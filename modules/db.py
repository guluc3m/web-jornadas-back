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
        users(user_id*, email*, name)
        events(event_id*, event_name, speaker_name, place, t_init, t_end)
        registers(user_id*, event_id*)
        """

        self.__dbFile = dbFilename

        self.__dbConnection = sqlite3.connect(self.__dbFile)
        self.__dbCursor = self.__dbConnection.cursor()

        # Enforce foreign key constraints on registers table
        self.__dbCursor.execute("PRAGMA foreign_keys = ON;")

        try:
            # USERS TABLE
            # --------------------------------------------------------------------------------------
            tableExists = self.__dbCursor.execute(
                """
                SELECT 1 FROM sqlite_master
                WHERE type='table' AND name='?';
                """,
                self.__usersTable,
            )

            if tableExists.fetchone() is None:
                print("[ INFO ] USERS table not found: Created")
                self.__dbCursor.execute(
                    """
                    CREATE TABLE ? (
                        userid INTEGER,
                        email TEXT,
                        name TEXT NOT NULL,
                        PRIMARY KEY (userid, email)
                    );
                    """,
                    self.__usersTable,
                )

            # EVENTS TABLE
            # --------------------------------------------------------------------------------------
            tableExists = self.__dbCursor.execute(
                """
                SELECT 1 FROM sqlite_master
                WHERE type='table' AND name='?';
                """,
                self.__eventsTable,
            )

            if tableExists.fetchone() is None:
                print("[ INFO ] EVENTS table not found: Created")
                self.__dbCursor.execute(
                    """
                    CREATE TABLE ? (
                        event_id INTEGER PRIMARY KEY,
                        event_name TEXT UNIQUE,
                        speaker_name TEXT NOT NULL,
                        place TEXT NOT NULL,
                        t_init TEXT NOT NULL,
                        t_end TEXT NOT NULL
                    );
                    """,
                    self.__eventsTable,
                )

            # REGISTERS TABLE
            # --------------------------------------------------------------------------------------
            tableExists = self.__dbCursor.execute(
                """
                SELECT 1 FROM sqlite_master
                WHERE type='table' AND name='?';
                """,
                self.__registersTable,
            )

            if tableExists.fetchone() is None:
                print("[ INFO ] REGISTERS table not found: Created")
                self.__dbCursor.execute(
                    """
                    CREATE TABLE ? (
                        userid INTEGER,
                        event_id INTEGER,
                        PRIMARY KEY (userid, event_id),
                        FOREIGN KEY (userid) REFERENCES users(userid) ON UPDATE CASCADE,
                        FOREIGN KEY (event_id) REFERENCES events(event_id) ON UPDATE CASCADE
                    );
                    """,
                    self.__registersTable,
                )

        except sqlite3.Error:
            print(
                "[ ERROR ] SQLITE3 error during initialization operation",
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

        if self.__dbCursor:
            registeredUsersCount = self.__dbCursor.execute(
                """
                SELECT COUNT(*) AS reg_count
                FROM ?
                GROUP BY event_id
                """,
                self.__registersTable,
            ).fetchone()[0]

            print(f"[ INFO ] Found {registeredUsersCount} users in {eventId} table")

            return registeredUsersCount

        else:
            print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
            return 0

    def retrieve_usrs_registered(
        self, eventId: int, offset: int, numElements: int
    ) -> list[tuple[str, str]]:
        """
        Returns all registered users of an event, ordered by register time, and returned in tuples of size
        indexEnd - indexBegin.

        Parameters:
        eventId: ID of the event from which to retrieve the users.
        offset: Users table offset.
        indexEnd: Number of elements to read and return.

        Returns:
        Array of tuples with the name, the email, and all events where the user is registered.
        """

        if self.__dbCursor:
            registeredUsersCount = self.__dbCursor.execute(
                """
                SELECT u.name, u.email
                FROM ? u
                INNER JOIN ? r ON u.userid = r.userid
                WHERE r.event_id = ?
                ORDER BY u.userid
                LIMIT ?, OFFSET ?;
                """,
                (self.__usersTable, self.__eventsTable, eventId, numElements, offset),
            )

            # TODO: Esta wea hay que probarla, no tengo ni puta idea si lo devuelve como yo quiero
            return registeredUsersCount.fetchall()

        else:
            print("[ ERROR ] DB cursor not initialized", file=sys.stderr)
            return [("user", "user@placeholder.com")]
