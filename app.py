import contextlib
import datetime
import csv
import math
import functools
import glob
import secrets
import tempfile
import html
import io
import json
import os
import random
import re
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FROZEN = getattr(sys, "frozen", False)

HERE = os.getcwd() if FROZEN else os.path.dirname(os.path.abspath(__file__))
if FROZEN:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())


def bundled(name):
    p = os.path.join(sys._MEIPASS, name + (".exe" if os.name == "nt" else ""))
    if os.path.exists(p) and not os.access(p, os.X_OK):
        os.chmod(p, 0o755)
    return p


def tool(name):
    if not FROZEN:
        venv = os.path.expanduser(f"~/.venvs/streamtube/bin/{name}")
        return [venv] if os.path.exists(venv) else [name]
    if name == "ffmpeg":
        return [bundled(name)]
    return [sys.executable, "--run-tool", name]


JS_ARGS = ["--js-runtimes", "quickjs:" + bundled("qjs")] if FROZEN and os.path.exists(bundled("qjs")) else []

VERSION = "1.0.0"


@functools.lru_cache(maxsize=1)
def bundled_versions():
    out = []
    for name, mod in (("yt-dlp", "yt_dlp.version"), ("streamlink", "streamlink")):
        try:
            v = getattr(__import__(mod, fromlist=["__version__"]), "__version__")
        except Exception:
            v = "not bundled"
        out.append(f"{name} {esc(v)}")
    return " · ".join(out)


DB_PATH = os.environ.get("STREAMTUBE_DB", os.path.join(HERE, "streamtube.db"))
PORT = int(os.environ.get("STREAMTUBE_PORT", "8765"))
MEDIA_SLOTS = max(1, int(os.environ.get("STREAMTUBE_MEDIA_SLOTS", "2")))
FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}
CHANNEL_ID_RE = re.compile(r"(UC[0-9A-Za-z_-]{22})")

REGION = os.environ.get("STREAMTUBE_REGION", "").upper()
LANG = os.environ.get("STREAMTUBE_LANG", "")
AUTO_REGION, AUTO_LANG = REGION, LANG
REGION_LANG = {
    "GR": "el", "CY": "el", "DE": "de", "AT": "de", "CH": "de", "LI": "de",
    "FR": "fr", "BE": "fr", "LU": "fr", "MC": "fr",
    "ES": "es", "MX": "es", "AR": "es", "CO": "es", "CL": "es", "PE": "es", "VE": "es",
    "UY": "es", "EC": "es", "GT": "es", "BO": "es", "DO": "es", "PY": "es", "CR": "es",
    "PA": "es", "PR": "es", "IT": "it", "SM": "it",
    "PT": "pt", "BR": "pt", "AO": "pt", "MZ": "pt", "CV": "pt", "NL": "nl", "AW": "nl",
    "TR": "tr", "PL": "pl", "RO": "ro", "MD": "ro", "BG": "bg", "SE": "sv",
    "DK": "da", "GL": "da", "NO": "no", "SJ": "no", "FI": "fi", "CZ": "cs", "SK": "sk",
    "HU": "hu", "RU": "ru", "BY": "ru", "KZ": "ru", "KG": "ru", "UA": "uk",
    "SA": "ar", "AE": "ar", "EG": "ar", "MA": "ar", "DZ": "ar", "TN": "ar", "JO": "ar",
    "LB": "ar", "KW": "ar", "QA": "ar", "BH": "ar", "OM": "ar", "IQ": "ar", "LY": "ar",
    "IL": "he", "IN": "hi", "ID": "id", "VN": "vi", "TH": "th", "JP": "ja", "KR": "ko",
    "TW": "zh", "HK": "zh", "CN": "zh",
    "US": "en", "GB": "en", "IE": "en", "AU": "en", "CA": "en", "NZ": "en", "ZA": "en",
    "NG": "en", "SG": "en", "PH": "en",
}
COUNTRY_NAMES = {
    "GR": "Greece", "CY": "Cyprus", "US": "United States", "GB": "United Kingdom",
    "DE": "Germany", "AT": "Austria", "CH": "Switzerland", "LI": "Liechtenstein",
    "FR": "France", "BE": "Belgium", "LU": "Luxembourg", "MC": "Monaco",
    "ES": "Spain", "MX": "Mexico", "AR": "Argentina", "CO": "Colombia", "CL": "Chile",
    "PE": "Peru", "VE": "Venezuela", "UY": "Uruguay", "EC": "Ecuador", "GT": "Guatemala",
    "BO": "Bolivia", "DO": "Dominican Republic", "PY": "Paraguay", "CR": "Costa Rica",
    "PA": "Panama", "PR": "Puerto Rico",
    "IT": "Italy", "SM": "San Marino", "PT": "Portugal", "BR": "Brazil", "AO": "Angola",
    "MZ": "Mozambique", "CV": "Cape Verde", "NL": "Netherlands", "AW": "Aruba",
    "TR": "Türkiye", "PL": "Poland", "RO": "Romania", "MD": "Moldova", "BG": "Bulgaria",
    "SE": "Sweden", "DK": "Denmark", "GL": "Greenland", "NO": "Norway", "SJ": "Svalbard",
    "FI": "Finland", "CZ": "Czechia", "SK": "Slovakia", "HU": "Hungary", "RU": "Russia",
    "BY": "Belarus", "KZ": "Kazakhstan", "KG": "Kyrgyzstan", "UA": "Ukraine",
    "SA": "Saudi Arabia", "AE": "United Arab Emirates", "EG": "Egypt", "MA": "Morocco",
    "DZ": "Algeria", "TN": "Tunisia", "JO": "Jordan", "LB": "Lebanon", "KW": "Kuwait",
    "QA": "Qatar", "BH": "Bahrain", "OM": "Oman", "IQ": "Iraq", "LY": "Libya",
    "IL": "Israel", "IN": "India", "ID": "Indonesia", "VN": "Vietnam", "TH": "Thailand",
    "JP": "Japan", "KR": "South Korea", "TW": "Taiwan", "HK": "Hong Kong", "CN": "China",
    "IE": "Ireland", "AU": "Australia", "CA": "Canada", "NZ": "New Zealand",
    "ZA": "South Africa", "NG": "Nigeria", "SG": "Singapore", "PH": "Philippines",
}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36"


def yt_headers():
    return {"User-Agent": UA, "Accept-Language": f"{LANG or 'en'},en;q=0.8",
            "Cookie": "SOCS=CAI"}


def detect_region():
    global REGION, LANG
    if not REGION:
        if yt_blocked():
            REGION = "US"
        else:
            try:
                req = urllib.request.Request("https://www.youtube.com/", headers=yt_headers())
                with yt_call(lambda: urllib.request.urlopen(req, timeout=15), bg=True) as r:
                    m = re.search(r'"GL":"([A-Z]{2})"', r.read().decode("utf-8", "replace"))
                REGION = m.group(1) if m else "US"
            except Exception:
                REGION = "US"
    LANG = LANG or REGION_LANG.get(REGION, "en")


db_lock = threading.Lock()
media_sem = threading.BoundedSemaphore(MEDIA_SLOTS)
LOCAL = "127.0.0.1"
hd_src = {}
HD_CHUNK = 10 << 20


@functools.lru_cache(maxsize=500)
def key_lock(kind, key):
    return threading.Lock()


class YtBlocked(RuntimeError):
    pass


YT_PARALLEL = max(1, min(8, int(os.environ.get("STREAMTUBE_YT_PARALLEL", "4"))))
yt_sem = threading.BoundedSemaphore(YT_PARALLEL)
yt_bg_sem = threading.BoundedSemaphore(2)
yt_gate = threading.Lock()
yt_state = {"until": 0.0, "strikes": 0, "last_trip": 0.0, "reason": ""}
yt_state_at = 0.0

RATE_LIMIT_HINTS = ("429", "not a bot", "unusual traffic", "too many requests", "rate limit exceeded", "rate-limited")


def looks_rate_limited(text):
    t = (text or "").lower()
    return any(h in t for h in RATE_LIMIT_HINTS)


def sync_yt_state():
    global yt_state_at
    now = time.time()
    if now - yt_state_at >= 2.0:
        load_yt_state()
        yt_state_at = now


def next_yt_slot(slot):
    gap = random.uniform(0.3, 0.8) if slot == "bg" else random.uniform(0.25, 0.6)
    key = "yt_next_" + slot
    with db_lock, db() as c:
        row = c.execute("SELECT value FROM app_state WHERE key=?", (key,)).fetchone()
        now, nxt = time.time(), float(row["value"]) if row else 0.0
        wait = max(0.0, nxt - now)
        c.execute("INSERT OR REPLACE INTO app_state VALUES(?,?)", (key, str(max(now, nxt) + gap)))
    if wait > 0:
        time.sleep(wait)


def yt_blocked():
    sync_yt_state()
    return time.time() < yt_state["until"]


def yt_cooldown():
    sync_yt_state()
    left = max(0, int(yt_state["until"] - time.time()))
    if left >= 3600:
        return f"{left // 3600}h {left % 3600 // 60}m"
    return f"{left // 60}m {left % 60:02d}s" if left >= 60 else f"{left}s"


def trip(retry_after=None, reason=""):
    now = time.time()
    with yt_gate:
        if yt_state["until"] > now:
            return
        if now - yt_state["last_trip"] > 6 * 3600:
            yt_state["strikes"] = 0
        yt_state["strikes"] += 1
        yt_state["last_trip"] = now
        pause = min(900 * 2 ** (yt_state["strikes"] - 1), 6 * 3600)
        try:
            pause = max(pause, int(retry_after))
        except (TypeError, ValueError):
            pass
        yt_state["until"] = max(yt_state["until"], now + pause + random.uniform(0, 120))
        yt_state["reason"] = reason or "HTTP 429"
    try:
        save_yt_state()
    except Exception:
        pass


def yt_call(fn, *args, bg=False, **kwargs):
    with (yt_bg_sem if bg else yt_sem):
        if yt_blocked():
            raise YtBlocked(f"YouTube is rate-limiting this IP; retrying in about {yt_cooldown()}")
        next_yt_slot("bg" if bg else "fg")
        try:
            out = fn(*args, **kwargs)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                trip(e.headers.get("Retry-After"), f"HTTP 429 from {e.url}")
            raise
        if isinstance(out, subprocess.CompletedProcess) and out.returncode:
            blob = (out.stderr or "") + (out.stdout or "")
            if looks_rate_limited(blob):
                line = next((x for x in blob.splitlines() if looks_rate_limited(x)), "")
                trip(None, "yt-dlp/streamlink: " + line.strip()[:300])
        return out


@contextlib.contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS channels(
            id TEXT PRIMARY KEY, title TEXT, last_fetch REAL, error TEXT);
        CREATE TABLE IF NOT EXISTS collections(
            name TEXT, channel_id TEXT, PRIMARY KEY(name, channel_id));
        CREATE TABLE IF NOT EXISTS videos(
            id TEXT PRIMARY KEY, channel_id TEXT, title TEXT,
            published TEXT, views INTEGER, description TEXT, watched INTEGER DEFAULT 0);
        """)
        try:
            c.execute("ALTER TABLE channels ADD COLUMN avatar TEXT")
        except sqlite3.OperationalError:
            pass
        c.execute("CREATE TABLE IF NOT EXISTS channel_avatars(id TEXT PRIMARY KEY, url TEXT, fetched REAL)")
        c.execute("CREATE TABLE IF NOT EXISTS app_state(key TEXT PRIMARY KEY, value TEXT)")
        c.execute("CREATE INDEX IF NOT EXISTS videos_published ON videos(published DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS videos_channel ON videos(channel_id, published DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS collections_channel ON collections(channel_id)")
        c.execute("""CREATE TABLE IF NOT EXISTS followed_playlists(
            id TEXT PRIMARY KEY, title TEXT, ctitle TEXT, channel_id TEXT, thumb TEXT, added REAL)""")
        c.execute("CREATE TABLE IF NOT EXISTS progress(id TEXT PRIMARY KEY, pos REAL, dur REAL, updated REAL)")
        c.execute("""CREATE TABLE IF NOT EXISTS history(
            id TEXT PRIMARY KEY, title TEXT, channel_id TEXT, ctitle TEXT, watched_at REAL)""")
        c.execute("CREATE INDEX IF NOT EXISTS history_watched ON history(watched_at DESC)")
        c.execute("""INSERT OR IGNORE INTO history SELECT v.id, v.title, v.channel_id, ch.title, COALESCE(p.updated, 0)
            FROM videos v JOIN channels ch ON ch.id=v.channel_id LEFT JOIN progress p ON p.id=v.id WHERE v.watched=1""")
        c.execute("""CREATE TABLE IF NOT EXISTS video_meta(
            id TEXT PRIMARY KEY, cid TEXT, ctitle TEXT, title TEXT, dur REAL, vtype TEXT, updated REAL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS playback(
            id INTEGER PRIMARY KEY AUTOINCREMENT, vid TEXT, sid TEXT, seq INTEGER,
            played REAL, pos REAL, dur REAL, vtype TEXT, cid TEXT, day TEXT, hour INTEGER, at REAL)""")
        c.execute("CREATE INDEX IF NOT EXISTS playback_at ON playback(at DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS playback_vid ON playback(vid, at)")
        c.execute("CREATE INDEX IF NOT EXISTS playback_dedup ON playback(sid, seq)")
        c.execute("""CREATE TABLE IF NOT EXISTS sponsor_skips(
            id INTEGER PRIMARY KEY AUTOINCREMENT, vid TEXT, sid TEXT, seq INTEGER,
            category TEXT, skipped REAL, start REAL, end REAL, at REAL)""")
        c.execute("CREATE INDEX IF NOT EXISTS sponsor_skips_at ON sponsor_skips(at DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS sponsor_skips_dedup ON sponsor_skips(sid, seq)")
        now = time.time()
        c.execute("UPDATE history SET watched_at=? WHERE watched_at>?", (now, now + 60))


VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


def valid_vid(x):
    return bool(VIDEO_ID_RE.fullmatch(x or ""))


def get_progress(vid):
    with db() as c:
        r = c.execute("SELECT pos, dur FROM progress WHERE id=?", (vid,)).fetchone()
    return (r["pos"], r["dur"]) if r else None


VIDEO_TYPES = ("regular", "short", "live")


def cache_put(d, key, value, limit):
    d[key] = value
    while len(d) > limit:
        d.pop(next(iter(d)))


def cache_setdefault(d, key, value, limit):
    if key not in d:
        cache_put(d, key, value, limit)
    return d[key]


def finished(pos, dur):
    return dur > 0 and (pos >= dur * 0.95 or (dur >= 10 and dur - pos < 10))


def clean_num(x, hi=1e9):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return min(max(v, 0.0), hi) if v == v and v != float("inf") else 0.0


def video_type(vtype="", short=False, live=False):
    return vtype if vtype in VIDEO_TYPES else "live" if live else "short" if short else "regular"


def save_video_meta(c, vid, cid="", ctitle="", title="", dur=0, vtype=""):
    row = c.execute("SELECT * FROM video_meta WHERE id=?", (vid,)).fetchone()
    old = dict(row) if row else {}
    known = lambda k, v: v if v else old.get(k) or ""
    dur = clean_num(dur) or old.get("dur") or 0
    c.execute("INSERT OR REPLACE INTO video_meta VALUES(?,?,?,?,?,?,?)", (
        vid, known("cid", cid), known("ctitle", ctitle), known("title", title),
        dur, known("vtype", vtype), time.time()))


def record_playback(c, vid, sid, seq, played, pos, dur, vtype, cid, ctitle, title):
    played = clean_num(played, 3600)
    if played <= 0:
        return
    now = time.time()
    local = time.localtime(now)
    dur = clean_num(dur)
    pos = clean_num(pos)
    meta = c.execute("SELECT * FROM video_meta WHERE id=?", (vid,)).fetchone()
    sm = search_meta.get(vid) or {}
    cid = cid or (meta["cid"] if meta else "") or sm.get("channel_id") or ""
    ctitle = ctitle or (meta["ctitle"] if meta else "") or sm.get("ctitle") or ""
    title = title or (meta["title"] if meta else "") or sm.get("title") or ""
    dur = dur or (meta["dur"] if meta else 0) or sm.get("duration") or 0
    if dur > 0:
        played = min(played, dur + 5)
        pos = min(pos, dur + 5)
    if played <= 0:
        return
    vtype = (vtype if vtype in VIDEO_TYPES else
             "live" if sm.get("live") else
             "short" if sm.get("short") else
             meta["vtype"] if meta and meta["vtype"] in VIDEO_TYPES else "regular")
    if not CHANNEL_ID_RE.fullmatch(cid or ""):
        cid = ""
    save_video_meta(c, vid, cid, ctitle, title, dur, vtype)
    c.execute("""INSERT INTO playback(vid,sid,seq,played,pos,dur,vtype,cid,day,hour,at)
                 SELECT ?,?,?,?,?,?,?,?,?,?,? WHERE NOT EXISTS
                 (SELECT 1 FROM playback WHERE sid=? AND seq=?)""",
              (vid, sid, seq, played, pos, dur, vtype, cid,
               time.strftime("%Y-%m-%d", local), local.tm_hour, now, sid, seq))


def record_skip(c, vid, sid, seq, category, skipped, start, end):
    category = re.sub(r"[^a-z_]", "", (category or "").lower())[:32]
    if not category:
        return
    skipped = clean_num(skipped, 3600)
    if skipped <= 0:
        skipped = max(0.0, clean_num(end, 3600) - clean_num(start, 3600))
    meta = c.execute("SELECT dur FROM video_meta WHERE id=?", (vid,)).fetchone()
    dur = (meta["dur"] if meta else 0) or (search_meta.get(vid) or {}).get("duration") or 0
    if dur > 0:
        skipped = min(skipped, dur + 5)
    if skipped <= 0:
        return
    c.execute("""INSERT INTO sponsor_skips(vid,sid,seq,category,skipped,start,end,at)
                 SELECT ?,?,?,?,?,?,?,? WHERE NOT EXISTS
                 (SELECT 1 FROM sponsor_skips WHERE sid=? AND seq=?)""",
              (vid, sid, seq, category, skipped, clean_num(start, 3600), clean_num(end, 3600), time.time(), sid, seq))


def load_yt_state():
    global yt_state_at
    with db() as c:
        row = c.execute("SELECT value FROM app_state WHERE key='yt'").fetchone()
    if row:
        try:
            yt_state.update(json.loads(row["value"]))
        except (ValueError, TypeError):
            pass
    yt_state_at = time.time()


def save_yt_state():
    global yt_state_at
    payload = {k: yt_state[k] for k in ("until", "strikes", "last_trip", "reason")}
    with db_lock, db() as c:
        c.execute("INSERT OR REPLACE INTO app_state VALUES('yt',?)", (json.dumps(payload),))
    yt_state_at = time.time()


QUALITIES = ("auto", "1080p", "720p", "480p", "360p", "240p")
SPONSORS = {"off": "Off", "sponsor": "Sponsor segments",
            "sponsor,intro,outro,selfpromo": "Sponsor, intro, outro, self-promo"}
METHODS = {"auto": "Automatic: direct up to 360p, ffmpeg for HD and live",
           "direct": "Direct relay only: up to 360p, no live streams",
           "ffmpeg": "ffmpeg only: up to 1080p, and live streams",
           "embed": "YouTube embed only: YouTube's own player"}
METHOD_NAMES = {"direct": "Direct relay", "ffmpeg": "ffmpeg", "embed": "YouTube embed"}
THEMES = {
    "auto": {},
    "light": {"--bg": "#fff", "--fg": "#0f0f0f", "--mut": "#606060", "--chip": "#0000000d",
              "--chip-h": "#0000001a", "--line": "#0000001a", "--hover": "#0000000d", "--acc": "#ff0033",
              "--inv": "#0f0f0f", "--inv-fg": "#fff", "--sb": "#f8f8f8", "--sbb": "#d3d3d3",
              "--pop": "#fff", "--link": "#065fd4"},
    "dark": {"--bg": "#0f0f0f", "--fg": "#f1f1f1", "--mut": "#aaa", "--chip": "#ffffff1a",
             "--chip-h": "#ffffff33", "--line": "#ffffff33", "--hover": "#ffffff1a", "--acc": "#ff0033",
             "--inv": "#f1f1f1", "--inv-fg": "#0f0f0f", "--sb": "#222", "--sbb": "#303030",
             "--pop": "#282828", "--link": "#3ea6ff"},
    "gruvbox": {"--bg": "#282828", "--fg": "#ebdbb2", "--mut": "#a89984", "--chip": "#ffffff14",
                "--chip-h": "#ffffff26", "--line": "#ffffff26", "--hover": "#ffffff14", "--acc": "#fb4934",
                "--inv": "#ebdbb2", "--inv-fg": "#282828", "--sb": "#3c3836", "--sbb": "#504945",
                "--pop": "#3c3836", "--link": "#83a598"},
    "nord": {"--bg": "#2e3440", "--fg": "#eceff4", "--mut": "#9aa5b1", "--chip": "#ffffff14",
             "--chip-h": "#ffffff26", "--line": "#ffffff26", "--hover": "#ffffff14", "--acc": "#bf616a",
             "--inv": "#eceff4", "--inv-fg": "#2e3440", "--sb": "#3b4252", "--sbb": "#4c566a",
             "--pop": "#3b4252", "--link": "#88c0d0"},
    "solarized": {"--bg": "#fdf6e3", "--fg": "#073642", "--mut": "#657b83", "--chip": "#002b361a",
                  "--chip-h": "#002b3633", "--line": "#002b3633", "--hover": "#002b361a", "--acc": "#dc322f",
                  "--inv": "#073642", "--inv-fg": "#fdf6e3", "--sb": "#eee8d5", "--sbb": "#93a1a1",
                  "--pop": "#eee8d5", "--link": "#268bd2"},
    "custom": {},  # the user's own CSS on top of auto
}
SETTINGS_DEFAULTS = {
    "method": "auto", "quality": "auto", "autoplay": True, "resume": True, "sponsor": "sponsor",
    "live_minutes": 30, "refresh_startup": False,
    "theme": "auto", "custom_css": "",
}
CFG = dict(SETTINGS_DEFAULTS)
CFG_AT = 0.0


def settings():
    global CFG_AT
    now = time.time()
    if now - CFG_AT >= 1.0:
        load_settings()
        CFG_AT = now
    return CFG


def theme_css():
    if settings()["theme"] == "custom":
        return re.sub(r"</style", "", settings()["custom_css"], flags=re.I)
    return palette_css(settings()["theme"])


def palette_css(theme):
    pal = THEMES.get(theme) or {}
    return f":root{{{';'.join(f'{k}:{v}' for k, v in pal.items())}}}" if pal else ""


def theme_meta():
    pal = THEMES.get(settings()["theme"]) or {}
    if pal:
        return f'<meta name=theme-color content="{pal["--bg"]}">'
    return ('<meta name=theme-color content="#fff" media="(prefers-color-scheme:light)">'
            '<meta name=theme-color content="#0f0f0f" media="(prefers-color-scheme:dark)">')


def load_settings():
    with db() as c:
        row = c.execute("SELECT value FROM app_state WHERE key='settings'").fetchone()
    if not row:
        return
    try:
        saved = json.loads(row["value"])
    except (ValueError, TypeError):
        return
    if saved.get("theme_css") and "custom_css" not in saved:  # older versions put the CSS on top of any theme
        saved["custom_css"] = "\n".join(filter(None, [palette_css(saved.get("theme")), saved["theme_css"]]))
        saved["theme"] = "custom"
    CFG.update({k: saved[k] for k in CFG if k in saved})
    if CFG["quality"] not in QUALITIES:
        CFG["quality"] = "auto"
    if CFG["method"] not in METHODS:
        CFG["method"] = "auto"


def save_settings(new):
    global CFG_AT
    with db_lock, db() as c:
        row = c.execute("SELECT value FROM app_state WHERE key='settings'").fetchone()
        saved = {}
        if row:
            try:
                saved = json.loads(row["value"])
            except (ValueError, TypeError):
                pass
        saved.update(new)
        c.execute("INSERT OR REPLACE INTO app_state VALUES('settings',?)", (json.dumps(saved),))
    CFG.update(new)
    CFG_AT = time.time()


def apply_region():
    global REGION, LANG
    REGION = (AUTO_REGION or "US").upper()
    LANG = (AUTO_LANG or REGION_LANG.get(REGION) or "en").lower()


def parse_opml(data, default_collection):
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("OPML with a DTD or entities is not accepted")
    root = ET.fromstring(data)
    body = root.find("body")
    out = []

    def channel_of(el):
        for attr in ("xmlUrl", "htmlUrl", "url"):
            m = CHANNEL_ID_RE.search(el.get(attr, ""))
            if m:
                return m.group(1)
        return None

    def walk(el, collection):
        for child in el.findall("outline"):
            cid = channel_of(child)
            title = child.get("title") or child.get("text") or cid
            if cid:
                out.append((collection, cid, title))
            elif len(child):
                walk(child, title or collection)

    walk(body if body is not None else root, default_collection)
    return out


def parse_takeout_csv(data, default_collection):
    out = []
    for row in csv.reader(io.StringIO(data.decode("utf-8-sig"))):
        if row and CHANNEL_ID_RE.fullmatch(row[0].strip()):
            out.append((default_collection, row[0].strip(), row[2] if len(row) > 2 else row[0]))
    return out


SUBS = "Subscriptions"


def import_entries(entries):
    with db_lock, db() as c:
        for coll, cid, title in entries:
            c.execute("INSERT OR IGNORE INTO channels(id, title) VALUES(?,?)", (cid, title))
            c.execute("INSERT OR IGNORE INTO collections VALUES(?,?)", (coll or SUBS, cid))


YTZERO_SID = "ytzero-import"
YTZERO_MAX_UNPACKED = 64 << 20
YTZERO_MAX_LINES = 200000


def import_ytzero(data):
    """Merge a ytzero portable backup (zip bytes) into the database, keeping newer StreamTube data.

    Returns (channel ids, counts). Everything is one transaction, and importing again adds no duplicates."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("not a zip file")
    names = set(z.namelist())
    if sum(i.file_size for i in z.infolist()) > YTZERO_MAX_UNPACKED:
        raise ValueError("backup is too large")
    unpacked = 0

    def read_limited(path):
        nonlocal unpacked
        allowed = YTZERO_MAX_UNPACKED - unpacked
        with z.open(path) as f:
            raw = f.read(allowed + 1)
        if len(raw) > allowed:
            raise ValueError("backup is too large")
        unpacked += len(raw)
        return raw

    def load(path):
        return json.loads(read_limited(path)) if path in names else None

    def jl(path):
        if path not in names:
            return []
        lines = [x for x in read_limited(path).split(b"\n") if x.strip()]
        if len(lines) > YTZERO_MAX_LINES:
            raise ValueError("backup has too many entries")
        return [json.loads(x) for x in lines]

    manifest = load("manifest.json")
    if not isinstance(manifest, dict) or manifest.get("format") != "ytzero.portable-backup":
        raise ValueError("not a ytzero backup")
    if manifest.get("formatVersion") != 1:
        raise ValueError(f"unsupported ytzero backup version {manifest.get('formatVersion')}")
    profiles = load("profiles/index.json")
    if not profiles:
        raise ValueError("the backup has no profile")
    prof = f"profiles/{profiles[0]['id']}/"

    # IDs end up in links and markup, so rows with malformed ones are dropped here.
    def is_vid(x):
        return bool(VIDEO_ID_RE.fullmatch(x.get("video_id") or ""))

    def is_cid(cid):
        return bool(CHANNEL_ID_RE.fullmatch(cid or ""))

    def utc_ts(s):
        if not s:
            return 0.0
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc).timestamp()

    def local_ts(e):  # events are bucketed by local day and hour
        return datetime.datetime.fromisoformat(e["day"]).replace(hour=int(e["hour"])).timestamp()

    def dur_secs(s):  # "2:35" / "1:02:03"
        n = 0
        try:
            for part in str(s or "").split(":"):
                n = n * 60 + int(part)
        except ValueError:
            return 0.0
        return float(n)

    def avatar_url(cid):
        url = (chans.get(cid) or {}).get("thumbnail") or ""
        return re.sub(r"=s\d+", "=s176", url) if url.startswith("https://") else None

    chans = {c["channel_id"]: c for c in jl("instance/channels.jsonl") if is_cid(c.get("channel_id"))}
    refs = {v["video_id"]: v for v in jl("library/referenced-videos.jsonl") if is_vid(v)}
    state = {v["video_id"]: v for v in jl(prof + "video-state.jsonl") if is_vid(v)}
    subs = [s["channel_id"] for s in jl(prof + "subscriptions.jsonl") if s.get("followed") and is_cid(s.get("channel_id"))]
    events = [e for e in jl(prof + "analytics/events.jsonl") if is_vid(e)]
    now = time.time()

    def ctitle(cid):
        c = chans.get(cid) or {}
        return c.get("custom_title") or c.get("title") or ""

    def vcid(vid):
        cid = (refs.get(vid) or {}).get("channel_id")
        return cid if is_cid(cid) else ""

    def vdur(vid):
        return (clean_num((state.get(vid) or {}).get("watch_duration"))
                or dur_secs((refs.get(vid) or {}).get("duration")))

    def vtype(vid):
        return "live" if (refs.get(vid) or {}).get("live_status") not in (None, "", "none") else "regular"

    watched_at, played_at = {}, {}
    for h in jl(prof + "history.jsonl"):
        if is_vid(h):
            watched_at[h["video_id"]] = max(watched_at.get(h["video_id"], 0.0), utc_ts(h.get("watched_at")))
    watch_events = [e for e in events if e.get("type") == "watch-time" and clean_num(e.get("seconds")) > 0]
    for e in watch_events:
        played_at[e["video_id"]] = max(played_at.get(e["video_id"], 0.0), local_ts(e))

    n = {"subscriptions": len(set(subs)), "history entries": len(watched_at), "playlists": 0}
    with db_lock, db() as c:
        for cid in subs:
            c.execute("INSERT OR IGNORE INTO channels(id,title) VALUES(?,?)", (cid, ctitle(cid) or cid))
            c.execute("UPDATE channels SET avatar=? WHERE id=? AND avatar IS NULL", (avatar_url(cid), cid))
            c.execute("INSERT OR IGNORE INTO collections VALUES(?,?)", (SUBS, cid))
        for cid in chans.keys() - set(subs):
            if avatar_url(cid):
                c.execute("INSERT OR IGNORE INTO channel_avatars VALUES(?,?,?)", (cid, avatar_url(cid), now))
        for t in jl(prof + "tags.jsonl"):
            for cid in t.get("channels") or []:
                if t.get("name") and is_cid(cid):
                    c.execute("INSERT OR IGNORE INTO collections VALUES(?,?)", (t["name"], cid))

        for vid, r in refs.items():
            c.execute("INSERT OR IGNORE INTO video_meta VALUES(?,?,?,?,?,?,?)",
                      (vid, vcid(vid), ctitle(vcid(vid)), r.get("title") or "", vdur(vid), vtype(vid), now))

        for vid, ts in watched_at.items():
            c.execute("""INSERT INTO history VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE
                         SET watched_at=excluded.watched_at WHERE excluded.watched_at>watched_at""",
                      (vid, (refs.get(vid) or {}).get("title") or "", vcid(vid), ctitle(vcid(vid)), min(now, ts)))

        for vid, st in state.items():
            if st.get("watch_position") is not None and vdur(vid) > 0:
                pos, dur = clean_num(st["watch_position"]), vdur(vid)
                c.execute("""INSERT INTO progress VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE
                             SET pos=excluded.pos, dur=excluded.dur, updated=excluded.updated
                             WHERE excluded.updated>updated""",
                          (vid, pos, dur, max(now, watched_at.get(vid) or 0, played_at.get(vid) or 0)))

        subscribed = {r["id"] for r in c.execute("SELECT id FROM channels")}
        for vid, st in state.items():
            r = refs.get(vid)
            if st.get("watched") and r and vcid(vid) in subscribed:
                pub = r.get("published_at") or ""
                try:
                    pub = datetime.datetime.fromtimestamp(utc_ts(pub), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
                except ValueError:
                    pass
                c.execute("""INSERT INTO videos(id,channel_id,title,published,views,description,watched)
                             VALUES(?,?,?,?,0,?,1) ON CONFLICT(id) DO UPDATE SET watched=1""",
                          (vid, vcid(vid), r.get("title") or vid, pub, r.get("description") or ""))

        # Watch statistics have no key of their own: replace what an earlier import added.
        c.execute("DELETE FROM playback WHERE sid=?", (YTZERO_SID,))
        c.execute("DELETE FROM sponsor_skips WHERE sid=?", (YTZERO_SID,))
        for i, e in enumerate(watch_events):
            vid = e["video_id"]
            c.execute("INSERT INTO playback(vid,sid,seq,played,pos,dur,vtype,cid,day,hour,at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (vid, YTZERO_SID, i, clean_num(e["seconds"], 3600),
                       clean_num((state.get(vid) or {}).get("watch_position")), vdur(vid), vtype(vid), vcid(vid),
                       e["day"], int(e["hour"]), local_ts(e)))
        for i, e in enumerate(events):
            cat = re.sub(r"[^a-z_]", "", (e.get("category") or "").lower())[:32]
            skipped = clean_num(e.get("skipped_seconds"))
            if e.get("type") == "sponsorblock" and cat and skipped > 0:
                c.execute("INSERT INTO sponsor_skips(vid,sid,seq,category,skipped,start,end,at) VALUES(?,?,?,?,?,0,0,?)",
                          (e["video_id"], YTZERO_SID, i, cat, skipped, utc_ts(e.get("created_at"))))

        for p in jl(prof + "followed-playlists.jsonl"):
            if PLAYLIST_ID_RE.fullmatch(p.get("playlist_id") or ""):
                cid = p.get("channel_id") if is_cid(p.get("channel_id")) else ""
                if c.execute("INSERT OR IGNORE INTO followed_playlists VALUES(?,?,?,?,?,?)",
                             (p["playlist_id"], p.get("title") or "", ctitle(cid), cid, p.get("thumbnail") or "",
                              utc_ts(p.get("followed_at")))).rowcount:
                    n["playlists"] += 1

        keywords = dig(load(prof + "settings.json"), "plugins", "discovery", "payload", "settings", "user_keywords")
        if isinstance(keywords, str):
            row = c.execute("SELECT value FROM app_state WHERE key='foryou_tags'").fetchone()
            tags = parse_tags((row["value"] + "," if row else "") + keywords)
            c.execute("INSERT OR REPLACE INTO app_state VALUES('foryou_tags',?)", (", ".join(tags),))
    return sorted(set(subs)), n


