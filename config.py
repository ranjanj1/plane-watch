"""Settings, loaded from .env. See .env.example for what each one means."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Anything we write lives here. Locally that's the project folder; on a hosted
# read-only filesystem (Vercel and friends) point it at a writable temp dir with
# PLANEWATCH_STATE_DIR=/tmp. Reference data stays in the repo either way.
STATE_DIR = Path(os.getenv("PLANEWATCH_STATE_DIR") or BASE_DIR)

# A hosted instance is shared: several visitors hit the same warm container. If
# one of them saved a location it would become everyone else's default, so
# persisting "home" is a local-only feature. The map still works either way -
# the page sends lat/lon with every /api/planes call.
HOSTED = bool(os.getenv("PLANEWATCH_STATE_DIR"))


def _f(name, default):
    return float(os.getenv(name) or default)


def _i(name, default):
    return int(float(os.getenv(name) or default))


# Where you are. The web UI writes home.json when you pick a spot on the map;
# it wins over .env so both the UI and the watcher agree on one location.
HOME_FILE = STATE_DIR / "home.json"


def _home_override():
    try:
        import json
        return json.loads(HOME_FILE.read_text())
    except Exception:
        return {}


_home = _home_override()
# Fallback is CVG airport - a public landmark, and a sensible default for
# anyone who clones this. home.json overrides it the moment you pick a spot.
HOME_LAT = float(_home.get("lat") or _f("HOME_LAT", 39.0489))
HOME_LON = float(_home.get("lon") or _f("HOME_LON", -84.6678))
HOME_ELEV_FT = float(_home.get("elev_ft") or _f("HOME_ELEV_FT", 900))
HOME_LABEL = _home.get("label") or os.getenv("HOME_LABEL") or "Home"

# How much sky.
SCAN_RADIUS_NM = _f("SCAN_RADIUS_NM", 20)
OVERHEAD_RADIUS_NM = _f("OVERHEAD_RADIUS_NM", 3)
MAX_ALERT_ALT_FT = _i("MAX_ALERT_ALT_FT", 30000)
ALERT_COOLDOWN_MIN = _i("ALERT_COOLDOWN_MIN", 30)
POLL_INTERVAL_SEC = _i("POLL_INTERVAL_SEC", 5)

# What you can actually see. A balcony shows you a wedge of sky, not a dome:
# walls cut it off left and right, the railing cuts off the bottom, and the
# ceiling cuts off the top -- so anything near straight up is hidden.
_view = _home.get("view") or {}
VIEW_BEARING_DEG = float(_view.get("bearing") or _f("VIEW_BEARING_DEG", 135))
VIEW_WIDTH_DEG = float(_view.get("width") or _f("VIEW_WIDTH_DEG", 170))
VIEW_MIN_ELEV_DEG = float(_view.get("min_elev") if _view.get("min_elev") is not None
                          else _f("VIEW_MIN_ELEV_DEG", 10))
VIEW_MAX_ELEV_DEG = float(_view.get("max_elev") or _f("VIEW_MAX_ELEV_DEG", 75))
# When true, only push about aircraft that will actually cross your view.
VIEW_ONLY_ALERTS = (os.getenv("VIEW_ONLY_ALERTS", "true").strip().lower()
                    in ("1", "true", "yes", "on"))

ADSB_SOURCE = os.getenv("ADSB_SOURCE", "adsbfi").strip().lower()

NTFY_BASE_URL = (os.getenv("NTFY_BASE_URL") or "https://ntfy.sh").rstrip("/")
NTFY_TOPIC = (os.getenv("NTFY_TOPIC") or "").strip()

DB_PATH = STATE_DIR / "sightings.sqlite"
DATA_DIR = BASE_DIR / "data"
AIRLINES_CSV = DATA_DIR / "airlines.csv"
AIRPORTS_CSV = DATA_DIR / "airports.csv"
