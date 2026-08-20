"""Background watcher: logs every pass and pushes when one comes overhead.

    python watch.py              # run forever
    python watch.py --dry-run    # print what it would push, send nothing
    python watch.py --test       # send one test push and exit

The push is timed to arrive *before* the plane is overhead, using its projected
closest approach, so you have time to get to a window and look.
"""
import argparse
import time
from datetime import datetime

import db
import enrich
import geo
import notify
import view
from config import (ALERT_COOLDOWN_MIN, HOME_ELEV_FT, HOME_LAT, HOME_LON,
                    MAX_ALERT_ALT_FT, OVERHEAD_RADIUS_NM, POLL_INTERVAL_SEC,
                    SCAN_RADIUS_NM, VIEW_ONLY_ALERTS)
from live import observe
from sources import adsb

# Push once the plane is projected to be overhead within this many seconds.
LEAD_TIME_SEC = 150
# An aircraft is considered "gone" after this long without a position report,
# which is when we commit its closest approach to the log.
ENCOUNTER_GAP_SEC = 120

# hex -> {"best": plane at its closest so far, "last_seen": timestamp}
_encounters = {}


def is_alertable(plane):
    """Would you actually want your phone to buzz for this one?

    With VIEW_ONLY_ALERTS on, the test is "will this cross the patch of sky I
    can see from the balcony", not "will it pass near the building". Those are
    very different questions: a plane directly overhead is behind the ceiling,
    and most of what passes close by sits too low to clear the railing.
    """
    if plane.get("on_ground"):
        return False
    alt = plane.get("alt_ft")
    if MAX_ALERT_ALT_FT and alt is not None and alt > MAX_ALERT_ALT_FT:
        return False

    if VIEW_ONLY_ALERTS:
        vis = plane.get("visibility") or {}
        eta = vis.get("eta_sec")
        return eta is not None and eta <= LEAD_TIME_SEC

    if plane["dist_nm"] <= OVERHEAD_RADIUS_NM:
        return True
    cpa, eta = plane.get("cpa_nm"), plane.get("cpa_sec")
    return (cpa is not None and eta is not None
            and cpa <= OVERHEAD_RADIUS_NM and 0 < eta <= LEAD_TIME_SEC)


def format_alert(plane):
    """The text that lands on your lock screen."""
    vis = plane.get("visibility") or {}
    peak = vis.get("peak")

    if VIEW_ONLY_ALERTS and vis.get("eta_sec") is not None:
        eta = vis["eta_sec"]
        when = "in view now" if eta == 0 else f"in view in ~{eta}s"
        look = f"look {plane['compass']}"
        if peak:
            look = (f"look {geo.compass(peak['bearing_deg'])}, "
                    f"rising to {int(round(peak['elevation_deg']))}° up")
        lines = [when, look]
    else:
        eta = plane.get("cpa_sec")
        when = (f"overhead in ~{eta}s" if eta and eta > 5
                else f"overhead now ({plane['dist_nm']:.1f} nm)")
        elev = plane.get("elevation_deg")
        look = f"look {plane['compass']}"
        if elev is not None:
            look += f", {int(round(elev))}° up"
        lines = [when, look]

    aircraft = plane.get("description") or plane.get("type_code") or "unknown type"
    detail = [aircraft]
    if plane.get("registration"):
        detail.append(plane["registration"])
    if plane.get("year"):
        detail.append(f"built {plane['year']}")
    lines.append("  ·  ".join(detail))

    alt = plane.get("alt_ft")
    altitude = f"{int(alt):,} ft" if alt is not None else "altitude unknown"
    lines.append(f"{altitude}  ·  {plane.get('phase') or ''}".strip(" ·"))

    if plane.get("route_label"):
        lines.append(plane["route_label"])

    return "\n".join(lines)


def alert_title(plane):
    airline = plane.get("airline") or "Aircraft"
    flight = plane.get("flight_no") or plane.get("registration") or ""
    return f"{airline} {flight}".strip()