def rss_feed(cid):
    req = urllib.request.Request(FEED_URL.format(cid), headers={"User-Agent": "Mozilla/5.0"})
    with yt_call(lambda: urllib.request.urlopen(req, timeout=20), bg=True) as r:
        root = ET.fromstring(r.read())
    rows = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", namespaces=NS)
        if not vid or not VIDEO_ID_RE.fullmatch(vid):
            continue
        stats = e.find("media:group/media:community/media:statistics", NS)
        try:
            views = int(stats.get("views", 0)) if stats is not None else 0
        except (TypeError, ValueError):
            views = 0
        rows.append((
            vid, cid,
            e.findtext("a:title", namespaces=NS),
            e.findtext("a:published", namespaces=NS),
            views,
            e.findtext("media:group/media:description", default="", namespaces=NS),
        ))
    return root.findtext("a:title", default=cid, namespaces=NS), rows


def ytdlp_feed(cid, n=15):
    j = _ytdlp_json(["--playlist-end", str(n), "--extractor-args", "youtubetab:approximate_date",
                     f"https://www.youtube.com/channel/{cid}/videos"], bg=True)
    rows = []
    for e in j.get("entries") or []:
        if not VIDEO_ID_RE.fullmatch(e.get("id") or ""):
            continue
        ts = e.get("timestamp")
        published = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(ts)) if ts else ""
        rows.append((e["id"], cid, e.get("title") or e["id"], published, e.get("view_count") or 0, e.get("description") or ""))
    return j.get("channel") or cid, rows


FALLBACK_EVERY = 3600


def fetch_channel(cid):
    try:
        title, rows = rss_feed(cid)
    except YtBlocked:
        return 0
    except Exception as e:
        with db() as c:
            row = c.execute("SELECT last_fetch FROM channels WHERE id=?", (cid,)).fetchone()
        if row and row["last_fetch"] and time.time() - row["last_fetch"] < FALLBACK_EVERY:
            return 0
        try:
            title, rows = ytdlp_feed(cid)
        except YtBlocked:
            return 0
        except Exception as e2:
            with db_lock, db() as c:
                c.execute("UPDATE channels SET error=?, last_fetch=? WHERE id=?",
                          (f"RSS: {e}; yt-dlp: {e2}", time.time(), cid))
            return 0
    with db_lock, db() as c:
        c.execute("UPDATE channels SET title=?, error=NULL, last_fetch=? WHERE id=?", (title, time.time(), cid))
        c.executemany("""INSERT INTO videos(id, channel_id, title, published, views, description)
                         VALUES(?,?,?,?,?,?)
                         ON CONFLICT(id) DO UPDATE SET title=excluded.title, views=excluded.views""", rows)
    return len(rows)


def lookup_avatar(cid):
    req = urllib.request.Request(f"https://www.youtube.com/channel/{cid}", headers=yt_headers())
    try:
        with yt_call(lambda: urllib.request.urlopen(req, timeout=20), bg=True) as r:
            m = re.search(r'<meta property="og:image" content="([^"]+)"', r.read().decode("utf-8", "replace"))
    except YtBlocked:
        raise
    except Exception:
        return None
    return re.sub(r"=s\d+", "=s176", html.unescape(m.group(1))) if m else None


def fetch_avatar(cid):
    try:
        url = any_avatar(cid)
    except YtBlocked:
        return
    if url:
        with db_lock, db() as c:
            c.execute("UPDATE channels SET avatar=? WHERE id=?", (url, cid))


def any_avatar(cid):
    with db() as c:
        row = c.execute("SELECT avatar FROM channels WHERE id=?", (cid,)).fetchone()
        if not row:
            return ""
        if row["avatar"]:
            return row["avatar"]
        row = c.execute("SELECT url avatar FROM channel_avatars WHERE id=? AND (url!='' OR fetched>?)",
                        (cid, time.time() - 86400)).fetchone()
    if row:
        return row["avatar"]
    with key_lock("avatar", cid):
        with db() as c:
            row = c.execute("SELECT url FROM channel_avatars WHERE id=? AND fetched>?", (cid, time.time() - 60)).fetchone()
        if row:
            return row["url"]
        try:
            url = lookup_avatar(cid) or ""
        except YtBlocked:
            return ""
        with db_lock, db() as c:
            c.execute("INSERT OR REPLACE INTO channel_avatars VALUES(?,?,?)", (cid, url, time.time()))
        return url


def fetch_missing_avatars():
    with db() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM channels WHERE avatar IS NULL")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(fetch_avatar, ids))


refresh_state = {"running": False, "done": 0, "total": 0, "pending": [], "last": 0.0}
refresh_lock = threading.Lock()
AUTO_REFRESH_EVERY = 900


def auto_refresh():
    if time.time() - refresh_state["last"] >= AUTO_REFRESH_EVERY and not yt_blocked():
        start_refresh()


def refresh_all(channel_ids=None):
    if channel_ids is None:
        with db() as c:
            channel_ids = [r["id"] for r in c.execute("SELECT id FROM channels")]
    with refresh_lock:
        refresh_state.update(done=0, total=len(channel_ids))

    def one(cid):
        try:
            return fetch_channel(cid)
        except Exception:
            return 0
        finally:
            with refresh_lock:
                refresh_state["done"] += 1
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            n = sum(pool.map(one, channel_ids))
    finally:
        with refresh_lock:
            refresh_state["running"] = False
            pending = list(dict.fromkeys(refresh_state["pending"]))
            refresh_state["pending"] = []
    if pending:
        start_refresh(pending)
    else:
        threading.Thread(target=fetch_missing_avatars, daemon=True).start()
    return n


def start_refresh(channel_ids=None):
    with refresh_lock:
        if refresh_state["running"]:
            if channel_ids:
                refresh_state["pending"].extend(channel_ids)
            return False
        refresh_state["running"] = True
        refresh_state["last"] = time.time()
    threading.Thread(target=refresh_all, args=(channel_ids,), daemon=True).start()
    return True


def refresh_loop():
    while True:
        time.sleep(AUTO_REFRESH_EVERY)
        if not yt_blocked():
            start_refresh()


live_now = set()
live_checked = 0.0


def scan_live():
    global live_now, live_checked
    if yt_blocked():
        return
    with db() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM channels")]
    found = set()

    def check(cid):
        try:
            j = _ytdlp_json(["--playlist-end", "5", f"https://www.youtube.com/channel/{cid}/streams"], bg=True)
        except Exception:
            return None
        return cid if any(e.get("live_status") == "is_live" for e in j.get("entries") or []) else None

    with ThreadPoolExecutor(max_workers=2) as pool:
        for r in pool.map(check, ids):
            if r:
                found.add(r)
    live_now, live_checked = found, time.time()


def live_loop():
    while True:
        minutes = max(0, int(settings()["live_minutes"]))
        if minutes:
            try:
                scan_live()
            except Exception:
                pass
        time.sleep(minutes * 60 or 300)


_icon_cache = {}


def _png(w, h, rows):
    def chunk(tag, data):
        body = tag + data
        return len(data).to_bytes(4, "big") + body + (zlib.crc32(body) & 0xFFFFFFFF).to_bytes(4, "big")
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes((8, 6, 0, 0, 0)))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows), 9))
            + chunk(b"IEND", b""))


def _icon_png(size, style):
    scale = {"any": 1.0, "maskable": 0.62, "apple": 0.80}[style]
    tri = [(-0.16 * scale, -0.32 * scale), (-0.16 * scale, 0.32 * scale), (0.40 * scale, 0)]
    edges = []
    for i in range(3):
        ax, ay = tri[i]
        bx, by = tri[(i + 1) % 3]
        nx, ny = by - ay, ax - bx
        ln = (nx * nx + ny * ny) ** 0.5 or 1
        nx, ny = nx / ln, ny / ln
        edges.append((nx, ny, nx * ax + ny * ay))
    unit = size / 2
    rows = []
    for py in range(size):
        row = bytearray()
        v = (py + 0.5) * 2 / size - 1
        for px in range(size):
            u = (px + 0.5) * 2 / size - 1
            t = min(nx * u + ny * v - c for nx, ny, c in edges) * unit + 0.5
            t = 0.0 if t < 0 else 1.0 if t > 1 else t
            if style == "any":
                a = (1 - (u * u + v * v) ** 0.5) * unit + 0.5
                a = 0.0 if a < 0 else 1.0 if a > 1 else a
                row += b"\0\0\0\0" if a <= 0 else bytes((255, round(255 * t), round(51 + 204 * t), round(a * 255)))
            else:
                row += bytes((255, round(255 * t), round(51 + 204 * t), 255))
        rows.append(bytes(row))
    return _png(size, size, rows)


def icon_png(size, style="any"):
    key = (size, style)
    if key not in _icon_cache:
        _icon_cache[key] = _icon_png(size, style)
    return _icon_cache[key]


def pwa_asset(path):
    if path == "/manifest.webmanifest":
        icons = []
        for size in (192, 512):
            icons.append({"src": f"/icon-{size}.png", "sizes": f"{size}x{size}",
                          "type": "image/png", "purpose": "any"})
            icons.append({"src": f"/icon-{size}-maskable.png", "sizes": f"{size}x{size}",
                          "type": "image/png", "purpose": "maskable"})
        return "application/manifest+json", json.dumps({
            "id": "/", "name": "StreamTube", "short_name": "StreamTube",
            "description": "A minimal YouTube front end.",
            "start_url": "/", "scope": "/", "display": "standalone",
            "background_color": "#0f0f0f", "theme_color": "#ff0033",
            "categories": ["video", "entertainment"], "icons": icons,
        }).encode()
    m = re.fullmatch(r"/icon-(192|512)(-maskable)?\.png", path)
    if m:
        return "image/png", icon_png(int(m.group(1)), "maskable" if m.group(2) else "any")
    if path == "/apple-touch-icon.png":
        return "image/png", icon_png(180, "apple")
    if path == "/sw.js":
        return "text/javascript", SW_JS.encode()
    if path == "/offline":
        return "text/html; charset=utf-8", offline_page().encode()
    return None


SW_JS = """\
const CACHE = 'streamtube-v1';
const SHELL = ['/offline', '/manifest.webmanifest', '/icon-192.png', '/icon-512.png', '/apple-touch-icon.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys =>
    Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin) return;
  if (e.request.method !== 'GET') return;
  if (url.pathname.startsWith('/media/') || url.pathname.startsWith('/avatar/')) return;
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).catch(() => caches.match('/offline')));
    return;
  }
  if (/\\.(png|webmanifest)$/.test(url.pathname)) {
    e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request)));
  }
});
"""


def offline_page():
    return f"""<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>StreamTube</title>
<style>{CSS}</style><body><main style="margin:0"><div class=empty><h2>You're offline</h2>
<div>StreamTube can't reach its server right now.</div>
<a class="pill pri" href="/" style="margin-top:16px">Try again</a></div></main>"""


def watch_url(vid):
    return f"https://www.youtube.com/watch?v={vid}"


def height_key(q):
    m = re.match(r"(\d+)p", q or "")
    return int(m.group(1)) if m else 0


def fps_key(q):
    m = re.match(r"\d+p(\d+)", q or "")
    return int(m.group(1)) if m else 0


def real_qualities(streams):
    best = {}
    for q in streams:
        if q.startswith("_") or q in ("best", "worst") or q.startswith("audio"):
            continue
        h = height_key(q)
        if h not in best or fps_key(q) > fps_key(best[h]):
            best[h] = q
    return sorted(best.values(), key=height_key, reverse=True)


def match_quality(q, real):
    if not real:
        return "best"
    if q in ("best", "auto"):
        return real[0]
    if q == "worst":
        return real[-1]
    return min(real, key=lambda r: abs(height_key(r) - height_key(q)))


resolved = {}
resolve_fail = {}
RESOLVE_TTL = 3600
RESOLVE_FAIL_TTL = 90


def streamlink_resolve(vid):
    r = yt_call(subprocess.run, [*tool("streamlink"), "--json", watch_url(vid)],
                capture_output=True, text=True, timeout=60)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError(r.stdout + r.stderr)
    if "error" in j:
        if looks_rate_limited(j["error"]):
            trip(None, "streamlink: " + j["error"][:200])
        raise RuntimeError(j["error"])
    return j.get("streams", {})


def ytdlp_video(vid, pick):
    """Return pick(yt-dlp's data for a video).

    Solving YouTube's JavaScript challenges with the bundled QuickJS takes about 20 s, so that is only
    done when yt-dlp finds nothing usable without it."""
    out = {}
    for js in ([], JS_ARGS) if JS_ARGS else ([],):
        r = yt_call(subprocess.run, [*tool("yt-dlp"), *js, "-J", "--no-playlist", watch_url(vid)],
                    capture_output=True, text=True, timeout=90)
        try:
            j = json.loads(r.stdout)
        except ValueError:
            j = None
        if isinstance(j, dict):
            out = pick(j)
            if out:
                break
        else:
            tail = ((r.stderr or "").strip().splitlines() or ["yt-dlp failed"])[-1]
            if js or not JS_ARGS or "format" not in tail.lower():
                raise RuntimeError(tail)
    return out


def ytdlp_resolve(vid):
    streams = ytdlp_video(vid, pick_muxed)
    if not streams:
        raise RuntimeError("yt-dlp found no stream with both audio and video")
    return streams


def pick_muxed(j):
    live = j.get("live_status") == "is_live"
    muxed = [f for f in j.get("formats") or [] if f.get("vcodec") not in (None, "none")
             and f.get("acodec") not in (None, "none") and f.get("url")
             and (f.get("protocol", "").startswith("m3u8") if live else f.get("protocol") in ("http", "https"))]
    streams = {}
    for f in sorted(muxed, key=lambda f: (f.get("height") or 0, f.get("language_preference") or 0)):
        streams[f"{f.get('height') or 0}p"] = {"type": "hls" if live else "http", "url": f["url"], "via": "yt-dlp",
                                               "headers": f.get("http_headers") or {}}
    if not streams:
        return {}
    keys = list(streams)
    streams["worst"], streams["best"] = streams[keys[0]], streams[keys[-1]]
    return streams


def resolve(vid, fresh=False):
    now = time.time()
    hit = resolved.get(vid)
    if hit and not fresh and now - hit[0] < RESOLVE_TTL:
        return hit[1]
    fail = resolve_fail.get(vid)
    if fail and not fresh and now - fail[0] < RESOLVE_FAIL_TTL:
        raise RuntimeError(fail[1])
    with key_lock("resolve", vid):
        hit = resolved.get(vid)
        if hit and not fresh and time.time() - hit[0] < RESOLVE_TTL:
            return hit[1]
        fail = resolve_fail.get(vid)
        if fail and not fresh and time.time() - fail[0] < RESOLVE_FAIL_TTL:
            raise RuntimeError(fail[1])
        try:
            try:
                streams = streamlink_resolve(vid)
            except Exception as e:
                if isinstance(e, YtBlocked) or looks_rate_limited(str(e)):
                    raise
                try:
                    streams = ytdlp_resolve(vid)
                except Exception as e2:
                    raise RuntimeError(f"streamlink: {e}\nyt-dlp: {e2}")
                streams["_fallback_reason"] = {"type": "info", "url": str(e)}
        except Exception as e:
            if not isinstance(e, YtBlocked):
                cache_put(resolve_fail, vid, (time.time(), str(e)), 500)
            if hit and not fresh:
                return hit[1]
            raise
        cache_put(resolved, vid, (time.time(), streams), 500)
        resolve_fail.pop(vid, None)
        return streams


HD_MAX = 1080
hd_cache = {}


def pick_hd(formats):
    audio = max((f for f in formats if f.get("vcodec") == "none" and (f.get("acodec") or "").startswith("mp4a")
                 and f.get("protocol") == "https" and f.get("url")),
                key=lambda f: (f.get("language_preference") or 0, "drc" not in str(f.get("format_id")), f.get("abr") or 0),
                default=None)
    if not audio:
        return {}
    out = {}
    for f in formats:
        h = f.get("height") or 0
        if ((f.get("vcodec") or "").startswith("avc1") and f.get("acodec") == "none" and f.get("protocol") == "https"
                and f.get("url") and 0 < h <= HD_MAX):
            key = f"{h}p" + (f"{int(f['fps'])}" if (f.get("fps") or 0) > 30 else "")
            out[key] = {"type": "mux", "url": f["url"], "audio": audio["url"], "headers": f.get("http_headers") or {}}
    return out


landing_cache = {}


def seek_landing(url, t):
    try:
        r = subprocess.run([*tool("ffmpeg"), "-v", "error", "-copyts", "-ss", f"{t:.3f}", "-i", url, "-map", "0:v:0",
                            "-c", "copy", "-frames:v", "1", "-f", "framecrc", "-"],
                           capture_output=True, text=True, timeout=30)
        tb = re.search(r"#tb 0: (\d+)/(\d+)", r.stdout)
        first = next(line for line in r.stdout.splitlines() if line and not line.startswith("#"))
        pts = int(first.split(",")[2])
        return pts * int(tb.group(1)) / int(tb.group(2))
    except (OSError, subprocess.TimeoutExpired, StopIteration, AttributeError, ValueError, IndexError):
        return t


def hd_streams(vid):
    hit = hd_cache.get(vid)
    if hit and time.time() - hit[0] < RESOLVE_TTL:
        return hit[1]
    with key_lock("hd", vid):
        hit = hd_cache.get(vid)
        if hit and time.time() - hit[0] < RESOLVE_TTL:
            return hit[1]
        try:
            out = ytdlp_video(vid, lambda j: pick_hd(j.get("formats") or []))
        except Exception:
            return {}
        cache_put(hd_cache, vid, (time.time(), out), 300)
        return out


