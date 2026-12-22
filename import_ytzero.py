"""Import a ytzero portable backup into a NEW StreamTube database.

usage: python3 import_ytzero.py <backup_dir> <new.db> [timezone]
"""
import datetime
import json
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

import app

backup, out = sys.argv[1], sys.argv[2]
TZ = ZoneInfo(sys.argv[3] if len(sys.argv) > 3 else "Europe/Athens")
UTC = datetime.timezone.utc
if os.path.exists(out):
    sys.exit(f"{out} already exists; refusing to overwrite")


def jl(*parts):
    path = os.path.join(backup, *parts)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def utc_ts(s):  # "2026-09-11 07:57:07" (SQLite UTC)
    return datetime.datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp() if s else 0.0


def local_ts(day, hour):
    return datetime.datetime.fromisoformat(day).replace(hour=int(hour), tzinfo=TZ).timestamp()


def dur_secs(s):  # "2:35" / "1:02:03"
    try:
        n = 0
        for p in str(s or "").split(":"):
            n = n * 60 + int(p)
        return float(n)
    except ValueError:
        return 0.0


def avatar(url):
    return re.sub(r"=s\d+", "=s176", url) if url else None


profile = json.load(open(os.path.join(backup, "profiles", "index.json"), encoding="utf-8"))[0]["id"]
P = ("profiles", profile)

chans = {c["channel_id"]: c for c in jl("instance", "channels.jsonl")}
refs = {v["video_id"]: v for v in jl("library", "referenced-videos.jsonl")}
state = {v["video_id"]: v for v in jl(*P, "video-state.jsonl")}
subs = [s for s in jl(*P, "subscriptions.jsonl") if s.get("followed")]
events = jl(*P, "analytics", "events.jsonl")
now = time.time()


def ctitle(cid):
    c = chans.get(cid) or {}
    return c.get("custom_title") or c.get("title") or ""


def vdur(vid):
    st = state.get(vid) or {}
    return float(st.get("watch_duration") or 0) or dur_secs((refs.get(vid) or {}).get("duration"))


def vtype(vid):
    r = refs.get(vid) or {}
    return "live" if r.get("live_status") not in (None, "", "none") else "regular"


