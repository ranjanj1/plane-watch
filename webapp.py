"""Local web UI: a live map of what's over your apartment.

    python webapp.py     ->  http://127.0.0.1:5055

Serves a single page plus a small JSON API that wraps the same modules the
terminal tools use, so the map and `live.py` always agree.
"""
import json
import time

from flask import Flask, jsonify, request, send_from_directory

import enrich
import geo
import view
from config import (BASE_DIR, HOME_ELEV_FT, HOME_FILE, HOME_LABEL, HOME_LAT, HOSTED,
                    HOME_LON, OVERHEAD_RADIUS_NM, POLL_INTERVAL_SEC,
                    SCAN_RADIUS_NM, VIEW_BEARING_DEG, VIEW_MAX_ELEV_DEG,
                    VIEW_MIN_ELEV_DEG, VIEW_WIDTH_DEG)
from sources import adsb

app = Flask(__name__, static_folder=str(BASE_DIR / "web"), static_url_path="")

# Route lookups hit the network, so only ask about the nearest few.
ROUTE_LOOKUP_LIMIT = 6
# Nominatim asks for no more than one request per second.
GEOCODE_MIN_INTERVAL_SEC = 1.0
_last_geocode = 0.0


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/config")
def api_config():
    """Startup values for the page: where home is and how big the rings are."""
    return jsonify({
        "home": {"lat": HOME_LAT, "lon": HOME_LON,
                 "elev_ft": HOME_ELEV_FT, "label": HOME_LABEL},
        "scan_radius_nm": SCAN_RADIUS_NM,
        "overhead_radius_nm": OVERHEAD_RADIUS_NM,
        "poll_interval_sec": POLL_INTERVAL_SEC,
        "view": {"bearing": VIEW_BEARING_DEG, "width": VIEW_WIDTH_DEG,
                 "min_elev": VIEW_MIN_ELEV_DEG, "max_elev": VIEW_MAX_ELEV_DEG},
    })


@app.route("/api/planes")
def api_planes():
    """Everything in range of the given point, enriched and sorted by distance."""
    lat = float(request.args.get("lat", HOME_LAT))
    lon = float(request.args.get("lon", HOME_LON))
    radius = float(request.args.get("radius", SCAN_RADIUS_NM))
    elev_ft = float(request.args.get("elev_ft", HOME_ELEV_FT))
    # The cone can be tweaked live in the UI before it's saved, so take it from
    # the query string and fall back to the configured values.
    cone = {
        "center": float(request.args.get("bearing", VIEW_BEARING_DEG)),
        "width": float(request.args.get("width", VIEW_WIDTH_DEG)),
        "min_elev": float(request.args.get("min_elev", VIEW_MIN_ELEV_DEG)),
        "max_elev": float(request.args.get("max_elev", VIEW_MAX_ELEV_DEG)),
    }

    planes, error = adsb.fetch(lat, lon, radius)
    if error:
        return jsonify({"error": error, "planes": [], "now": time.time()}), 502

    for plane in planes:
        dist = geo.haversine_nm(lat, lon, plane["lat"], plane["lon"])
        bearing = geo.bearing_deg(lat, lon, plane["lat"], plane["lon"])
        cpa, eta = geo.closest_approach(dist, bearing, plane.get("track_deg"),
                                        plane.get("gs_kt"))
        plane.update({
            "dist_nm": round(dist, 2),
            "bearing_deg": round(bearing, 1),
            "compass": geo.compass(bearing),
            "elevation_deg": (round(geo.elevation_deg(dist, plane.get("alt_ft"), elev_ft), 1)
                              if plane.get("alt_ft") is not None else None),
            "cpa_nm": round(cpa, 2) if cpa is not None else None,
            "cpa_sec": eta,
        })
        vis = view.visibility(plane, lat, lon, elev_ft, **cone)
        plane["visible_now"] = vis["visible_now"]
        plane["visible_in_sec"] = vis["eta_sec"]
        plane["visible_peak_elev"] = (round(vis["peak"]["elevation_deg"], 1)
                                      if vis["peak"] else None)
        plane["visible_peak_compass"] = (geo.compass(vis["peak"]["bearing_deg"])
                                         if vis["peak"] else None)

    planes.sort(key=lambda p: p["dist_nm"])
    for index, plane in enumerate(planes):
        enrich.enrich(plane, with_route=index < ROUTE_LOOKUP_LIMIT)

    return jsonify({"planes": planes, "now": time.time(), "error": None})