CSS = """
:root{--bg:#fff;--fg:#0f0f0f;--mut:#606060;--chip:#0000000d;--chip-h:#0000001a;--line:#0000001a;
 --hover:#0000000d;--acc:#ff0033;--inv:#0f0f0f;--inv-fg:#fff;--sb:#f8f8f8;--sbb:#d3d3d3;--pop:#fff;--link:#065fd4}
@media (prefers-color-scheme:dark){:root{--bg:#0f0f0f;--fg:#f1f1f1;--mut:#aaa;--chip:#ffffff1a;--chip-h:#ffffff33;
 --line:#ffffff33;--hover:#ffffff1a;--inv:#f1f1f1;--inv-fg:#0f0f0f;--sb:#222;--sbb:#303030;--pop:#282828;--link:#3ea6ff}}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.4 Roboto,Arial,sans-serif}
a{color:inherit;text-decoration:none}
button,input,select{font:inherit;color:inherit}
svg{width:24px;height:24px;fill:currentColor;flex:none}
header{position:fixed;inset:0 0 auto;height:56px;display:flex;align-items:center;justify-content:space-between;
 gap:16px;padding:0 16px;background:var(--bg);z-index:10}
.l,.r{display:flex;align-items:center;gap:8px;flex:none}
.r form{margin:0}
.ib{width:40px;height:40px;border-radius:50%;border:0;background:none;display:grid;place-items:center;cursor:pointer}
.ib:hover{background:var(--hover)}
.logo{display:flex;align-items:center;gap:6px;font-weight:700;font-size:19px;letter-spacing:-.6px;padding-left:4px}
.mark{width:26px;height:26px;border-radius:50%;background:var(--acc);position:relative;flex:none}
.mark:after{content:"";position:absolute;left:10px;top:7px;border:6px solid transparent;border-left:9px solid #fff;border-right:0}
.search{display:flex;flex:0 1 640px;min-width:0}
.search input{flex:1;min-width:0;height:40px;padding:0 16px;border:1px solid var(--sbb);border-right:0;
 border-radius:40px 0 0 40px;background:var(--bg);outline:none}
.search input:focus{border-color:#1c62b9}
.search button{width:64px;height:40px;border:1px solid var(--sbb);border-radius:0 40px 40px 0;background:var(--sb);
 cursor:pointer;display:grid;place-items:center}
.search button svg{width:22px}
.side{position:fixed;top:56px;bottom:0;left:0;width:240px;overflow-y:auto;padding:12px;background:var(--bg);z-index:9;
 scrollbar-width:thin;scrollbar-color:transparent transparent;transition:transform .2s}
.side:hover{scrollbar-color:var(--chip-h) transparent}
.it{display:flex;align-items:center;gap:24px;height:40px;padding:0 12px;border-radius:10px;white-space:nowrap;overflow:hidden}
.it span{overflow:hidden;text-overflow:ellipsis}
.it:hover{background:var(--hover)}.it.on{background:var(--chip);font-weight:500}
.side hr{border:0;border-top:1px solid var(--line);margin:12px 0}
.side h3{font-size:16px;font-weight:500;margin:6px 12px 4px}
.side h3 a{display:block;padding:6px 0;border-radius:10px}.side h3 a:hover{color:var(--mut)}
.sidemore summary{list-style:none;cursor:pointer}.sidemore summary::-webkit-details-marker{display:none}
.sidemore[open] summary{display:none}
.scrim{display:none}
main{margin:56px 0 0 240px;padding:0 24px 24px;min-height:calc(100vh - 56px)}
.mini .side{width:72px;padding:4px}
.mini .side .ext{display:none}
.mini .it{flex-direction:column;justify-content:center;gap:6px;height:74px;font-size:10px;padding:0}
.mini main{margin-left:72px}
.wp .side,.narrow .side{transform:translateX(-100%);width:240px;padding:12px}
.wp main{margin-left:0}
.open .side{transform:none;box-shadow:0 0 24px #0005}
.open .scrim{display:block;position:fixed;inset:56px 0 0;background:#0006;z-index:8}
@media(max-width:800px){
 .side{transform:translateX(-100%);width:240px!important;padding:12px!important}
 .side .ext{display:block!important}
 .it{flex-direction:row!important;height:40px!important;font-size:14px!important;padding:0 12px!important;gap:24px!important}
 .open .side{transform:none}
 main{margin-left:0!important;padding:0 16px 24px}
 header{padding:0 8px;gap:8px}
}
@media(max-width:560px){.lt{display:none}.search button{width:48px}}
.chips{position:sticky;top:56px;background:var(--bg);z-index:5;display:flex;gap:12px;padding:12px 0;overflow-x:auto;scrollbar-width:none}
.addtag{display:inline-flex;flex-direction:row;gap:6px;align-items:center}
.addtag summary{list-style:none;cursor:pointer;white-space:nowrap}
.addtag summary::-webkit-details-marker{display:none}
.addtag form{display:inline-flex;gap:4px;align-items:center;margin:0}
.addtag input.chip{height:32px;padding:0 12px;border-radius:8px;border:1px solid var(--sbb);background:var(--bg);color:var(--fg);font:inherit;min-width:140px}
.addtag input.chip:focus{border-color:#1c62b9;outline:none}
.chip{flex:none;height:32px;padding:0 12px;border-radius:8px;background:var(--chip);display:flex;align-items:center;font-weight:500;white-space:nowrap}
.chip:hover{background:var(--chip-h)}.chip.on{background:var(--inv);color:var(--inv-fg)}
button.chip{border:0;font:inherit;color:inherit;cursor:pointer}form.inline{display:contents}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(310px,100%),1fr));gap:40px 16px;padding-top:12px}
.thumb{position:relative;display:block;aspect-ratio:16/9;border-radius:12px;overflow:hidden;background:var(--chip)}
.thumb img{width:100%;height:100%;object-fit:cover;display:block}
.seen{position:absolute;left:0;bottom:0;height:4px;background:var(--acc)}
.thumb:has(.donefx) img{filter:grayscale(.45) brightness(.58) saturate(.32);opacity:.82}
.ctl{position:absolute;left:0;right:0;bottom:0;padding:28px 12px 4px;color:#fff;opacity:0;transition:opacity .2s;
 background:linear-gradient(transparent,#000b)}
.player.active .ctl,.player.paused .ctl,.ctl:has(:focus-visible){opacity:1}
.player:not(.active):not(.paused){cursor:none}
.seek{width:100%;margin:0;height:4px;accent-color:var(--acc);cursor:pointer}
.player.live .seek{visibility:hidden}
.crow{display:flex;align-items:center;gap:2px;margin-top:4px}
.cb{width:40px;height:40px;border:0;background:none;color:#fff;display:grid;place-items:center;cursor:pointer;border-radius:50%}
.cb:hover{background:#ffffff26}
.player.paused .i-pause,.player:not(.paused) .i-play,.player.muted .i-vol,.player:not(.muted) .i-mute{display:none}
.vol{width:72px;accent-color:#fff;cursor:pointer}
.ctime{font-size:13px;margin-left:10px;font-variant-numeric:tabular-nums;white-space:nowrap}
.grow{flex:1}
.csel{height:30px;margin-left:6px;padding:0 8px;border:0;border-radius:15px;background:#ffffff26;color:#fff;
 font:inherit;font-size:13px;cursor:pointer}
.csel option{color:#000;background:#fff}
.player:fullscreen{max-height:none;border-radius:0}
@media(max-width:600px){.vol{display:none}}
.info{display:flex;gap:12px;margin-top:12px;align-items:flex-start}
.txt{flex:1;min-width:0;display:flex;flex-direction:column}
.t{font-size:16px;font-weight:500;line-height:22px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;
 overflow:hidden;margin-bottom:4px}
.sub{color:var(--mut);font-size:14px;line-height:20px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
a.sub:hover{color:var(--fg)}
.av{width:var(--s);height:var(--s);border-radius:50%;display:inline-grid;place-items:center;color:#fff;font-weight:500;
 font-size:calc(var(--s)*.45);flex:none;line-height:1;position:relative;overflow:hidden}
.av img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.menu{position:relative;flex:none}
.menu summary{list-style:none;cursor:pointer;width:36px;height:36px;border-radius:50%;display:grid;place-items:center;
 margin:-6px -8px 0 0;opacity:0}
.menu summary::-webkit-details-marker{display:none}
.menu summary:hover{background:var(--hover)}
.card:hover .menu summary,.menu[open] summary{opacity:1}
@media(hover:none){.menu summary{opacity:1}}
.menu>div{position:absolute;right:0;top:36px;background:var(--pop);border-radius:12px;padding:8px 0;min-width:220px;z-index:20;
 box-shadow:0 4px 32px #0000001a,0 0 0 1px var(--line)}
.menu>div>*{display:flex;gap:16px;align-items:center;width:100%;padding:8px 16px;border:0;background:none;cursor:pointer;
 text-align:left;white-space:nowrap}
.menu>div>*:hover{background:var(--hover)}
.watch{display:flex;gap:24px;padding-top:24px;max-width:1754px;margin:0 auto}
html.watch{display:block}
.primary{flex:1;min-width:0}
.secondary{width:402px;flex:none}
@media(max-width:1000px){.watch{flex-direction:column}.secondary{width:auto}}
.player{aspect-ratio:16/9;max-height:calc(100vh - 169px);width:100%;background:#000;border-radius:12px;overflow:hidden;
 position:relative;display:grid;place-items:center}
.player.vert{aspect-ratio:9/16;width:min(400px,100%);max-height:none;margin:0 auto}
.player video{width:100%;height:100%;display:block}
.player iframe{width:100%;height:100%;border:0;display:block}
.player .err{color:#fff;padding:24px;text-align:center}
h1.vt{font-size:20px;font-weight:700;line-height:28px;margin:12px 0 0}
.owner{display:flex;align-items:center;gap:12px;margin-top:12px;flex-wrap:wrap}
.who{display:flex;flex-direction:column;margin-right:12px;min-width:0}
.who b{font-size:16px;font-weight:500}
.who .sub{font-size:12px;line-height:18px}
.actions{margin-left:auto;display:flex;gap:8px;flex-wrap:wrap}
.pill{height:36px;padding:0 16px;border-radius:18px;border:0;background:var(--chip);display:inline-flex;align-items:center;
 gap:6px;font-weight:500;cursor:pointer;white-space:nowrap}
.pill:hover{background:var(--chip-h)}.pill svg{width:20px;height:20px}
.pill.pri{background:var(--inv);color:var(--inv-fg)}
select.pill{appearance:none;-webkit-appearance:none}
select option{background:var(--pop);color:var(--fg)}
.desc{background:var(--chip);border-radius:12px;padding:12px;margin-top:12px;cursor:pointer}
.desc:hover{background:var(--chip-h)}.desc.open{cursor:auto}.desc.open:hover{background:var(--chip)}
.dtext{white-space:pre-wrap;max-height:60px;overflow:hidden;margin-top:4px;overflow-wrap:anywhere}
.desc.open .dtext{max-height:none}.desc.open .more{display:none}
.more{font-weight:500}.dtext a{color:var(--link)}
.note{color:var(--mut);font-size:12px;margin-top:8px}
.nexthead{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;font-size:16px;font-weight:500}
.nexthead label{display:flex;gap:8px;align-items:center;font-size:14px;font-weight:400;color:var(--mut);cursor:pointer}
.nexthead input{accent-color:var(--acc)}
.tabsw{display:flex;gap:8px;overflow-x:auto;scrollbar-width:none;min-width:0}
.tabsw .chip{border:0;cursor:pointer;font-size:14px}
.compact{display:flex;gap:8px;margin-bottom:8px;border-radius:8px}
.compact .thumb{width:168px;flex:none;border-radius:8px}
.compact .t{font-size:14px;line-height:20px}
.compact .sub{font-size:12px;line-height:18px}
.chhead{display:flex;gap:24px;align-items:center;padding:24px 0 16px}
.chhead h1{font-size:36px;margin:0 0 8px;line-height:1.1}
.chhead .row{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}
.tabs{display:flex;gap:24px;border-bottom:1px solid var(--line)}
.tabs span{padding:12px 0;font-weight:500;border-bottom:2px solid var(--fg)}
.tabs a{padding:12px 0;font-weight:500;color:var(--mut);border-bottom:2px solid transparent}
.tabs a:hover{color:var(--fg)}.tabs a.on{color:var(--fg);border-bottom-color:var(--fg)}
.banner{display:block;width:100%;aspect-ratio:6.2/1;object-fit:cover;border-radius:16px;margin-top:16px;background:var(--chip)}
.chdesc{max-width:700px;white-space:nowrap;cursor:pointer;margin-top:4px}
.chdesc.open{white-space:pre-wrap}
@media(max-width:600px){.chhead{flex-direction:column;align-items:flex-start}.chhead h1{font-size:28px}}
.rows{max-width:900px;padding-top:16px}
.rows h1{font-size:24px;margin:8px 0 16px}
.chgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:16px}
.chcard{display:flex;flex-direction:column;align-items:center;text-align:center;gap:6px;padding:16px 8px;border-radius:12px}
.chcard:hover{background:var(--hover)}
.chcard>a{display:flex;flex-direction:column;align-items:center;gap:10px}
.chcard b{font-size:16px;font-weight:500;overflow-wrap:anywhere}
.chcard .pill{margin-top:6px}
.rowi{display:flex;gap:16px;align-items:center;padding:12px 0;border-bottom:1px solid var(--line)}
.bad{color:#f44;font-size:12px}
.log{background:var(--chip);border-radius:12px;padding:12px;white-space:pre-wrap;font:12px/1.5 ui-monospace,monospace;
 max-height:220px;overflow:auto;margin:8px 0 24px}
.state{font-size:12px;padding:2px 8px;border-radius:4px;background:var(--chip);font-weight:500}
.state.run{background:var(--acc);color:#fff}
dialog{border:0;border-radius:12px;background:var(--pop);color:var(--fg);padding:24px;width:min(480px,calc(100vw - 32px));
 box-shadow:0 4px 32px #0004}
dialog::backdrop{background:#0008}
dialog h2{margin:0 0 4px;font-size:20px}
dialog input{display:block;width:100%;margin:16px 0 0;padding:10px 12px;border-radius:8px;border:1px solid var(--line);background:var(--bg)}
dialog .row{display:flex;gap:8px;justify-content:flex-end;margin-top:24px}
#toast{position:fixed;left:24px;bottom:24px;background:var(--inv);color:var(--inv-fg);padding:14px 16px;border-radius:8px;
 max-width:min(480px,calc(100vw - 48px));transform:translateY(200%);transition:transform .25s;z-index:30}
#toast.on{transform:none}
.dur{position:absolute;right:4px;bottom:4px;background:#000c;color:#fff;font-size:12px;font-weight:500;padding:1px 4px;
 border-radius:4px;line-height:18px}
.dur.live{background:var(--acc)}
.livedot{width:6px;height:6px;border-radius:50%;background:var(--acc);margin-left:auto;flex:none}
.mini .livedot{display:none}
.sect{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:24px 0 8px}
.sect h2{font-size:20px;margin:0;font-weight:700}
.sect form{margin:0}
.lsearch{display:flex;margin-left:auto;min-width:0;flex:0 1 360px}
.lsearch input{flex:1;min-width:0;height:36px;padding:0 14px;border:1px solid var(--sbb);border-right:0;
 border-radius:18px 0 0 18px;background:var(--bg);outline:none}
.lsearch button{width:48px;height:36px;border:1px solid var(--sbb);border-radius:0 18px 18px 0;background:var(--sb);
 cursor:pointer;display:grid;place-items:center}
.lsearch svg{width:20px}
.results{max-width:1096px;padding-top:4px}
.res{display:flex;gap:16px;margin-bottom:16px}
.res .thumb{width:min(500px,45%);flex:none}
.res .t{font-size:18px;line-height:26px;flex:1}
.rtop{display:flex;gap:8px;align-items:flex-start}
.chan{display:flex;align-items:center;gap:8px;margin:12px 0;width:max-content;max-width:100%}
.chan:hover .sub{color:var(--fg)}
.snip{font-size:12px;color:var(--mut);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
@media(max-width:600px){.res{flex-direction:column}.res .thumb{width:100%}}
.dur svg{width:14px;height:14px;vertical-align:-2px}
.plico{width:24px;height:24px;border-radius:6px;object-fit:cover;flex:none;background:var(--chip)}
.inl{display:inline-flex;margin:0}
.plact{display:flex;gap:8px;flex-wrap:wrap;margin-top:4px}
.plstack{margin-top:10px;overflow:visible!important}
.plstack img{border-radius:12px}
.plstack:before,.plstack:after{content:"";position:absolute;left:12px;right:12px;top:-5px;height:5px;border-radius:8px 8px 0 0;
 background:var(--chip-h)}
.plstack:after{left:24px;right:24px;top:-10px;background:var(--chip)}
.plwrap{display:flex;gap:24px;padding-top:24px;align-items:flex-start}
.plside{width:360px;flex:none;position:sticky;top:80px;border-radius:16px;padding:24px;color:#fff;overflow:hidden;
 isolation:isolate;background:#222}
.plbg{position:absolute;inset:0;background:center/cover;filter:blur(48px) brightness(.5) saturate(1.4);transform:scale(1.4);z-index:-1}
.plside .thumb{border-radius:12px}
.plside h1{font-size:28px;line-height:36px;margin:16px 0 12px;overflow-wrap:anywhere}
.plside .sub{color:#ffffffb3;white-space:normal}
.plowner{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.plside .row{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0}
.plside .pill{background:#ffffff26;color:#fff}.plside .pill:hover{background:#ffffff40}
.plside .pill.pri{background:#fff;color:#0f0f0f}
.pldesc{white-space:pre-wrap!important;max-height:120px;overflow:auto}
.pldesc a{color:#fff;text-decoration:underline}
.pllist{flex:1;min-width:0}
.plrow{display:flex;gap:8px;align-items:center;padding:8px 8px 8px 0;border-radius:12px}
.plrow:hover{background:var(--hover)}.plrow.cur{background:var(--chip-h)}
.plrow .idx{width:32px;text-align:center;color:var(--mut);flex:none;font-size:14px}
.plrow .thumb{width:160px;flex:none;border-radius:8px}
.plrow .t{font-size:16px;line-height:22px}
.plrow .sub{font-size:12px}
@media(max-width:1000px){.plwrap{flex-direction:column;align-items:stretch}.plside{width:auto;position:static}}
.plpanel{border:1px solid var(--line);border-radius:12px;margin-bottom:16px;overflow:hidden}
.plhead{padding:12px 8px 12px 16px;background:var(--chip);display:flex;align-items:center;gap:8px}
.plhead>div{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.plshuf{font-size:20px;color:var(--mut);flex:none}.plshuf.on{color:var(--fg);background:var(--chip-h)}
.plhead b{font-size:18px}
.plitems{max-height:min(400px,50vh);overflow-y:auto;padding:4px 0;position:relative}
.plpanel .plrow{padding:4px 8px 4px 0;border-radius:0}
.plpanel .plrow .thumb{width:100px}
.plpanel .plrow .t{font-size:14px;line-height:20px}
.plpanel .plrow .idx{width:24px;font-size:12px}
.empty{text-align:center;padding:96px 16px;color:var(--mut)}
.empty h2{color:var(--fg);margin-bottom:8px}
.empty .pill{margin-top:16px}
.set h2{font-size:18px;margin:24px 0 12px}
.set label{display:flex;flex-direction:column;gap:6px;margin-bottom:16px;font-weight:500;max-width:460px}
.set label.check{flex-direction:row;align-items:center;gap:8px;font-weight:400}
.set input,.set select{height:36px;padding:0 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)}
.set input[type=checkbox]{height:auto;width:auto}
.set textarea{min-height:180px;padding:10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg);
 font:12px/1.5 ui-monospace,monospace;resize:vertical}
.set label.wide{max-width:none}
.set .hint{font-weight:400;color:var(--mut);font-size:12px}
.set .row{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0 24px}
.chat{border:1px solid var(--line);border-radius:12px;margin-bottom:16px;overflow:hidden}
.chathead{padding:8px 8px 8px 16px;background:var(--chip);display:flex;align-items:center;gap:8px}
.chathead b{font-size:16px}.chathead .sub{flex:1}
.chatlog{height:min(520px,60vh);overflow-y:auto;padding:6px 0;font-size:13px;line-height:18px;overflow-wrap:anywhere}
.chatyt{width:100%;height:min(560px,65vh);border:0;display:block}
.cm{padding:3px 16px}
.cm .an{color:var(--mut);font-weight:500;margin-right:6px}
.cm.mod .an{color:#5e84f1}.cm.owner .an{color:#e0a800}.cm.member .an{color:#2ba640}
.cm img{height:18px;width:18px;vertical-align:-4px}
.cm.paid{margin:4px 8px;border-radius:8px;padding:6px 10px;color:#fff;background:var(--paid,#1565c0)}
.cm.paid .an{color:#ffffffcc}
.ins{max-width:1280px;margin:0 auto}
.ihead{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:20px 0 8px}
.ihead h1{font-size:24px;margin:0}
.ihead .sub{white-space:normal}
.icards{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:10px;margin-top:12px}
.icard{background:var(--chip);border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:4px;min-width:0;
 transition:background .2s,transform .2s}
.icard:hover{background:var(--chip-h);transform:translateY(-1px)}
.icard .k{font-size:12px;color:var(--mut);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.icard .v{font-size:21px;font-weight:700;letter-spacing:-.4px;font-variant-numeric:tabular-nums;line-height:1.25}
.icard .m{font-size:12px;color:var(--mut)}
.icard .up{color:#2ba640}.icard .dn{color:#f44}
.ipanel{background:var(--chip);border-radius:14px;padding:16px;margin-top:12px}
.ipanel h2{font-size:17px;margin:0 0 4px}
.ipanel .sub{white-space:normal;margin-bottom:12px}
.ihint{font-size:12px;color:var(--mut);margin-top:8px}
.ichart{width:100%;height:auto;display:block;overflow:visible}
.ichart text{font:11px Roboto,Arial,sans-serif;fill:var(--mut)}
.ichart .gridline{stroke:var(--line);stroke-width:1}
.ichart .bar{fill:var(--acc);transition:opacity .15s;pointer-events:none}
.ichart .hit{fill:transparent;cursor:crosshair}
.ichart .hit:hover{fill:var(--hover)}
.idist{display:flex;gap:20px;align-items:center;flex-wrap:wrap}
.idonut{width:132px;height:132px;flex:none}
.idonut text{font-size:5px;fill:var(--fg);font-weight:700}
.ilegend{flex:1;min-width:220px;display:flex;flex-direction:column;gap:8px}
.ilerow{display:flex;align-items:center;gap:10px;font-size:13px;min-width:0}
.idot{width:10px;height:10px;border-radius:50%;flex:none}
.ilerow b{margin-left:auto;font-variant-numeric:tabular-nums;white-space:nowrap}
.ilerow span.pct{color:var(--mut);width:46px;text-align:right;font-variant-numeric:tabular-nums}
.hmw{overflow-x:auto;scrollbar-width:thin;padding-bottom:4px}
.hmg{display:grid;grid-template-columns:38px repeat(24,minmax(22px,1fr));gap:3px;min-width:640px}
.hmh{font-size:10px;color:var(--mut);text-align:center;padding:2px 0;border-radius:4px}
.hmh.peak{background:var(--acc);color:#fff;font-weight:700}
.hmd{font-size:11px;color:var(--mut);display:flex;align-items:center;justify-content:flex-end;padding-right:4px}
.hmc{height:20px;border-radius:4px;background:var(--chip-h);position:relative;cursor:crosshair;transition:transform .12s}
.hmc i{position:absolute;inset:0;border-radius:4px;background:var(--acc);opacity:var(--a,0)}
.hmc:hover{transform:scale(1.12);z-index:1}
.hmc.peakh{box-shadow:inset 0 0 0 1px var(--acc)}
.ihgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:10px}
.irow{display:flex;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid var(--line);min-width:0}
.irow:last-child{border-bottom:0}
a.irow:hover .iname b{text-decoration:underline}
.inum{width:20px;color:var(--mut);font-size:12px;text-align:right;flex:none;font-variant-numeric:tabular-nums}
.iname{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px}
.iname b{font-size:14px;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.iname .sub{font-size:12px}
.ival{font-size:13px;font-weight:500;white-space:nowrap;font-variant-numeric:tabular-nums;text-align:right}
.ipct{width:52px;font-size:12px;color:var(--mut);text-align:right;font-variant-numeric:tabular-nums}
.iscols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:12px;margin-top:12px}
.sbar{display:flex;align-items:center;gap:10px;margin:8px 0;font-size:13px}
.sbar .sl{width:130px;flex:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sbar .st{flex:1;height:10px;border-radius:5px;background:var(--chip-h);overflow:hidden}
.sbar .sf{height:100%;border-radius:5px;background:var(--acc);transition:width .3s}
.sbar .sv{width:92px;text-align:right;flex:none;font-variant-numeric:tabular-nums;color:var(--mut)}
#itip{position:fixed;z-index:40;pointer-events:none;opacity:0;transition:opacity .12s;background:var(--inv);
 color:var(--inv-fg);padding:6px 10px;border-radius:8px;font-size:12px;white-space:nowrap;box-shadow:0 4px 16px #0003}
#itip.on{opacity:1}
.iempty{color:var(--mut);font-size:13px;padding:12px 0;text-align:center}
"""

PWA_CSS = """
header{height:calc(56px + env(safe-area-inset-top));padding-left:max(16px,env(safe-area-inset-left));
 padding-right:max(16px,env(safe-area-inset-right))}
main{margin-top:calc(56px + env(safe-area-inset-top))}
.side,.chips{top:calc(56px + env(safe-area-inset-top))}
.open .scrim{inset:calc(56px + env(safe-area-inset-top)) 0 0}
"""

HEAD_JS = """try{if(innerWidth>800&&localStorage.getItem('mini')==='1')document.documentElement.classList.add('mini')}catch(e){}"""