app.DB_PATH = out
app.init_db()
n = {}
with app.db() as c:
    # channels + Subscriptions collection
    sub_ids = set()
    for s in subs:
        cid = s["channel_id"]
        sub_ids.add(cid)
        c.execute("INSERT OR IGNORE INTO channels(id,title,avatar) VALUES(?,?,?)",
                  (cid, ctitle(cid) or cid, avatar((chans.get(cid) or {}).get("thumbnail"))))
        c.execute("INSERT OR IGNORE INTO collections VALUES(?,?)", (app.SUBS, cid))
    n["channels"] = len(sub_ids)

    # avatars for every other known channel (history/stats pages)
    rows = [(cid, avatar(ch.get("thumbnail")), now) for cid, ch in chans.items()
            if cid not in sub_ids and ch.get("thumbnail")]
    c.executemany("INSERT OR REPLACE INTO channel_avatars VALUES(?,?,?)", rows)
    n["channel_avatars"] = len(rows)

    # tags -> collections
    k = 0
    for t in jl(*P, "tags.jsonl"):
        for cid in t.get("channels") or []:
            c.execute("INSERT OR IGNORE INTO collections VALUES(?,?)", (t["name"], cid))
            k += 1
    n["tag collections"] = k

    # video_meta
    for vid, r in refs.items():
        c.execute("INSERT OR REPLACE INTO video_meta VALUES(?,?,?,?,?,?,?)",
                  (vid, r.get("channel_id") or "", ctitle(r.get("channel_id")), r.get("title") or "",
                   vdur(vid), vtype(vid), now))
    n["video_meta"] = len(refs)

    # history: latest watch per video
    last = {}
    for h in jl(*P, "history.jsonl"):
        last[h["video_id"]] = max(last.get(h["video_id"], 0.0), utc_ts(h["watched_at"]))
    for vid, ts in last.items():
        r = refs.get(vid) or {}
        c.execute("INSERT OR REPLACE INTO history VALUES(?,?,?,?,?)",
                  (vid, r.get("title") or "", r.get("channel_id") or "", ctitle(r.get("channel_id")), ts))
    n["history"] = len(last)

    # progress
    k = 0
    for vid, st in state.items():
        pos, dur = st.get("watch_position"), vdur(vid)
        if pos is not None and dur > 0:
            c.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?)", (vid, float(pos), dur, last.get(vid) or now))
            k += 1
    n["progress"] = k

    # watched videos of subscribed channels -> videos table (feed "watched" marks)
    k = 0
    for vid, st in state.items():
        r = refs.get(vid)
        if st.get("watched") and r and r.get("channel_id") in sub_ids:
            pub = r.get("published_at") or ""
            try:
                pub = datetime.datetime.fromisoformat(pub).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S+00:00")
            except ValueError:
                pass
            c.execute("""INSERT INTO videos(id,channel_id,title,published,views,description,watched)
                         VALUES(?,?,?,?,0,?,1) ON CONFLICT(id) DO UPDATE SET watched=1""",
                      (vid, r["channel_id"], r.get("title") or vid, pub, r.get("description") or ""))
            k += 1
    n["videos (watched)"] = k

    # playback (watch-time events, already bucketed by local day/hour)
    k = 0
    for i, e in enumerate(events):
        if e.get("type") != "watch-time" or not e.get("seconds"):
            continue
        vid = e["video_id"]
        st = state.get(vid) or {}
        cid = (refs.get(vid) or {}).get("channel_id") or ""
        c.execute("INSERT INTO playback(vid,sid,seq,played,pos,dur,vtype,cid,day,hour,at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (vid, "ytzero-import", i, min(float(e["seconds"]), 3600.0), float(st.get("watch_position") or 0),
                   vdur(vid), vtype(vid), cid if app.CHANNEL_ID_RE.fullmatch(cid) else "",
                   e["day"], int(e["hour"]), local_ts(e["day"], e["hour"])))
        k += 1
    n["playback"] = k

    # sponsor skips
    k = 0
    for i, e in enumerate(events):
        if e.get("type") != "sponsorblock" or not e.get("skipped_seconds"):
            continue
        cat = re.sub(r"[^a-z_]", "", (e.get("category") or "").lower())[:32]
        if cat:
            c.execute("INSERT INTO sponsor_skips(vid,sid,seq,category,skipped,start,end,at) VALUES(?,?,?,?,?,0,0,?)",
                      (e["video_id"], "ytzero-import", i, cat, float(e["skipped_seconds"]), utc_ts(e.get("created_at"))))
            k += 1
    n["sponsor_skips"] = k

    # followed playlists
    k = 0
    for p in jl(*P, "followed-playlists.jsonl"):
        c.execute("INSERT OR REPLACE INTO followed_playlists VALUES(?,?,?,?,?,?)",
                  (p["playlist_id"], p.get("title") or "", ctitle(p.get("channel_id")), p.get("channel_id") or "",
                   p.get("thumbnail") or "", utc_ts(p.get("followed_at"))))
        k += 1
    n["followed_playlists"] = k

    # For You tags from discovery keywords
    try:
        s = json.load(open(os.path.join(backup, *P, "settings.json"), encoding="utf-8"))
        kw = s["plugins"]["discovery"]["payload"]["settings"]["user_keywords"]
        tags = app.parse_tags(kw)
        if tags:
            c.execute("INSERT OR REPLACE INTO app_state VALUES('foryou_tags',?)", (", ".join(tags),))
            n["foryou_tags"] = ", ".join(tags)
    except (OSError, KeyError, TypeError):
        pass

with app.db() as c:
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    print("integrity:", c.execute("PRAGMA integrity_check").fetchone()[0])
for k, v in n.items():
    print(f"{k:20} {v}")
