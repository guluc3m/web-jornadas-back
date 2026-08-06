#! env python

"""
Usage example:

./populate_table.py --event_id 1000 \
                    --event_name "How to Basic" \
                    --speaker_name "Pepito de los palotes" \
                    --place "2.3.C05" \
                    --day "14 septiembre" \
                    --t_init "1400" \
                    --t_end "1500"
"""

import argparse

from .modules.db import DbHandler


def populate_curr_info():
    """
    Functions already has a default setup, either from past events, or from the current
    one, ready to deploy directly into the running app.
    """
    DbHandler.populate_table(1, "Charla1", "Nombre1", "XX.XX.XX", "Dia 1", 1000, 1100)
    DbHandler.populate_table(2, "Charla2", "Nombre2", "XX.XX.XX", "Dia 1", 1200, 1300)
    DbHandler.populate_table(3, "Charla3", "Nombre3", "XX.XX.XX", "Dia 2", 1000, 1100)
    DbHandler.populate_table(4, "Charla4", "Nombre4", "XX.XX.XX", "Dia 2", 1200, 1300)
    DbHandler.populate_table(5, "Charla5", "Nombre5", "XX.XX.XX", "Dia 3", 1000, 1100)
    DbHandler.populate_table(6, "Charla6", "Nombre6", "XX.XX.XX", "Dia 3", 1200, 1300)
    DbHandler.populate_table(7, "Charla7", "Nombre7", "XX.XX.XX", "Dia 4", 1000, 1100)
    DbHandler.populate_table(8, "Charla8", "Nombre8", "XX.XX.XX", "Dia 4", 1200, 1300)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        prog="table_pop_jornadas",
        description="Table population with events info Jornadas Técnicas",
    )

    parser.add_argument("--event_id")
    parser.add_argument("--event_name")
    parser.add_argument("--speaker_name")
    parser.add_argument("--place")
    parser.add_argument("--day")
    parser.add_argument("--t_init")
    parser.add_argument("--t_end")

    args = parser.parse_args()

    DbHandler.populate_table(
        int(args.event_id),
        args.event_name,
        args.speaker_name,
        args.place,
        args.day,
        int(args.t_init),
        int(args.t_end),
    )