JS = """
const H=document.documentElement;
const get=k=>{try{return localStorage.getItem(k)}catch(e){return null}};
const set=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};
const AP_DEFAULT=__AP_DEFAULT__,SBC=__SB_CATS__;
function toggleNav(){
  if(innerWidth<=800||H.classList.contains('wp'))H.classList.toggle('open');
  else{H.classList.toggle('mini');set('mini',H.classList.contains('mini')?'1':'0')}
}
function toast(t,ms){const s=document.getElementById('toast');s.textContent=t;s.classList.add('on');
  clearTimeout(s._t);s._t=setTimeout(()=>s.classList.remove('on'),ms||4000)}
document.addEventListener('click',e=>document.querySelectorAll('details.menu[open]').forEach(d=>{if(!d.contains(e.target))d.open=false}));
const T=document.getElementById('toast');
if(T.textContent.trim())toast(T.textContent,6000);
if(location.search.includes('msg=')){const u=new URL(location);u.searchParams.delete('msg');history.replaceState(null,'',u)}
const YE=document.getElementById('yt'),V=document.getElementById('vid')||(YE?ytPlayer(YE):null),AP=document.getElementById('ap');
const PB=V?{sid:crypto.randomUUID?crypto.randomUUID():Date.now()+Math.random().toString(36).slice(2),
 seq:0,pend:0,wlast:-1,save:()=>{}}:null;
if(AP){AP.checked=AP_DEFAULT;AP.onchange=()=>fetch('/autoplay',{method:'POST',body:new URLSearchParams({on:AP.checked?'1':'0'})})}
// Gives YouTube's embedded player the parts of the <video> interface used below, so progress, history,
// autoplay next and SponsorBlock work the same way.
function ytPlayer(el){
  const s=new EventTarget(),fire=e=>s.dispatchEvent(new Event(e));let p=null,st=-1,to=0,until=0;
  const time=()=>{const t=p?p.getCurrentTime()||0:0;
    if(Date.now()<until&&Math.abs(t-to)>2)return to;until=0;return t};
  Object.defineProperties(s,{
    currentTime:{get:time,set:t=>{if(p){to=t;until=Date.now()+5000;p.seekTo(t,true)}}},
    duration:{get:()=>el.dataset.type==='live'?Infinity:p&&p.getDuration()||NaN},
    paused:{get:()=>st!==1},ended:{get:()=>st===0}});
  s.dataset=el.dataset;s.play=()=>Promise.resolve();
  window.onYouTubeIframeAPIReady=()=>{const y=new YT.Player(el,{events:{
    onReady:()=>{p=y;st=y.getPlayerState();
      const d=y.getVideoData&&y.getVideoData()||{},D=el.dataset;  // the server knew nothing: ask the player
      if(!D.title&&d.title){D.title=document.title=document.querySelector('h1.vt').textContent=d.title;
        if(!D.ctitle&&d.author)D.ctitle=document.querySelector('.who b').textContent=d.author}},
    onStateChange:e=>{st=e.data;if(st===2)fire('pause');if(st===0)fire('ended')}}})};
  const j=document.createElement('script');j.src='https://www.youtube.com/iframe_api';document.head.append(j);
  setInterval(()=>{if(st===1)fire('timeupdate')},500);
  return s}
// YouTube's own chat, loaded by the browser, for when the server is rate-limited
function ytChat(box){
  const f=document.createElement('iframe'),bg=getComputedStyle(document.body).backgroundColor.match(/\\d+/g)||[255];
  f.className='chatyt';f.title='YouTube live chat';f.referrerPolicy='strict-origin-when-cross-origin';
  f.src='https://www.youtube.com/live_chat?v='+encodeURIComponent(box.dataset.id)+'&embed_domain='+
    encodeURIComponent(location.hostname)+(bg[0]<128?'&dark_theme=1':'');
  box.replaceChildren(f)}
function pane(i){document.querySelectorAll('.secondary .pane').forEach((p,j)=>p.hidden=i!==j);
  document.querySelectorAll('.tabsw .chip').forEach((c,j)=>c.classList.toggle('on',i===j))}
async function histRemove(b,id){
  const r=await fetch('/history/remove',{method:'POST',body:new URLSearchParams({id})});
  if(!r.ok)return toast('Something went wrong');
  b.closest('.card').remove();toast('Removed from history')}
async function subToggle(b){
  const on=b.textContent==='Unsubscribe',d=b.dataset;
  const r=await fetch(on?'/unsubscribe':'/subscribe',{method:'POST',redirect:'manual',body:new URLSearchParams(
    on?{id:d.id}:{id:d.id,title:d.title,avatar:d.avatar})});
  if(!r.ok&&r.type!=='opaqueredirect')return toast('Something went wrong');
  b.textContent=on?'Subscribe':'Unsubscribe';b.classList.toggle('pri',on);
  toast(on?'Unsubscribed from '+d.title:'Subscribed to '+d.title)}
async function sponsorblock(id){
  if(!SBC.length)return;
  try{
    const h=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(id)))]
      .map(b=>b.toString(16).padStart(2,'0')).join('');
    const r=await fetch('https://sponsor.ajay.app/api/skipSegments/'+h.slice(0,4)+'?categories='+encodeURIComponent(JSON.stringify(SBC)));
    if(!r.ok)return;
    const segs=((await r.json()).find(x=>x.videoID===id)||{segments:[]}).segments.filter(s=>s.actionType==='skip');
    V.addEventListener('timeupdate',()=>{for(const {segment:[a,b],category} of segs)
      if(!V.paused&&NOW()>=a&&NOW()<b-0.3){
        if(PB){PB.save();PB.wlast=-1;
          navigator.sendBeacon('/sponsorblock',new URLSearchParams({id:V.dataset.id,sid:PB.sid,seq:++PB.seq,
            category:category||'',skipped:(b-a).toFixed(2),start:a,end:b}))}
        seekTo(b);toast('Skipped sponsor segment')}});
  }catch(e){}}
let OFF=V?+V.dataset.off||0:0;
const MUX=()=>V.dataset.mux==='1';
const NOW=()=>OFF+V.currentTime;
const DUR=()=>MUX()||!isFinite(V.duration)?(+V.dataset.dur||V.duration):V.duration;
function load(q,t,playing){
  const o=document.querySelector('#q option[value="'+CSS.escape(q)+'"]'),m=!!(o&&o.dataset.mux);
  if(PB)PB.wlast=-1;
  V.dataset.mux=m?'1':'0';V.dataset.q=q;
  OFF=m?Math.floor(t):0;
  V.src='/media/'+encodeURIComponent(V.dataset.id)+'?q='+encodeURIComponent(q)+(m&&OFF?'&t='+OFF:'');
  if(m&&OFF)landing(q,OFF);
  V.load();
  V.addEventListener('loadedmetadata',()=>{if(!m&&t>0&&isFinite(V.duration))V.currentTime=t;
    if(playing)V.play().catch(()=>{})},{once:true})}
async function landing(q,t){
  try{const j=await (await fetch('/seek?id='+encodeURIComponent(V.dataset.id)+'&q='+encodeURIComponent(q)+'&t='+t)).json();
    if(V.dataset.q===q&&OFF===t)OFF=j.k}catch(e){}}
if(V&&MUX()&&OFF)landing(V.dataset.q,OFF);
function seekTo(t){const d=DUR();t=Math.max(0,isFinite(d)&&d?Math.min(t,d-1):t);
  if(PB)PB.wlast=-1;
  if(MUX())load(V.dataset.q,t,!V.paused);else V.currentTime=t}
function unmute(){if(V.muted){V.muted=false;if(!V.volume)V.volume=1}}
if(V){
  V.play().catch(e=>{if(e.name!=='NotAllowedError')return;
    V.muted=true;V.play().catch(()=>{});
    const sound=()=>{unmute();['pointerdown','keydown','touchstart'].forEach(ev=>removeEventListener(ev,sound,true))};
    ['pointerdown','keydown','touchstart'].forEach(ev=>addEventListener(ev,sound,true));
    toast('Sound starts on your first click')});
  const start=+V.dataset.start||0;
  if(start)V.addEventListener('loadedmetadata',()=>{if(isFinite(V.duration))V.currentTime=start},{once:true});
  let last=-10;
  const save=()=>{
    const d=DUR(),dur=isFinite(d)&&d>0?d:0,dt=V.dataset;
    PB.wlast=-1;
    const p={id:dt.id,sid:PB.sid,seq:++PB.seq,pos:V.ended?dur:NOW(),played:PB.pend.toFixed(2),
      cid:dt.cid||'',ctitle:dt.ctitle||'',title:dt.title||'',type:dt.type||''};
    PB.pend=0;
    if(dur>0)p.dur=dur;
    navigator.sendBeacon('/progress',new URLSearchParams(p))};
  PB.save=save;
  const bump=()=>{
    const t=NOW();
    if(!V.paused&&PB.wlast>=0){const d=t-PB.wlast;if(d>0&&d<8)PB.pend+=d}
    PB.wlast=V.paused?-1:t};
  V.addEventListener('timeupdate',()=>{bump();if(Math.abs(NOW()-last)>=5){last=NOW();save()}});
  V.addEventListener('pause',save);
  addEventListener('pagehide',save);
  V.addEventListener('ended',()=>{save();const n=document.querySelector('.plpanel .nextup')||document.querySelector('.secondary .pane:not([hidden]) .compact');
    if(n&&(AP&&AP.checked||n.classList.contains('nextup')))location=n.href});
  sponsorblock(V.dataset.id);
  const Q=document.getElementById('q');
  if(Q){
    const real=[...Q.options].map(o=>o.value).filter(v=>v!=='auto');
    const AO=[...Q.options].find(o=>o.value==='auto');
    let cur=V.dataset.q||real[0]||'',auto=V.dataset.auto==='1',stalls=0,healthy=0,switched=Date.now();
    const label=()=>{if(AO)AO.textContent=auto?'auto · '+cur:'auto'};
    const setQ=q=>{if(!q||q===cur)return;
      cur=q;switched=Date.now();label();load(q,NOW(),!V.paused)};
    const step=d=>{if(!auto)return;const i=real.indexOf(cur);
      const n=Math.max(0,Math.min(real.length-1,i+d));if(i>=0&&n!==i)setQ(real[n])};
    Q.onchange=()=>{auto=Q.value==='auto';label();if(auto){stalls=healthy=0}else setQ(Q.value)};
    V.addEventListener('waiting',()=>{if(auto&&!V.paused&&Date.now()-switched>8000&&++stalls>=2){stalls=0;step(1)}});
    setInterval(()=>{if(!auto||V.paused||document.hidden){healthy=0;return}
      const b=V.buffered,ahead=b.length?b.end(b.length-1)-V.currentTime:0;
      if(V.readyState>=3&&ahead>(isFinite(DUR())?12:4)){if(++healthy>=4){healthy=0;step(-1)}}
      else{healthy=0;if(ahead<1&&V.readyState<3&&Date.now()-switched>8000)step(1)}
    },5000);
    label();
  }
  if(!YE)playerBar();
}
function playerBar(){
  const P=V.closest('.player'),$=id=>document.getElementById(id),SK=$('seek'),CT=$('ctime'),CV=$('cvol'),CC=$('ccsel');
  let seeking=false,idle;
  const fmt=s=>{s=Math.max(0,Math.floor(s));const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=String(s%60).padStart(2,'0');
    return h?h+':'+String(m).padStart(2,'0')+':'+x:m+':'+x};
  const sync=()=>{const d=DUR(),live=!isFinite(d);
    P.classList.toggle('paused',V.paused);P.classList.toggle('muted',V.muted||!V.volume);P.classList.toggle('live',live);
    if(live){CT.textContent='● LIVE';return}
    if(d&&!seeking)SK.value=NOW()/d*1000;
    CT.textContent=fmt(NOW())+' / '+fmt(d||0)};
  ['play','pause','timeupdate','volumechange','loadedmetadata','durationchange'].forEach(e=>V.addEventListener(e,sync));
  const toggle=()=>V.paused?V.play():V.pause();
  const fs=()=>document.fullscreenElement?document.exitFullscreen():P.requestFullscreen();
  const wake=()=>{P.classList.add('active');clearTimeout(idle);idle=setTimeout(()=>P.classList.remove('active'),1500)};
  $('cplay').onclick=V.onclick=toggle;V.ondblclick=fs;$('cfs').onclick=fs;
  $('cmute').onclick=()=>{V.muted=!V.muted;if(!V.muted&&!V.volume)V.volume=CV.value=1};
  CV.oninput=()=>{V.volume=+CV.value;V.muted=!V.volume};
  SK.oninput=()=>{seeking=true;CT.textContent=fmt(SK.value/1000*DUR())+' / '+fmt(DUR())};
  SK.onchange=()=>{seekTo(SK.value/1000*DUR());seeking=false};
  if(CC)CC.onchange=()=>[...V.textTracks].forEach((t,i)=>t.mode=i==CC.value?'showing':'disabled');
  P.addEventListener('mousemove',wake);P.addEventListener('touchstart',wake,{passive:true});
  P.addEventListener('mouseleave',()=>{clearTimeout(idle);P.classList.remove('active')});
  document.addEventListener('keydown',e=>{
    if(e.target.closest('input:not([type=range]),select,textarea')||e.ctrlKey||e.metaKey||e.altKey)return;
    const k=e.key.toLowerCase();
    if(k===' '||k==='k')toggle();else if(k==='f')fs();else if(k==='m')$('cmute').click();
    else if(k==='arrowright')seekTo(NOW()+5);else if(k==='arrowleft')seekTo(NOW()-5);else return;
    e.preventDefault();wake()});
  sync();
}
let TICK=0,LAST='';
function followFeeds(){if(!TICK)TICK=setInterval(async()=>{
  const d=new DOMParser().parseFromString(await (await fetch(location.href)).text(),'text/html');
  const h=d.querySelector('main').innerHTML;
  if(h!==LAST){LAST=h;document.querySelector('main').innerHTML=h}
  if(!d.getElementById('busy')){clearInterval(TICK);TICK=0}},3000)}
if(!V&&document.getElementById('busy'))followFeeds();
async function refreshFeeds(){
  const r=await fetch('/refresh',{method:'POST'}).catch(()=>null);
  toast(r&&r.ok?await r.text():'Something went wrong');
  if(r&&r.ok&&location.pathname==='/'&&!new URLSearchParams(location.search).get('search'))followFeeds()}
const CUR=document.querySelector('.plitems .cur');if(CUR)CUR.parentNode.scrollTop=CUR.offsetTop-CUR.parentNode.offsetTop-8;
const CH=document.getElementById('chat');
if(CH)(async function(){
  const log=document.getElementById('chatlog'),st=document.getElementById('chatstat'),seen=new Set();
  let cont='';
  const add=m=>{if(m.id&&seen.has(m.id))return;seen.add(m.id);
    const d=document.createElement('div');d.className='cm'+(m.role?' '+m.role:'')+(m.amount?' paid':'');
    if(m.color)d.style.setProperty('--paid',m.color);
    if(m.amount){const a=document.createElement('b');a.textContent=m.amount+' ';d.append(a)}
    const n=document.createElement('span');n.className='an';n.textContent=m.author;d.append(n);
    for(const r of m.runs){if(r.e){const i=document.createElement('img');i.src=r.e;i.alt=r.a||'';
      i.referrerPolicy='no-referrer';d.append(i)}else if(r.t)d.append(r.t)}
    log.append(d)};
  while(document.body.contains(CH)){
    let wait=5000;
    try{
      const j=await (await fetch('/chat',{method:'POST',body:new URLSearchParams({id:CH.dataset.id,c:cont})})).json();
      if(j.blocked)return ytChat(CH);
      if(j.error){st.textContent=j.error;cont='';wait=15000;if(j.fatal)return}
      else{
        const atEnd=log.scrollHeight-log.scrollTop-log.clientHeight<40;
        j.messages.forEach(add);
        while(log.children.length>300)log.firstChild.remove();
        if(atEnd)log.scrollTop=log.scrollHeight;
        st.textContent='';cont=j.next;wait=j.wait;
        if(j.ended){st.textContent='Chat ended';return}
      }
    }catch(e){st.textContent='Reconnecting…';wait=8000}
    await new Promise(r=>setTimeout(r,wait));
  }
})();
if('serviceWorker' in navigator)addEventListener('load',()=>navigator.serviceWorker.register('/sw.js',{scope:'/'}).catch(()=>{}));
let INSTALL=null;
const IB=document.getElementById('install');
addEventListener('beforeinstallprompt',e=>{e.preventDefault();INSTALL=e;if(IB)IB.hidden=false});
addEventListener('appinstalled',()=>{INSTALL=null;if(IB)IB.hidden=true});
if(IB)IB.onclick=()=>{if(INSTALL){INSTALL.prompt();INSTALL=null;IB.hidden=true}};
"""

ICONS = {
    "menu": "M3 6h18v2H3zm0 5h18v2H3zm0 5h18v2H3z",
    "search": "M10 3a7 7 0 0 1 5.6 11.2l5.1 5.1-1.4 1.4-5.1-5.1A7 7 0 1 1 10 3zm0 2a5 5 0 1 0 0 10 5 5 0 0 0 0-10z",
    "home": "M12 3l9 8h-3v9h-5v-6h-2v6H6v-9H3z",
    "foryou": "M12 2l2.4 6.6L21 11l-6.6 2.4L12 20l-2.4-6.6L3 11l6.6-2.4z",
    "list": "M4 5h16v2H4zm0 6h16v2H4zm0 6h10v2H4z",
    "upload": "M11 16V7.8l-3.3 3.3-1.4-1.4L12 4l5.7 5.7-1.4 1.4L13 7.8V16zM5 18h14v2H5z",
    "refresh": "M12 4a8 8 0 0 1 6.9 4H16v2h6V4h-2v2.3A10 10 0 1 0 22 12h-2a8 8 0 1 1-8-8z",
    "down": "M7.4 8.6L12 13.2l4.6-4.6L18 10l-6 6-6-6z",
    "trash": "M9 3h6l1 2h4v2H4V5h4zM6 9h12l-1 12H7z",
    "play": "M8 5v14l11-7z",
    "pause": "M6 5h4v14H6zm8 0h4v14h-4z",
    "vol": "M3 9v6h4l5 5V4L7 9zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z",
    "mute": "M3 9v6h4l5 5V4L7 9zm13.6 3l2.9-2.9-1.4-1.4-2.9 2.9-2.9-2.9-1.4 1.4 2.9 2.9-2.9 2.9 1.4 1.4 2.9-2.9 2.9 2.9 1.4-1.4z",
    "fs": "M5 5h5v2H7v3H5zm9 0h5v5h-2V7h-3zM5 14h2v3h3v2H5zm12 3v-3h2v5h-5v-2z",
    "history": "M12 3a9 9 0 1 1-9 9h2a7 7 0 1 0 2.05-4.95L9 9H3V3l2.64 2.64A9 9 0 0 1 12 3zm-1 4h2v4.6l3.5 2.1-1 1.7L11 12.7z",
    "insights": "M4 20h16v2H4zm2-8h3v7H6zm5-8h3v15h-3zm5 5h3v10h-3z",
    "live": "M12 10a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM7.8 7.8l1.4 1.4a4 4 0 0 0 0 5.6l-1.4 1.4a6 6 0 0 1 0-8.4zm8.4 0a6 6 0 0 1 0 8.4"
            "l-1.4-1.4a4 4 0 0 0 0-5.6zM5 5l1.4 1.4a8 8 0 0 0 0 11.2L5 19A10 10 0 0 1 5 5zm14 0a10 10 0 0 1 0 14l-1.4-1.4"
            "a8 8 0 0 0 0-11.2z",
    "more": "M12 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4zm0 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4zm0 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4z",
    "ext": "M14 3h7v7h-2V6.4l-8.3 8.3-1.4-1.4L17.6 5H14zM5 5h6v2H6v11h11v-5h2v7H4V5z",
    "settings": "M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58a.49.49 0 0 0 .12-.61"
                "l-1.92-3.32a.49.49 0 0 0-.59-.22l-2.39.96a7.03 7.03 0 0 0-1.62-.94l-.36-2.54a.48.48 0 0 0-.48-.41"
                "h-3.84a.48.48 0 0 0-.48.41l-.36 2.54c-.59.24-1.13.55-1.62.94l-2.39-.96a.49.49 0 0 0-.59.22L2.74 8.87"
                "c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32"
                "c.12.22.37.29.59.22l2.39-.96c.5.39 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.48-.41"
                "l.36-2.54c.59-.24 1.13-.55 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32a.49.49 0 0 0-.12-.61l-2.01-1.58z"
                "M12 15.6A3.6 3.6 0 1 1 12 8.4a3.6 3.6 0 0 1 0 7.2z",
    "install": "M11 3h2v8.2l3.3-3.3 1.4 1.4L12 15l-5.7-5.7 1.4-1.4L11 11.2zM5 17h14v2H5z",
}
PALETTE = ["#c62828", "#6a1b9a", "#283593", "#0277bd", "#00695c", "#558b2f", "#ef6c00", "#4e342e", "#37474f", "#ad1457"]


def esc(s):
    return html.escape(str(s or ""))


def icon(name):
    return f'<svg viewBox="0 0 24 24" fill-rule="evenodd" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


def avatar(cid, title, size=36, img=None):
    color = PALETTE[sum(map(ord, cid or "")) % len(PALETTE)]
    if not img and CHANNEL_ID_RE.fullmatch(cid or ""):
        img = f"/avatar/{cid}"
    pic = f'<img src="{esc(img)}" alt="" loading=lazy referrerpolicy=no-referrer onerror="this.remove()">' if img else ""
    return f'<span class=av style="--s:{size}px;background:{color}">{esc((title or "?").strip()[:1].upper())}{pic}</span>'


