import os
import re
import sqlite3
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from shutil import copy

"""
DB handler for all info stored about the event, with possible
reutilization for other events.

Users Table
  - userid (INTEGER, PRIMARY KEY) - Unique identifier for the user.
  - email (TEXT, UNIQUE, NOT NULL) - User's email address.
  - name (TEXT, NOT NULL) - User's display name.

Events Table
  - event_id (INTEGER, PRIMARY KEY) - Unique identifier for the event.
  - event_name (TEXT, UNIQUE) - Name of the event.
  - speaker_name (TEXT, NOT NULL) - Name of the presenter/speaker.
  - place (TEXT, NOT NULL) - Location of the event.
  - day (TEXT, NOT NULL) - Day of the event.
  - t_init (TEXT, NOT NULL) - Starting time/date.
  - t_end (TEXT, NOT NULL) - Ending time/date.

Registers Table (Many-to-Many Join Table)
  - userid (INTEGER, PRIMARY KEY) - Foreign key linking to Users (`ON UPDATE CASCADE`).
  - event_id (INTEGER, PRIMARY KEY) - Foreign key linking to Events (`ON UPDATE CASCADE`).

System state Table
  - key (TEXT, PRIMARY KEY) - Key of the value to share across processes on the backend
  - value (INTEGER) - Value of said key
"""