@app.route("/api/home", methods=["POST"])
def api_set_home():
    """Persist a location picked on the map so the watcher uses it too."""
    body = request.get_json(silent=True) or {}
    try:
        home = {
            "lat": round(float(body["lat"]), 6),
            "lon": round(float(body["lon"]), 6),
            "elev_ft": float(body.get("elev_ft") or HOME_ELEV_FT),
            "label": (body.get("label") or "Home")[:120],
        }
        incoming = body.get("view") or {}
        home["view"] = {
            "bearing": float(incoming.get("bearing", VIEW_BEARING_DEG)) % 360,
            "width": max(5.0, min(360.0, float(incoming.get("width", VIEW_WIDTH_DEG)))),
            "min_elev": max(0.0, min(89.0, float(incoming.get("min_elev", VIEW_MIN_ELEV_DEG)))),
            "max_elev": max(1.0, min(90.0, float(incoming.get("max_elev", VIEW_MAX_ELEV_DEG)))),
        }
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "lat and lon are required numbers"}), 400

    if HOSTED:
        # Shared instance - accept the pick for this session but never persist it,
        # or the next visitor inherits someone else's balcony.
        return jsonify({"saved": home,
                        "persisted": False,
                        "note": "Location applies to this session only on the hosted demo."})

    HOME_FILE.write_text(json.dumps(home, indent=2) + "\n")
    # config.py reads this at import, so long-running processes need a restart.
    return jsonify({"saved": home,
                    "persisted": True,
                    "note": "Restart watch.py for notifications to use this location."})


@app.route("/api/search")
def api_search():
    """Address lookup, proxied so we can send a proper identifying User-Agent."""
    global _last_geocode
    query = (request.args.get("q") or "").strip()
    if len(query) < 3:
        return jsonify({"results": []})

    wait = GEOCODE_MIN_INTERVAL_SEC - (time.time() - _last_geocode)
    if wait > 0:
        time.sleep(wait)
    _last_geocode = time.time()

    import requests
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": query, "format": "json", "limit": 6, "addressdetails": 0},
            headers={"User-Agent": adsb.USER_AGENT}, timeout=10)
        resp.raise_for_status()
        results = [{"label": item.get("display_name"),
                    "lat": float(item["lat"]), "lon": float(item["lon"])}
                   for item in resp.json()]
    except Exception as exc:
        return jsonify({"results": [], "error": str(exc)}), 502
    return jsonify({"results": results})


def lan_address():
    """This machine's address on the local network, for opening on a phone.

    Opening a UDP socket toward a public address makes the OS pick the interface
    it would actually route through; nothing is sent.
    """
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:
        return None
    finally:
        sock.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Plane Watch map UI")
    parser.add_argument("--lan", action="store_true",
                        help="serve to other devices on your network (e.g. your phone)")
    parser.add_argument("--host", default=None, help="explicit bind address")
    parser.add_argument("--port", type=int, default=5055)
    args = parser.parse_args()

    host = args.host or ("0.0.0.0" if args.lan else "127.0.0.1")

    print(f"plane-watch UI  ->  http://127.0.0.1:{args.port}")
    if host == "0.0.0.0":
        lan = lan_address()
        if lan:
            print(f"on your phone    ->  http://{lan}:{args.port}")
        print("\n  Reachable by anything on this network -- there is no login.")
        print("  Only do this on a network you trust, and stop it when you're done.")
        print("  The browser's location button won't work over plain http on a phone;")
        print("  set your spot by tapping the map instead.\n")

    app.run(host=host, port=args.port, debug=False)
