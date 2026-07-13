import re
import sqlite3
import sys

"""
DB handler for all info stored about the event, with possible
reutilization for other events.
"""


class DbHandler:
    __dbFile = None
    __usersTable = "users"
    __eventsTable = "events"
    __registersTable = "registers"
    __dbConnection = None
    __dbCursor = None

    def __init__(self, dbFilename: str):
        """
        Connects to the database and checks if required tables are created.
        users(userid*, email, name)
        events(event_id*, event_name, speaker_name, place, t_init, t_end)
        registers(userid*, event_id*)
        """

        self.__dbFile = dbFilename

        self.__dbConnection = sqlite3.connect(self.__dbFile)
        self.__dbCursor = self.__dbConnection.cursor()

        # Enforce foreign key constraints
        self.__dbCursor.execute("PRAGMA foreign_keys = ON;")

        try:
            # USERS TABLE
            # --------------------------------------------------------------------------------------
            tableExists = self.__dbCursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;",
                (self.__usersTable,),
            )

            if tableExists.fetchone() is None:
                print("[ INFO ] USERS table not found: Created")
                self.__dbCursor.execute(
                    f"""
                    CREATE TABLE {self.__usersTable} (
                        userid INTEGER PRIMARY KEY,
                        email TEXT UNIQUE NOT NULL,
                        name TEXT NOT NULL
                    );
                    """
                )

            # EVENTS TABLE
            # --------------------------------------------------------------------------------------
            tableExists = self.__dbCursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;",
                (self.__eventsTable,),
            )

            if tableExists.fetchone() is None:
                print("[ INFO ] EVENTS table not found: Created")
                self.__dbCursor.execute(
                    f"""
                    CREATE TABLE {self.__eventsTable} (
                        event_id INTEGER PRIMARY KEY,
                        event_name TEXT UNIQUE,
                        speaker_name TEXT NOT NULL,
                        place TEXT NOT NULL,
                        t_init TEXT NOT NULL,
                        t_end TEXT NOT NULL
                    );
                    """
                )

            # REGISTERS TABLE
            # --------------------------------------------------------------------------------------
            tableExists = self.__dbCursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;",
                (self.__registersTable,),
            )

            if tableExists.fetchone() is None:
                print("[ INFO ] REGISTERS table not found: Created")
                self.__dbCursor.execute(
                    f"""
                    CREATE TABLE {self.__registersTable} (
                        userid INTEGER,
                        event_id INTEGER,
                        PRIMARY KEY (userid, event_id),
                        FOREIGN KEY (userid) REFERENCES {self.__usersTable}(userid) ON UPDATE CASCADE,
                        FOREIGN KEY (event_id) REFERENCES {self.__eventsTable}(event_id) ON UPDATE CASCADE
                    );
                    """
                )

            self.__dbConnection.commit()

        except sqlite3.Error as e:
            print(
                f"[ ERROR ] SQLITE3 error during initialization operation: {e}",
                file=sys.stderr,
            )

    def retrieve_num_registered(self, eventId: int) -> int:
        """
        Retrieves the amount of users registered to an event.

        Parameters:
        eventId: ID of the event.

        Returns:
        Registered users to event.
        """

        if not self.__dbCursor:
            print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
            return 0

        try:
            row = self.__dbCursor.execute(
                f"""
                SELECT COUNT(*) AS reg_count
                FROM {self.__registersTable}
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

        if not self.__dbCursor:
            print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
            return []

        try:
            result = self.__dbCursor.execute(
                f"""
                SELECT u.name, u.email
                FROM {self.__usersTable} u
                INNER JOIN {self.__registersTable} r ON u.userid = r.userid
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

    def register_usr(self, name: str, email: str, eventsIds: list[int]):
        """
        Gets the user we want to register, checks if he already registered
        to any other event, and updates the registration accordingly

        Parameters:
        name: User real name
        email: Registered user email
        eventsIds: Array with all IDs to subscribe the user to
        """

        emailPattern = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

        if not self.__dbCursor or not self.__dbConnection:
            print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
            return

        # sanity check, email format before touching the DB
        if not emailPattern.match(email):
            print(f"[ ERROR ] '{email}' doesn't look like a valid email address.")
            return

        try:
            # Use INSERT OR IGNORE because the email is UNIQUE.
            # If the user already exists, this just does nothing.
            self.__dbCursor.execute(
                f"INSERT OR IGNORE INTO {self.__usersTable} (email, name) VALUES (?, ?);",
                (email, name),
            )

            # grab the userid
            row = self.__dbCursor.execute(
                f"SELECT userid FROM {self.__usersTable} WHERE email = ?;",
                (email,),
            ).fetchone()

            if not row:
                print(f"[ ERROR ] Failed to retrieve user ID for {email}")
                return

            userId = row[0]

            # link the user to each event in the list
            for eventId in eventsIds:
                # INSERT OR IGNORE handles the case where a user tries 
                # to register for the same event twice.
                self.__dbCursor.execute(
                    f"INSERT OR IGNORE INTO {self.__registersTable} (userid, event_id) VALUES (?, ?);",
                    (userId, eventId),
                )

            # Save everything to the disk
            self.__dbConnection.commit()
            print(f"[ INFO ] Successfully updated registrations for: {email}")
            # Si lees esto eres un muerdeantenas

        except sqlite3.Error as e: 
            self.__dbConnection.rollback()
            print(f"[ ERROR ] Something went sideways while registering the user: {e}", file=sys.stderr)

    def close(self):
        """Commits any pending changes and closes the database connection."""
        if self.__dbConnection:
            self.__dbConnection.commit()
            self.__dbConnection.close()
            self.__dbConnection = None
            self.__dbCursor = None
