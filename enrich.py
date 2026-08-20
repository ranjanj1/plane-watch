"""Turn raw ADS-B fields into things a human wants to read.

A raw contact is 'ATN3315 / B763 / 13625 ft'. What you actually want on your
phone at 2am is 'Air Transport International, Boeing 767-300F, descending into
CVG from Rockford'. This module does that translation using two offline CSVs
plus one small online lookup for routes.
"""
import csv
import re
import sys

import requests

import db
import geo
from config import (AIRLINES_CSV, AIRPORTS_CSV, HOME_LAT, HOME_LON)

# Airports within this many nm of home are candidates for "descending into X".
LOCAL_AIRPORT_RADIUS_NM = 60
REAL_AIRPORT_TYPES = {"large_airport", "medium_airport"}

# Callsigns are '<3-letter ICAO airline><flight number>'. Anything else (a bare
# tail number like N725AA) is a private or general-aviation flight.
_AIRLINE_CALLSIGN = re.compile(r"^([A-Z]{3})(\d[A-Z0-9]*)$")

# The OpenFlights dump is from ~2014, so it is thin on freight operators (most of
# what crosses CVG at night) and stale on carriers that launched or rebranded
# since. These take precedence over the CSV.
AIRLINE_OVERRIDES = {
    # Freight -- the CVG night shift
    "GTI": "Atlas Air", "ATN": "Air Transport International", "ABX": "ABX Air",
    "CKS": "Kalitta Air", "BOX": "AeroLogic", "DHK": "DHL Air UK",
    "DAE": "DHL Aero Expreso", "GEC": "Lufthansa Cargo", "FDX": "FedEx Express",
    "UPS": "UPS Airlines", "CLX": "Cargolux", "NCA": "Nippon Cargo Airlines",
    "AJT": "Amerijet International", "CAO": "Air China Cargo",
    "GXA": "Amazon Air", "SQC": "Singapore Airlines Cargo",
    "CJT": "Cargojet", "MPH": "Martinair Cargo", "GEC": "Lufthansa Cargo",
    # Passenger carriers OpenFlights gets wrong or has never heard of
    "MXY": "Breeze Airways", "VXP": "Avelo Airlines", "ROU": "Air Canada Rouge",
    "LXJ": "Flexjet", "EJA": "NetJets", "JIA": "PSA Airlines",
    "EDV": "Endeavor Air", "GJS": "GoJet Airlines", "SCX": "Sun Country",
    "AAY": "Allegiant Air", "NKS": "Spirit Airlines", "FFT": "Frontier Airlines",
    "SKW": "SkyWest", "ASH": "Mesa Airlines", "RPA": "Republic Airways",
}

_airlines = None
_airports = None
_local_airports = None


def _load_airlines():
    """OpenFlights airlines.dat: id, name, alias, iata, icao, callsign, country, active."""
    global _airlines
    if _airlines is not None:
        return _airlines
    _airlines = {}
    try:
        with open(AIRLINES_CSV, newline="", encoding="utf-8", errors="replace") as fh:
            for row in csv.reader(fh):
                if len(row) < 5:
                    continue
                icao, name = row[4].strip(), row[1].strip()
                if len(icao) == 3 and icao.isalpha() and name and name != "\\N":
                    _airlines.setdefault(icao.upper(), name)
    except FileNotFoundError:
        print("[warn] data/airlines.csv missing -- run scripts/fetch_reference_data.py",
              file=sys.stderr)
    return _airlines


def _load_airports():
    """OurAirports airports.csv, keyed by ICAO-style ident."""
    global _airports
    if _airports is not None:
        return _airports
    _airports = {}
    try:
        with open(AIRPORTS_CSV, newline="", encoding="utf-8", errors="replace") as fh:
            for row in csv.DictReader(fh):
                ident = (row.get("ident") or "").strip().upper()
                if len(ident) != 4:
                    continue
                try:
                    lat = float(row.get("latitude_deg") or "nan")
                    lon = float(row.get("longitude_deg") or "nan")
                except ValueError:
                    lat = lon = float("nan")
                _airports[ident] = {
                    "name": (row.get("name") or "").strip(),
                    "city": (row.get("municipality") or "").strip(),
                    "country": (row.get("iso_country") or "").strip(),
                    "iata": (row.get("iata_code") or "").strip(),
                    "type": (row.get("type") or "").strip(),
                    "lat": lat,
                    "lon": lon,
                }
    except FileNotFoundError:
        print("[warn] data/airports.csv missing -- run scripts/fetch_reference_data.py",
              file=sys.stderr)
    return _airports


def local_airports():
    """Real airports within LOCAL_AIRPORT_RADIUS_NM of home, nearest first.

    Precomputed once so that naming the field a plane is working costs a few
    dozen distance checks per plane instead of eighty thousand.
    """
    global _local_airports
    if _local_airports is not None:
        return _local_airports
    _local_airports = []
    for ident, info in _load_airports().items():
        if info["type"] not in REAL_AIRPORT_TYPES:
            continue
        if info["lat"] != info["lat"]:  # NaN check
            continue
        dist = geo.haversine_nm(HOME_LAT, HOME_LON, info["lat"], info["lon"])
        if dist <= LOCAL_AIRPORT_RADIUS_NM:
            _local_airports.append((ident, info))
    _local_airports.sort(key=lambda pair: geo.haversine_nm(
        HOME_LAT, HOME_LON, pair[1]["lat"], pair[1]["lon"]))
    return _local_airports


