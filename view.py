"""What you can actually see from where you stand.

A balcony is not a planetarium. It shows you a wedge of sky: bounded left and
right by the walls, below by the railing and whatever is on the ground, and --
the part people forget -- bounded ABOVE by the ceiling or the floor of the
balcony upstairs. A plane passing directly overhead at 85 degrees of elevation
is behind concrete. The interesting traffic is the stuff crossing your wedge at
a moderate angle, and that is what this module finds.
"""
import math

import geo
from config import (VIEW_BEARING_DEG, VIEW_MAX_ELEV_DEG, VIEW_MIN_ELEV_DEG,
                    VIEW_WIDTH_DEG)

# How far ahead to project a plane's path when asking "will this become visible?"
DEFAULT_HORIZON_SEC = 300
DEFAULT_STEP_SEC = 5


def angular_delta(a, b):
    """Smallest absolute difference between two bearings, in degrees (0-180)."""
    return abs((a - b + 180) % 360 - 180)


def in_cone(bearing, elevation,
            center=None, width=None, min_elev=None, max_elev=None):
    """Is a point at this bearing and elevation inside the visible wedge?"""
    center = VIEW_BEARING_DEG if center is None else center
    width = VIEW_WIDTH_DEG if width is None else width
    min_elev = VIEW_MIN_ELEV_DEG if min_elev is None else min_elev
    max_elev = VIEW_MAX_ELEV_DEG if max_elev is None else max_elev

    if elevation is None or bearing is None:
        return False
    if not (min_elev <= elevation <= max_elev):
        return False
    return angular_delta(bearing, center) <= width / 2.0


def project(plane, seconds):
    """Where the plane will be in N seconds if it keeps doing what it's doing.

    Flat-earth offset -- accurate to well under a nautical mile over the few
    minutes we look ahead, which is far finer than the wedge boundaries.
    """
    track = plane.get("track_deg")
    speed = plane.get("gs_kt")
    lat, lon = plane.get("lat"), plane.get("lon")
    if None in (track, speed, lat, lon):
        return lat, lon, plane.get("alt_ft")

    nm = speed * (seconds / 3600.0)
    rad = math.radians(track)
    north_nm, east_nm = nm * math.cos(rad), nm * math.sin(rad)

    new_lat = lat + north_nm / 60.0
    cos_lat = math.cos(math.radians(lat)) or 1e-9
    new_lon = lon + east_nm / (60.0 * cos_lat)

    alt = plane.get("alt_ft")
    if alt is not None:
        alt = max(0.0, alt + (plane.get("vert_rate_fpm") or 0) * (seconds / 60.0))
    return new_lat, new_lon, alt


def sample(plane, home_lat, home_lon, home_elev_ft, seconds):
    """Bearing / elevation / distance from home at some point in the future."""
    lat, lon, alt = project(plane, seconds)
    if lat is None or lon is None:
        return None
    dist = geo.haversine_nm(home_lat, home_lon, lat, lon)
    bearing = geo.bearing_deg(home_lat, home_lon, lat, lon)
    elevation = geo.elevation_deg(dist, alt, home_elev_ft)
    return {"t": seconds, "dist_nm": dist, "bearing_deg": bearing,
            "elevation_deg": elevation, "alt_ft": alt}


def visibility(plane, home_lat, home_lon, home_elev_ft,
               horizon_sec=DEFAULT_HORIZON_SEC, step_sec=DEFAULT_STEP_SEC,
               **cone):
    """When, if ever, does this plane cross the visible wedge?

    Returns a dict:
        visible_now  -- in the wedge at this instant
        eta_sec      -- seconds until it enters the wedge (0 if already in it),
                        or None if it never does inside the horizon
        peak         -- the sample where it sits highest in the wedge, which is
                        the best moment to be looking
    """
    result = {"visible_now": False, "eta_sec": None, "peak": None}

    now = sample(plane, home_lat, home_lon, home_elev_ft, 0)
    if now is None:
        return result
    result["visible_now"] = in_cone(now["bearing_deg"], now["elevation_deg"], **cone)

    best = None
    for seconds in range(0, int(horizon_sec) + 1, int(step_sec)):
        point = sample(plane, home_lat, home_lon, home_elev_ft, seconds)
        if point is None or not in_cone(point["bearing_deg"], point["elevation_deg"], **cone):
            continue
        if result["eta_sec"] is None:
            result["eta_sec"] = seconds
        if best is None or point["elevation_deg"] > best["elevation_deg"]:
            best = point

    result["peak"] = best
    return result


def cone_polygon(home_lat, home_lon, radius_nm, center=None, width=None, steps=24):
    """Wedge outline as [(lat, lon), ...] for drawing on a map."""
    center = VIEW_BEARING_DEG if center is None else center
    width = VIEW_WIDTH_DEG if width is None else width

    points = [(home_lat, home_lon)]
    start = center - width / 2.0
    for i in range(steps + 1):
        bearing = math.radians(start + width * i / steps)
        north_nm = radius_nm * math.cos(bearing)
        east_nm = radius_nm * math.sin(bearing)
        lat = home_lat + north_nm / 60.0
        cos_lat = math.cos(math.radians(home_lat)) or 1e-9
        points.append((lat, home_lon + east_nm / (60.0 * cos_lat)))
    points.append((home_lat, home_lon))
    return points
