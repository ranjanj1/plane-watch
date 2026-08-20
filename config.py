"""Settings, loaded from .env. See .env.example for what each one means."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _f(name, default):
    return float(os.getenv(name) or default)


def _i(name, default):
    return int(float(os.getenv(name) or default))


# Where you are. The web UI writes home.json when you pick a spot on the map;
# it wins over .env so both the UI and the watcher agree on one location.
HOME_FILE = BASE_DIR / "home.json"


def _home_override():
    try:
        import json
        return json.loads(HOME_FILE.read_text())
    except Exception:
        return {}


_home = _home_override()
HOME_LAT = float(_home.get("lat") or _f("HOME_LAT", 38.9989))
HOME_LON = float(_home.get("lon") or _f("HOME_LON", -84.6266))
HOME_ELEV_FT = float(_home.get("elev_ft") or _f("HOME_ELEV_FT", 900))
HOME_LABEL = _home.get("label") or "Home"

# How much sky.
SCAN_RADIUS_NM = _f("SCAN_RADIUS_NM", 20)
OVERHEAD_RADIUS_NM = _f("OVERHEAD_RADIUS_NM", 3)
MAX_ALERT_ALT_FT = _i("MAX_ALERT_ALT_FT", 30000)
ALERT_COOLDOWN_MIN = _i("ALERT_COOLDOWN_MIN", 30)
POLL_INTERVAL_SEC = _i("POLL_INTERVAL_SEC", 5)

ADSB_SOURCE = os.getenv("ADSB_SOURCE", "adsbfi").strip().lower()

NTFY_BASE_URL = (os.getenv("NTFY_BASE_URL") or "https://ntfy.sh").rstrip("/")
NTFY_TOPIC = (os.getenv("NTFY_TOPIC") or "").strip()

DB_PATH = BASE_DIR / "sightings.sqlite"
DATA_DIR = BASE_DIR / "data"
AIRLINES_CSV = DATA_DIR / "airlines.csv"
AIRPORTS_CSV = DATA_DIR / "airports.csv"
