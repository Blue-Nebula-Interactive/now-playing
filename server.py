"""Now-playing page for a TV or wall tablet.

Serves index.html, /api/now (what Music Assistant is playing, read from Home
Assistant) and /art (the cover, relayed), so the TV only ever talks to this
one port. /api/level streams a loudness number for the VU meter, taken from
Music Assistant's MilkDrop audio feed. Stdlib plus `websockets`.
"""
import json
import math
import os
import re
import sqlite3
import struct
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from websockets.sync.client import connect

HASS_URL = os.environ["HASS_URL"].rstrip("/")
HASS_TOKEN = os.environ["HASS_TOKEN"]
# Everything about one particular home is a setting; see .env.example.
# Music Assistant's players in Home Assistant; the first one playing wins.
PLAYERS = os.environ.get("PLAYERS", "media_player.living_room").split(",")
# A TV box (an Apple TV, say). While it is on and no music is, the page shows its logo in place of the record. Empty = off.
TV_PLAYER = os.environ.get("TV_PLAYER", "")
WEATHER_ENTITY = os.environ.get("WEATHER_ENTITY", "weather.home")
PLACE = os.environ.get("PLACE", "Weather")           # the label over the weather
GAME_CALENDAR = os.environ.get("GAME_CALENDAR", "")  # a calendar of "Away Team @ Home Team" events; empty hides the cell
HERE = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(HERE, "index.html")
CLIENTS = {}


def hass(path, timeout=5, data=None):
    """GET a Home Assistant path, or POST when data (a dict) is given."""
    req = urllib.request.Request(HASS_URL + path, headers={"Authorization": "Bearer " + HASS_TOKEN, "Content-Type": "application/json"},
                                 data=json.dumps(data).encode() if data is not None else None)
    return urllib.request.urlopen(req, timeout=timeout)


IDLE_KEEP = 3600  # seconds a stopped track stays on screen as paused before the page goes idle
# Home Assistant says "playing" before any sound comes out: synced speakers are sent the audio ahead of
# time. Measured on a Music Assistant AirPlay group: about 5 s from pressing play to sound once the group
# has let its speakers go (10 s after a pause), about 1 s if it has not. /api/now reports "starting" for
# that long, so a play button can keep spinning until there is sound.
# shortcut: fixed delays, not a signal from the speakers; set START_LEAD_COLD and START_LEAD_WARM to 0 to switch it off
START_LEAD_COLD = float(os.environ.get("START_LEAD_COLD", "4"))
START_LEAD_WARM = float(os.environ.get("START_LEAD_WARM", "1"))
GROUP_GRACE = 10
STOPPED = {"at": None}  # when the player on screen last stopped


def now_playing():
    """What is on: the TV box's programme, else the music."""
    music = music_playing()
    return tv_playing(music) or music


def tv_playing(music):
    """The TV box's programme, unless real music is playing.

    TV sound through a soundbar shows up as a "playing" speaker carrying the programme's title (and sometimes
    its poster), so a speaker with no cover, or with the same title as the box, is the TV and not music.
    """
    if not TV_PLAYER:
        return None
    try:
        s = json.load(hass("/api/states/" + TV_PLAYER))
    except Exception:  # the box is off the network: carry on with the music
        return None
    if s.get("state") not in ("playing", "paused"):
        return None
    a = s.get("attributes", {})
    title, app = a.get("media_title"), a.get("app_name")
    echo = bool(title) and music.get("title") == title
    if music.get("state") == "playing" and music.get("_art") and not echo:
        return None
    # no duration: the page then draws no progress bar, and nothing is kept in the song cache
    return {"state": s["state"], "starting": False, "source": "tv", "title": title or app, "artist": app if title else None,
            "album": None, "duration": None, "position": None,
            # the programme's poster, when the app gives one; the page shows it in place of the logo
            "_art": a.get("entity_picture") or (music.get("_art") if echo else None), "_entity": TV_PLAYER}


