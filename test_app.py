"""Self-check for viewing insights calculations and page rendering."""
import datetime
import os
import sys
import tempfile
import time

import app

DB = os.path.join(tempfile.gettempdir(), "streamtube-insights-test.db")
if os.path.exists(DB):
    os.remove(DB)
app.DB_PATH = DB
app.init_db()

today = datetime.date.today()


def ts(days_ago, hour=12):
    d = today - datetime.timedelta(days=days_ago)
    return time.mktime((d.year, d.month, d.day, hour, 0, 0, 0, 0, -1)), d.isoformat()


def add(vid, days_ago, hour, played, pos, dur, cid, ctitle, vtype="regular", sid="s1", seq=1):
    at, day = ts(days_ago, hour)
    with app.db_lock, app.db() as c:
        app.save_video_meta(c, vid, cid, ctitle, "Title " + vid, dur, vtype)
        c.execute("INSERT INTO playback(vid,sid,seq,played,pos,dur,vtype,cid,day,hour,at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (vid, sid, seq, played, pos, dur, vtype, cid, day, hour, at))
        c.execute("INSERT INTO sponsor_skips(vid,sid,seq,category,skipped,start,end,at) VALUES(?,?,?,?,?,?,?,?)",
                  (vid, sid, seq, "sponsor", 30, 10, 40, at))


add("prev1", 35, 12, 600, 600, 600, "UColdAAAAAAAAAAAAAAAAAA", "Old Channel")
add("v1", 0, 9, 600, 600, 600, "UCaaaAAAAAAAAAAAAAAAAAA", "Alpha Channel")
add("v2", 0, 1, 300, 300, 600, "UCaaaAAAAAAAAAAAAAAAAAA", "Alpha Channel", seq=2)
add("v3", 1, 20, 200, 300, 1000, "UCbbbAAAAAAAAAAAAAAAAAA", "Beta Channel", "short", "s2", 1)
add("v4", 2, 14, 50, 50, 1000, "UCcccAAAAAAAAAAAAAAAAAA", "Gamma", "live", "s3", 1)
add("v5", 3, 14, 400, 480, 500, "UCaaaAAAAAAAAAAAAAAAAAA", "Alpha Channel", seq=3)
add("v1", 4, 20, 60, 600, 600, "UCaaaAAAAAAAAAAAAAAAAAA", "Alpha Channel", seq=4)
at, _ = ts(60, 12)
with app.db_lock, app.db() as c:
    c.execute("INSERT INTO history VALUES(?,?,?,?,?)", ("old1", "Old Alpha", "UCaaaAAAAAAAAAAAAAAAAAA", "Alpha Channel", at))

D = app.insights_data(30)
assert abs(D["total"] - 1610) < 0.01
assert abs(D["prev_total"] - 600) < 0.01
assert len(D["vids"]) == 5 and len(D["active_days"]) == 5 and D["streak"] == 5
assert abs(D["types"]["short"] - 200) < 0.01 and abs(D["types"]["live"] - 50) < 0.01
assert D["fin"] == 2 and D["prog"] == 2 and D["aban"] == 1
assert D["skip_count"] == 6 and abs(D["saved"] - 180) < 0.01
assert D["peak_hour"] == 9
assert [c[0]["title"] for c in D["comp_rows"]] == ["Alpha Channel"]
assert [c["title"] for c, _, _ in D["disc"]] == ["Beta Channel", "Gamma"]
for key, _, _ in app.INSIGHT_RANGES:
    html = app.insights_page({"range": key})
    assert "<h1>Insights</h1>" in html and "NaN" not in html and "undefined" not in html
    assert "id='itip'" in app.page(html, active="insights")
empty = os.path.join(tempfile.gettempdir(), "streamtube-insights-empty.db")
if os.path.exists(empty):
    os.remove(empty)
app.DB_PATH = empty
app.init_db()
assert "No viewing activity in this period" in app.insights_page({"range": "7"})
print("insights: OK")
