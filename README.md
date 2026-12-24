# Plane Watch

**A plane passing directly overhead is invisible from a balcony.** It's behind
the ceiling. So an app that pings you when aircraft come *close* is telling you
about precisely the ones you can't see.

Plane Watch tracks the wedge of sky you can actually see — bounded by your walls,
your railing, and the floor of the unit above you — and tells you what's about to
cross it, which way to face, and how far up to look.

![Live map of aircraft over Florence, KY](docs/demo.gif)

Built under the approach paths of CVG, which is DHL's Americas superhub and a
major Amazon Air hub — so the sky here is busiest at 2am, full of freighters.

---

## The idea

Point your phone's compass off the balcony. That heading, plus how far you can
see left and right, plus the angles your railing and ceiling cut off, define a
wedge. Everything else is wall.

Near a busy airport the filter is brutal, and that's the point — a typical scan
finds **10 aircraft in range and 2 you could actually see:**

| | |
|---|---|
| ![Full map](docs/screenshot-map.png) | ![Visible only](docs/screenshot-visible-only.png) |
| Everything in range. Dimmed rows are aircraft you can't see. | `👁 Visible only` — what's left. |

Click any aircraft for a compass showing which way to face and a protractor
showing how far up to look:

<p align="center">
  <img src="docs/screenshot-detail.png" width="420" alt="Aircraft detail card">
</p>

There's a terminal version too, if you'd rather not open a browser:

```
PLANE WATCH  38.9989, -84.6266   scanning 20 nm  ·  overhead = 3 nm  ·  18:31:02
────────────────────────────────────────────────────────────────────────────────
FLIGHT    AIRLINE               AIRCRAFT               ALT  KTS LOOK      DIST CLOSEST        DOING
◉ DAL703  Delta Air Lines       BOEING 737-900       5,500  241 W    5°    2.1 0.8nm in 24s   descending into CVG
  ATN3315 Air Transport Intl    BOEING 767-300       9,675  286 NE   7°   12.6 passing        descending into LUK
  LXJ319  Flexjet               EMBRAER Praetor 500 40,525  466 SE  23°   15.6 passing        overflight at cruise
```

Everything runs on free, keyless community ADS-B feeds. No API key, no account,
no card.

## Setup

```bash
cd plane-watch
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
./.venv/bin/python scripts/fetch_reference_data.py
cp .env.example .env
```

Then edit `.env` — the two things that matter:

- **`HOME_LAT` / `HOME_LON`** — right-click your apartment in Google Maps and
  copy the numbers, or just pick the spot on the map in the UI. Every "can I see
  it?" and "which way to look" answer is computed from this.
- **`NTFY_TOPIC`** — any unguessable string, e.g. `plane-watch-8f3k2j`. Install
  the [ntfy](https://ntfy.sh) app on your phone and subscribe to that topic.
  Anyone who guesses the name can read your notifications, so make it random.

## Use

### Map UI (start here)

```bash
./.venv/bin/python webapp.py
```

Open **http://127.0.0.1:5055**. A dark live map of the sky around you:

- **Pick your location** — click the `Home` chip, then search an address, tap
  `◎ Me` for your device's GPS, drag the house pin, or click anywhere on the
  map. `Save as my location` writes `home.json`, which the terminal tools and
  the watcher read too.
- **Aircraft** are drawn pointing the way they're actually flying and coloured
  by altitude, with a fading trail behind each one.
- **Click any plane** (on the map or in the list) for a detail card: a compass
  showing which way to face and a protractor showing how far up to look, plus
  type, registration, speed, and closest approach.
- The yellow ring is your overhead radius; the dashed ring is the scan limit.

It works on a phone — the layout stacks map-over-list — so you can carry it
outside and use `◎ Me` to watch from wherever you're standing.

### Terminal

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

## What you can actually see

A balcony is not a planetarium. It shows you a wedge of sky, and the app only
alerts on aircraft that will cross **that wedge**:

- **left and right** by the walls — a facing direction and a total width
- **below** by the railing and whatever is on the ground
- **above** by the ceiling, or the floor of the balcony upstairs

That last one is the counterintuitive part, and it inverts the naive design. A
plane passing directly overhead at 85° is behind concrete — invisible. The
planes worth telling you about are the ones crossing your wedge at a moderate
angle, which are usually *not* the closest ones.

Set it in the map UI (`Home` → *What you can see from there*), or in `.env`:

```
VIEW_BEARING_DEG=132    # compass direction you face
VIEW_WIDTH_DEG=60       # total span, i.e. 30 deg either side
VIEW_MIN_ELEV_DEG=10    # railing cuts off everything below this
VIEW_MAX_ELEV_DEG=75    # ceiling cuts off everything above this
VIEW_ONLY_ALERTS=true
```

The effect is dramatic near a busy airport. A typical scan shows ~9 aircraft in
range and **2** that you could actually see; the rest are behind the building or
sitting too low to clear the railing.

### Calibrating it

The two elevation limits are guesses until you check them. The app calibrates
itself if you let it:

1. Stand on the balcony with the map open on your phone.
2. When a plane appears at the very bottom edge of your view, tap it — the
   elevation shown is your real `VIEW_MIN_ELEV_DEG`.
3. When one disappears under the ceiling, tap it — that is your
   `VIEW_MAX_ELEV_DEG`.

One caveat on the facing: if your phone's compass is set to magnetic rather than
true north, the reading is off by roughly 6° around Cincinnati. With a 60° window
that is a small error, but it is worth a check if planes keep showing up just
outside the edge of the wedge.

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
| address search | [Nominatim](https://nominatim.openstreetmap.org) | proxied through `/api/search`, rate-limited to 1 req/sec |
| map background | [OpenFreeMap](https://openfreemap.org) | free, no key, loaded in the browser |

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

## Web API

`webapp.py` is a thin Flask wrapper over the same modules the terminal tools use.

| endpoint | purpose |
|---|---|
| `GET /api/config` | home location and ring radii |
| `GET /api/planes?lat=&lon=&radius=&elev_ft=&bearing=&width=&min_elev=&max_elev=` | enriched aircraft, nearest first, each flagged with whether and when it crosses your view |
| `POST /api/home` | persist a picked location to `home.json` |
| `GET /api/search?q=` | address lookup |

It binds to `127.0.0.1` by default.

### Opening it on your phone

```bash
./.venv/bin/python webapp.py --lan
```

This serves on all interfaces and prints the address to type into your phone —
a private `192.168.x.x` style address on your own network. The phone has to be
on the same Wi-Fi.

Three things to expect:

- **macOS firewall** will likely prompt the first time; allow incoming
  connections for `python` or the phone will time out.
- **The `◎ Me` button won't work there.** Browsers restrict geolocation to
  secure origins, and a plain-http LAN address isn't one (only `localhost` is
  exempt). Tap the map to move the pin instead — and normally you don't need to,
  since `home.json` already has your spot.
- **The IP can change** when your router hands out a new lease. The startup
  banner always prints the current one; reserve a static lease if you want it
  fixed.

There is no login. On `--lan`, anyone on that network can open it and read your
saved coordinates — fine at home, not on shared or public Wi-Fi. Leave the flag
off for ordinary desktop use.

## Next

- Run `watch.py` under launchd so it survives reboots
- Morning digest: what flew over last night, busiest hour, anything unusual
- Rarity scoring, so only genuinely interesting aircraft push
- Point the RTSP camera up and auto-capture the predicted overhead pass
