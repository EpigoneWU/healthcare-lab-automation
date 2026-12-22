import csv
from pathlib import Path
import argparse
import json
from .db import SessionLocal, init_db
from .pipeline import import_csv, record_failure

def main():
    parser = argparse.ArgumentParser(description="Import synthetic lab CSV")
    parser.add_argument("csv_path")
    args = parser.parse_args()
    init_db()
    with SessionLocal() as db:
        try:
            result = import_csv(args.csv_path, db)
        except (OSError, ValueError, csv.Error) as exc:
            record_failure(db, Path(args.csv_path).name, "cli", type(exc).__name__)
            raise
        print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