def music_playing():
    """The first playing player, else the first paused one, else nothing.

    Music Assistant reports a paused speaker group as "idle" with the track still loaded. That counts as
    paused here, so the page keeps the song up and can resume it, until it has sat there for IDLE_KEEP.
    """
    states = []
    for entity in PLAYERS:
        try:
            states.append(json.load(hass("/api/states/" + entity)))
        except Exception:  # one player offline must not blank the page
            continue
    for wanted in ("playing", "paused", "idle"):
        for s in states:
            a = s.get("attributes", {})
            if s.get("state") == wanted and a.get("media_title"):
                changed = datetime.fromisoformat(s["last_changed"])
                age = (datetime.now(timezone.utc) - changed).total_seconds()
                if wanted == "idle" and age > IDLE_KEEP:
                    continue
                starting = False
                if wanted == "playing":
                    quick = STOPPED["at"] and (changed - STOPPED["at"]).total_seconds() < GROUP_GRACE
                    starting = age < (START_LEAD_WARM if quick else START_LEAD_COLD)
                else:
                    STOPPED["at"] = changed
                position = a.get("media_position")
                # the TV has no internet, so its clock can't be trusted: work out elapsed here
                if wanted == "playing" and position is not None and a.get("media_position_updated_at"):
                    since = datetime.fromisoformat(a["media_position_updated_at"])
                    position += (datetime.now(timezone.utc) - since).total_seconds()
                return {
                    "state": "paused" if wanted == "idle" else wanted,
                    "starting": starting,
                    "title": a.get("media_title"),
                    "artist": a.get("media_artist"),
                    "album": a.get("media_album_name"),
                    "duration": a.get("media_duration"),
                    "position": position,
                    # the picture URL changes with the track, so it doubles as a cache key
                    "_art": a.get("entity_picture"),
                    "_entity": s["entity_id"],  # which player the mini view's buttons act on
                }
    return {"state": "idle"}


def public(data):
    """What the TV gets: Home Assistant's picture URL carries a token, so send only /art."""
    raw = data.pop("_art", None)
    data.pop("_entity", None)
    if raw:
        data["art"] = "/art?c=" + str(abs(hash(raw)))
    return data


# shortcut: a fixed UTC offset, no daylight-saving rules (the image has no timezone data); change UTC_OFFSET when your clocks change
LOCAL = timezone(timedelta(hours=float(os.environ.get("UTC_OFFSET", "0"))))
CONDITIONS = {"partlycloudy": "Partly cloudy", "clear-night": "Clear", "lightning-rainy": "Thunderstorms",
              "snowy-rainy": "Sleet", "windy-variant": "Windy"}