def nearest_airport(lat, lon):
    """(ident, info, distance_nm) for the closest real airport, or None."""
    best = None
    for ident, info in local_airports():
        dist = geo.haversine_nm(lat, lon, info["lat"], info["lon"])
        if best is None or dist < best[2]:
            best = (ident, info, dist)
    return best


def short_code(ident, info=None):
    """Prefer the IATA code people actually say out loud: KCVG -> CVG."""
    info = info or airport(ident)
    if info and info.get("iata"):
        return info["iata"]
    return ident[1:] if len(ident) == 4 and ident.startswith("K") else ident


def airline_for(callsign, owner=None):
    """Best available human name for who is operating this flight."""
    match = _AIRLINE_CALLSIGN.match((callsign or "").upper())
    if match:
        prefix = match.group(1)
        if prefix in AIRLINE_OVERRIDES:
            return AIRLINE_OVERRIDES[prefix]
        name = _load_airlines().get(prefix)
        if name:
            return name
    if owner:
        # Registry owner names are shouty and full of LLC noise; tidy them up.
        # 'CARGO AIRCRAFT MANAGEMENT INC' -> 'Cargo Aircraft Management'
        words = owner.title().replace(",", " ").split()
        noise = {"Inc", "Inc.", "Llc", "Llc.", "L.L.C.", "Ltd", "Ltd.", "Co", "Co.",
                 "Corp", "Corp.", "Dba", "Trustee", "Trust", "Lp", "Plc"}
        while words and words[-1] in noise:
            words.pop()
        return " ".join(words).strip(" ,.") or owner.title()
    if match:
        return match.group(1)
    return "Private / GA"


def flight_number(callsign):
    match = _AIRLINE_CALLSIGN.match((callsign or "").upper())
    return f"{match.group(1)}{match.group(2)}" if match else callsign


def airport(icao):
    return _load_airports().get((icao or "").strip().upper())


def airport_label(icao):
    """'Cincinnati (CVG)' -- short enough for a notification line."""
    info = airport(icao)
    if not info:
        return icao
    place = info["city"] or info["name"]
    code = info["iata"] or icao
    return f"{place} ({code})"


def route_for(callsign, timeout=6):
    """Scheduled origin-destination for a callsign, e.g. 'KRFD-KCVG'.

    Comes from hexdb.io, a community schedule database. Cached locally so we hit
    it once per callsign per 12 hours. Returns None when unknown -- and note the
    data is a *schedule*, not live truth, so it can be out of date.
    """
    if not callsign or not _AIRLINE_CALLSIGN.match(callsign.upper()):
        return None
    cached = db.cached_route(callsign)
    if cached is not None:
        return cached or None
    route = None
    try:
        resp = requests.get(f"https://hexdb.io/api/v1/route/icao/{callsign}", timeout=timeout)
        if resp.ok:
            route = (resp.json() or {}).get("route") or None
    except Exception:
        return None  # don't cache a network failure as "unknown"
    db.cache_route(callsign, route or "")
    return route


def route_label(route):
    """'KRFD-KCVG' -> 'Rockford (RFD) -> Cincinnati (CVG)'."""
    if not route:
        return None
    legs = [leg for leg in route.split("-") if leg]
    return " -> ".join(airport_label(leg) for leg in legs)


def phase(plane):
    """Guess what the plane is doing relative to your home airport.

    Schedule data is patchy, but altitude plus climb rate plus distance to CVG
    is almost always enough to tell you the interesting part: is this thing
    coming down on top of me, or just passing through at cruise?
    """
    if plane.get("on_ground"):
        return "on the ground"
    alt = plane.get("alt_ft")
    if alt is None:
        return None
    rate = plane.get("vert_rate_fpm") or 0
    speed = plane.get("gs_kt") or 0

    if alt >= 28000:
        return "overflight at cruise"

    near = nearest_airport(plane["lat"], plane["lon"])
    if near and near[2] < 15 and alt < 12000:
        ident, info, _ = near
        code = short_code(ident, info)
        if rate < -300:
            return f"descending into {code}"
        if rate > 300:
            return f"climbing out of {code}"
        if alt < 5000 and speed < 200:
            return f"low and slow near {code}"
        return f"holding near {code}"

    if rate < -400:
        return "descending"
    if rate > 400:
        return "climbing"
    return "cruising" if alt >= 18000 else "level"


def route_is_plausible(plane, route):
    """Reject schedule data that the plane's own behaviour contradicts.

    hexdb's routes are community-maintained schedules and some entries are years
    stale -- it will happily tell you a 737 on short final into Cincinnati is
    flying Atlanta to Belize City. If the aircraft is clearly working a specific
    field, that field should appear somewhere in its route. When it doesn't, the
    route is wrong and showing it is worse than showing nothing.
    """
    if not route:
        return False
    alt = plane.get("alt_ft")
    if alt is None or alt >= 12000:
        return True  # too high to attribute to a field; nothing to contradict

    near = nearest_airport(plane["lat"], plane["lon"])
    if not near or near[2] >= 15:
        return True

    field = short_code(near[0], near[1]).upper()
    legs = {short_code(leg).upper() for leg in route.split("-") if leg}
    legs |= {leg.upper() for leg in route.split("-") if leg}
    return field in legs


def enrich(plane, with_route=True):
    """Add human-readable fields in place, and return the plane."""
    plane["airline"] = airline_for(plane.get("callsign"), plane.get("owner"))
    plane["flight_no"] = flight_number(plane.get("callsign"))
    plane["phase"] = phase(plane)
    if with_route:
        route = route_for(plane.get("callsign"))
        plane["route"] = route
        plane["route_stale"] = bool(route) and not route_is_plausible(plane, route)
        plane["route_label"] = None if plane["route_stale"] else route_label(route)
    return plane