def ago(iso):
    try:
        dt = datetime.datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        t = dt.astimezone(datetime.timezone.utc).timestamp()
    except ValueError:
        return ""
    s = max(0, time.time() - t)
    for unit, n in (("year", 31536000), ("month", 2592000), ("week", 604800),
                    ("day", 86400), ("hour", 3600), ("minute", 60)):
        if s >= n:
            k = int(s // n)
            return f"{k} {unit}{'s' if k > 1 else ''} ago"
    return "just now"


def fmt_date(iso):
    try:
        y, m, d = (int(x) for x in (iso or "")[:10].split("-"))
    except ValueError:
        return (iso or "")[:10]
    if REGION == "US":
        return f"{m:02d}/{d:02d}/{y}"
    if LANG in ("ja", "zh", "ko"):
        return f"{y}/{m:02d}/{d:02d}"
    if REGION == "CA":
        return f"{y}-{m:02d}-{d:02d}"
    return f"{d:02d}/{m:02d}/{y}"


def fmt_views(n):
    n = n or 0
    return f"{fmt_count(n)} view{'' if n == 1 else 's'}"


def meta(v):
    return " • ".join(x for x in (fmt_views(v["views"]), ago(v["published"])) if x)


def linkify(text):
    return re.sub(r"(https?://[^\s<]+)", r'<a href="\1" target=_blank rel=noopener>\1</a>', esc(text))


def page(body, flash="", active="", title="StreamTube", search="", kind=""):
    with db() as c:
        chans = c.execute("SELECT id, title, avatar FROM channels ORDER BY title COLLATE NOCASE").fetchall()
        fpls = c.execute("SELECT id, title, thumb FROM followed_playlists ORDER BY added DESC").fetchall()

    def item(href, key, ico, label, live=False):
        on = " on" if key == active else ""
        dot = "<i class=livedot title=Live></i>" if live else ""
        return f'<a class="it{on}" href="{href}" title="{esc(label)}">{ico}<span>{esc(label)}</span>{dot}</a>'

    side = (item("/", "home", icon("home"), "Home") + item("/foryou", "foryou", icon("foryou"), "For you")
            + item("/live", "live", icon("live"), "Live", bool(live_now))
            + item("/channels", "channels", icon("list"), "Channels") + item("/history", "history", icon("history"), "History")
            + item("/insights", "insights", icon("insights"), "Insights")
            + item("/settings", "settings", icon("settings"), "Settings"))
    chans = sorted(chans, key=lambda r: r["id"] not in live_now)
    side += "<div class=ext><hr>" + item("/playlists", "playlists", icon("list"), "Your playlists")
    side += "".join(item(f"/playlist?list={r['id']}", "pl:" + r["id"],
                         f'<img class=plico src="{esc(r["thumb"])}" alt="" loading=lazy>', r["title"]) for r in fpls)
    subs = [item(f"/channel?id={r['id']}", "ch:" + r["id"], avatar(r["id"], r["title"], 24, r["avatar"]), r["title"],
                 r["id"] in live_now) for r in chans]
    hidden_active = any(active == "ch:" + r["id"] for r in chans[5:])
    rest = (f"<details class=sidemore{' open' if hidden_active else ''}><summary class=it>{icon('down')}"
            f"<span>Show {len(subs) - 5} more</span></summary>" + "".join(subs[5:]) + "</details>") if len(subs) > 5 else ""
    side += "<hr><h3><a href=/channels>Subscriptions ›</a></h3>" + "".join(subs[:5]) + rest + "</div>"
    cool = (f'<div class=note style="margin:0 0 8px">YouTube is rate-limiting this IP — showing cached results. '
            f'Next attempt in {yt_cooldown()}.</div>') if yt_blocked() else ""
    busy = (f'<div id=busy class=note style="margin:0 0 8px">Fetching feeds… {refresh_state["done"]}/{refresh_state["total"]} '
            f'channels. New videos appear as they arrive.</div>') if refresh_state["running"] and active == "home" else ""
    cats = [] if settings()["sponsor"] == "off" else settings()["sponsor"].split(",")
    js = (JS.replace("__AP_DEFAULT__", "true" if settings()["autoplay"] else "false")
            .replace("__SB_CATS__", json.dumps([c for c in cats if c])))
    if active == "insights":
        js += INSIGHTS_JS
    return f"""<!doctype html><html lang=en class="{kind}"><head><meta charset=utf-8>
<link rel=icon href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Ccircle cx='12' cy='12' r='12' fill='%23ff0033'/%3E%3Cpath d='M9 6l9 6-9 6z' fill='%23fff'/%3E%3C/svg%3E">
<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><title>{esc(title)}</title>
<link rel=manifest href="/manifest.webmanifest">
<link rel=apple-touch-icon href="/apple-touch-icon.png">
<meta name=apple-mobile-web-app-capable content=yes>
<meta name=apple-mobile-web-app-title content="StreamTube">
<meta name=apple-mobile-web-app-status-bar-style content=black-translucent>
{theme_meta()}
<link rel=preconnect href="https://fonts.googleapis.com"><link rel=preconnect href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Roboto:wght@400;500;700&display=swap" rel=stylesheet>
<style>{CSS}{PWA_CSS}{theme_css()}</style><script>{HEAD_JS}</script></head><body>
<header><div class=l><button class=ib onclick="toggleNav()" aria-label="Menu">{icon('menu')}</button>
 <a class=logo href="/"><span class=mark></span><span class=lt>StreamTube</span></a></div>
<form class=search action="/" role=search onsubmit="toast('Searching…',15000)"><input name=search placeholder="Search" value="{esc(search)}" aria-label=Search>
 <button aria-label=Search>{icon('search')}</button></form>
<div class=r><button id=install class=ib hidden title="Install app">{icon('install')}</button>
 <button class=ib onclick="imp.showModal()" title="Import subscriptions">{icon('upload')}</button>
 <button class=ib onclick="refreshFeeds()" title="Refresh feeds">{icon('refresh')}</button></div>
</header>
<nav class=side>{side}</nav><div class=scrim onclick="toggleNav()"></div>
<main>{cool}{busy}{body}</main>
<dialog id=imp><form method=post action=/import enctype="multipart/form-data" onsubmit="imp.close();toast('Importing…',8000)">
 <h2>Import subscriptions</h2>
 <div class=sub style="white-space:normal">OPML file or Google Takeout <i>subscriptions.csv</i>.</div>
 <input type=file name=file accept=".opml,.xml,.csv" required>
 <div class=row><button type=button class=pill onclick="imp.close()">Cancel</button><button class="pill pri">Import</button></div>
</form></dialog>
<div id=toast role=status>{esc(flash)}</div>
<script>{js}</script></body></html>"""


def kebab(v):
    remove = (f'<button onclick="histRemove(this,\'{v["id"]}\')">{icon("trash")} Remove from history</button>'
              if isinstance(v, dict) and v.get("history") else "")
    return f"""<details class=menu><summary aria-label="More">{icon('more')}</summary><div>
<a href="{watch_url(v['id'])}" target=_blank rel=noopener>{icon('ext')} Open on YouTube</a>{remove}</div></details>"""


def thumb(v, badge_html=""):
    p = get_progress(v["id"])
    width = min(100, p[0] / p[1] * 100) if p and p[1] else 0
    if p and finished(*p):
        mark = f"<i class=donefx></i><i class=seen style='width:{width:.0f}%'></i>"
    elif p and p[0] > 5:
        mark = f"<i class=seen style='width:{width:.0f}%'></i>"
    else:
        mark = ""
    return f'<img loading=lazy src="https://i.ytimg.com/vi/{v["id"]}/mqdefault.jpg" alt="">{mark}{badge_html}'


def card(v):
    is_dict = isinstance(v, dict)
    info = v.get("meta_text") or meta(v) if is_dict else meta(v)
    href = channel_href(v)
    return f"""<div class=card><a class=thumb href="/watch?id={v['id']}">{thumb(v, badge(v) if is_dict else "")}</a>
<div class=info><a href="{href}" title="{esc(v['ctitle'])}">{avatar(v['channel_id'], v['ctitle'], img=v['cavatar'])}</a>
<div class=txt><a class=t href="/watch?id={v['id']}" title="{esc(v['title'])}">{esc(v['title'])}</a>
<a class=sub href="{href}">{esc(v['ctitle'])}</a><div class=sub>{esc(info)}</div></div>{kebab(v)}</div></div>"""


def compact(v):
    is_dict = isinstance(v, dict)
    info = v.get("meta_text") or meta(v) if is_dict else meta(v)
    return f"""<a class=compact href="/watch?id={v['id']}"><span class=thumb>{thumb(v, badge(v) if is_dict else "")}</span>
<span class=txt><span class=t>{esc(v['title'])}</span><span class=sub>{esc(v['ctitle'])}</span>
<span class=sub>{esc(info)}</span></span></a>"""


search_cache = {}
search_meta = {}


def _ytdlp_json(args, timeout=90, bg=False):
    r = yt_call(subprocess.run, [*tool("yt-dlp"), "--flat-playlist", "-J", *args],
                capture_output=True, text=True, timeout=timeout, bg=bg)
    tail = ((r.stderr or "").strip().splitlines() or ["yt-dlp failed"])[-1]
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError(tail)
    if not isinstance(j, dict):
        raise RuntimeError(tail)
    return j


LIVE_FILTER = "EgJAAQ%253D%253D"


def yt_search(query, n=30, live=False):
    key = ("live:" if live else "") + query
    ttl = 300 if live else 600
    hit = search_cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    with key_lock("search", key):
        hit = search_cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        target = (f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp={LIVE_FILTER}"
                  if live else f"ytsearch{n}:{query}")
        try:
            entries = _ytdlp_json(["--playlist-end", str(n), target]).get("entries") or []
        except Exception:
            if hit:
                return hit[1]
            raise
        with db() as c:
            avatars = {row["id"]: row["avatar"] for row in c.execute("SELECT id, avatar FROM channels")}
            watched = {row["id"] for row in c.execute("SELECT id FROM videos WHERE watched=1")}
        out = []
        for e in entries:
            if not valid_vid(e.get("id")):
                continue
            cid = e.get("channel_id") if CHANNEL_ID_RE.fullmatch(e.get("channel_id") or "") else ""
            v = {"id": e["id"], "title": e.get("title") or e["id"], "channel_id": cid,
                 "ctitle": e.get("channel") or e.get("uploader") or "", "cavatar": avatars.get(cid),
                 "subscribed": cid in avatars, "views": e.get("view_count") or 0, "published": "",
                 "description": e.get("description") or "", "duration": e.get("duration"),
                 "live": e.get("live_status") == "is_live", "query": key,
                 "meta_text": f"{e['concurrent_view_count']:,} watching" if e.get("concurrent_view_count") else "",
                 "watching": e.get("concurrent_view_count") or 0,
                 "watched": e["id"] in watched or search_meta.get(e["id"], {}).get("watched", False)}
            cache_put(search_meta, v["id"], v, 2000)
            out.append(v)
        cache_put(search_cache, key, (time.time(), out), 200)
        return out


def fmt_dur(s):
    if not s:
        return ""
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02}:{sec:02}" if h else f"{m}:{sec:02}"


def badge(v):
    if v.get("live"):
        return "<b class='dur live'>LIVE</b>"
    if v.get("badge_text"):
        return f"<b class=dur>{esc(v['badge_text'])}</b>"
    return f"<b class=dur>{fmt_dur(v['duration'])}</b>" if v.get("duration") else ""


def channel_href(v):
    return f"/channel?id={v['channel_id']}" if v["channel_id"] else f"/?search={urllib.parse.quote(v['ctitle'])}"


channel_cache = {}
CHANNEL_REF_RE = re.compile(r"UC[0-9A-Za-z_-]{22}|@[\w.\-]{3,}")
CHANNEL_TABS = [("videos", "Videos"), ("streams", "Live"), ("shorts", "Shorts"), ("playlists", "Playlists")]


def fmt_count(n):
    for d, s in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= d:
            x = n / d
            return (f"{x:.2f}".rstrip("0").rstrip(".") if x < 10 else f"{x:.1f}".rstrip("0").rstrip(".") if x < 100
                    else str(int(x))) + s
    return str(n)


def yt_channel(ref, tab="videos", n=60):
    key = (ref, tab)
    hit = channel_cache.get(key)
    if hit and time.time() - hit[0] < 900:
        return hit[1]
    with key_lock("channel", key):
        hit = channel_cache.get(key)
        if hit and time.time() - hit[0] < 900:
            return hit[1]
        base = f"https://www.youtube.com/{'channel/' if ref.startswith('UC') else ''}{ref}/{tab}"
        try:
            j = _ytdlp_json(["--playlist-end", str(n), base])
        except Exception:
            if hit:
                return hit[1]
            raise
        cid = j.get("channel_id") if CHANNEL_ID_RE.fullmatch(j.get("channel_id") or "") else ""
        thumbs = {t.get("id"): t.get("url") for t in j.get("thumbnails") or []}
        avatar_url = thumbs.get("avatar_uncropped")
        with db() as c:
            sub = c.execute("SELECT avatar FROM channels WHERE id=?", (cid,)).fetchone()
            watched = {row["id"] for row in c.execute("SELECT id FROM videos WHERE watched=1")}
        info = {"id": cid, "title": j.get("channel") or j.get("uploader") or ref, "handle": j.get("uploader_id") or "",
                "subs": int(j.get("channel_follower_count") or 0), "description": j.get("description") or "",
                "avatar": (sub and sub["avatar"]) or (re.sub(r"=s\d+.*$", "", avatar_url) + "=s176" if avatar_url else None),
                "banner": thumbs.get("banner_uncropped"), "subscribed": sub is not None, "videos": [], "playlists": []}
        for e in j.get("entries") or []:
            eid = e.get("id") or ""
            if e.get("ie_key") == "YoutubeTab" or "playlist?list=" in (e.get("url") or ""):
                if not PLAYLIST_ID_RE.fullmatch(eid):
                    continue
                pthumbs = [t.get("url") for t in e.get("thumbnails") or [] if t.get("url")]
                info["playlists"].append({"id": eid, "title": e.get("title") or eid,
                                          "thumb": pthumbs[-1] if pthumbs else ""})
                continue
            if not valid_vid(eid):
                continue
            v = {"id": eid, "title": e.get("title") or eid, "channel_id": cid, "ctitle": info["title"],
                 "cavatar": info["avatar"], "subscribed": info["subscribed"], "views": e.get("view_count") or 0,
                 "published": "", "description": e.get("description") or "", "duration": e.get("duration"),
                 "live": e.get("live_status") == "is_live", "query": None,
                 "badge_text": "UPCOMING" if e.get("live_status") == "is_upcoming" else "",
                 "meta_text": fmt_views(e["view_count"]) if e.get("view_count") else "",
                 "watched": e["id"] in watched or search_meta.get(e["id"], {}).get("watched", False)}
            cache_setdefault(search_meta, v["id"], v, 2000)
            info["videos"].append(v)
        cache_put(channel_cache, key, (time.time(), info), 100)
        return info


SORTS = [("latest", "Latest"), ("popular", "Popular"), ("oldest", "Oldest")]


def sort_videos(videos, how):
    if how == "popular":
        return sorted(videos, key=lambda v: -(v["views"] or 0))
    return list(reversed(videos)) if how == "oldest" else videos


def sort_chips(base, how):
    return "<div class=chips>" + "".join(f'<a class="chip{" on" if key == how else ""}" href="{base}&sort={key}">{label}</a>'
                                         for key, label in SORTS) + "</div>"


def sub_button(cid, title, avatar_url, subscribed):
    if not CHANNEL_ID_RE.fullmatch(cid or ""):
        return ""
    return (f'<button class="pill{"" if subscribed else " pri"}" data-id="{cid}" data-title="{esc(title)}" '
            f'data-avatar="{esc(avatar_url or "")}" onclick="subToggle(this)">'
            f'{"Unsubscribe" if subscribed else "Subscribe"}</button>')


def channel_page(ref, tab, how="latest"):
    if not CHANNEL_REF_RE.fullmatch(ref or ""):
        return "<div class=empty><h2>Unknown channel</h2></div>", "Channel"
    tab = tab if tab in dict(CHANNEL_TABS) else "videos"
    try:
        ch = yt_channel(ref, tab)
    except Exception as e:
        return f"<div class=empty><h2>Couldn't load this channel</h2><div>{esc(e)}</div></div>", "Channel"
    action = sub_button(ch["id"], ch["title"], ch["avatar"], ch["subscribed"])
    stats = " • ".join(x for x in (ch["handle"], f"{fmt_count(ch['subs'])} subscribers" if ch["subs"] else "") if x)
    banner = f'<img class=banner src="{esc(ch["banner"])}" alt="" referrerpolicy=no-referrer>' if ch["banner"] else ""
    tabs = "".join(f'<a class="{"on" if t == tab else ""}" href="/channel?id={urllib.parse.quote(ref)}&tab={t}">{label}</a>'
                   for t, label in CHANNEL_TABS)
    body = f"""{banner}<div class=chhead>{avatar(ch['id'], ch['title'], 120, ch['avatar'])}<div style="min-width:0">
<h1>{esc(ch['title'])}</h1><div class=sub>{esc(stats)}</div>
<div class="sub chdesc" onclick="this.classList.toggle('open')">{esc(ch['description'])}</div>
<div class=row>{action}<a class=pill href="https://www.youtube.com/channel/{ch['id']}" target=_blank rel=noopener>{icon('ext')} YouTube</a></div></div></div>
<div class="tabs ctabs">{tabs}</div>"""
    if ch["playlists"]:
        return body + "<div class=grid>" + "".join(plcard(p) for p in ch["playlists"]) + "</div>", ch["title"]
    if not ch["videos"]:
        return body + "<div class=empty><h2>Nothing here</h2></div>", ch["title"]
    chips = sort_chips(f"/channel?id={urllib.parse.quote(ref)}&tab={tab}", how)
    return body + chips + "<div class=grid>" + "".join(card(v) for v in sort_videos(ch["videos"], how)) + "</div>", ch["title"]


playlist_cache = {}
PLAYLIST_ID_RE = re.compile(r"[\w-]{10,64}")


def yt_playlist(pid, n=500):
    hit = playlist_cache.get(pid)
    if hit and time.time() - hit[0] < 900:
        return hit[1]
    with key_lock("playlist", pid):
        hit = playlist_cache.get(pid)
        if hit and time.time() - hit[0] < 900:
            return hit[1]
        try:
            j = _ytdlp_json(["--playlist-end", str(n),
                             f"https://www.youtube.com/playlist?list={pid}"], timeout=120)
        except Exception:
            if hit:
                return hit[1]
            raise
        with db() as c:
            avatars = {row["id"]: row["avatar"] for row in c.execute("SELECT id, avatar FROM channels")}
            watched = {row["id"] for row in c.execute("SELECT id FROM videos WHERE watched=1")}
        cid = j.get("channel_id") or ""
        info = {"id": pid, "title": j.get("title") or pid, "channel_id": cid, "ctitle": j.get("channel") or j.get("uploader") or "",
                "subscribed": cid in avatars, "cavatar": avatars.get(cid), "count": int(j.get("playlist_count") or 0),
                "views": int(j.get("view_count") or 0), "modified": j.get("modified_date") or "",
                "description": j.get("description") or "", "videos": []}
        for e in j.get("entries") or []:
            if not valid_vid(e.get("id")) or e.get("title") in ("[Private video]", "[Deleted video]"):
                continue
            ecid = e.get("channel_id") if CHANNEL_ID_RE.fullmatch(e.get("channel_id") or "") else ""
            v = {"id": e["id"], "title": e.get("title") or e["id"], "channel_id": ecid,
                 "ctitle": e.get("channel") or e.get("uploader") or "", "cavatar": avatars.get(ecid),
                 "subscribed": ecid in avatars, "views": e.get("view_count") or 0, "published": "", "description": "",
                 "duration": e.get("duration"), "live": e.get("live_status") == "is_live", "query": None, "badge_text": "",
                 "meta_text": fmt_views(e["view_count"]) if e.get("view_count") else "",
                 "watched": e["id"] in watched or search_meta.get(e["id"], {}).get("watched", False)}
            cache_setdefault(search_meta, v["id"], v, 2000)
            info["videos"].append(v)
        info["count"] = info["count"] or len(info["videos"])
        cache_put(playlist_cache, pid, (time.time(), info), 100)
        return info


PLAYLIST_FILTER = "EgIQAw%253D%253D"


def yt_search_playlists(query, n=30):
    key = "pl:" + query
    hit = search_cache.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    with key_lock("search", key):
        hit = search_cache.get(key)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp={PLAYLIST_FILTER}"
        try:
            entries = _ytdlp_json(["--playlist-end", str(n), url]).get("entries") or []
        except Exception:
            if hit:
                return hit[1]
            raise
        with db() as c:
            avatars = {row["id"]: row["avatar"] for row in c.execute("SELECT id, avatar FROM channels")}
        out = []
        for e in entries:
            if not PLAYLIST_ID_RE.fullmatch(e.get("id") or ""):
                continue
            cid = e.get("channel_id") if CHANNEL_ID_RE.fullmatch(e.get("channel_id") or "") else ""
            thumbs = [t.get("url") for t in e.get("thumbnails") or [] if t.get("url")]
            out.append({"id": e["id"], "title": e.get("title") or e["id"], "channel_id": cid,
                        "ctitle": e.get("channel") or e.get("uploader") or "", "cavatar": avatars.get(cid),
                        "subscribed": cid in avatars, "thumb": thumbs[-1] if thumbs else ""})
        cache_put(search_cache, key, (time.time(), out), 200)
        return out


def followed_ids():
    with db() as c:
        return {r["id"] for r in c.execute("SELECT id FROM followed_playlists")}


def follow_button(p, followed, back):
    back_field = f'<input type=hidden name=back value="{esc(back)}">'
    if followed:
        return (f'<form method=post action=/playlist/unfollow class=inl><input type=hidden name=id value="{esc(p["id"])}">'
                f'{back_field}<button class=pill title="Unfollow">✓ Following</button></form>')
    fields = "".join(f'<input type=hidden name={k} value="{esc(p.get(k) or "")}">'
                     for k in ("id", "title", "ctitle", "channel_id", "thumb"))
    return f'<form method=post action=/playlist/follow class=inl>{fields}{back_field}<button class="pill pri">+ Follow</button></form>'


def plresult(p, followed, back):
    href = f"/playlist?list={p['id']}"
    chan = (f'<a class=chan href="{channel_href(p)}">{avatar(p["channel_id"], p["ctitle"], 24, p["cavatar"])}'
            f'<span class=sub>{esc(p["ctitle"])}</span></a>' if p["ctitle"] else "")
    return f"""<div class="res card"><a class="thumb plstack" href="{href}"><img loading=lazy src="{esc(p['thumb'])}" alt=""
 referrerpolicy=no-referrer><b class=dur>{icon('list')} Playlist</b></a>
<div class=txt><div class=rtop><a class=t href="{href}" title="{esc(p['title'])}">{esc(p['title'])}</a></div>{chan}
<div class=plact>{follow_button(p, followed, back)}<a class=pill href="{href}">View full playlist</a></div></div></div>"""


def followed_page():
    with db() as c:
        rows = c.execute("SELECT * FROM followed_playlists ORDER BY added DESC").fetchall()
    if not rows:
        return """<div class=empty><h2>No playlists yet</h2>
<div>Search for something, pick the <b>Playlists</b> chip, and follow the ones you like.</div></div>"""
    return f"<div class=rows style='max-width:none'><h1>Your playlists ({len(rows)})</h1></div><div class=grid>" +\
        "".join(plcard(r) for r in rows) + "</div>"


def owner_href(cid):
    return f"/channel?id={cid}" if cid else "#"


def plrow(v, i, pid, current=False, nextup=False, extra=""):
    cls = "plrow" + (" cur" if current else "") + (" nextup" if nextup else "")
    sub = " • ".join(x for x in (v["ctitle"], v["meta_text"]) if x)
    return f"""<a class="{cls}" href="/watch?id={v['id']}&list={pid}{extra}"><span class=idx>{'▶' if current else i}</span>
<span class=thumb>{thumb(v, badge(v))}</span><span class=txt><span class=t>{esc(v['title'])}</span>
<span class=sub>{esc(sub)}</span></span></a>"""


def shuffled_order(n, seed):
    order = list(range(n))
    if seed:
        random.Random(seed).shuffle(order)
    return order


def plcard(p):
    return f"""<div class=card><a class=thumb href="/playlist?list={p['id']}"><img loading=lazy src="{esc(p['thumb'])}" alt=""
 referrerpolicy=no-referrer><b class=dur>{icon('list')} Playlist</b></a>
<div class=info><div class=txt><a class=t href="/playlist?list={p['id']}" title="{esc(p['title'])}">{esc(p['title'])}</a>
<a class=sub href="/playlist?list={p['id']}">View full playlist</a></div></div></div>"""


def playlist_page(pid):
    if not PLAYLIST_ID_RE.fullmatch(pid or ""):
        return "<div class=empty><h2>Unknown playlist</h2></div>", "Playlist"
    try:
        pl = yt_playlist(pid)
    except Exception as e:
        return f"<div class=empty><h2>Couldn't load this playlist</h2><div>{esc(e)}</div></div>", "Playlist"
    if not pl["videos"]:
        return "<div class=empty><h2>This playlist is empty or private</h2></div>", pl["title"]
    first = pl["videos"][0]["id"]
    m = pl["modified"]
    updated = f"Updated {ago(f'{m[:4]}-{m[4:6]}-{m[6:8]}')}" if len(m) == 8 else ""
    stats = " • ".join(x for x in (f"{pl['count']} videos", fmt_views(pl["views"]) if pl["views"] else "", updated) if x)
    href = owner_href(pl["channel_id"])
    owner = (f'<a class=plowner href="{href}">{avatar(pl["channel_id"], pl["ctitle"], 24, pl["cavatar"])}<b>{esc(pl["ctitle"])}</b></a>'
             if pl["ctitle"] else "")
    cover = f"https://i.ytimg.com/vi/{first}/hqdefault.jpg"
    me = {"id": pid, "title": pl["title"], "ctitle": pl["ctitle"], "channel_id": pl["channel_id"],
          "thumb": f"https://i.ytimg.com/vi/{first}/mqdefault.jpg"}
    followed = pid in followed_ids()
    if followed:
        with db_lock, db() as c:
            c.execute("UPDATE followed_playlists SET title=?, ctitle=?, thumb=? WHERE id=?",
                      (me["title"], me["ctitle"], me["thumb"], pid))
    side = f"""<aside class=plside><div class=plbg style="background-image:url('{cover}')"></div>
<a class=thumb href="/watch?id={first}&list={pid}"><img src="https://i.ytimg.com/vi/{first}/mqdefault.jpg" alt=""></a>
<h1>{esc(pl['title'])}</h1>{owner}<div class=sub>{esc(stats)}</div>
<div class=row><a class="pill pri" href="/watch?id={first}&list={pid}">▶ Play all</a>
<a class=pill href="/watch?list={pid}&shuffle=new">⤮ Shuffle</a>{follow_button(me, followed, f"/playlist?list={pid}")}
<a class=pill href="https://www.youtube.com/playlist?list={pid}" target=_blank rel=noopener>{icon('ext')} YouTube</a></div>
<div class="sub pldesc">{linkify(pl['description'])}</div></aside>"""
    rows = "".join(plrow(v, i + 1, pid) for i, v in enumerate(pl["videos"]))
    return f"<div class=plwrap>{side}<div class=pllist>{rows}</div></div>", pl["title"]


def youtube_link(text):
    t = text.strip()
    lm = re.search(r"[?&]list=([\w-]{10,64})", t)
    m = re.search(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})", t)
    if m:
        return f"/watch?id={m.group(1)}" + (f"&list={lm.group(1)}" if lm else "")
    if lm:
        return f"/playlist?list={lm.group(1)}"
    m = re.search(r"youtube\.com/(?:channel/(UC[\w-]{22})|(@[\w.\-]+))", t) or re.fullmatch(r"(UC[\w-]{22})|(@[\w.\-]{3,})", t)
    if m:
        return f"/channel?id={urllib.parse.quote(m.group(1) or m.group(2))}"
    return None


def result(v):
    return f"""<div class="res card"><a class=thumb href="/watch?id={v['id']}">{thumb(v, badge(v))}</a>
<div class=txt><div class=rtop><a class=t href="/watch?id={v['id']}" title="{esc(v['title'])}">{esc(v['title'])}</a>{kebab(v)}</div>
<span class=sub>{fmt_views(v['views']) if v['views'] else ''}</span>
<a class=chan href="{channel_href(v)}">{avatar(v['channel_id'], v['ctitle'], 24, v['cavatar'])}<span class=sub>{esc(v['ctitle'])}</span></a>
<div class=snip>{esc(v['description'])}</div></div></div>"""


def search_page(q):
    query, scope = q["search"], q.get("s", "yt")
    qq = urllib.parse.quote(query)
    chips = (f'<div class=chips><a class="chip{" on" if scope not in ("subs", "pl") else ""}" href="/?search={qq}">YouTube</a>'
             f'<a class="chip{" on" if scope == "pl" else ""}" href="/?search={qq}&s=pl">Playlists</a>'
             f'<a class="chip{" on" if scope == "subs" else ""}" href="/?search={qq}&s=subs">Your subscriptions</a></div>')
    if scope == "subs":
        return chips + home(q)
    if scope == "pl":
        try:
            pls = yt_search_playlists(query)
        except Exception as e:
            return chips + f"<div class=empty><h2>Search failed</h2><div>{esc(e)}</div></div>"
        if not pls:
            return chips + "<div class=empty><h2>No playlists found</h2></div>"
        followed, back = followed_ids(), f"/?search={qq}&s=pl"
        return chips + "<div class=results>" + "".join(plresult(p, p["id"] in followed, back) for p in pls) + "</div>"
    try:
        rows = yt_search(query)
    except Exception as e:
        return chips + f"<div class=empty><h2>Search failed</h2><div>{esc(e)}</div></div>"
    if not rows:
        return chips + "<div class=empty><h2>No results</h2><div>Try different keywords.</div></div>"
    return chips + "<div class=results>" + "".join(result(v) for v in rows) + "</div>"


MAX_TAGS = 5


def parse_tags(raw):
    tags = []
    for t in (raw or "").split(","):
        t = t.strip()[:60]
        if t and t.lower() not in {x.lower() for x in tags}:
            tags.append(t)
    return tags[:MAX_TAGS]


