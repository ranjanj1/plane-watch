"""One-time download of the offline lookup tables.

  airlines.csv -- OpenFlights: ICAO airline code -> airline name  (~6k rows)
  airports.csv -- OurAirports: ICAO ident -> airport name, city   (~80k rows)

Both are public-domain-ish community datasets. Re-run occasionally to refresh.
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import AIRLINES_CSV, AIRPORTS_CSV, DATA_DIR  # noqa: E402

SOURCES = [
    ("https://raw.githubusercontent.com/jpatokal/openflights/master/data/airlines.dat",
     AIRLINES_CSV),
    ("https://davidmegginson.github.io/ourairports-data/airports.csv",
     AIRPORTS_CSV),
]


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for url, dest in SOURCES:
        print(f"downloading {dest.name} ...", end=" ", flush=True)
        resp = requests.get(url, timeout=120)
        resp.raise_for_status()
        dest.write_bytes(resp.content)
        print(f"{len(resp.content) // 1024} KB")
    print("done")


if __name__ == "__main__":
    main()