class DbHandler:
    dbFile = "event.db"
    usersTable = "users"
    eventsTable = "events"
    registersTable = "registers"
    stateTable = "state"
    __dbConnection = None
    __dbCursor = None

    # Kepp the count of operations, to backup the DDBB each 20 operations
    __opCount = 0
    __opIter = 10

    def __init__(self, dbFilename: str, workers: int):
        """
        Connects to the database and checks if required tables are created.
        users(userid*, email, name)
        events(event_id*, event_name, speaker_name, place, t_init, t_end)
        registers(userid*, event_id*)
        """

        self.dbFile = dbFilename
        self.__opCount = 0
        self._lock = threading.RLock()

        # The connection is shared between request worker threads and the
        # lifespan shutdown handler, so serialize access with _lock.
        self.__dbConnection = sqlite3.connect(
            self.dbFile,
            timeout=30,
            check_same_thread=False,
            isolation_level=None,
        )
        self.__dbCursor = self.__dbConnection.cursor()

        # Enforce foreign key constraints and wait for concurrent writers
        self.__dbCursor.execute("PRAGMA foreign_keys = ON;")
        self.__dbCursor.execute("PRAGMA journal_mode=WAL;")
        self.__dbCursor.execute("PRAGMA busy_timeout = 30000;")

        # Backup dir for the DDBB
        os.makedirs("backup", exist_ok=True)

        try:
            # USERS TABLE
            # --------------------------------------------------------------------------------------
            self.__dbCursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.usersTable} (
                    userid INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL
                );
                """
            )

            # EVENTS TABLE
            # --------------------------------------------------------------------------------------
            self.__dbCursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.eventsTable} (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_name TEXT UNIQUE,
                    speaker_name TEXT NOT NULL,
                    place TEXT NOT NULL,
                    day TEXT NOT NULL,
                    t_init TEXT NOT NULL,
                    t_end TEXT NOT NULL
                );
                """
            )

            # REGISTERS TABLE
            # --------------------------------------------------------------------------------------
            self.__dbCursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.registersTable} (
                    userid INTEGER,
                    event_id INTEGER,
                    PRIMARY KEY (userid, event_id),
                    FOREIGN KEY (userid) REFERENCES {self.usersTable}(userid) ON UPDATE CASCADE,
                    FOREIGN KEY (event_id) REFERENCES {self.eventsTable}(event_id) ON UPDATE CASCADE
                );
                """
            )

            # SYSTEM STATE TABLE
            # --------------------------------------------------------------------------------------
            self.__dbCursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.stateTable} (
                    key TEXT PRIMARY KEY,
                    value INTEGER
                );
                """
            )
            self.__dbCursor.execute(
                f"INSERT OR REPLACE INTO {self.stateTable} (key, value) VALUES ('workers', ?);",
                (workers,),
            )

            self.__dbConnection.commit()

        except sqlite3.Error as e:
            print(
                f"[ ERROR ] SQLITE3 error during initialization operation: {e}",
                file=sys.stderr,
            )

    @contextmanager
    def _worker_slot(self):
        """Guarantees that every acquired DB worker slot is released."""
        acquired = self.acquire_worker()
        try:
            yield acquired
        finally:
            if acquired:
                self.release_worker()

    def retrieve_num_registered(self, eventId: int) -> int:
        """
        Retrieves the amount of users registered to an event.

        Parameters:
        eventId: ID of the event.

        Returns:
        Registered users to event.
        """
        with self._lock:
            with self._worker_slot() as acquired:
                if not acquired:
                    return 0

                if not self.__dbCursor:
                    print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
                    return 0

                try:
                    row = self.__dbCursor.execute(
                        f"""
                        SELECT COUNT(*) AS reg_count
                        FROM {self.registersTable}
                        WHERE event_id = ?;
                        """,
                        (eventId,),
                    ).fetchone()

                    registeredUsersCount = row[0] if row else 0

                    print(
                        f"[ INFO ] Found {registeredUsersCount} users registered to event {eventId}"
                    )

                    return registeredUsersCount

                except sqlite3.Error as e:
                    print(
                        f"[ ERROR ] SQLITE3 error retrieving registered count: {e}",
                        file=sys.stderr,
                    )
                    return 0

    def retrieve_usrs_registered(
        self, eventId: int, offset: int, numElements: int
    ) -> list[tuple[str, str]]:
        """
        Returns registered users of an event, ordered by userid, paginated.

        Parameters:
        eventId: ID of the event from which to retrieve the users.
        offset: Offset into the result set to start from.
        numElements: Number of elements to read and return.

        Returns:
        List of tuples (name, email) of registered users.
        """
        with self._lock:
            with self._worker_slot() as acquired:
                if not acquired:
                    return []

                if not self.__dbCursor:
                    print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
                    return []

                try:
                    result = self.__dbCursor.execute(
                        f"""
                        SELECT u.name, u.email
                        FROM {self.usersTable} u
                        INNER JOIN {self.registersTable} r ON u.userid = r.userid
                        WHERE r.event_id = ?
                        ORDER BY u.userid
                        LIMIT ? OFFSET ?;
                        """,
                        (eventId, numElements, offset),
                    )

                    return result.fetchall()

                except sqlite3.Error as e:
                    print(
                        f"[ ERROR ] SQLITE3 error retrieving registered users: {e}",
                        file=sys.stderr,
                    )
                    return []

    def register_usr(self, name: str, email: str, eventsIds: list[int]) -> bool:
        """
        Gets the user we want to register, checks if he already registered
        to any other event, and updates the registration accordingly

        Parameters:
        name: User real name
        email: Registered user email
        eventsIds: Array with all IDs to subscribe the user to

        Returns:
        True if the operation completed, False otherwise.
        """
        emailPattern = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

        with self._lock:
            if not self.__dbCursor or not self.__dbConnection:
                print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
                return False

            # sanity check, email format before touching the DB
            if not emailPattern.match(email):
                print(f"[ ERROR ] '{email}' doesn't look like a valid email address.")
                return False

            with self._worker_slot() as acquired:
                if not acquired:
                    print("[ ERROR ] No DB workers available", file=sys.stderr)
                    return False

                try:
                    self.__dbConnection.execute("BEGIN IMMEDIATE;")

                    # Use INSERT OR IGNORE because the email is UNIQUE.
                    # If the user already exists, this just does nothing.
                    self.__dbCursor.execute(
                        f"INSERT OR IGNORE INTO {self.usersTable} (email, name) VALUES (?, ?);",
                        (email, name),
                    )

                    # grab the userid
                    row = self.__dbCursor.execute(
                        f"SELECT userid FROM {self.usersTable} WHERE email = ?;",
                        (email,),
                    ).fetchone()

                    if not row:
                        self.__dbConnection.execute("ROLLBACK;")
                        print(f"[ ERROR ] Failed to retrieve user ID for {email}")
                        return False

                    userId = row[0]

                    # link the user to each event in the list
                    for eventId in eventsIds:
                        # INSERT OR IGNORE handles the case where a user tries
                        # to register for the same event twice.
                        self.__dbCursor.execute(
                            f"INSERT OR IGNORE INTO {self.registersTable} (userid, event_id) VALUES (?, ?);",
                            (userId, eventId),
                        )

                    # Save everything to the disk
                    self.__dbConnection.execute("COMMIT;")
                    print(f"[ INFO ] Successfully updated registrations for: {email}")
                    # Si lees esto eres un muerdeantenas
                    return True

                except sqlite3.Error as e:
                    try:
                        self.__dbConnection.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass
                    print(
                        f"[ ERROR ] Something went sideways while registering the user: {e}",
                        file=sys.stderr,
                    )
                    return False

    def retrieve_events(self) -> list[tuple[int, str, str, str, str, str]]:
        """
        Returns a list with all events available.

        Returns:
        List with all events in tuples with the following order: [EVENT_ID, TITLE, HOST, HOURS, DAY, PLACE]
        """
        with self._lock:
            with self._worker_slot() as acquired:
                if not acquired:
                    return [(0, "", "", "", "", "")]

                if not self.__dbCursor or not self.__dbConnection:
                    print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
                    return [(0, "", "", "", "", "")]

                try:
                    result = self.__dbCursor.execute(
                        f"SELECT * FROM {self.eventsTable}"
                    )

                    # List comprenhension on the fetched data of the table, using the schema defined in the docstrings
                    return [
                        (
                            int(event_id),
                            str(event_name),
                            str(speaker_name),
                            f"{t_init[:1]}:{t_init[2:]} - {t_end[:1]}:{t_end[2:]}",
                            str(day),
                            str(place),
                        )
                        for (
                            event_id,
                            event_name,
                            speaker_name,
                            place,
                            day,
                            t_init,
                            t_end,
                        ) in result.fetchall()
                    ]

                except sqlite3.Error as e:
                    print(
                        "[ ERROR ] Failed to retrieve data from database",
                        file=sys.stderr,
                    )
                    return [(0, "", "", "", "", "")]

    def close(self):
        """Commits any pending changes and closes the database connection."""
        with self._lock:
            if self.__dbConnection:
                self.__dbConnection.commit()
                self.__dbConnection.close()
                self.__dbConnection = None
                self.__dbCursor = None

    def acquire_worker(self) -> bool:
        """
        Acquires one of the free workers, whose value is stored in the DDBB.

        Returns:
        - True if free
        - False if all occupied
        """
        with self._lock:
            if not self.__dbCursor or not self.__dbConnection:
                print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
                return False

            # Periodic backup every __opIter operations
            if self.__opCount % self.__opIter == 0:
                copy(
                    f"./{self.dbFile}",
                    f"./backup/{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}.db",
                )
            self.__opCount = (self.__opCount + 1) % self.__opIter

            try:
                self.__dbCursor.execute(
                    f"""
                    UPDATE {self.stateTable}
                    SET value = value - 1
                    WHERE key = 'workers' AND value > 0;
                    """
                )
                return self.__dbCursor.rowcount != 0
            except sqlite3.Error as e:
                print(
                    f"[ ERROR ] SQLITE3 error acquiring worker slot: {e}",
                    file=sys.stderr,
                )
                return False

    def release_worker(self) -> bool:
        """
        Releases one of the occupied workers, whose value is stored in the DDBB

        Returns:
        - True
        """
        with self._lock:
            if not self.__dbCursor or not self.__dbConnection:
                print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
                return False

            try:
                self.__dbCursor.execute(
                    f"UPDATE {self.stateTable} SET value = value + 1 WHERE key = 'workers';"
                )
                return True
            except sqlite3.Error as e:
                print(
                    f"[ ERROR ] SQLITE3 error releasing worker slot: {e}",
                    file=sys.stderr,
                )
                return False

    @staticmethod
    def populate_table(
        event_id: int,
        event_name: str,
        speaker_name: str,
        place: str,
        day: str,
        t_init: int,
        t_end: int,
    ):
        dbConnection = sqlite3.connect(DbHandler.dbFile)
        dbCursor = dbConnection.cursor()

        # Preconditions
        if (
            event_id > 1000
            or event_id < 0
            or len(event_name) > 100
            or len(speaker_name) > 50
            or len(place) > 15
            or len(day) > 20
            or t_init > 9999
            or t_end > 9999
        ):
            return -1

        try:
            dbCursor.execute(
                f"""
                INSERT OR REPLACE INTO {DbHandler.eventsTable} VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, event_name, speaker_name, place, day, t_init, t_end),
            )

        except sqlite3.Error as e:
            print(
                f"[ ERROR ] SQLITE3 error during insert operation: {e}",
                file=sys.stderr,
            )
            return -1

        dbConnection.commit()
        return 0