def foryou_tags():
    with db() as c:
        row = c.execute("SELECT value FROM app_state WHERE key='foryou_tags'").fetchone()
    return parse_tags(row["value"] if row else "")


def save_foryou(tags):
    with db_lock, db() as c:
        c.execute("INSERT OR REPLACE INTO app_state VALUES('foryou_tags',?)", (", ".join(tags),))


def foryou_page():
    tags = foryou_tags()
    chips = "".join(
        f'<form method=post action=/foryou class=inline><input type=hidden name=remove value="{esc(t)}">'
        f'<button class="chip on" title="Remove {esc(t)}">{esc(t)} ×</button></form>'
        for t in tags)
    add = (f'<details class=addtag>'
           f'<summary class=chip title="Add a tag">+</summary>'
           f'<form method=post action=/foryou class=addform>'
           f'<input name=add class="chip" placeholder="New tag" autocomplete=off required>'
           f'</form></details>')
    bar = f'<div class=chips>{chips}{add}</div>'
    if not tags:
        return bar + """<div class=empty><h2>Build your own feed</h2>
<div>Add a few keywords or tags and this page fills with videos matching them.</div></div>"""

    def search(tag):
        try:
            return yt_search(tag, 20)
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=min(4, len(tags))) as pool:
        lists = list(pool.map(search, tags))
    rows, seen = [], set()
    for i in range(max(map(len, lists), default=0)):
        for chunk in lists:
            v = chunk[i] if i < len(chunk) else None
            if v and v["id"] not in seen:
                seen.add(v["id"])
                rows.append(v)
                if len(rows) >= 60:
                    break
        if len(rows) >= 60:
            break
    if not rows:
        return bar + "<div class=empty><h2>No recommendations</h2><div>Try different keywords, or wait a moment and reload.</div></div>"
    return bar + "<div class=grid>" + "".join(card(v) for v in rows) + "</div>"


watch_cache = {}


def dig(obj, *path):
    for k in path:
        if isinstance(obj, dict):
            obj = obj.get(k)
        elif isinstance(obj, list) and isinstance(k, int) and -len(obj) <= k < len(obj):
            obj = obj[k]
        else:
            return None
    return obj


def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        obj = obj.values()
    if isinstance(obj, (list, type({}.values()))):
        for x in obj:
            r = find_key(x, key)
            if r is not None:
                return r
    return None


INNERTUBE_CLIENT = {"clientName": "WEB", "clientVersion": "2.20251020.01.00"}


def innertube(endpoint, vid):
    body = {"context": {"client": {**INNERTUBE_CLIENT, "hl": LANG or "en", "gl": REGION or "US"}}, "videoId": vid}
    req = urllib.request.Request(f"https://www.youtube.com/youtubei/v1/{endpoint}?prettyPrint=false",
                                 json.dumps(body).encode(), {**yt_headers(), "Content-Type": "application/json"})
    with yt_call(lambda: urllib.request.urlopen(req, timeout=20)) as r:
        return json.loads(r.read())


def yt_watch_data(vid):
    hit = watch_cache.get(vid)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    with key_lock("watch", vid):
        hit = watch_cache.get(vid)
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
        try:
            with ThreadPoolExecutor(max_workers=2) as ex:
                player_f, data_f = ex.submit(innertube, "player", vid), ex.submit(innertube, "next", vid)
                player, data = player_f.result(), data_f.result()
        except Exception:
            if hit:
                return hit[1]
            raise
        with db() as c:
            avatars = {row["id"]: row["avatar"] for row in c.execute("SELECT id, avatar FROM channels")}

        vd, mf = player.get("videoDetails") or {}, dig(player, "microformat", "playerMicroformatRenderer") or {}
        info = None
        if vd.get("videoId"):
            cid = vd.get("channelId", "")
            info = {"id": vid, "title": vd.get("title", vid), "channel_id": cid, "ctitle": vd.get("author", ""),
                    "cavatar": avatars.get(cid), "subscribed": cid in avatars, "views": int(vd.get("viewCount") or 0),
                    "published": mf.get("publishDate", ""), "description": vd.get("shortDescription", ""),
                    "duration": int(vd.get("lengthSeconds") or 0),
                    "live": bool(dig(mf, "liveBroadcastDetails", "isLiveNow")), "query": None, "watched": True,
                    "short": bool(mf.get("isShortsEligible"))}
            cache_put(search_meta, vid, info, 2000)
            with db_lock, db() as c:
                save_video_meta(c, vid, cid, info["ctitle"], info["title"], info["duration"],
                                video_type("", info["short"], info["live"]))

        related = []
        sections = dig(data, "contents", "twoColumnWatchNextResults", "secondaryResults", "secondaryResults", "results") or []
        items = [x for s in sections for x in (dig(s, "itemSectionRenderer", "contents") or [s])]
        for x in items:
            lk = x.get("lockupViewModel")
            if (not lk or lk.get("contentType") != "LOCKUP_CONTENT_TYPE_VIDEO"
                    or not valid_vid(lk.get("contentId"))):
                continue
            md = dig(lk, "metadata", "lockupMetadataViewModel") or {}
            rows = [[dig(p, "text", "content") or "" for p in row.get("metadataParts", [])]
                    for row in dig(md, "metadata", "contentMetadataViewModel", "metadataRows") or []]
            av = dig(md, "image", "decoratedAvatarViewModel") or {}
            cid = find_key(av, "browseId") or ""
            if not CHANNEL_ID_RE.fullmatch(cid):
                cid = ""
            badge_vm = find_key(lk.get("contentImage"), "thumbnailBadgeViewModel") or {}
            badge_text = badge_vm.get("text", "")
            is_live = "LIVE" in badge_vm.get("badgeStyle", "")
            rid = lk["contentId"]
            related.append({
                "id": rid, "title": dig(md, "title", "content") or rid, "channel_id": cid,
                "ctitle": dig(rows, 0, 0) or "", "cavatar": avatars.get(cid) or dig(av, "avatar", "avatarViewModel", "image", "sources", 0, "url"),
                "subscribed": cid in avatars, "views": 0, "published": "", "description": "", "duration": None,
                "live": is_live, "badge_text": badge_text,
                "meta_text": " • ".join(p for p in (rows[1] if len(rows) > 1 else []) if p), "query": None,
                "watched": search_meta.get(rid, {}).get("watched", False)})
        try:
            cache_put(chat_cont, vid, (time.time(), chat_start(vid, data)), 500)
        except Exception:
            chat_cont.pop(vid, None)
        cache_put(watch_cache, vid, (time.time(), (info, related)), 100)
        return info, related


chat_cont = {}


class ChatUnavailable(RuntimeError):
    pass


def chat_start(vid, data=None):
    data = data if data is not None else innertube("next", vid)
    bar = dig(data, "contents", "twoColumnWatchNextResults", "conversationBar") or {}
    lr = dig(bar, "liveChatRenderer")
    if not lr:
        msg = dig(bar, "conversationBarRenderer", "availabilityMessage", "messageRenderer", "text", "runs", 0, "text")
        raise ChatUnavailable(msg or "This video has no live chat")
    if lr.get("isReplay"):
        raise ChatUnavailable("This stream has ended; chat replay isn't supported")
    tok = dig(lr, "continuations", 0, "reloadContinuationData", "continuation")
    if not tok:
        raise ChatUnavailable("Chat is disabled for this stream")
    return tok


def chat_runs(runs):
    out = []
    for r in runs or []:
        if "text" in r:
            out.append({"t": r["text"]})
        elif "emoji" in r:
            e = r.get("emoji") or {}
            url = dig(e, "image", "thumbnails", 0, "url") or ""
            out.append({"e": url if url.startswith("https://") else "", "a": (e.get("shortcuts") or [""])[0]})
    return out


CHAT_KINDS = ("liveChatTextMessageRenderer", "liveChatPaidMessageRenderer",
              "liveChatPaidStickerRenderer", "liveChatMembershipItemRenderer")


def parse_chat(actions):
    out = []
    for a in actions:
        item = dig(a, "addChatItemAction", "item")
        if not item:
            continue
        kind, r = next(iter(item.items()))
        if kind not in CHAT_KINDS:
            continue
        role = ""
        for b in r.get("authorBadges") or []:
            br = b.get("liveChatAuthorBadgeRenderer") or {}
            icon_type = dig(br, "icon", "iconType")
            if icon_type == "OWNER":
                role = "owner"
            elif icon_type == "MODERATOR" and role != "owner":
                role = "mod"
            elif br.get("customThumbnail") and not role:
                role = "member"
        runs = chat_runs(dig(r, "message", "runs") or dig(r, "headerSubtext", "runs"))
        if not runs and dig(r, "headerSubtext", "simpleText"):
            runs = [{"t": r["headerSubtext"]["simpleText"]}]
        m = {"id": r.get("id", ""), "author": dig(r, "authorName", "simpleText") or "", "role": role, "runs": runs}
        if kind in ("liveChatPaidMessageRenderer", "liveChatPaidStickerRenderer"):
            m["amount"] = dig(r, "purchaseAmountText", "simpleText") or ""
            bg = r.get("bodyBackgroundColor") or r.get("backgroundColor")
            if isinstance(bg, int):
                m["color"] = "#%06x" % (bg & 0xFFFFFF)
        elif kind == "liveChatMembershipItemRenderer":
            m["role"] = "member"
        out.append(m)
    return out


def chat_poll(vid, cont):
    if not cont:
        hit = chat_cont.pop(vid, None)
        cont = hit[1] if hit and time.time() - hit[0] < 300 else chat_start(vid)
    body = {"context": {"client": {**INNERTUBE_CLIENT, "hl": LANG or "en", "gl": REGION or "US"}}, "continuation": cont}
    req = urllib.request.Request("https://www.youtube.com/youtubei/v1/live_chat/get_live_chat?prettyPrint=false",
                                 json.dumps(body).encode(), {**yt_headers(), "Content-Type": "application/json"})
    with yt_call(lambda: urllib.request.urlopen(req, timeout=20), bg=True) as r:
        j = json.loads(r.read())
    live = dig(j, "continuationContents", "liveChatContinuation") or {}
    nxt, wait = "", 5000
    for c in live.get("continuations") or []:
        d = c.get("invalidationContinuationData") or c.get("timedContinuationData") or c.get("reloadContinuationData")
        if d and d.get("continuation"):
            nxt = d["continuation"]
            wait = int(d.get("timeoutMs") or d.get("timeout") or 5000)
            break
    msgs = parse_chat(dig(live, "actions") or [])
    if nxt:
        cache_put(chat_cont, vid, (time.time(), nxt), 500)
    ended = not nxt
    return msgs, nxt, max(1000, min(wait, 30000)), ended


def home(q):
    query = (q.get("search") or "").strip()
    try:
        page_no = max(1, int(q.get("p", "1") or 1))
    except ValueError:
        page_no = 1
    per = 60
    sql = """SELECT v.*, c.title ctitle, c.avatar cavatar FROM videos v
             LEFT JOIN channels c ON c.id=v.channel_id"""
    args, where = [], []
    if query:
        where.append("(v.title LIKE ? OR v.description LIKE ? OR c.title LIKE ?)")
        args += [f"%{query}%"] * 3
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY COALESCE(v.published,'') DESC, v.views DESC LIMIT ? OFFSET ?"
    args += [per, (page_no - 1) * per]
    with db() as c:
        rows = c.execute(sql, args).fetchall()
    if not rows and not query:
        return """<div class=empty><h2>No subscriptions yet</h2>
<div>Import an OPML file or a Google Takeout <i>subscriptions.csv</i> to get started.</div>
<button class="pill pri" onclick="imp.showModal()">Import subscriptions</button></div>"""
    if not rows:
        return f"<div class=empty><h2>Nothing matches “{esc(query)}”</h2></div>"
    out = []
    for r in rows:
        d = dict(r)
        d["subscribed"] = True
        out.append(card(d))
    body = "<div class=grid>" + "".join(out) + "</div>"
    if len(rows) == per:
        nxt = f"/?p={page_no + 1}" + (f"&search={urllib.parse.quote(query)}" if query else "")
        body += f'<div style="text-align:center;margin-top:24px"><a class="pill" href="{nxt}">Load more</a></div>'
    return body


def history_page():
    with db() as c:
        rows = c.execute("""SELECT h.id, h.title, h.channel_id, h.ctitle, h.watched_at,
                                   c.avatar cavatar
                            FROM history h LEFT JOIN channels c ON c.id=h.channel_id
                            ORDER BY h.watched_at DESC LIMIT 200""").fetchall()
    if not rows:
        return "<div class=empty><h2>No history yet</h2><div>Videos you watch appear here.</div></div>"
    out = []
    for r in rows:
        d = dict(r)
        d["published"] = ""
        d["views"] = 0
        d["meta_text"] = "Watched " + ago(time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(r["watched_at"])))
        d["history"] = True
        out.append(card(d))
    return "<div class=grid>" + "".join(out) + "</div>"


INSIGHT_RANGES = (("7", "Last 7 days", 7), ("30", "Last 30 days", 30),
                  ("90", "Last 90 days", 90), ("365", "Last year", 365))
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
TYPE_LABELS = (("regular", "Regular videos", "var(--acc)"),
               ("short", "Shorts", "var(--link)"),
               ("live", "Live streams", "#f9ab00"))
SB_LABELS = {"sponsor": "Sponsor", "selfpromo": "Self-promotion",
             "interaction": "Interaction Reminder", "intro": "Intro", "outro": "Outro",
             "music_offtopic": "Music offtopic", "poi_highlight": "POI Highlight",
             "filler": "Filler", "bumpers": "Bumpers", "exclusive": "Exclusive"}

INSIGHTS_JS = """const IT=document.createElement('div');IT.id='itip';document.body.appendChild(IT);
document.addEventListener('pointermove',e=>{const el=e.target instanceof Element?e.target.closest('[data-tip]'):null;
  if(!el){IT.classList.remove('on');return}
  IT.textContent=el.getAttribute('data-tip');IT.classList.add('on');
  IT.style.left=Math.max(6,Math.min(innerWidth-IT.offsetWidth-8,e.clientX+14))+'px';
  IT.style.top=Math.max(6,e.clientY-IT.offsetHeight-12)+'px'});
document.addEventListener('pointerleave',()=>IT.classList.remove('on'));"""


def ifmt_dur(sec):
    s = int(round(max(0, sec or 0)))
    h, m, x = s // 3600, s % 3600 // 60, s % 60
    return f"{h}h {m:02d}m" if h else f"{m}m {x:02d}s" if m else f"{x}s"


def ifmt_short_dur(sec):
    s = int(round(max(0, sec or 0)))
    h, m = s // 3600, s % 3600 // 60
    return f"{h}h" if h else f"{m}m" if m else f"{s}s"


def insight_chan(cid, ctitle, chans, cavatars):
    name = ctitle or (chans.get(cid, {}).get("title") if cid else None) or "Unknown channel"
    img = (chans.get(cid, {}).get("avatar") or cavatars.get(cid)) if cid else None
    return avatar(cid or "", name, 28, img)


def insights_data(days):
    """Derive all viewing insights from recorded playback and SponsorBlock skips."""
    now = time.time()
    today = datetime.date.today()
    start_date = today - datetime.timedelta(days=days - 1)
    start = time.mktime(start_date.timetuple())
    prev_start = time.mktime((start_date - datetime.timedelta(days=days)).timetuple())
    day_list = [start_date + datetime.timedelta(days=i) for i in range(days)]
    daily = {d.isoformat(): 0.0 for d in day_list}
    hour_day = [[0.0] * 24 for _ in range(7)]
    hour_total = [0.0] * 24
    types = {k: 0.0 for k, _, _ in TYPE_LABELS}
    chans_agg, vids = {}, {}
    with db() as c:
        rows = c.execute("SELECT * FROM playback WHERE at>=? AND at<?", (start, now + 1)).fetchall()
        prev_total = c.execute("SELECT COALESCE(SUM(played),0) FROM playback WHERE at>=? AND at<?",
                               (prev_start, start)).fetchone()[0]
        skips = c.execute("SELECT * FROM sponsor_skips WHERE at>=? AND at<?", (start, now + 1)).fetchall()
        vmeta = {r["id"]: dict(r) for r in c.execute("SELECT * FROM video_meta")}
        chans = {r["id"]: dict(r) for r in c.execute("SELECT id,title,avatar FROM channels")}
        cavatars = {r["id"]: r["url"] for r in c.execute("SELECT id,url FROM channel_avatars")}
        first_pb = dict(c.execute("SELECT cid,MIN(at) FROM playback WHERE cid!='' GROUP BY cid"))
        first_hi = dict(c.execute("SELECT channel_id,MIN(watched_at) FROM history WHERE channel_id!='' GROUP BY channel_id"))
    for r in rows:
        p = clean_num(r["played"])
        day = r["day"]
        hour = int(r["hour"] or 0) % 24
        vtype = r["vtype"] if r["vtype"] in types else "regular"
        cid = r["cid"] or ""
        vid = r["vid"]
        mv = vmeta.get(vid, {})
        sm = search_meta.get(vid) or {}
        ctitle = (mv.get("ctitle") or sm.get("ctitle")
                  or (chans.get(cid, {}).get("title") if cid else "") or "Unknown channel")
        vdur = clean_num(r["dur"]) or clean_num(mv.get("dur")) or clean_num(sm.get("duration"))
        daily[day] = daily.get(day, 0.0) + p
        try:
            wd = datetime.date.fromisoformat(day).weekday()
        except ValueError:
            wd = datetime.date.fromtimestamp(r["at"]).weekday()
        hour_day[wd][hour] += p
        hour_total[hour] += p
        types[vtype] += p
        key = cid or ("name:" + ctitle)
        ch = chans_agg.setdefault(key, {"cid": cid, "title": ctitle, "played": 0.0,
                                        "vids": set(), "days": set()})
        ch["played"] += p
        ch["vids"].add(vid)
        ch["days"].add(day)
        v = vids.setdefault(vid, {"played": 0.0, "pos": 0.0, "dur": vdur, "vtype": vtype,
                                  "cid": cid, "key": key, "title": mv.get("title") or sm.get("title") or ""})
        v["played"] += p
        v["pos"] = max(v["pos"], clean_num(r["pos"]))
        v["dur"] = v["dur"] or vdur
    active_days = {d for d, v in daily.items() if v > 0}
    streak = 0
    cur = today if today.isoformat() in active_days else today - datetime.timedelta(days=1)
    while cur.isoformat() in active_days:
        streak += 1
        cur -= datetime.timedelta(days=1)
    cats, saved = {}, 0.0
    for s in skips:
        sec = clean_num(s["skipped"])
        label = SB_LABELS.get(s["category"], (s["category"] or "Other").replace("_", " ").title())
        entry = cats.setdefault(label, [0.0, 0])
        entry[0] += sec
        entry[1] += 1
        saved += sec
    known = [v for v in vids.values() if v["dur"] > 0]
    ratios = [min(1.0, v["pos"] / v["dur"]) for v in known]
    fin_cnt = sum(1 for v in known if finished(v["pos"], v["dur"]))
    prog_cnt = sum(1 for v in known if not finished(v["pos"], v["dur"]) and v["pos"] / v["dur"] >= 0.10)
    aban_cnt = sum(1 for v in known if not finished(v["pos"], v["dur"]) and v["pos"] / v["dur"] < 0.10)
    comp_rows = []
    by_key = {}
    for v in known:
        by_key.setdefault(v["key"], []).append(v)
    for key, cv in by_key.items():
        if len(cv) >= 2:
            done = sum(1 for v in cv if finished(v["pos"], v["dur"]))
            comp_rows.append((chans_agg[key], done, len(cv), done / len(cv) * 100))
    comp_rows.sort(key=lambda x: (-x[3], -x[2]))
    disc = []
    for ch in chans_agg.values():
        cid = ch["cid"]
        if not cid:
            continue
        firsts = [t for t in (first_pb.get(cid), first_hi.get(cid)) if t]
        if not firsts:
            continue
        earliest = min(firsts)
        if earliest >= start:
            disc.append((ch, datetime.date.fromtimestamp(earliest).isoformat(), earliest))
    disc.sort(key=lambda x: x[2], reverse=True)
    periods = [("Night", "00:00–05:00", sum(hour_total[0:5])),
               ("Morning", "05:00–12:00", sum(hour_total[5:12])),
               ("Afternoon", "12:00–17:00", sum(hour_total[12:17])),
               ("Evening", "17:00–24:00", sum(hour_total[17:24]))]
    return {"rows": rows, "days": days, "day_list": day_list, "daily": daily,
            "total": sum(daily.values()), "prev_total": prev_total, "active_days": active_days,
            "streak": streak, "types": types, "hour_day": hour_day, "hour_total": hour_total,
            "periods": periods, "peak_hour": max(range(24), key=lambda h: hour_total[h]) if sum(daily.values()) else -1,
            "chans": chans_agg, "vids": vids, "avg_comp": sum(ratios) / len(ratios) * 100 if ratios else 0.0,
            "fin": fin_cnt, "prog": prog_cnt, "aban": aban_cnt, "unknown_dur": len(vids) - len(known),
            "comp_rows": comp_rows, "disc": disc, "cats": cats, "saved": saved,
            "skip_count": len(skips), "chans_meta": chans, "avatars": cavatars}


def _i_card(label, value, meta="", cls=""):
    return (f'<div class=icard><span class=k>{esc(label)}</span><span class="v {cls}">{esc(value)}</span>'
            + (f'<span class=m>{esc(meta)}</span>' if meta else "") + '</div>')


def _i_row(ch, chans, avatars, primary, secondary, rank=""):
    rank_html = f'<span class=inum>{rank}</span>' if rank else ""
    href = (f'/channel?id={urllib.parse.quote(ch["cid"])}' if ch["cid"]
            else f'/?search={urllib.parse.quote(ch["title"])}')
    return (f'<a class=irow href="{esc(href)}">{rank_html}{insight_chan(ch["cid"], ch["title"], chans, avatars)}'
            f'<div class=iname><b title="{esc(ch["title"])}">{esc(ch["title"])}</b>'
            f'<span class=sub>{esc(secondary)}</span></div>'
            f'<div class=ival>{esc(primary)}</div></a>')


def _insights_timeline(day_list, daily):
    W, H, L, T, B = 1000, 180, 52, 12, 28
    ph, pw = H - T - B, W - L - 12
    top = max(daily.values()) * 1.1 or 60
    n = len(day_list)
    step = pw / n
    bw = max(1.0, step * (0.72 if n <= 30 else 0.9))
    out = [f'<svg class=ichart viewBox="0 0 {W} {H}" role=img aria-label="Daily viewing time">']
    for f in (0, 0.5, 1):
        y = T + ph * (1 - f)
        out.append(f'<line class=gridline x1={L} y1={y:.1f} x2={W-12} y2={y:.1f}/>')
        out.append(f'<text x={L-6} y={y+4:.1f} text-anchor=end>{ifmt_short_dur(top*f)}</text>')
    for i, d in enumerate(day_list):
        v = daily.get(d.isoformat(), 0.0)
        x = L + i * step
        h = v / top * ph if v > 0 else 0
        tip = f'{fmt_date(d.isoformat())} · {ifmt_dur(v)}'
        out.append(f'<rect class=hit x={x:.1f} y={T} width={step:.1f} height={ph} data-tip="{esc(tip)}"/>')
        if v > 0:
            out.append(f'<rect class=bar x={x+(step-bw)/2:.1f} y={T+ph-h:.1f} '
                       f'width={bw:.1f} height={max(1.5,h):.1f} rx=2/>')
        else:
            out.append(f'<rect x={x+(step-bw)/2:.1f} y={T+ph-1:.1f} width={bw:.1f} height=1 '
                       'rx=.5 fill=var(--line)/>')
        show = (n <= 7) or (n <= 30 and i % 5 == 0) or (n > 30 and (i == 0 or d.day == 1 or i == n - 1))
        if show:
            lbl = d.strftime("%a %d") if n <= 7 else d.strftime("%d %b") if n <= 30 else d.strftime("%b")
            out.append(f'<text x={x+step/2:.1f} y={H-8} text-anchor=middle>{lbl}</text>')
    out.append('</svg>')
    return "".join(out)


def _insights_donut(types, total):
    C = 2 * math.pi * 16
    parts, off = [], 0.0
    for key, label, color in TYPE_LABELS:
        v = types.get(key, 0)
        if v <= 0 or total <= 0:
            continue
        seg = v / total * C
        tip = f'{label}: {ifmt_dur(v)} ({v/total*100:.1f}%)'
        parts.append(f'<circle cx=21 cy=21 r=16 fill=none stroke="{color}" stroke-width=6 '
                     f'stroke-dasharray="{seg:.2f} {C-seg:.2f}" stroke-dashoffset="{-off:.2f}" '
                     f'transform="rotate(-90 21 21)" data-tip="{esc(tip)}"/>')
        off += seg
    return ('<svg class=idonut viewBox="0 0 42 42" role=img aria-label="Content distribution">'
            '<circle cx=21 cy=21 r=16 fill=none stroke="var(--chip-h)" stroke-width=6/>'
            + "".join(parts)
            + f'<text x=21 y=22 text-anchor=middle dominant-baseline=central>{ifmt_short_dur(total)}</text></svg>')


def _insights_heatmap(hour_day, peak):
    mx = max(max(r) for r in hour_day) or 0
    out = ['<div class=hmw><div class=hmg><div></div>']
    for h in range(24):
        lbl = f"{h:02d}" if h % 2 == 0 or h == peak else ""
        cls = "hmh peak" if h == peak else "hmh"
        out.append(f'<div class={cls} title="Hour {h:02d}:00">{lbl}</div>')
    for d in range(7):
        out.append(f'<div class=hmd>{DAY_NAMES[d]}</div>')
        for h in range(24):
            v = hour_day[d][h]
            a = 0 if mx <= 0 or v <= 0 else 0.12 + 0.88 * (v / mx) ** 0.6
            tip = f'{DAY_NAMES[d]} {h:02d}:00–{(h+1)%24:02d}:00 · {ifmt_dur(v)}'
            cls = "hmc" + (" peakh" if h == peak else "")
            out.append(f'<div class={cls} data-tip="{esc(tip)}"><i style="--a:{a:.2f}"></i></div>')
    out.append('</div></div>')
    return "".join(out)


