import argparse
import json
from .db import SessionLocal, init_db
from .pipeline import import_csv

def main():
    parser = argparse.ArgumentParser(description="Import synthetic lab CSV")
    parser.add_argument("csv_path")
    args = parser.parse_args()
    init_db()
    with SessionLocal() as db:
        print(json.dumps(import_csv(args.csv_path, db), indent=2))

if __name__ == "__main__":
    main()
