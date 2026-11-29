# export_seed.py: writes the whole database as a text file of SQL commands
import sqlite3
from pathlib import Path

DB = Path("crudecompass.db")
OUT = Path("data") / "crudecompass_seed.sql"
SKIP_DATA_FOR = ("weather_readings",)     # keep the table design, leave out the changing rows

def main():
    if not DB.exists():
        raise SystemExit(f"{DB} not found. Run this from the folder that contains it.")
    OUT.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB)
    skipped = 0
    with OUT.open("w", encoding="utf-8") as f:
        for line in conn.iterdump():
            if any(line.startswith(f'INSERT INTO "{t}"') for t in SKIP_DATA_FOR):
                skipped += 1
                continue
            f.write(line + "\n")
    conn.close()
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1_000_000:.1f} MB), skipped {skipped} weather rows")

main()