"""Local, time-stamped observations. Never persist VK text, credentials or user IDs."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json

MSK = timezone(timedelta(hours=3))
HOURS = (1, 6, 24, 72)
WINDOW = 30 * 60
DAY = 86400
REACH_SOURCES = ('reach_subscribers', 'reach_viral', 'reach_ads')
SAMPLE_METRICS = ('members','reach','views','likes','comments','reposts') + REACH_SOURCES
SAMPLE_COLUMNS = ','.join(SAMPLE_METRICS)


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS luna_sources (
            gid INTEGER, kind TEXT, stamp INTEGER, covered TEXT, missing INTEGER,
            partial INTEGER, failed INTEGER, PRIMARY KEY(gid,kind));
        CREATE TABLE IF NOT EXISTS luna_posts (
            gid INTEGER, pid INTEGER, published INTEGER, first_seen INTEGER,
            details TEXT, PRIMARY KEY(gid,pid));
        CREATE INDEX IF NOT EXISTS luna_dates ON luna_posts(gid,published);
        CREATE TABLE IF NOT EXISTS luna_samples (
            gid INTEGER, pid INTEGER, observed INTEGER, checkpoint INTEGER,
            members INTEGER, reach INTEGER, views INTEGER, likes INTEGER,
            comments INTEGER, reposts INTEGER,
            PRIMARY KEY(gid,pid,observed), UNIQUE(gid,pid,checkpoint));
        CREATE INDEX IF NOT EXISTS luna_sample_age ON luna_samples(gid,observed);
    ''')
    # Old databases keep all historical samples; absent source breakdowns stay NULL.
    columns = {row[1] for row in db.execute('PRAGMA table_info(luna_samples)')}
    for name in REACH_SOURCES:
        if name not in columns:
            db.execute(f'ALTER TABLE luna_samples ADD COLUMN {name} INTEGER')


def forget(db, gid):
    for table in ('luna_posts', 'luna_samples', 'luna_sources'):
        db.execute(f'DELETE FROM {table} WHERE gid=?', (gid,))


def failed(db, gid, kind, now):
    db.execute('''INSERT INTO luna_sources(gid,kind,failed) VALUES(?,?,?)
                  ON CONFLICT(gid,kind) DO UPDATE SET failed=excluded.failed''', (gid, kind, now))


def sources(db, gid):
    return {kind: dict(stamp=stamp, covered=day, missing=missing, partial=bool(partial), failed=error)
            for kind, stamp, day, missing, partial, error in db.execute(
                'SELECT kind,stamp,covered,missing,partial,failed FROM luna_sources WHERE gid=?', (gid,))}


def record(db, gid, kind, rows, now):
    if kind not in ('wall', 'stats', 'members') or not rows:
        return
    day = max(rows)
    missing = 0
    partial = False
    if kind == 'stats':
        today = datetime.fromtimestamp(now, MSK).date()
        missing = sum((today-timedelta(days=i)).isoformat() not in rows for i in range(1, 8))
        partial = any(r.get('reach') is None for r in rows.values())
    elif kind == 'wall':
        wall = rows[day]
        visible = {p['id'] for p in wall['posts']}
        tracking = db.execute('SELECT pid FROM luna_posts WHERE gid=? AND published BETWEEN ? AND ?',
                              (gid,now-72*3600-WINDOW,now))
        missing = sum(pid not in visible for pid, in tracking)
        partial = bool(wall.get('warnings') or missing or
                       any(any(p.get(k) is None for k in ('reach','likes','comments','reposts','views'))
                           for p in wall['posts']))
        for post in wall['posts']:
            published = post.get('published')
            # Old snapshots without an exact publication timestamp remain descriptive only.
            if not published or published > now or now-published >= 73*3600:
                continue
            pid = post['id']
            details = {key: post[key] for key in ('day','hour','format','topics','slot','emoji',
                       'hashtags','part','share','choice') if key in post}
            db.execute('INSERT OR IGNORE INTO luna_posts VALUES(?,?,?,?,?)',
                       (gid,pid,published,now,json.dumps(details,ensure_ascii=False)))
            age = now-published
            checkpoint = next((h for h in HOURS if 0 <= age-h*3600 < WINDOW), None)
            values = (wall.get('members'),) + tuple(post.get(k) for k in SAMPLE_METRICS[1:])
            if checkpoint:
                old = db.execute(f'SELECT observed,{SAMPLE_COLUMNS} FROM luna_samples '
                                 'WHERE gid=? AND pid=? AND checkpoint=?',(gid,pid,checkpoint)).fetchone()
                if old:
                    known = {i for i, v in enumerate(old[1:]) if v is not None}
                    incoming = {i for i, v in enumerate(values) if v is not None}
                    # Keep one coherent observation. Only promote a strictly more complete
                    # later sample inside the window; never overwrite a known zero with NULL.
                    if now > old[0] and known < incoming:
                        db.execute('UPDATE luna_samples SET checkpoint=NULL '
                                   'WHERE gid=? AND pid=? AND observed=?',(gid,pid,old[0]))
                    else:
                        checkpoint = None
            db.execute(f'INSERT OR IGNORE INTO luna_samples '
                       f'(gid,pid,observed,checkpoint,{SAMPLE_COLUMNS}) VALUES ({",".join("?" for _ in range(4+len(values)))})',
                       (gid,pid,now,checkpoint,*values))
            # The same timestamp can already exist as a non-checkpoint observation.
            if checkpoint is not None:
                db.execute(f'UPDATE luna_samples SET checkpoint=?,'
                           + ','.join(f'{name}=?' for name in SAMPLE_METRICS)
                           + ' WHERE gid=? AND pid=? AND observed=? AND checkpoint IS NULL',
                           (checkpoint,*values,gid,pid,now))
        db.execute('DELETE FROM luna_samples WHERE gid=? AND checkpoint IS NULL AND observed<?',
                   (gid, now-7*DAY))
        db.execute('DELETE FROM luna_samples WHERE gid=? AND observed<?', (gid, now-365*DAY))
        db.execute('DELETE FROM luna_posts WHERE gid=? AND published<?', (gid, now-369*DAY))
    db.execute('INSERT OR REPLACE INTO luna_sources VALUES(?,?,?,?,?,?,NULL)',
               (gid,kind,now,day,missing,partial))


def measurements(db, gid, now):
    """Keep denominators separate. Select only posts actually measured inside each window."""
    counts = {h:0 for h in HOURS}
    recent = {}
    daily = []
    rows = db.execute('''SELECT p.pid,p.published,p.details,s.observed,s.checkpoint,s.members,
                                s.reach,s.views,s.likes,s.comments,s.reposts,
                                s.reach_subscribers,s.reach_viral,s.reach_ads
                         FROM luna_posts p LEFT JOIN luna_samples s
                         ON s.gid=p.gid AND s.pid=p.pid AND s.checkpoint IS NOT NULL
                         WHERE p.gid=? AND p.published BETWEEN ? AND ?
                         ORDER BY p.published DESC,p.pid DESC,s.observed''', (gid,now-365*DAY,now))
    for (pid, published, details, stamp, hour, members, reach, views, likes, comments, reposts,
         subscribers, viral, ads) in rows:
        if len(recent) < 15:
            recent.setdefault(pid,dict(id=pid,published=published,points={}))
        if hour is None or stamp > now:
            continue
        counts[hour] += 1
        actions = None if None in (likes,comments,reposts) else likes+comments+reposts
        er = round(100*actions/members,3) if members and actions is not None else None
        per_reach = round(100*actions/reach,3) if reach and actions is not None else None
        if pid in recent:
            recent[pid]['points'][hour] = dict(age=(stamp-published)//60,views=views,reach=reach,
                                               er=er,perReach=per_reach,reach_subscribers=subscribers,
                                               reach_viral=viral,reach_ads=ads)
        if hour == 24:
            daily.append(dict(json.loads(details),id=pid,er=er,reach_ads=ads))
    return dict(counts=counts,recent=list(recent.values())), daily[::-1]


def evidence(db, gid, action, since, end):
    """Only score observable actions. Unknown topics and missing posts are not proof."""
    records = db.execute('''SELECT pid,published,details FROM luna_posts
                            WHERE gid=? AND published>=? AND published<? AND first_seen<?
                            ORDER BY published,pid''', (gid,since-7*DAY,end,end))
    parts = defaultdict(list)
    slots = defaultdict(list)
    moved = defaultdict(list)
    for pid, published, raw in records:
        post = json.loads(raw)
        if action == 'timing' and post.get('topics') and post.get('format') and post.get('hour') is not None:
            key = (post['topics'][0],post['format'])
            (slots if published < since else moved)[key].append((pid,post['hour']))
        if published < since:
            continue
        if action in ('choice','share') and post.get(action):
            return [pid]
        if not post.get('topics'):
            continue
        topic = post['topics'][0]
        if action == 'series':
            series = parts[topic]
            if post.get('part') == len(series)+1:
                series.append(pid)
            if len(series) == 3:
                return series
    for key, posts in moved.items():
        prior = slots[key]
        if len(posts) >= 2 and len(prior) >= 2 and len({h for _,h in prior}) == 1:
            by_hour = defaultdict(list)
            for pid,hour in posts:
                if hour != prior[0][1]:
                    by_hour[hour].append(pid)
                    if len(by_hour[hour]) == 2:
                        return [i for i,_ in prior[-2:]] + by_hour[hour]
    return []
