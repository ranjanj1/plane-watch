# plane-watch

Live view of every aircraft over your apartment, and a push notification when
one is about to pass directly overhead — with the airline, flight number,
aircraft type, where it's going, and **which way to look**.

Built for Florence, KY, under the CVG approach paths.

```
PLANE WATCH  38.9989, -84.6266   scanning 20 nm  ·  overhead = 3 nm  ·  18:31:02
────────────────────────────────────────────────────────────────────────────────
FLIGHT    AIRLINE               AIRCRAFT               ALT  KTS LOOK      DIST CLOSEST        DOING
◉ DAL703  Delta Air Lines       BOEING 737-900       5,500  241 W    5°    2.1 0.8nm in 24s   descending into CVG
  ATN3315 Air Transport Intl    BOEING 767-300       9,675  286 NE   7°   12.6 passing        descending into LUK
  LXJ319  Flexjet               EMBRAER Praetor 500 40,525  466 SE  23°   15.6 passing        overflight at cruise
```

## Setup

```bash
cd plane-watch
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
./.venv/bin/python scripts/fetch_reference_data.py
cp .env.example .env
```

Then edit `.env` — the two things that matter:

- **`HOME_LAT` / `HOME_LON`** — right-click your apartment in Google Maps and
  copy the numbers. Every "is it overhead?" and "which way to look" answer is
  computed from this, so a lazy guess gives lazy answers.
- **`NTFY_TOPIC`** — any unguessable string, e.g. `plane-watch-8f3k2j`. Install
  the [ntfy](https://ntfy.sh) app on your phone and subscribe to that topic.
  Anyone who guesses the name can read your notifications, so make it random.

## Use

```bash
./.venv/bin/python live.py
```

The live dashboard, refreshing every 5 seconds. Planes inside your overhead
radius are highlighted; anything below 10,000 ft is cyan. `Ctrl-C` to quit.

```bash
./.venv/bin/python watch.py
```

The background watcher. Logs every pass to `sightings.sqlite` and pushes to your
phone when a plane is projected to come within `OVERHEAD_RADIUS_NM`. Useful flags:

| flag | what it does |
|---|---|
| `--test` | send one test push, confirm your phone is wired up |
| `--dry-run` | print alerts to the terminal instead of pushing |
| `--once` | single poll, then exit |

## Reading the display

- **LOOK** — compass direction plus elevation angle above the horizon. `NNW 35°`
  means face north-northwest and look about a third of the way up the sky. 90°
  is straight overhead, 0° is on the horizon.
- **CLOSEST** — projected closest approach and how long until it happens, from
  the plane's current heading and speed. `0.8nm in 24s` is your cue to go outside.
- **DOING** — inferred from altitude, climb rate, and distance to the nearest
  real airport.

Notifications are timed to arrive up to 150 seconds *before* the closest
approach, so you have time to get to a window.

## Tuning the noise

CVG is busy. Out of the box you'll get pushed for anything within 3 nm below
30,000 ft, with a 30-minute per-aircraft cooldown. If that's too much:

- lower `OVERHEAD_RADIUS_NM` to `1.5`
- lower `MAX_ALERT_ALT_FT` to `12000` — only planes actually on approach or
  climbout, which are the ones big enough in the sky to be worth seeing
- raise `ALERT_COOLDOWN_MIN`

Let it log for a week first, then tune against what actually showed up.

## Where the data comes from

| what | source | notes |
|---|---|---|
| live positions | [adsb.fi](https://adsb.fi) (or adsb.lol) | free, no key, community-run |
| airline names | OpenFlights + local overrides | the dump is ~2014, so cargo carriers and newer airlines are hardcoded in `enrich.py` |
| airport names | [OurAirports](https://ourairports.com) | offline CSV |
| routes | [hexdb.io](https://hexdb.io) | **schedules, not live truth** |

Aircraft broadcast their position continuously on 1090 MHz (ADS-B). These feeds
re-broadcast what volunteers' antennas hear. They run on donated bandwidth —
`POLL_INTERVAL_SEC=5` is polite; don't hammer it.

### The route caveat

Route data is the weak link. hexdb entries are community-maintained schedules
and some are years out of date — it will cheerfully claim a 737 on short final
into Cincinnati is flying Atlanta to Belize City. `enrich.route_is_plausible()`
throws out any route that contradicts what the aircraft is visibly doing, so
you'll often see no route rather than a wrong one. That's deliberate.

Cargo callsigns (`GTI`, `ATN`, `ABX`, `CKS`) are mostly absent from the route
database entirely, which is a shame given they're most of what flies over CVG at
night. Getting real routes is a phase-2 problem.

## The database

`sightings.sqlite` gets **one row per pass**, not one per poll — each aircraft is
recorded at its closest approach, written once it leaves the scan radius.

```sql
SELECT airline, COUNT(*) n FROM sightings GROUP BY airline ORDER BY n DESC LIMIT 10;
SELECT * FROM sightings WHERE dist_nm < 2 ORDER BY seen_at DESC;
SELECT strftime('%H', seen_at) hour, COUNT(*) FROM sightings GROUP BY hour;
```

## Next

- Run `watch.py` under launchd so it survives reboots
- Morning digest: what flew over last night, busiest hour, anything unusual
- Rarity scoring, so only genuinely interesting aircraft push
- Point the RTSP camera up and auto-capture the predicted overhead pass