def insights_page(q):
    days = 30
    for key, _, d in INSIGHT_RANGES:
        if q.get("range") == key:
            days = d
    D = insights_data(days)
    tabs = "".join(f'<a class="chip{" on" if days == d else ""}" href="/insights?range={key}">{label}</a>'
                   for key, label, d in INSIGHT_RANGES)
    head = (f'<div class=ihead><div><h1>Insights</h1>'
            f'<div class=sub>Your actual playback activity, channels and SponsorBlock savings</div></div>'
            f'<div class=chips>{tabs}</div></div>')
    if not D["rows"]:
        return ('<div class=ins>' + head +
                '<div class="ipanel iempty" style="padding:42px 16px"><h2 style="margin-bottom:6px">'
                'No viewing activity in this period</h2>Insights are calculated from real playback as you watch '
                'videos in StreamTube. Nothing is estimated or filled in.</div></div>')
    total, prev = D["total"], D["prev_total"]
    chg = (total - prev) / prev * 100 if prev > 0 else None
    chg_cls = ("up" if chg >= 0 else "dn") if chg is not None else ""
    body = '<div class=ins>' + head + '<div class=icards>' + "".join([
        _i_card("Total viewing time", ifmt_dur(total), f"over {days} days"),
        _i_card("Viewing time change", f"{'+' if chg >= 0 else ''}{chg:.1f}%" if chg is not None else "—",
                (f"vs previous {days} days" if chg is not None else "No previous period data"), chg_cls),
        _i_card("Daily average", ifmt_dur(total / days), "per calendar day"),
        _i_card("Unique videos", str(len(D["vids"])), "distinct videos played"),
        _i_card("Active days", f"{len(D['active_days'])} / {days}", "days with playback"),
        _i_card("Current streak", f"{D['streak']} {'day' if D['streak'] == 1 else 'days'}", "consecutive days"),
        _i_card("Time saved", ifmt_dur(D["saved"]), f"{D['skip_count']} SponsorBlock skips"),
    ]) + '</div>'
    body += ('<div class=ipanel><h2>Viewing over time</h2>'
             '<div class=sub>Daily playback time · hover a day for the exact duration</div>'
             + _insights_timeline(D["day_list"], D["daily"]) + '</div>')
    chans, avatars = D["chans_meta"], D["avatars"]
    dist_rows = "".join(
        f'<div class=ilerow><span class=idot style=background:{color}></span>{esc(label)}'
        f'<b>{D["types"].get(key, 0) / 3600:.1f}h</b><span class=pct>'
        f'{D["types"].get(key, 0) / total * 100:.0f}%</span></div>'
        for key, label, color in TYPE_LABELS)
    body += '<div class=iscols>'
    body += ('<div class=ipanel><h2>Content distribution</h2>'
             '<div class=sub>Actual playback time by video type</div><div class=idist>'
             + _insights_donut(D["types"], total) + f'<div class=ilegend>{dist_rows}</div></div></div>')
    body += ('<div class=ipanel><h2>Video watching behavior</h2>'
             '<div class=sub>How you consume individual videos</div><div class=icards>'
             + _i_card("Average completion", f'{D["avg_comp"]:.0f}%', "of video duration")
             + _i_card("Videos finished", str(D["fin"]), "≥95% or final 10s")
             + _i_card("Left in progress", str(D["prog"]), "10–95% watched")
             + _i_card("Quickly abandoned", str(D["aban"]), "under 10% watched")
             + '</div><div class=ihint>Each video is counted once, using its furthest playback position.'
             + (f' {D["unknown_dur"]} video(s) without a known duration were excluded.'
                if D["unknown_dur"] else '') + '</div></div>')
    body += '</div>'
    peak = D["peak_hour"]
    peak_note = (f'Peak viewing hour: <b>{peak:02d}:00–{(peak+1)%24:02d}:00</b> '
                 f'({ifmt_dur(D["hour_total"][peak])} total)' if peak >= 0 else '')
    rhythm = ('<div class=ipanel><h2>Viewing rhythm</h2>'
              '<div class=sub>Playback intensity by day of the week and hour of the day</div>'
              + _insights_heatmap(D["hour_day"], peak)
              + (f'<div class=ihint>{peak_note}</div>' if peak_note else '')
              + '<div class=ihgrid>' + "".join(
                  _i_card(name, ifmt_dur(sec), span) for name, span, sec in D["periods"]) + '</div></div>')
    body += rhythm
    top_ch = sorted(D["chans"].values(), key=lambda c: -c["played"])[:10]
    freq_ch = sorted(D["chans"].values(), key=lambda c: (-len(c["days"]), -c["played"]))[:10]
    body += '<div class=iscols>'
    body += ('<div class=ipanel><h2>Top channels</h2>'
             '<div class=sub>Ranked by actual playback time</div>'
             + ("".join(_i_row(ch, chans, avatars, ifmt_dur(ch["played"]),
                               f'{len(ch["vids"])} video{"s" if len(ch["vids"]) != 1 else ""} watched', i)
                        for i, ch in enumerate(top_ch, 1))
                or '<div class=iempty>No channel playback recorded.</div>') + '</div>')
    body += ('<div class=ipanel><h2>Most frequently watched channels</h2>'
             '<div class=sub>Channels visited on the most distinct days</div>'
             + ("".join(_i_row(ch, chans, avatars, ifmt_dur(ch["played"]),
                               f'{len(ch["days"])} active day{"s" if len(ch["days"]) != 1 else ""}', i)
                        for i, ch in enumerate(freq_ch, 1))
                or '<div class=iempty>No channel playback recorded.</div>') + '</div>')
    body += '</div>'
    body += '<div class=iscols>'
    body += ('<div class=ipanel><h2>Channel completion rates</h2>'
             '<div class=sub>Channels with at least two watched videos</div>'
             + ("".join(_i_row(ch, chans, avatars, f"{rate:.0f}%", f"{done} of {n} completed")
                        for ch, done, n, rate in D["comp_rows"][:10])
                or '<div class=iempty>Watch at least two videos from a channel with a known duration to see '
                   'completion rates.</div>') + '</div>')
    body += ('<div class=ipanel><h2>New channel discoveries</h2>'
             '<div class=sub>First-time channels in this period</div>'
             + ("".join(_i_row(ch, chans, avatars, ifmt_dur(ch["played"]), f"First watched {fmt_date(day)}")
                        for ch, day, _ in D["disc"][:10])
                or '<div class=iempty>No first-time channels in this period.</div>') + '</div>')
    body += '</div>'
    cats = sorted(D["cats"].items(), key=lambda kv: -kv[1][0])
    mx_cat = max((v[1][0] for v in cats), default=0) or 1
    sb_bars = "".join(
        f'<div class=sbar title="{esc(name)}: {ifmt_dur(sec)} across {cnt} skip{"s" if cnt != 1 else ""}">'
        f'<span class=sl>{esc(name)}</span><span class=st><span class=sf style="width:{sec/mx_cat*100:.1f}%"></span></span>'
        f'<span class=sv>{ifmt_dur(sec)} · {cnt}</span></div>'
        for name, (sec, cnt) in cats)
    body += ('<div class=ipanel><h2>SponsorBlock statistics</h2>'
             '<div class=sub>Time saved by segments actually skipped during playback</div>'
             + (f'<div class=icards style="max-width:240px">'
                + _i_card("Total time saved", ifmt_dur(D["saved"]), f'{D["skip_count"]} skipped segments')
                + '</div>' + sb_bars if cats else
                '<div class=iempty>No SponsorBlock segments were skipped during this period.</div>')
             + '</div></div>')
    return body


def channels_page():
    with db() as c:
        rows = c.execute("SELECT id, title, avatar FROM channels ORDER BY title COLLATE NOCASE").fetchall()
    if not rows:
        return """<div class=empty><h2>No subscriptions yet</h2>
<button class="pill pri" onclick="imp.showModal()">Import subscriptions</button></div>"""
    cards = []
    for r in rows:
        cid = r["id"]
        cards.append(f"""<div class=chcard><a href="/channel?id={esc(cid)}">
{avatar(cid, r["title"], 88, r["avatar"])}<b>{esc(r["title"])}</b></a></div>""")
    return f"<div class=rows style='max-width:none'><h1>Subscriptions ({len(rows)})</h1></div>" + \
           "<div class=chgrid>" + "".join(cards) + "</div>"


LIVE_TOPICS = [("All", "live"), ("News", "news"), ("Music", "music"), ("Gaming", "gaming"),
               ("Sports", "sports"), ("Radio", "radio"), ("Nature", "nature cam"), ("Space", "space")]
TOPIC_ORDER = [name for name, _ in LIVE_TOPICS]
LOCAL_TOPICS = {
    "el": ["ελληνικά", "ενημέρωση", "ελληνική μουσική", "gaming ελληνικά", "αθλητικά",
           "ραδιόφωνο", "κάμερα live", "διάστημα"],
    "de": ["deutsch", "nachrichten", "musik", "gaming", "sport", "radio", "natur livecam", "weltraum"],
    "fr": ["français", "actualités", "musique", "gaming", "sport", "radio", "webcam nature", "espace"],
    "es": ["español", "noticias", "música", "gaming", "deportes", "radio", "cámara naturaleza", "espacio"],
    "it": ["italiano", "notizie", "musica", "gaming", "sport", "radio", "webcam natura", "spazio"],
    "pt": ["português", "notícias", "música", "games", "esportes", "rádio", "câmera natureza", "espaço"],
    "nl": ["nederlands", "nieuws", "muziek", "gaming", "sport", "radio", "natuur cam", "ruimte"],
    "tr": ["türkçe", "haberler", "müzik", "oyun", "spor", "radyo", "doğa kamerası", "uzay"],
    "pl": ["polski", "wiadomości", "muzyka", "gry", "sport", "radio", "kamera przyrody", "kosmos"],
    "ro": ["română", "știri", "muzică", "gaming", "sport", "radio", "cameră natură", "spațiu"],
    "bg": ["български", "новини", "музика", "игри", "спорт", "радио", "камера природа", "космос"],
    "sv": ["svenska", "nyheter", "musik", "gaming", "sport", "radio", "naturkamera", "rymden"],
    "da": ["dansk", "nyheder", "musik", "gaming", "sport", "radio", "naturkamera", "rummet"],
    "no": ["norsk", "nyheter", "musikk", "gaming", "sport", "radio", "naturkamera", "verdensrommet"],
    "fi": ["suomi", "uutiset", "musiikki", "pelaaminen", "urheilu", "radio", "luontokamera", "avaruus"],
    "cs": ["česky", "zprávy", "hudba", "hraní", "sport", "rádio", "přírodní kamera", "vesmír"],
    "sk": ["slovensky", "správy", "hudba", "hranie", "šport", "rádio", "prírodná kamera", "vesmír"],
    "hu": ["magyar", "hírek", "zene", "játék", "sport", "rádió", "természet kamera", "űr"],
    "ru": ["русский", "новости", "музыка", "игры", "спорт", "радио", "камера природа", "космос"],
    "uk": ["українська", "новини", "музика", "ігри", "спорт", "радіо", "камера природа", "космос"],
    "ar": ["عربي", "أخبار", "موسيقى", "ألعاب", "رياضة", "راديو", "كاميرا طبيعة", "الفضاء"],
    "he": ["עברית", "חדשות", "מוזיקה", "גיימינג", "ספורט", "רדיו", "מצלמת טבע", "חלל"],
    "hi": ["हिन्दी", "समाचार", "संगीत", "गेमिंग", "खेल", "रेडियो", "प्रकृति कैमरा", "अंतरिक्ष"],
    "id": ["indonesia", "berita", "musik", "game", "olahraga", "radio", "kamera alam", "luar angkasa"],
    "vi": ["tiếng việt", "tin tức", "âm nhạc", "game", "thể thao", "radio", "camera thiên nhiên", "vũ trụ"],
    "th": ["ไทย", "ข่าว", "เพลง", "เกม", "กีฬา", "วิทยุ", "กล้องธรรมชาติ", "อวกาศ"],
    "ja": ["日本語", "ニュース", "音楽", "ゲーム", "スポーツ", "ラジオ", "自然ライブカメラ", "宇宙"],
    "ko": ["한국어", "뉴스", "음악", "게임", "스포츠", "라디오", "자연 라이브 카메라", "우주"],
    "zh": ["中文", "新闻", "音乐", "游戏", "体育", "电台", "自然直播", "太空"],
}


def live_query(topic, worldwide):
    local = [] if worldwide else LOCAL_TOPICS.get(LANG) or []
    if local and topic in TOPIC_ORDER:
        return local[TOPIC_ORDER.index(topic)]
    return dict(LIVE_TOPICS).get(topic, "live")


def subs_live():
    if not live_now:
        with db() as c:
            has_channels = c.execute("SELECT 1 FROM channels LIMIT 1").fetchone() is not None
        if not has_channels:
            why = 'No subscriptions yet: <a href="#" onclick="imp.showModal();return false"><b>import them</b></a>.'
        elif not settings()["live_minutes"]:
            why = 'The live check is off; turn it on under <a href="/settings"><b>Settings</b></a>.'
        elif not live_checked:
            why = "Checking your channels… (the first check after a start takes a few minutes)."
        else:
            when = ago(time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(live_checked)))
            why = f"Nobody is live right now (checked {esc(when)})."
        return f"<p class=sub>{why}</p>"
    with db() as c:
        ph = ",".join("?" * len(live_now))
        rows = c.execute(f"SELECT id, title, avatar FROM channels WHERE id IN ({ph}) ORDER BY title COLLATE NOCASE",
                         list(live_now)).fetchall()
    return "<div class=chgrid>" + "".join(f"""<div class=chcard><a href="/channel?id={esc(r['id'])}&tab=streams">
{avatar(r['id'], r['title'], 88, r['avatar'])}<b>{esc(r['title'])}</b></a></div>""" for r in rows) + "</div>"


def live_page(q):
    out = "<div class=sect><h2>Live now from your subscriptions</h2></div>" + subs_live()
    topic = q.get("t", "All")
    lq = q.get("lq", "").strip()
    has_local = bool(LOCAL_TOPICS.get(LANG))
    worldwide = q.get("w") == "1" or not has_local
    query = lq or live_query(topic, worldwide)
    wq = "&w=1" if worldwide and has_local else ""
    chips = "".join(f'<a class="chip{" on" if not lq and name == topic else ""}" href="/live?t={urllib.parse.quote(name)}{wq}">'
                    f'{esc(name)}</a>' for name, _ in LIVE_TOPICS)
    scope = ""
    if has_local:
        t = urllib.parse.quote(topic)
        scope = (f'<div class=tabsw><a class="chip{"" if worldwide else " on"}" href="/live?t={t}">'
                 f'{esc(COUNTRY_NAMES.get(REGION, REGION))}</a>'
                 f'<a class="chip{" on" if worldwide else ""}" href="/live?t={t}&w=1">Worldwide</a></div>')
    out += f"""<div class=sect><h2>Live on YouTube</h2>{scope}
<form class=lsearch action=/live onsubmit="toast('Searching live streams…',15000)"><input name=lq value="{esc(lq)}" placeholder="Search live streams">
{'<input type=hidden name=w value=1>' if wq else ''}<button aria-label=Search>{icon('search')}</button></form></div>
<div class=chips>{chips}</div>"""
    try:
        rows = sorted(yt_search(query, 30, live=True), key=lambda v: -v.get("watching", 0))
    except Exception as e:
        return out + f"<div class=empty><h2>Live search failed</h2><div>{esc(e)}</div></div>"
    if not rows:
        return out + "<div class=empty><h2>No live streams found</h2></div>"
    return out + "<div class=grid>" + "".join(card(v) for v in rows) + "</div>"


def settings_page():
    s = settings()
    themes = "".join(f'<option value="{k}"{" selected" if k == s["theme"] else ""}>{k.title()}</option>' for k in THEMES)
    sponsor_opts = "".join(f'<option value="{k}"{" selected" if k == s["sponsor"] else ""}>{v}</option>' for k, v in SPONSORS.items())
    quality_opts = "".join(f'<option value="{k}"{" selected" if k == s["quality"] else ""}>{k}</option>' for k in QUALITIES)
    method_opts = "".join(f'<option value="{k}"{" selected" if k == s["method"] else ""}>{esc(v)}</option>' for k, v in METHODS.items())
    return f"""<div class=rows><h1>Settings</h1>
<form class=set method=post action=/settings>
<label>Playback method<select name=method>{method_opts}</select>
<span class=hint>With the embed, your browser connects to YouTube directly, ads may
appear, and YouTube picks the quality.</span></label>
<label>Default video quality<select name=quality>{quality_opts}</select></label>
<label class=check><input type=checkbox name=autoplay value=1{" checked" if s["autoplay"] else ""}>Autoplay next video</label>
<label class=check><input type=checkbox name=resume value=1{" checked" if s["resume"] else ""}>Resume where I left off</label>
<label>SponsorBlock<select name=sponsor>{sponsor_opts}</select></label>
<label class=check><input type=checkbox name=refresh_startup value=1{" checked" if s["refresh_startup"] else ""}>Refresh feeds on startup</label>
<label>Live status check interval (minutes)<input type=number name=live_minutes value="{s['live_minutes']}" min=0 max=1440>
<span class=hint>0 disables the per-channel live scan (fewer YouTube requests).</span></label>
<label>Theme<select name=theme>{themes}</select></label>
<label class=wide>Custom theme CSS<textarea name=custom_css placeholder=":root{{--acc:#ff0033}}" oninput="this.form.theme.value='custom'">{esc(s["custom_css"])}</textarea>
<span class=hint>Used when the theme is Custom, and kept when you pick another one.</span></label>
<div class=row><button class="pill pri">Save settings</button></div>
</form>
<form class=set method=post action=/import enctype="multipart/form-data" onsubmit="toast('Importing…',30000)">
<h2>Import from ytzero</h2>
<label>Backup file (.zip)<input type=file name=file accept=".zip" required style="height:auto;padding:8px 10px">
<span class=hint>Adds your subscriptions, history, progress, watch statistics, followed playlists and For you tags.
Existing StreamTube data is kept, and importing again adds no duplicates. Only the first ytzero profile is imported.</span></label>
<div class=row><button class="pill pri">Import backup</button></div>
</form>
<div class=note>StreamTube {VERSION} · {bundled_versions()} · Region: {esc(REGION)} · Language: {esc(LANG)}</div>
</div>"""


def stored_info(vid):
    """What is already known about a video, for when YouTube can't be asked. Empty if nothing is."""
    with db() as c:
        m = c.execute("SELECT * FROM video_meta WHERE id=?", (vid,)).fetchone()
        v = c.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
        h = c.execute("SELECT * FROM history WHERE id=?", (vid,)).fetchone()
        m, v, h, sm = dict(m or {}), dict(v or {}), dict(h or {}), search_meta.get(vid) or {}
        cid = sm.get("channel_id") or m.get("cid") or v.get("channel_id") or h.get("channel_id") or ""
        ch = dict(c.execute("SELECT title, avatar FROM channels WHERE id=?", (cid,)).fetchone() or {})
    title = sm.get("title") or m.get("title") or v.get("title") or h.get("title")
    if not title:
        return {}
    dur = sm.get("duration") or m.get("dur") or (get_progress(vid) or (0, 0))[1]
    return {**sm, "id": vid, "title": title, "channel_id": cid, "duration": dur,
            "ctitle": sm.get("ctitle") or m.get("ctitle") or ch.get("title") or h.get("ctitle") or "",
            "cavatar": sm.get("cavatar") or ch.get("avatar"), "views": sm.get("views") or v.get("views") or 0,
            "published": sm.get("published") or v.get("published") or "",
            "description": sm.get("description") or v.get("description") or "",
            "live": sm.get("live") or (m.get("vtype") == "live" and not dur),
            "short": sm.get("short") or m.get("vtype") == "short"}


def stored_related(vid, cid, n=20):
    """Unwatched videos from the subscriptions, the same channel first."""
    with db() as c:
        rows = [dict(r) for r in c.execute("""SELECT v.*, c.title ctitle, c.avatar cavatar FROM videos v
            JOIN channels c ON c.id=v.channel_id WHERE v.id!=? AND v.watched=0
            ORDER BY v.channel_id=? DESC, v.published DESC LIMIT ?""", (vid, cid or "", n))]
    return [r if r["views"] else {**r, "meta_text": ago(r["published"])} for r in rows]


def watch_page(q):
    vid = q.get("id", "")
    list_id = q.get("list", "")
    method = settings()["method"]
    if not VIDEO_ID_RE.fullmatch(vid):
        return "<div class=empty><h2>Unknown video</h2></div>", "Video", ""
    try:
        info, related = yt_watch_data(vid)
    except Exception as e:
        info, related = stored_info(vid), []
        if not info and method != "embed":
            return f"<div class=empty><h2>Couldn't load this video</h2><div>{esc(e)}</div></div>", "Video", ""
    info = info or stored_info(vid)
    related = related or stored_related(vid, info.get("channel_id"))

    streams, err, hd = {}, "", {}
    if method == "direct" and info.get("live"):
        err = "The direct relay can't play live streams."
    elif method == "ffmpeg" and not info.get("live"):
        hd = hd_streams(vid)
        if not hd:
            err = "yt-dlp found no separate video and audio for ffmpeg to join."
    elif method != "embed":
        with ThreadPoolExecutor(max_workers=1) as ex:
            no_hd = method == "direct" or info.get("live") or 0 < height_key(settings()["quality"]) <= 360
            hd_f = None if no_hd else ex.submit(hd_streams, vid)
            try:
                streams = resolve(vid)
            except Exception as e:
                err = str(e)
            hd = {k: s for k, s in hd_f.result().items() if height_key(k) > 360} if hd_f else {}
    if hd:
        streams, err = {**streams, **hd}, ""
    real = real_qualities(streams) if streams else []
    default_q = settings()["quality"]
    chosen = match_quality(default_q, real) if real else "best"
    q_opts = '<option value="auto">auto</option>' + "".join(
        f'<option value="{esc(x)}"{" data-mux=1" if x in hd else ""}'
        f'{" selected" if x == chosen and default_q != "auto" else ""}>{esc(x)}</option>' for x in real)

    pos, dur = get_progress(vid) or (0, 0)
    start = int(pos) if pos and dur and not finished(pos, dur) and settings()["resume"] else 0

    track = f"""data-id="{vid}" data-dur="{info.get('duration') or 0}"
 data-cid="{esc(info.get('channel_id') or '')}" data-ctitle="{esc(info.get('ctitle') or '')}"
 data-title="{esc(info.get('title') or '')}"
 data-type="{'live' if info.get('live') else 'short' if info.get('short') else 'regular'}\""""
    if err:
        hint = ("" if method == "auto" else f'<p>Playback method: {METHOD_NAMES[method]} only. '
                '<a href="/settings"><b>Change it in Settings</b></a></p>')
        player = f'<div class=player><div class=err>{esc(err)}{hint}</div></div>'
    elif method == "embed":
        # YouTube refuses to play an embed that sends no referrer, and the app's default policy sends none.
        player = f"""<div class=player{' vert' if info.get('short') else ''}>
<iframe id=yt src="https://www.youtube.com/embed/{vid}?enablejsapi=1&autoplay=1&playsinline=1&rel=0&start={start}" {track}
 data-mux=0 data-off=0 data-start=0 title="YouTube player" allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
 allowfullscreen referrerpolicy=strict-origin-when-cross-origin></iframe></div>"""
    else:
        mux = chosen in hd
        src = f"/media/{vid}?q={urllib.parse.quote(chosen)}" + (f"&t={start}" if mux and start else "")
        player = f"""<div class=player{' vert' if info.get('short') else ''}>
<video id=vid src="{src}" {track} data-q="{esc(chosen)}"
 data-mux="{'1' if mux else '0'}" data-off="{start if mux else 0}"
 data-auto="{'1' if default_q == 'auto' else '0'}" data-start="{0 if mux else start}"
 playsinline preload=metadata></video>
<div class=ctl><input class=seek id=seek type=range min=0 max=1000 value=0 step=1>
<div class=crow>
 <button class=cb id=cplay title="Play/pause (k)"><svg class=i-play viewBox="0 0 24 24"><path d="{ICONS['play']}"/></svg><svg class=i-pause viewBox="0 0 24 24"><path d="{ICONS['pause']}"/></svg></button>
 <button class=cb id=cmute title="Mute (m)"><svg class=i-vol viewBox="0 0 24 24"><path d="{ICONS['vol']}"/></svg><svg class=i-mute viewBox="0 0 24 24"><path d="{ICONS['mute']}"/></svg></button>
 <input class=vol id=cvol type=range min=0 max=1 step=0.01 value=1>
 <span class=ctime id=ctime></span>
 <span class=grow></span>
 <select class=csel id=q title="Quality">{q_opts}</select>
 <button class=cb id=cfs title="Fullscreen (f)"><svg viewBox="0 0 24 24"><path d="{ICONS['fs']}"/></svg></button>
</div></div></div>"""

    owner = channel_href(info) if info.get("channel_id") else "#"
    with db() as c:
        subscribed = c.execute("SELECT 1 FROM channels WHERE id=?", (info.get("channel_id") or "",)).fetchone() is not None
    who = info.get("ctitle") or ""
    face = (f'<a href="{owner}" style="display:contents">{avatar(info.get("channel_id"), who, 40, info.get("cavatar"))}</a>'
            if who else "")
    stats = " • ".join(x for x in (fmt_views(info["views"]) if info.get("views") else "", ago(info.get("published"))) if x)
    desc = (f"""<div class=desc onclick="this.classList.toggle('open')">
<b>{esc(fmt_date(info.get('published')))}</b>
<div class=dtext>{linkify(info.get('description'))}</div>
<div class=more>Show more</div></div>""" if info.get("description") or info.get("published") else "")
    body = f"""<div class=watch><div class=primary>
{player}
<h1 class="vt">{esc(info.get('title', ''))}</h1>
<div class=owner>
{face}
<div class=who><b>{esc(who)}</b>
<div class=sub>{stats}</div></div>
<div class=actions>
{sub_button(info.get('channel_id'), info.get('ctitle'), info.get('cavatar'), subscribed)}
<a class=pill href="https://www.youtube.com/watch?v={vid}" target=_blank rel=noopener>{icon('ext')} YouTube</a>
</div></div>
{desc}
</div>"""

    pl_html = ""
    if list_id and PLAYLIST_ID_RE.fullmatch(list_id):
        try:
            pl = yt_playlist(list_id)
        except Exception:
            pl = None
        if pl and pl["videos"]:
            vids = pl["videos"]
            seed = q.get("shuffle", "") if q.get("shuffle", "").isdigit() else ""
            order = shuffled_order(len(vids), seed)
            idx = next((i for i, v in enumerate(vids) if v["id"] == vid), None)
            pos = order.index(idx) if idx is not None else -1
            nxt = order[pos + 1] if pos + 1 < len(order) else None
            extra = f"&shuffle={seed}" if seed else ""
            rows = "".join(plrow(vids[i], n + 1, list_id, current=(i == idx), nextup=(i == nxt), extra=extra)
                           for n, i in enumerate(order))
            here = (f"{pos + 1}/{len(vids)}" if pos >= 0 else f"{len(vids)} videos") + (" · shuffled" if seed else "")
            pl_html = f"""<div class=plpanel><div class=plhead>
<a href="/playlist?list={list_id}" style="flex:1;min-width:0;display:flex;flex-direction:column;gap:2px">
<b>{esc(pl['title'])}</b><span class=sub>{esc(pl['ctitle'])} • {here}</span></a>
</div><div class=plitems>{rows}</div></div>"""

    rel = "".join(compact(v) for v in related[:20]) or "<div class=note>No recommendations.</div>"
    autoplay = "<label><input type=checkbox id=ap> Autoplay</label>"
    tabs = chat_pane = ""
    head = f"<div class=nexthead><span>Up next</span>{autoplay}</div>"
    if info.get("live"):
        head = ""
        tabs = ('<div class=nexthead><div class=tabsw><a class="chip on" href="#" onclick="pane(0);return false">Up next</a>'
                '<a class=chip href="#" onclick="pane(1);return false">Chat</a></div>' + autoplay + '</div>')
        chat_pane = (f'<div class=pane hidden><div class=chat id=chat data-id="{vid}"><div class=chathead><b>Live chat</b>'
                     f'<span class=sub id=chatstat></span></div><div class=chatlog id=chatlog></div></div></div>')
    secondary = f"""<div class=secondary>
{tabs}
<div class=pane>{pl_html}
{head}
{rel}</div>
{chat_pane}
</div>"""
    return body + secondary + "</div>", info.get("title", "Video"), "watch"


