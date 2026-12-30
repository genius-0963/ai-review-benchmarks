"""Run the report service with Python 3.10 or later."""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict

import reports


def main():
    parser = argparse.ArgumentParser(description="Schedule reports and inspect deliveries.")
    parser.add_argument("--db", default="reports.sqlite")
    commands = parser.add_subparsers(required=True, dest="command")
    schedule = commands.add_parser("schedule")
    schedule.add_argument("name")
    schedule.add_argument("at", type=int, help="Unix time in seconds")
    work = commands.add_parser("work")
    work.add_argument("--queue", required=True)
    work.add_argument("--now", type=int, required=True)
    history = commands.add_parser("history")
    history.add_argument("--limit", type=int, default=20)
    history.add_argument("--cursor")
    commands.add_parser("export")
    history.add_argument("--cursor", type=int)
    export = commands.add_parser("export")
    export.add_argument("--output", help="write the CSV to a file instead of stdout")
    commands.add_parser("summary")
    commands.add_parser("archive")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db)) as db:
        reports.migrate(db)
        if args.command == "schedule":
            print(reports.schedule(db, args.name, args.at))
        elif args.command == "work":
            print(reports.deliver_due(db, args.queue, args.now))
        elif args.command == "history":
            print(json.dumps(asdict(reports.history(db, args.limit, args.cursor))))
        elif args.command == "export":
            if args.output is not None:
                db_path = os.path.realpath(args.db)
                protected = {db_path} | {db_path + suffix for suffix in ("-wal", "-shm", "-journal")}
                if os.path.realpath(args.output) in protected or (
                    os.path.exists(args.output)
                    and any(
                        os.path.exists(p) and os.path.samefile(args.output, p)
                        for p in protected
                    )
                ):
                    parser.error("--output must not overwrite the database or its journal files")
                with open(args.output, "w", newline="", encoding="utf-8") as f:
                    count = reports.write_export(db, f)
            else:
                sys.stdout.reconfigure(newline="")
                count = reports.write_export(db, sys.stdout)
            print(f"Exported {count} rows", file=sys.stderr)
        elif args.command == "summary":
            print(json.dumps(reports.summary(db)))
        elif args.command == "archive":
            reports.export_to_sink(db, lambda batch: print(json.dumps(batch)))


if __name__ == "__main__":
    main()
