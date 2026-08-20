"""Spherical geometry for turning a plane's position into 'look that way'."""
import math

EARTH_RADIUS_NM = 3440.065
FT_PER_NM = 6076.115

_COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
            "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def haversine_nm(lat1, lon1, lat2, lon2):
    """Great-circle distance in nautical miles."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_NM * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Initial true bearing from point 1 to point 2, in degrees clockwise from north."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass(deg):
    """Bearing -> 16-point compass label, because 'NNW' beats '337 degrees' at 2am."""
    if deg is None:
        return "?"
    return _COMPASS[int((deg % 360) / 22.5 + 0.5) % 16]


def elevation_deg(dist_nm, alt_ft, observer_ft=0.0):
    """How high above the horizon to look, in degrees. 90 = straight up.

    Earth curvature is irrelevant at the ranges we care about (< 30 nm), so this
    is plain trigonometry on a flat ground plane.
    """
    if alt_ft is None:
        return None
    height = alt_ft - observer_ft
    horizontal_ft = max(dist_nm, 1e-6) * FT_PER_NM
    return math.degrees(math.atan2(height, horizontal_ft))


def closest_approach(dist_nm, bearing_to_plane, track_deg, ground_speed_kt):
    """Project the plane's current straight-line path past you.

    Returns (min_distance_nm, seconds_until). If the plane has already passed
    its closest point, seconds_until is 0 and min_distance is the distance now.
    """
    if None in (dist_nm, bearing_to_plane, track_deg, ground_speed_kt) or ground_speed_kt <= 0:
        return dist_nm, None

    # Local flat-earth frame centered on home: x = east, y = north, units nm.
    b = math.radians(bearing_to_plane)
    px, py = dist_nm * math.sin(b), dist_nm * math.cos(b)

    t = math.radians(track_deg)
    speed_nm_per_sec = ground_speed_kt / 3600.0
    vx, vy = speed_nm_per_sec * math.sin(t), speed_nm_per_sec * math.cos(t)

    v_sq = vx * vx + vy * vy
    if v_sq == 0:
        return dist_nm, None

    # Time that minimizes |p + v*t|.
    t_min = -(px * vx + py * vy) / v_sq
    if t_min <= 0:
        return dist_nm, 0

    cx, cy = px + vx * t_min, py + vy * t_min
    return math.hypot(cx, cy), int(round(t_min))