def safe_back(back):
    back = back or ""
    ok = back.startswith("/") and not back.startswith("//") and "\\" not in back and "\r" not in back and "\n" not in back
    return back if ok else "/playlists"


def avatar_bytes(cid):
    with db() as c:
        row = c.execute("SELECT avatar FROM channels WHERE id=?", (cid,)).fetchone()
        url = row["avatar"] if row and row["avatar"] else ""
        if not url:
            row = c.execute("SELECT url FROM channel_avatars WHERE id=?", (cid,)).fetchone()
            url = row["url"] if row else ""
    if not url:
        try:
            url = any_avatar(cid) or ""
        except YtBlocked:
            return None
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers=yt_headers())
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read(), r.headers.get("Content-Type", "image/jpeg")
    except Exception:
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "StreamTube/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def reply(self, code, body=b"", ctype="text/html; charset=utf-8", headers=None, cache=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if code != 204:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        if cache:
            self.send_header("Cache-Control", cache)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body and code != 204:
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass

    def redirect(self, where, msg=""):
        if msg:
            where += ("&" if "?" in where else "?") + "msg=" + urllib.parse.quote(msg)
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def check_csrf(self):
        origin = self.headers.get("Origin")
        site = self.headers.get("Sec-Fetch-Site")
        good_origin = bool(origin) and urllib.parse.urlparse(origin).netloc == self.headers.get("Host", "")
        if (origin and not good_origin) or site == "cross-site" or (not good_origin and site not in ("same-origin", "same-site")):
            self.reply(403, b"cross-origin POST refused", "text/plain")
            return False
        return True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self.path.startswith("/hdsrc/"):
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                return self.reply(403, b"local only", "text/plain")
            return self.hd_source(self.path[len("/hdsrc/"):])
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = u.path

        asset = pwa_asset(path)
        if asset:
            ctype, body = asset
            cache = "no-cache" if path in ("/sw.js", "/manifest.webmanifest", "/offline") else "max-age=604800"
            return self.reply(200, body, ctype, cache=cache)

        if path.startswith("/avatar/"):
            cid = path[len("/avatar/"):]
            if not CHANNEL_ID_RE.fullmatch(cid):
                return self.reply(404, b"not found", "text/plain")
            got = avatar_bytes(cid)
            if not got:
                return self.reply(404, b"no avatar", "text/plain", cache="max-age=60")
            data, ctype = got
            return self.reply(200, data, ctype, cache="max-age=86400")

        if path.startswith("/media/") or path == "/seek":
            vid = path[len("/media/"):] if path != "/seek" else q.get("id", "")
            if not VIDEO_ID_RE.fullmatch(vid):
                return self.reply(400, b"bad id", "text/plain")
            try:
                t = max(0.0, float(q.get("t") or 0))
            except ValueError:
                t = 0.0
            if path == "/seek":
                if not media_sem.acquire(blocking=False):
                    return self.reply(503, b"Too many streams at once; close another video tab", "text/plain")
                try:
                    return self.seek_info(vid, q.get("q", ""), t)
                finally:
                    media_sem.release()
            return self.media(vid, q.get("q", "auto"), t)

        try:
            if path == "/":
                target = youtube_link(q.get("search") or "")
                if target:
                    return self.redirect(target)
                if q.get("search"):
                    body, active = search_page(q), "home"
                else:
                    auto_refresh()
                    body, active = home(q), "home"
                return self.render(body, q, active=active, search=q.get("search", ""))
            if path == "/foryou":
                return self.render(foryou_page(), q, active="foryou")
            if path == "/live":
                return self.render(live_page(q), q, active="live", title="Live - StreamTube")
            if path == "/channels":
                return self.render(channels_page(), q, active="channels", kind="rows")
            if path == "/history":
                return self.render(history_page(), q, active="history")
            if path == "/insights":
                return self.render(insights_page(q), q, active="insights", title="Insights - StreamTube")
            if path == "/settings":
                return self.render(settings_page(), q, active="settings", kind="rows")
            if path == "/playlists":
                return self.render(followed_page(), q, active="playlists")
            if path == "/playlist":
                body, title = playlist_page(q.get("list", ""))
                return self.render(body, q, active="pl:" + q.get("list", ""), title=title, kind="playlist")
            if path == "/channel":
                ref = q.get("id", "")
                body, title = channel_page(ref, q.get("tab", "videos"), q.get("sort", "latest"))
                active = "ch:" + ref if ref.startswith("UC") else ""
                return self.render(body, q, active=active, title=title, kind="channel")
            if path == "/watch":
                if q.get("shuffle") == "new" and PLAYLIST_ID_RE.fullmatch(q.get("list", "")):
                    vids = yt_playlist(q["list"])["videos"]
                    if vids:
                        seed = str(random.randrange(1, 10**9))
                        first = vids[shuffled_order(len(vids), seed)[0]]["id"]
                        return self.redirect(f"/watch?id={first}&list={q['list']}&shuffle={seed}")
                body, title, kind = watch_page(q)
                return self.render(body, q, title=title, kind=kind)
            self.reply(404, page("<div class=empty><h2>Not found</h2></div>", active=""),
                       "text/html; charset=utf-8")
        except YtBlocked:
            self.reply(200, page(f'<div class=empty><h2>YouTube is rate-limiting this IP</h2>'
                                 f'<div>Retrying in about {yt_cooldown()}.</div></div>'),
                       "text/html; charset=utf-8")
        except Exception as e:
            traceback.print_exc()
            self.reply(500, page(f"<div class=empty><h2>Something went wrong</h2><div>{esc(e)}</div></div>"),
                       "text/html; charset=utf-8")

    def render(self, body, q, active="", title="StreamTube", search="", kind=""):
        doc = page(body, flash=q.get("msg", ""), active=active, title=title, search=search, kind=kind)
        self.reply(200, doc, "text/html; charset=utf-8", cache="no-cache")

    def do_POST(self):
        if not self.check_csrf():
            return
        u = urllib.parse.urlparse(self.path)
        path = u.path
        n = int(self.headers.get("Content-Length") or 0)
        if n > 64 * 1024 * 1024:
            return self.reply(413, b"too large", "text/plain")
        raw = self.rfile.read(n) if n else b""
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() == "multipart/form-data":
            return self.post_import(raw)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode("utf-8", "replace")).items()}
        try:
            if path == "/refresh":
                if yt_blocked():
                    msg = f"YouTube is rate-limiting this IP. Try again in {yt_cooldown()}."
                else:
                    msg = "Refreshing feeds in the background…" if start_refresh() else "Feeds are already refreshing…"
                return self.reply(200, msg, "text/plain; charset=utf-8")
            if path in ("/subscribe", "/unsubscribe"):
                cid = q.get("id", "")
                if not CHANNEL_ID_RE.fullmatch(cid):
                    return self.reply(400, b"bad channel id", "text/plain")
                if path == "/subscribe":
                    import_entries([(SUBS, cid, q.get("title") or cid)])
                    if q.get("avatar"):
                        with db_lock, db() as c:
                            c.execute("UPDATE channels SET avatar=? WHERE id=?", (q["avatar"], cid))
                    start_refresh([cid])
                    return self.redirect(f"/channel?id={cid}", "Subscribed")
                with db_lock, db() as c:
                    c.execute("DELETE FROM channels WHERE id=?", (cid,))
                    c.execute("DELETE FROM collections WHERE channel_id=?", (cid,))
                    c.execute("DELETE FROM videos WHERE channel_id=?", (cid,))
                live_now.discard(cid)
                return self.redirect(f"/channel?id={cid}", "Unsubscribed")
            if path == "/history/remove":
                vid = q.get("id", "")
                with db_lock, db() as c:
                    c.execute("DELETE FROM history WHERE id=?", (vid,))
                    c.execute("DELETE FROM progress WHERE id=?", (vid,))
                    c.execute("DELETE FROM video_meta WHERE id=?", (vid,))
                    c.execute("DELETE FROM playback WHERE vid=?", (vid,))
                    c.execute("DELETE FROM sponsor_skips WHERE vid=?", (vid,))
                    c.execute("UPDATE videos SET watched=0 WHERE id=?", (vid,))
                return self.redirect("/history", "Removed")
            if path in ("/playlist/follow", "/playlist/unfollow"):
                pid = q.get("id", "")
                if not PLAYLIST_ID_RE.fullmatch(pid):
                    return self.reply(400, b"bad playlist id", "text/plain")
                with db_lock, db() as c:
                    if path.endswith("/follow"):
                        c.execute("INSERT OR REPLACE INTO followed_playlists VALUES(?,?,?,?,?,?)",
                                  (pid, q.get("title", ""), q.get("ctitle", ""),
                                   q.get("channel_id", ""), q.get("thumb", ""), time.time()))
                    else:
                        c.execute("DELETE FROM followed_playlists WHERE id=?", (pid,))
                return self.redirect(safe_back(q.get("back")),
                                     "Following playlist" if path.endswith("/follow") else "Unfollowed")
            if path == "/foryou":
                tags = foryou_tags()
                if q.get("add"):
                    tags = parse_tags(", ".join(tags + [q["add"]]))
                elif q.get("remove"):
                    tags = [t for t in tags if t.lower() != q["remove"].lower()]
                save_foryou(tags)
                return self.redirect("/foryou")
            if path == "/progress":
                vid = q.get("id", "")
                if VIDEO_ID_RE.fullmatch(vid):
                    pos, dur = clean_num(q.get("pos", 0)), clean_num(q.get("dur", 0))
                    if dur > 0:
                        pos = min(pos, dur)
                    sid, seq = q.get("sid", "")[:64], clean_num(q.get("seq"), 1e9)
                    played = clean_num(q.get("played"), 3600)
                    cid, ctitle, title = q.get("cid", "")[:128], q.get("ctitle", "")[:200], q.get("title", "")[:300]
                    vtype = q.get("type", "")[:16]
                    with db_lock, db() as c:
                        if dur > 0:
                            c.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?)", (vid, pos, dur, time.time()))
                        if played > 0 and sid:
                            record_playback(c, vid, sid, seq, played, pos, dur, vtype, cid, ctitle, title)
                        if pos > 0 or played > 0:
                            meta_v = search_meta.get(vid) or {}
                            hm = c.execute("SELECT cid,ctitle,title FROM video_meta WHERE id=?", (vid,)).fetchone()
                            c.execute("INSERT OR REPLACE INTO history VALUES(?,?,?,?,?)",
                                      (vid, title or (hm["title"] if hm else "") or meta_v.get("title", ""),
                                       cid or (hm["cid"] if hm else "") or meta_v.get("channel_id", ""),
                                       ctitle or (hm["ctitle"] if hm else "") or meta_v.get("ctitle", ""),
                                       time.time()))
                        if finished(pos, dur):
                            c.execute("UPDATE videos SET watched=1 WHERE id=?", (vid,))
                return self.reply(204)
            if path == "/sponsorblock":
                vid = q.get("id", "")
                sid = q.get("sid", "")[:64]
                if VIDEO_ID_RE.fullmatch(vid) and sid and settings()["sponsor"] != "off":
                    with db_lock, db() as c:
                        record_skip(c, vid, sid, clean_num(q.get("seq"), 1e9), q.get("category", ""),
                                    clean_num(q.get("skipped"), 3600),
                                    clean_num(q.get("start"), 3600), clean_num(q.get("end"), 3600))
                return self.reply(204)
            if path == "/chat":
                vid = q.get("id", "")
                if not VIDEO_ID_RE.fullmatch(vid):
                    return self.reply(200, b'{"error":"bad id","fatal":true}', "application/json")
                try:
                    msgs, nxt, wait, ended = chat_poll(vid, q.get("c", ""))
                    payload = {"messages": msgs, "next": nxt or "", "wait": wait, "ended": ended}
                except ChatUnavailable as e:
                    payload = {"error": str(e), "fatal": True}
                except Exception as e:
                    payload = {"error": str(e), "fatal": False, "blocked": yt_blocked()}
                return self.reply(200, json.dumps(payload), "application/json")
            if path == "/autoplay":
                save_settings({"autoplay": q.get("on") == "1"})
                return self.reply(204)
            if path == "/settings":
                try:
                    live_minutes = max(0, int(q.get("live_minutes") or CFG["live_minutes"]))
                except ValueError:
                    live_minutes = CFG["live_minutes"]
                new = {
                    "method": q.get("method", CFG["method"]),
                    "quality": q.get("quality", CFG["quality"]),
                    "autoplay": "autoplay" in q, "resume": "resume" in q,
                    "sponsor": q.get("sponsor", CFG["sponsor"]),
                    "live_minutes": live_minutes,
                    "refresh_startup": "refresh_startup" in q,
                    "theme": q.get("theme", CFG["theme"]),
                    "custom_css": q.get("custom_css", ""),  # an emptied box is not sent on by parse_qs
                }
                if new["quality"] not in QUALITIES:
                    new["quality"] = "auto"
                if new["method"] not in METHODS:
                    new["method"] = "auto"
                if new["theme"] not in THEMES:
                    new["theme"] = "auto"
                if new["sponsor"] not in SPONSORS:
                    new["sponsor"] = "sponsor"
                save_settings(new)
                return self.redirect("/settings", "Settings saved")
            self.reply(404, b"not found", "text/plain")
        except Exception as e:
            traceback.print_exc()
            self.reply(500, page(f"<div class=empty><h2>Error</h2><div>{esc(e)}</div></div>"))

    def post_import(self, raw):
        back = "/channels"
        try:
            msg = BytesParser(policy=email_policy).parsebytes(
                b"Content-Type: " + self.headers.get("Content-Type", "").encode() + b"\r\n\r\n" + raw)
            for part in msg.iter_parts():
                fn = (part.get_filename() or "").lower()
                data = part.get_payload(decode=True)
                if not data:
                    continue
                if fn.endswith(".zip"):
                    back = "/settings"
                    cids, n = import_ytzero(data)
                    start_refresh(cids)
                    return self.redirect(back, "Imported from ytzero: " + ", ".join(f"{v} {k}" for k, v in n.items()))
                if fn.endswith((".opml", ".xml")):
                    entries = parse_opml(data, SUBS)
                elif fn.endswith(".csv"):
                    entries = parse_takeout_csv(data, SUBS)
                else:
                    continue
                import_entries(entries)
                start_refresh(list({cid for _, cid, _ in entries}))
                return self.redirect("/channels", f"Imported {len(entries)} subscriptions; fetching their videos")
            return self.redirect("/channels", "No recognised file in upload")
        except Exception as e:
            return self.redirect(back, f"Import failed: {e}")

    def media(self, vid, quality, t=0.0):
        if not media_sem.acquire(blocking=False):
            return self.reply(503, b"Too many streams at once; close another video tab", "text/plain")
        try:
            return self._media(vid, quality, t)
        finally:
            media_sem.release()

    def _media(self, vid, quality, t=0.0):
        method = settings()["method"]
        live = (search_meta.get(vid) or {}).get("live")  # live has no separate HD tracks and no direct file
        if not live and method != "direct" and (height_key(quality) > 360 or method == "ffmpeg"):
            s = hd_streams(vid).get(quality)
            if s:
                return self.mux(s, t)
        try:
            streams = resolve(vid)
        except Exception as e:
            return self.reply(502, f"Couldn't resolve stream: {e}".encode(), "text/plain")
        real = real_qualities(streams)
        want = settings()["quality"] if quality == "auto" else quality
        chosen = match_quality(want, real)
        s = streams.get(chosen) or streams.get("best")
        if not s or not s.get("url"):
            for v in streams.values():
                if isinstance(v, dict) and v.get("url"):
                    s = v
                    break
        if not s or not s.get("url"):
            return self.reply(404, b"No playable stream", "text/plain")
        url, stype = s["url"], s.get("type", "http")
        if not live and (stype != "http" or ".m3u8" in url):
            try:
                alt = ytdlp_resolve(vid)
                alt_real = real_qualities(alt)
                if alt_real:
                    s2 = alt.get(match_quality(chosen, alt_real)) or alt.get("best")
                    if s2 and s2.get("url") and s2.get("type") == "http":
                        s, url, stype = s2, s2["url"], "http"
            except Exception:
                pass
        if stype != "http" or ".m3u8" in url:
            if method == "direct":
                return self.reply(404, b"No stream for the direct relay", "text/plain")
            return self.remux(s)
        if method == "ffmpeg":
            return self.reply(404, b"No stream for ffmpeg", "text/plain")

        if self.command == "HEAD":
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            return

        hdrs = {**yt_headers(), **(s.get("headers") or {})}
        rng = self.headers.get("Range")
        if rng:
            hdrs["Range"] = rng
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=hdrs), timeout=30)
        except urllib.error.HTTPError as e:
            return self.reply(e.code, str(e).encode(), "text/plain")
        except Exception as e:
            return self.reply(502, str(e).encode(), "text/plain")
        try:
            self.send_response(getattr(r, "status", 200))
            for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag"):
                v = r.headers.get(h)
                if v:
                    self.send_header(h, v)
            if not r.headers.get("Accept-Ranges"):
                self.send_header("Accept-Ranges", "bytes")
            if not r.headers.get("Content-Length"):
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            while True:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except ConnectionError:
            pass
        finally:
            r.close()

    def remux(self, s):
        # play the address we already have: looking the video up again risks YouTube's bot check
        agent = (s.get("headers") or {}).get("User-Agent", UA)
        sl = subprocess.Popen([*tool("streamlink"), "--http-header", f"User-Agent={agent}", "--stdout",
                               "hls://" + s["url"], "best"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        # ffmpeg reads probesize bytes before it writes anything; its default 5 MB is over a minute of live video
        ff = subprocess.Popen([*tool("ffmpeg"), "-loglevel", "error", "-probesize", "250000", "-i", "pipe:0",
                               "-c", "copy", "-bsf:a", "aac_adtstoasc",
                               "-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof+delay_moov", "pipe:1"],
                              stdin=sl.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        sl.stdout.close()
        self.pipe_mp4(ff, sl)

    def mux(self, s, t):
        tokens = [secrets.token_urlsafe(24) for _ in range(2)]
        try:
            for tok, url in zip(tokens, (s["url"], s["audio"])):
                hd_src[tok] = (url, s.get("headers") or {"User-Agent": UA})
            urls = [f"http://{LOCAL}:{PORT}/hdsrc/{tok}" for tok in tokens]
            src, audio, shift = ["-i", urls[0], "-i", urls[1]], ["-c:a", "copy"], []
            if t:
                k = landing_cache.get((s["url"], round(t, 3))) or seek_landing(urls[0], t)
                src = ["-ss", f"{t:.3f}", "-i", urls[0], "-ss", f"{k:.3f}", "-i", urls[1]]
                audio = ["-c:a", "aac", "-b:a", "160k"]
                shift = ["-copyts", "-output_ts_offset", f"-{k:.3f}"]
            ff = subprocess.Popen([*tool("ffmpeg"), "-loglevel", "error", *shift[:1], *src, *shift[1:],
                                   "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", *audio,
                                   "-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "pipe:1"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.pipe_mp4(ff)
        finally:
            for tok in tokens:
                hd_src.pop(tok, None)

    def hd_source(self, tok):
        src = hd_src.get(tok)
        if not src:
            return self.reply(404, b"unknown or finished stream", "text/plain")
        url, headers = src
        m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        pos, end, total, sent_head = int(m.group(1)) if m else 0, None, None, False
        try:
            skip = 0
            while total is None or pos <= end:
                hi = pos + HD_CHUNK - 1 if end is None else min(pos + HD_CHUNK - 1, end)
                with urllib.request.urlopen(urllib.request.Request(url, headers={**headers, "Range": f"bytes={pos}-{hi}"}),
                                            timeout=30) as r:
                    if total is None:
                        cr = r.headers.get("Content-Range")
                        total = int(cr.rsplit("/", 1)[1]) if cr else int(r.headers.get("Content-Length") or 0)
                        skip = 0 if cr else (pos if m else 0)  # upstream ignored Range: its body starts at 0
                        end = min(int(m.group(2)), total - 1) if m and m.group(2) else total - 1
                        self.send_response(206 if m else 200)
                        self.send_header("Content-Type", r.headers.get("Content-Type", "application/octet-stream"))
                        self.send_header("Content-Length", str(max(0, end - pos + 1)))
                        self.send_header("Accept-Ranges", "bytes")
                        if m:
                            self.send_header("Content-Range", f"bytes {pos}-{end}/{total}")
                        self.end_headers()
                        sent_head = True
                    while chunk := r.read(256 * 1024):
                        if skip:
                            take = min(skip, len(chunk))
                            chunk, skip = chunk[take:], skip - take
                        if not chunk:
                            continue
                        if total is not None:
                            chunk = chunk[:max(0, total - pos)]
                            if not chunk:
                                break
                        self.wfile.write(chunk)
                        pos += len(chunk)
        except ConnectionError:
            pass
        except Exception as e:
            if not sent_head:
                return self.reply(502, str(e).encode(), "text/plain")
            self.close_connection = True

    def seek_info(self, vid, quality, t):
        s = hd_streams(vid).get(quality) if VIDEO_ID_RE.fullmatch(vid) else None
        k = t
        if s and t:
            key = (s["url"], round(t, 3))
            if key not in landing_cache:
                tok = secrets.token_urlsafe(24)
                hd_src[tok] = (s["url"], s.get("headers") or {"User-Agent": UA})
                try:
                    cache_put(landing_cache, key, seek_landing(f"http://{LOCAL}:{PORT}/hdsrc/{tok}", t), 500)
                finally:
                    hd_src.pop(tok, None)
            k = landing_cache[key]
        return self.reply(200, json.dumps({"k": k}), "application/json")

    def pipe_mp4(self, ff, *others):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        try:
            while chunk := ff.stdout.read1(64 * 1024):
                self.wfile.write(chunk)
        except ConnectionError:
            pass
        finally:
            for p in (ff, *others):
                if p:
                    p.kill()
                    p.wait()


def main():
    global PORT, DB_PATH, LOCAL
    import argparse
    ap = argparse.ArgumentParser(description="StreamTube: a YouTube front end that plays through streamlink.")
    ap.add_argument("--port", type=int, default=PORT, help="HTTP port (default %(default)s, or $STREAMTUBE_PORT)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on (default %(default)s); use 0.0.0.0 for other devices on your network")
    ap.add_argument("--db", default=DB_PATH, help="SQLite database file (default %(default)s)")
    args = ap.parse_args()
    PORT, DB_PATH = args.port, args.db
    init_db()
    load_yt_state()
    load_settings()
    if AUTO_REGION:
        apply_region()
    else:
        detect_region()
    try:
        srv = ThreadingHTTPServer((args.host, PORT), Handler)
        LOCAL = "127.0.0.1" if args.host in ("0.0.0.0", "localhost") else "[::1]" if args.host == "::" else args.host
    except OSError as e:
        sys.exit(f"Can't listen on {args.host}:{PORT}: {e}\nAnother StreamTube is probably running; or use --port.")
    print(f"StreamTube on http://{args.host}:{PORT}  (db: {DB_PATH})", file=sys.stderr)
    threading.Thread(target=refresh_loop, daemon=True).start()
    threading.Thread(target=live_loop, daemon=True).start()
    if settings()["refresh_startup"] and not yt_blocked():
        start_refresh()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if sys.argv[1:2] == ["--run-tool"]:
        name = sys.argv[2]
        sys.argv = [name, *sys.argv[3:]]
        if name == "yt-dlp":
            import yt_dlp
            sys.exit(yt_dlp.main())
        from streamlink_cli.main import main as streamlink_main
        sys.exit(streamlink_main())
    main()