def tags_for(plane):
    if (plane.get("emergency") or "none") != "none":
        return ["rotating_light"]
    alt = plane.get("alt_ft") or 0
    return ["airplane_small"] if alt < 5000 else ["airplane"]


def track_encounter(plane):
    """Remember each aircraft at its closest point, for the log."""
    now = time.time()
    record = _encounters.get(plane["hex"])
    if record is None or plane["dist_nm"] < record["best"]["dist_nm"]:
        _encounters[plane["hex"]] = {"best": plane, "last_seen": now}
    else:
        record["last_seen"] = now


def flush_finished_encounters():
    """Write one row per completed pass -- not one row per poll."""
    now = time.time()
    for hex_code in [h for h, r in _encounters.items()
                     if now - r["last_seen"] > ENCOUNTER_GAP_SEC]:
        db.log_sighting(_encounters.pop(hex_code)["best"])


def poll_once(dry_run=False, verbose=True):
    planes, error = adsb.fetch(HOME_LAT, HOME_LON, SCAN_RADIUS_NM)
    if error:
        if verbose:
            print(f"[{datetime.now():%H:%M:%S}] feed error: {error}")
        return

    observe(planes)
    for plane in planes:
        # Offline enrichment (airline, type, phase) is cheap and belongs on every
        # logged row. The route lookup is a network call, so it waits until we
        # know we're actually pushing about this one.
        enrich.enrich(plane, with_route=False)
        plane["visibility"] = view.visibility(plane, HOME_LAT, HOME_LON, HOME_ELEV_FT)
        track_encounter(plane)

        if not is_alertable(plane):
            continue
        if db.recently_alerted(plane["hex"], ALERT_COOLDOWN_MIN):
            continue

        enrich.enrich(plane)  # now with the route lookup
        title, body = alert_title(plane), format_alert(plane)
        if dry_run:
            print(f"\n--- would push ---\n{title}\n{body}\n")
        else:
            try:
                notify.send(body, title=title, tags=tags_for(plane))
            except Exception as exc:
                print(f"[push failed] {exc}")
                continue
            print(f"[{datetime.now():%H:%M:%S}] pushed: {title} "
                  f"({plane['dist_nm']:.1f} nm, {plane.get('cpa_sec')}s)")
        db.mark_alerted(plane["hex"])

    flush_finished_encounters()


def main():
    parser = argparse.ArgumentParser(description="Watch the sky, push when overhead")
    parser.add_argument("--dry-run", action="store_true",
                        help="print alerts instead of sending them")
    parser.add_argument("--test", action="store_true",
                        help="send one test notification and exit")
    parser.add_argument("--once", action="store_true", help="one poll, then exit")
    args = parser.parse_args()

    db.init()

    if args.test:
        notify.send("If you can read this, plane-watch can reach your phone.",
                    title="Plane watch test", tags=["airplane"])
        print("test push sent")
        return

    if VIEW_ONLY_ALERTS:
        from config import (VIEW_BEARING_DEG, VIEW_MAX_ELEV_DEG,
                            VIEW_MIN_ELEV_DEG, VIEW_WIDTH_DEG)
        half = VIEW_WIDTH_DEG / 2
        print(f"watching {SCAN_RADIUS_NM:.0f} nm around {HOME_LAT}, {HOME_LON}")
        print(f"alerting only on what you can see: "
              f"{VIEW_BEARING_DEG - half:.0f}-{VIEW_BEARING_DEG + half:.0f}° "
              f"({geo.compass(VIEW_BEARING_DEG)}), "
              f"{VIEW_MIN_ELEV_DEG:.0f}-{VIEW_MAX_ELEV_DEG:.0f}° above horizon")
    else:
        print(f"watching {SCAN_RADIUS_NM:.0f} nm around {HOME_LAT}, {HOME_LON} "
              f"(overhead = {OVERHEAD_RADIUS_NM:.0f} nm, elev {HOME_ELEV_FT:.0f} ft)")
    while True:
        try:
            poll_once(dry_run=args.dry_run)
        except Exception as exc:
            print(f"[poll error] {exc}")
        if args.once:
            return
        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nstopped.")
