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

import sqlite3
import sys
import argparse

from modules.db import DbHandler

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        prog="table_pop_jornadas", description="Table population with events info Jornadas Técnicas"
    )

    parser.add_argument("--event_id")
    parser.add_argument("--event_name")
    parser.add_argument("--speaker_name")
    parser.add_argument("--place")
    parser.add_argument("--day")
    parser.add_argument("--t_init")
    parser.add_argument("--t_end")

    args = parser.parse_args()

    DbHandler.populate_table(int(args.event_id),
                             args.event_name,
                             args.speaker_name,
                             args.place,
                             args.day,
                             int(args.t_init),
                             int(args.t_end))
