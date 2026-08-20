"""Live terminal view of everything in the sky over your apartment.

    python live.py

Refreshes every POLL_INTERVAL_SEC. Ctrl-C to quit.
"""
import argparse
import shutil
import sys
import time
from datetime import datetime

import enrich
import geo
from config import (HOME_ELEV_FT, HOME_LAT, HOME_LON, OVERHEAD_RADIUS_NM,
                    POLL_INTERVAL_SEC, SCAN_RADIUS_NM)
from sources import adsb

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
RED = "\033[91m"
GREEN = "\033[92m"

CLEAR = "\033[H\033[J"

# Routes come from a network lookup, so only ask about the few planes that
# actually matter -- the ones nearest you.
ROUTE_LOOKUP_LIMIT = 6


def observe(planes):
    """Attach distance / bearing / elevation / closest-approach for each plane."""
    for plane in planes:
        dist = geo.haversine_nm(HOME_LAT, HOME_LON, plane["lat"], plane["lon"])
        bearing = geo.bearing_deg(HOME_LAT, HOME_LON, plane["lat"], plane["lon"])
        plane["dist_nm"] = dist
        plane["bearing_deg"] = bearing
        plane["compass"] = geo.compass(bearing)
        plane["elevation_deg"] = geo.elevation_deg(dist, plane.get("alt_ft"), HOME_ELEV_FT)
        cpa, eta = geo.closest_approach(dist, bearing, plane.get("track_deg"),
                                        plane.get("gs_kt"))
        plane["cpa_nm"], plane["cpa_sec"] = cpa, eta
    planes.sort(key=lambda p: p["dist_nm"])
    return planes


def enrich_all(planes):
    for index, plane in enumerate(planes):
        enrich.enrich(plane, with_route=index < ROUTE_LOOKUP_LIMIT)
    return planes


def _trim(text, width):
    text = str(text if text is not None else "")
    return text if len(text) <= width else text[: width - 1] + "…"


def _fmt_alt(plane):
    if plane.get("on_ground"):
        return "ground"
    alt = plane.get("alt_ft")
    return f"{int(alt):,}" if alt is not None else "?"


def _fmt_look(plane):
    """'WSW 31°' -- where to point your face."""
    elev = plane.get("elevation_deg")
    if elev is None:
        return plane["compass"]
    return f"{plane['compass']:<3} {int(round(elev)):>2}°"


def _fmt_cpa(plane):
    """'1.2nm in 45s' -- how close it gets, and when."""
    cpa, eta = plane.get("cpa_nm"), plane.get("cpa_sec")
    if cpa is None or eta is None:
        return ""
    if eta == 0:
        return f"{DIM}passing{RESET}"
    when = f"{eta}s" if eta < 90 else f"{eta // 60}m"
    return f"{cpa:.1f}nm in {when}"


def _color_for(plane):
    if (plane.get("emergency") or "none") != "none":
        return RED
    if plane["dist_nm"] <= OVERHEAD_RADIUS_NM:
        return BOLD + YELLOW
    alt = plane.get("alt_ft") or 0
    if alt and alt < 10000:
        return CYAN
    return ""


def render(planes, error, width):
    now = datetime.now().strftime("%H:%M:%S")
    lines = []
    header = (f"{BOLD}PLANE WATCH{RESET}  {HOME_LAT:.4f}, {HOME_LON:.4f}  "
              f"{DIM}scanning {SCAN_RADIUS_NM:.0f} nm  ·  overhead = "
              f"{OVERHEAD_RADIUS_NM:.0f} nm  ·  {now}{RESET}")
    lines.append(header)
    lines.append(DIM + "─" * width + RESET)

    if error:
        lines.append(f"{RED}feed error: {_trim(error, width - 14)}{RESET}")
        lines.append("")

    cols = (f"{'FLIGHT':<9} {'AIRLINE':<22} {'AIRCRAFT':<22} {'ALT':>7} "
            f"{'KTS':>4} {'LOOK':<8} {'DIST':>6} {'CLOSEST':<15} DOING")
    lines.append(DIM + _trim(cols, width) + RESET)

    if not planes:
        lines.append(f"{DIM}  nothing in range right now{RESET}")

    for plane in planes:
        color = _color_for(plane)
        marker = "◉ " if plane["dist_nm"] <= OVERHEAD_RADIUS_NM else "  "
        row = (f"{_trim(plane.get('flight_no') or plane['hex'], 9):<9} "
               f"{_trim(plane.get('airline'), 22):<22} "
               f"{_trim(plane.get('description') or plane.get('type_code'), 22):<22} "
               f"{_fmt_alt(plane):>7} "
               f"{int(plane['gs_kt']) if plane.get('gs_kt') else '':>4} "
               f"{_fmt_look(plane):<8} "
               f"{plane['dist_nm']:>5.1f}  ")
        # CPA carries its own colour codes, so pad it before appending.
        cpa_text = _fmt_cpa(plane)
        visible_len = len(cpa_text.replace(DIM, "").replace(RESET, ""))
        row += cpa_text + " " * max(0, 15 - visible_len) + " "
        row += _trim(plane.get("phase") or "", 22)
        lines.append(color + marker + row + RESET)

    # Spotlight: full detail on whatever is closest right now.
    if planes:
        star = planes[0]
        lines.append("")
        lines.append(DIM + "─" * width + RESET)
        detail = [f"{BOLD}{star.get('airline')} {star.get('flight_no') or ''}{RESET}"]
        bits = [star.get("description") or star.get("type_code") or "unknown type"]
        if star.get("registration"):
            bits.append(star["registration"])
        if star.get("year"):
            bits.append(f"built {star['year']}")
        detail.append("  ".join(str(b) for b in bits))
        if star.get("route_label"):
            detail.append(f"{GREEN}{star['route_label']}{RESET}  {DIM}(scheduled){RESET}")
        look = f"look {star['compass']}"
        if star.get("elevation_deg") is not None:
            look += f", {int(round(star['elevation_deg']))}° above the horizon"
        detail.append(f"{star['dist_nm']:.1f} nm away, {_fmt_alt(star)} ft · {look}")
        lines.append("  " + "\n  ".join(detail))

    lines.append("")
    lines.append(f"{DIM}Ctrl-C to quit{RESET}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Live sky view over your apartment")
    parser.add_argument("--once", action="store_true", help="print one frame and exit")
    parser.add_argument("--radius", type=float, default=SCAN_RADIUS_NM,
                        help="scan radius in nautical miles")
    args = parser.parse_args()

    while True:
        width = min(shutil.get_terminal_size((120, 40)).columns, 140)
        planes, error = adsb.fetch(HOME_LAT, HOME_LON, args.radius)
        enrich_all(observe(planes))
        frame = render(planes, error, width)
        if args.once:
            print(frame)
            return
        sys.stdout.write(CLEAR + frame + "\n")
        sys.stdout.flush()
        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nclear skies.")
