"""Live aircraft positions from a free, keyless ADS-B feed.

Two interchangeable community feeds are supported. Both re-broadcast what
volunteers' antennas pick up off 1090 MHz, and both return the same field names
(they run the same readsb-derived software), so one normaliser covers both.

  adsbfi  -- opendata.adsb.fi, richest: adds aircraft description, operator, year
  adsblol -- api.adsb.lol, same core fields, useful as a fallback
"""
import requests

from config import ADSB_SOURCE

# Community feeds run on donated bandwidth. Identify ourselves and poll gently.
USER_AGENT = "plane-watch/0.1 (personal hobby plane spotter; single home location)"

ENDPOINTS = {
    "adsbfi": "https://opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/{dist}",
    "adsblol": "https://api.adsb.lol/v2/point/{lat}/{lon}/{dist}",
}


def _num(value):
    """alt_baro is the integer altitude in feet, or the string 'ground'."""
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _clean_callsign(raw):
    """The feed pads callsigns to 8 chars ('UAL1495 ')."""
    cleaned = (raw or "").strip()
    return cleaned or None


def normalize(raw):
    alt = _num(raw.get("alt_baro"))
    return {
        "hex": (raw.get("hex") or "").strip().lower(),
        "callsign": _clean_callsign(raw.get("flight")),
        "registration": _clean_callsign(raw.get("r")),
        "type_code": _clean_callsign(raw.get("t")),
        "description": _clean_callsign(raw.get("desc")),
        "owner": _clean_callsign(raw.get("ownOp")),
        "year": _clean_callsign(raw.get("year")),
        "alt_ft": alt,
        "on_ground": raw.get("alt_baro") == "ground",
        "gs_kt": _num(raw.get("gs")),
        "track_deg": _num(raw.get("track")),
        "vert_rate_fpm": _num(raw.get("baro_rate")),
        "lat": _num(raw.get("lat")),
        "lon": _num(raw.get("lon")),
        "squawk": _clean_callsign(raw.get("squawk")),
        "emergency": _clean_callsign(raw.get("emergency")),
    }


def fetch(lat, lon, radius_nm, source=None, timeout=15):
    """Every aircraft the network can see within radius_nm of (lat, lon).

    Returns [] on any network trouble -- a live dashboard should skip a frame,
    not crash.
    """
    source = (source or ADSB_SOURCE)
    url = ENDPOINTS.get(source, ENDPOINTS["adsbfi"]).format(
        lat=lat, lon=lon, dist=int(round(radius_nm)))
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:
        return [], str(exc)

    # adsb.fi calls the list "aircraft"; adsb.lol calls it "ac".
    raw_list = payload.get("aircraft") or payload.get("ac") or []
    planes = [normalize(item) for item in raw_list]
    return [p for p in planes if p["hex"] and p["lat"] is not None], None
