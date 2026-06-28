import sqlite3

"""
DB handler for all info stored about the event, with possible
reutilization for other events.

users(user_id*, email*, name)
events(event_id*, event_name, speaker_name, place, t_init, t_end)
registers(user_id*, event_id*)
"""


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect("jornadas.db")
    cursor = conn.cursor()

    # Check if users and
    table_exists = cursor.execute("SELECT FROM users")

    return conn