SLOW = {"at": 0.0, "data": {}}
STATIC = os.path.join(HERE, "static")
TYPES = {".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".json": "application/json"}
with open(os.path.join(STATIC, "teams.json")) as f:
    TEAMS = json.load(f)  # "Columbus Blue Jackets" -> "CBJ"; logos are static/team-CBJ.svg


def next_game(events, now):
    """The calendar's next game as team codes (away first) and a short time, or None."""
    for event in events:
        start = datetime.fromisoformat(event["start"]["dateTime"]).astimezone(LOCAL)
        if start < now - timedelta(hours=3):  # skip games that are over
            continue
        away, _, home = event["summary"].partition(" @ ")
        away = away.split(" ", 1)[1] if not away[0].isalnum() else away  # drop the leading emoji
        days = (start.date() - now.date()).days
        day = "Today" if days == 0 else "Tomorrow" if days == 1 else start.strftime("%a") if days < 7 else start.strftime("%a %b %-d")
        # a team missing from teams.json comes through as its full name, shown as text
        return {"away": TEAMS.get(away.strip(), away.strip()), "home": TEAMS.get(home.strip(), home.strip()),
                "when": day + " " + start.strftime("%-I:%M %p")}
    return None


def footer():
    """Clock, weather and the next game. Weather and the game refresh every five minutes."""
    now = datetime.now(LOCAL)
    if now.timestamp() - SLOW["at"] > 300:
        data = {}
        try:
            w = json.load(hass("/api/states/" + WEATHER_ENTITY))
            cond = CONDITIONS.get(w["state"], w["state"].replace("-", " ").capitalize())
            data["weather"] = {"temp": round(w["attributes"]["temperature"]), "cond": cond, "icon": w["state"]}
        except Exception:
            pass
        try:
            if GAME_CALENDAR:
                span = "?" + urllib.parse.urlencode({"start": now.isoformat(timespec="seconds"),
                                                     "end": (now + timedelta(days=60)).isoformat(timespec="seconds")})
                data["game"] = next_game(json.load(hass("/api/calendars/" + GAME_CALENDAR + span)), now)
        except Exception:
            pass
        SLOW.update(at=now.timestamp(), data=data)
    return dict(SLOW["data"], place=PLACE, time=now.strftime("%-I:%M %p"), date=now.strftime("%a %b %-d"))


# ---- VU meter: Music Assistant's live audio feed, boiled down to one number
MA_URL = os.environ.get("MA_URL", "").rstrip("/")
MA_TOKEN = os.environ.get("MA_TOKEN", "")
# Frames are stamped with when they become audible. Raise this if the needle runs ahead of the speakers.
DELAY_US = int(os.environ.get("VU_DELAY_MS", "0")) * 1000
VIEWERS = set()  # open /api/level connections; the feed only runs while there is one
LEVEL = [0.0]
RECENT = deque(maxlen=60)  # (when, level) for the last few seconds of real audio, for the waveform
BINS = 120
WAVE = {"key": None, "bins": [None] * BINS, "palette": None, "dirty": False, "saved": 0.0}
WAVE_LOCK = threading.Lock()
# Every song's outline is kept in a small SQLite file, so the next time the song plays the page has the
# whole outline from the first second. Without a writable DATA_DIR nothing is kept and the page works as before.
DATA = os.environ.get("DATA_DIR", os.path.join(HERE, "data"))


def wave_db():
    os.makedirs(DATA, exist_ok=True)
    db = sqlite3.connect(os.path.join(DATA, "waves.db"), timeout=5)
    db.execute("CREATE TABLE IF NOT EXISTS waves (key TEXT PRIMARY KEY, bins TEXT NOT NULL, updated REAL NOT NULL, palette TEXT)")
    if "palette" not in [col[1] for col in db.execute("PRAGMA table_info(waves)")]:  # a file from before palettes were kept
        db.execute("ALTER TABLE waves ADD COLUMN palette TEXT")
    return db


def wave_load(key):
    """The outline and the cover's colours kept for a song, or an empty outline and no colours."""
    try:
        with closing(wave_db()) as db:
            row = db.execute("SELECT bins, palette FROM waves WHERE key = ?", (key,)).fetchone()
        bins = json.loads(row[0]) if row else None
        if bins and len(bins) == BINS:
            return bins, row[1]
    except Exception as err:
        print("wave cache:", repr(err)[:120], flush=True)
    return [None] * BINS, None


def keep_palette(query, art):
    """Keep the cover's colours with the song on screen, for the /cache page.

    The page works them out from the cover and sends them as up to eight hex colours ("pal=aabbcc-ddeeff").
    They are only accepted in that exact form, and only for the cover on screen. The first set for a song stays.
    """
    q = urllib.parse.parse_qs(query)
    pal = q.get("pal", [""])[0]
    if not art or q.get("for", [""])[0] != art or not re.fullmatch(r"[0-9a-f]{6}(-[0-9a-f]{6}){0,7}", pal):
        return
    with WAVE_LOCK:
        if WAVE["key"] and not WAVE["palette"]:
            WAVE["palette"] = pal
            WAVE["dirty"] = True


def wave_save():
    """Keep the current song's outline, if it gained anything since the last save."""
    if not WAVE["dirty"]:
        return
    try:
        with closing(wave_db()) as db, db:
            db.execute("INSERT OR REPLACE INTO waves (key, bins, updated, palette) VALUES (?, ?, ?, ?)",
                       (WAVE["key"], json.dumps(WAVE["bins"]), time.time(), WAVE["palette"]))
        WAVE["dirty"] = False
    except Exception as err:
        print("wave cache:", repr(err)[:120], flush=True)


PAGE_SIZE = 25


def cached_songs(page=1):
    """One page of the remembered songs, most recently played first, for the /cache page."""
    try:
        with closing(wave_db()) as db:
            total = db.execute("SELECT COUNT(*) FROM waves").fetchone()[0]
            pages = max(1, math.ceil(total / PAGE_SIZE))
            page = min(max(page, 1), pages)
            rows = db.execute("SELECT key, bins, updated, palette FROM waves ORDER BY updated DESC LIMIT ? OFFSET ?",
                              (PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    except Exception as err:
        print("wave cache:", repr(err)[:120], flush=True)
        return {"total": 0, "page": 1, "pages": 1, "songs": []}
    songs = []
    for key, bins, updated, palette in rows:
        title, artist, seconds = json.loads(key)
        bins = json.loads(bins)
        songs.append({"title": title or "", "artist": artist or "", "length": "%d:%02d" % divmod(int(seconds), 60),
                      "heard": round(100 * sum(1 for b in bins if b) / len(bins)), "bins": bins,
                      "palette": ["#" + c for c in palette.split("-")] if palette else [],
                      "played": datetime.fromtimestamp(updated, LOCAL).strftime("%b %-d, %-I:%M %p")})
    return {"total": total, "page": page, "pages": pages, "songs": songs}


def waveform(now):
    """The current track's loudness outline, as BINS slots; None where no audio has ever been heard.

    It starts from what was kept the last times the song played and gains the slots heard this time.
    A song is known by its title, artist and length, so two recordings that share all three share an outline.
    """
    if now.get("state") not in ("playing", "paused") or not now.get("duration"):
        return None
    with WAVE_LOCK:
        key = json.dumps([now.get("title"), now.get("artist"), round(now["duration"])])
        if key != WAVE["key"]:
            wave_save()
            bins, palette = wave_load(key)
            WAVE.update(key=key, bins=bins, palette=palette, dirty=False, saved=time.monotonic())
        fresh = [level for when, level in list(RECENT) if time.monotonic() - when < 2.5]
        if fresh and now["state"] == "playing" and now.get("position") is not None:
            slot = min(BINS - 1, int(now["position"] / now["duration"] * BINS))
            level = round(sum(fresh) / len(fresh), 2)
            if level > (WAVE["bins"][slot] or 0):
                WAVE["bins"][slot] = level
                WAVE["dirty"] = True
        if time.monotonic() - WAVE["saved"] > 30:  # also during the song, so a restart loses little
            wave_save()
            WAVE["saved"] = time.monotonic()
        return list(WAVE["bins"])
SQUARES = [(i - 128) ** 2 for i in range(256)]


def us():
    return time.monotonic_ns() // 1000


def to_level(mean_square):
    """Mean square of 8-bit samples (128 = silence) as a needle position: 0 at -26 dBFS, 1 at -4 dBFS."""
    if mean_square <= 0:
        return 0.0
    db = 10 * math.log10(mean_square / 16384)
    return min(1.0, max(0.0, (db + 26) / 22))


def playing_queue():
    """Id of the Music Assistant queue that is playing, or None. Synced speakers give no audio; the queue does."""
    req = urllib.request.Request(
        MA_URL + "/api", data=json.dumps({"command": "player_queues/all", "args": {}}).encode(),
        headers={"Authorization": "Bearer " + MA_TOKEN, "Content-Type": "application/json"})
    for queue in json.load(urllib.request.urlopen(req, timeout=5)):
        if queue.get("state") == "playing":
            return queue["queue_id"]
    return None


def follow(queue_id):
    """Read one queue's audio frames and keep LEVEL at what is audible right now.

    Stays connected across track changes and pauses. Music Assistant throws away audio once the
    speakers have fetched it, which is 10 to 15 seconds ahead of what is audible, so a fresh
    connection starts that far behind. One that is already attached gets each new track from its start.
    """
    url = MA_URL.replace("http", "ws", 1) + "/milkdrop_visualizer?player=" + queue_id
    with connect(url, max_size=None) as ws:
        ws.send(json.dumps({"type": "auth", "token": MA_TOKEN}))
        sent = us()
        ws.send(json.dumps({"type": "client/time", "payload": {"client_transmitted": sent}}))
        offset = None  # Music Assistant's clock minus ours
        pending = deque(maxlen=4000)  # frames arrive about five seconds before they are audible
        tick = last_frame = time.monotonic()
        cleared = None
        smooth = LEVEL[0]
        while VIEWERS:
            try:
                msg = ws.recv(timeout=0.02)
            except TimeoutError:
                msg = None
            if isinstance(msg, bytes):
                if msg[0] == 22:  # a slice of waveform: tag, timestamp, 1024 samples
                    body = msg[9::2]
                    pending.append((struct.unpack(">q", msg[1:9])[0], sum(map(SQUARES.__getitem__, body)) / len(body)))
                    last_frame = time.monotonic()
                    if cleared:  # temporary diagnostic
                        print("vu first frame %.1fs after clear, due in ms" % (last_frame - cleared),
                              (pending[-1][0] - us() - (offset or 0)) // 1000, flush=True)
                        cleared = None
            elif msg:
                data = json.loads(msg)
                if data.get("type") == "server/time":
                    offset = data["payload"]["server_received"] - (sent + us()) // 2
                elif data.get("type") in ("stream/clear", "stream/end"):
                    # Kept, not cleared: at a track change these are the last seconds of the old song, not yet audible.
                    # temporary diagnostic for the slow start on each song
                    print("vu", data["type"], "pending", len(pending), "last due in ms",
                          (pending[-1][0] - us() - (offset or 0)) // 1000 if pending else None, flush=True)
                    cleared = time.monotonic()
            if time.monotonic() - last_frame > 30:  # quiet for a while: leave only if another queue took over
                last_frame = time.monotonic()
                if playing_queue() not in (None, queue_id):
                    return
            if time.monotonic() - tick >= 0.05:
                tick = time.monotonic()
                due = []
                while offset is not None and pending and pending[0][0] <= us() + offset - DELAY_US:
                    due.append(pending.popleft()[1])
                target = to_level(sum(due) / len(due)) if due else 0.0
                smooth += (target - smooth) * 0.35  # needle weight
                LEVEL[0] = smooth
                if due:
                    RECENT.append((tick, target))


def feed():
    """Keep following whatever is playing, for as long as a page is watching."""
    while True:
        try:
            queue_id = playing_queue() if VIEWERS and MA_TOKEN else None
            if queue_id:
                follow(queue_id)
        except Exception as err:
            print("vu feed:", repr(err)[:160], flush=True)
        LEVEL[0] = 0.0
        time.sleep(2)


FRAME = [None]


def frame():
    """Which frame layer the page wears: the option picked in Home Assistant's "Now Playing frame" list, or None.

    A frame is a decorative border drawn over the page. Each has a `body.frame-<name>` block in index.html.
    """
    try:
        FRAME[0] = json.load(hass("/api/states/input_select.now_playing_frame"))["state"]
    except Exception:  # Home Assistant briefly away: keep the frame that was up
        pass
    name = FRAME[0]
    if not name or not name.isalnum() or name == "none":  # it becomes a CSS class name
        return None
    today = datetime.now(LOCAL)
    # the Christmas lights come down after January 6, whatever is picked
    if name == "lights" and not (today.month == 12 or (today.month == 1 and today.day <= 6)):
        return None
    return name


ATMOSPHERE = [None]


def atmosphere():
    """Which atmosphere layer (weather between the page and its frame) is picked in Home Assistant, or None.

    Each has a `body.atmo-<name>` block in index.html.
    """
    try:
        ATMOSPHERE[0] = json.load(hass("/api/states/input_select.now_playing_atmosphere"))["state"]
    except Exception:  # Home Assistant briefly away: keep what was up
        pass
    name = ATMOSPHERE[0]
    return name if name and name.isalnum() and name != "none" else None  # it becomes a CSS class name


ACCENT = {"for": "unset"}


def share_accent(query, art):
    """Publish the mini view's label colour as sensor.now_playing_accent in Home Assistant ("r,g,b", or "none"
    when nothing plays), so a dashboard can colour its own text to match the cover. Once per cover.

    The colour comes from the page, so it is only accepted as three numbers, and only for the cover on screen.
    """
    value = "none"
    if art:
        q = urllib.parse.parse_qs(query)
        value = q.get("accent", [""])[0]
        if q.get("for", [""])[0] != art or not re.fullmatch(r"\d{1,3},\d{1,3},\d{1,3}", value) \
                or max(map(int, value.split(","))) > 255:
            return
    if ACCENT["for"] == art:
        return
    try:
        # shortcut: not sent again until the cover changes, so a Home Assistant restart loses it for the rest of the song
        hass("/api/states/sensor.now_playing_accent",
             data={"state": value, "attributes": {"friendly_name": "Now Playing accent", "icon": "mdi:palette"}}).close()
        ACCENT["for"] = art
    except Exception:
        pass


# The mini view's buttons. Nothing else can be asked of Home Assistant through this server.
CONTROLS = {"prev": "media_previous_track", "toggle": "media_play_pause", "next": "media_next_track"}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=HERE, **kwargs)

    def send_bytes(self, body, ctype, cache="no-store"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/now":
            # log each client's fullscreen state when it changes (the only view into the TV)
            # (keyed by browser, because Docker hides the caller's address)
            seen = (self.headers.get("User-Agent", "?")[-45:], self.path.partition("?")[2])
            if CLIENTS.get(seen[0]) != seen[1]:
                CLIENTS[seen[0]] = seen[1]
                print("client", *seen, flush=True)
            data = public(now_playing())
            share_accent(self.path.partition("?")[2], data.get("art"))
            data["wave"] = waveform(data)
            keep_palette(self.path.partition("?")[2], data.get("art"))
            data["frame"] = frame()
            data["atmosphere"] = atmosphere()
            # the page reloads itself when index.html changes
            data["v"] = int(os.path.getmtime(INDEX))
            data["footer"] = footer()
            self.send_bytes(json.dumps(data).encode(), "application/json")
        elif path == "/api/level":
            # one number, twenty times a second, for as long as the page stays open
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            VIEWERS.add(self)
            try:
                while True:
                    self.wfile.write(b"data: %.3f\n\n" % LEVEL[0])
                    self.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                pass
            finally:
                VIEWERS.discard(self)
        elif path.startswith("/static/"):
            # basename only, so a request can never climb out of the static folder
            name = os.path.basename(path)
            ctype = TYPES.get(os.path.splitext(name)[1])
            full = os.path.join(STATIC, name)
            if not ctype or not os.path.isfile(full):
                self.send_error(404)
                return
            with open(full, "rb") as f:
                self.send_bytes(f.read(), ctype, cache="max-age=86400")
        elif path == "/art":
            art = now_playing().get("_art")
            # only ever relay Home Assistant's own picture path
            if not art or not art.startswith("/api/"):
                self.send_error(404)
                return
            try:
                with hass(art, timeout=10) as r:
                    self.send_bytes(r.read(), r.headers.get("Content-Type", "image/jpeg"))
            except Exception:
                self.send_error(502)
        elif path == "/api/cache":
            try:
                page = int(urllib.parse.parse_qs(self.path.partition("?")[2]).get("page", ["1"])[0])
            except ValueError:
                page = 1
            self.send_bytes(json.dumps(cached_songs(page)).encode(), "application/json")
        elif path == "/cache":
            with open(os.path.join(HERE, "cache.html"), "rb") as f:
                self.send_bytes(f.read(), "text/html; charset=utf-8")
        elif path in ("/", "/index.html"):
            with open(INDEX, "rb") as f:
                self.send_bytes(f.read(), "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        """/api/control: body is one word from CONTROLS, sent to the player that is on screen."""
        if self.path != "/api/control":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        cmd = self.rfile.read(min(length, 16)).decode("ascii", "replace").strip()
        now = now_playing()
        entity = now.get("_entity")
        if cmd not in CONTROLS or not entity:  # unknown word, or nothing playing or paused
            self.send_error(400)
            return
        service = CONTROLS[cmd]
        if cmd == "toggle":  # said outright: a group that reports "idle" while paused may not answer a play/pause toggle
            service = "media_pause" if now["state"] == "playing" else "media_play"
        try:
            hass("/api/services/media_player/" + service, data={"entity_id": entity}).close()
        except Exception:
            self.send_error(502)
            return
        self.send_bytes(b"{}", "application/json")

    def log_message(self, *args):  # quiet: the page polls every two seconds
        pass


if __name__ == "__main__":
    threading.Thread(target=feed, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8790), Handler).serve_forever()
