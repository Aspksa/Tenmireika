"""Luna's SQLite task queue, learning snapshots, diagnostics and rotating backups."""
from contextlib import closing
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

import luna_lab as lab
import luna_tracking

# Periods are measured from successful completion. Failed tasks have their own backoff.
PERIODS = dict(members=3600, wall=900, stats=3600, audience=86400, analyze=21600,
               train=86400, tests=259200, strategy=604800, review=2592000)
REMOTE = ('members','wall','stats','audience')
USER_KEY = ('wall','stats')


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS lab_groups (gid INTEGER PRIMARY KEY, enabled INTEGER);
        CREATE TABLE IF NOT EXISTS lab_jobs (
            gid INTEGER, kind TEXT, due INTEGER, retries INTEGER, PRIMARY KEY(gid,kind));
        CREATE TABLE IF NOT EXISTS lab_events (
            id INTEGER PRIMARY KEY, gid INTEGER, kind TEXT, stamp INTEGER, status TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS lab_runs (
            gid INTEGER, day TEXT, stamp REAL, payload TEXT, PRIMARY KEY(gid,day));
        CREATE TABLE IF NOT EXISTS lab_models (
            gid INTEGER, day TEXT, metric TEXT, horizon INTEGER, payload TEXT,
            PRIMARY KEY(gid,day,metric,horizon));
    ''')


def forget(db,gid):
    for name in ('groups','jobs','events','runs','models'):
        db.execute(f'DELETE FROM lab_{name} WHERE gid=?',(gid,))


def configure(db,gid,enabled):
    db.execute('INSERT OR REPLACE INTO lab_groups VALUES(?,?)',(gid,enabled))
    if enabled:
        db.executemany('INSERT OR IGNORE INTO lab_jobs VALUES(?,?,0,0)',[(gid,k) for k in PERIODS])


def finish(db,gid,kind,status,detail='',now=None):
    now = int(time.time()) if now is None else now
    if kind in PERIODS:
        row = db.execute('SELECT retries FROM lab_jobs WHERE gid=? AND kind=?',(gid,kind)).fetchone()
        if row and row[0] and status=='ok':
            detail = ('Работа восстановлена. '+detail).strip()
        failures = min(7,row[0]+1) if row and status=='error' else 0
        delay = min(PERIODS[kind],60*2**(failures-1)) if failures else PERIODS[kind]
        db.execute('UPDATE lab_jobs SET due=?,retries=? WHERE gid=? AND kind=?',
                   (now+delay,failures,gid,kind))
    db.execute('INSERT INTO lab_events(gid,kind,stamp,status,detail) VALUES(?,?,?,?,?)',
               (gid,kind,now,status,detail))
    db.execute('DELETE FROM lab_events WHERE gid=? AND id NOT IN (SELECT id FROM lab_events '
               'WHERE gid=? ORDER BY id DESC LIMIT 200)',(gid,gid))


def due(db,now):
    rows = db.execute('''SELECT j.gid,j.kind FROM lab_jobs j JOIN lab_groups g ON j.gid=g.gid
                         WHERE g.enabled=1 AND j.due<=? ORDER BY j.due,j.rowid''',(now,))
    return list(rows)


def backup(path,day):
    """Atomic SQLite backup of analytics only, with seven rotating weekday slots."""
    folder = path.parent / (path.stem+'.backups')
    folder.mkdir(mode=0o700,exist_ok=True)
    target = folder/f'luna-{day.weekday()}.sqlite3'
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as handle:
        temp = Path(handle.name)
    try:
        with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(temp)) as dst:
            if src.execute('PRAGMA quick_check').fetchone()!=('ok',):
                raise sqlite3.DatabaseError()
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()!=('ok',):
                raise sqlite3.DatabaseError()
        os.replace(temp,target)
        return target
    finally:
        temp.unlink(missing_ok=True)


def catalog(db,today):
    start = (today-timedelta(days=365)).isoformat()
    recent = {}
    for gid,raw in db.execute("""SELECT community,payload FROM observations WHERE category='wall'
                                 AND day BETWEEN ? AND ? ORDER BY day DESC""",(start,today.isoformat())):
        seen = recent.setdefault(gid,{})
        for post in json.loads(raw)['posts']:
            if start<=post['day']<today.isoformat():
                seen.setdefault(post['id'],post)
    return {gid:sorted(v.values(),key=lambda p:(p['day'],p['id'])) for gid,v in recent.items()}


def versions(db,gid):
    result = {}
    for day,key,horizon,raw in db.execute('SELECT day,metric,horizon,payload FROM lab_models '
                                         'WHERE gid=? ORDER BY day DESC',(gid,)):
        result.setdefault((key,horizon),[]).append((date.fromisoformat(day),json.loads(raw)))
    return result


def build(db,gid,today,report,sizes,kind):
    history = {r['day']:r for r in report['daily']}
    posts_by_group = catalog(db,today)
    posts = posts_by_group.get(gid,[])
    features = lab.describe(posts)
    peers = lab.library(gid,posts_by_group,sizes)
    old = versions(db,gid)
    models = lab.train(history,today,old)
    changes, checked = [], []
    for metric,model in models.items():
        for prediction in model['forecasts']:
            horizon = prediction['days']
            prev = old.get((metric,horizon),[])
            if prev:
                prior = prev[0][1]
                if prediction['rollback'] or prior['method']!=prediction['method']:
                    changes.append(dict(metric=metric,days=horizon,old=prior['method'],
                                        method=prediction['method'],rollback=prediction['rollback']))
            if kind in ('train','review','manual') or abs(model['drift'] or 0)>=30:
                db.execute('INSERT OR REPLACE INTO lab_models VALUES(?,?,?,?,?)',
                           (gid,today.isoformat(),metric,horizon,json.dumps(prediction)))
        for horizon in lab.HORIZONS:
            for issued,p in old.get((metric,horizon),[]):
                if issued>=today or p['target']>model['end']:
                    continue
                target = p['target']
                actual = lab.contiguous({target:history.get(target,{})},date.fromisoformat(target),metric)
                if actual:
                    checked.append(dict(metric=metric,days=horizon,target=target,predicted=p['estimate'],
                                        actual=round(actual[-1],2), error=round(abs(actual[-1]-p['estimate']),2)))
                    break
    measurements, comparable = luna_tracking.measurements(db,gid,int(time.time()))
    organic = [post for post in comparable if post['reach_ads'] == 0]
    tests = [lab.experiment(organic,k) for k in ('emoji','hashtags')]
    earlier = db.execute('SELECT payload FROM lab_runs WHERE gid=? AND day<? ORDER BY day DESC LIMIT 1',
                         (gid,today.isoformat())).fetchone()
    prior_run = json.loads(earlier[0]) if earlier else {}
    if prior_run.get('organicOnly'):
        for current in tests:
            for prior in prior_run['tests']:
                if current['feature']!=prior['feature'] or not prior['signal']:
                    continue
                if not current['signal']:
                    current['change'] = 'Прежняя связь больше не подтверждается.'
                elif (prior['wins']>prior['pairs']/2)!=(current['wins']>current['pairs']/2):
                    current['change'] = 'Направление связи изменилось.'
    manager = report['manager']
    completed = [t for t in manager['log'] if t['status']=='verified']
    rates = [r for f in features['features'].get('format',[]) if (r:=lab.success(posts,f['label']))]
    gaps = [dict(key=k,missing=30-sum(k in history.get((today-timedelta(days=i)).isoformat(),{})
                                    for i in range(0 if k=='members' else 1,30 if k=='members' else 31)))
            for k in ('members','reach','views','unsubscribed')]
    tone = report['wall'].get('tone',{})
    state = dict(day=today.isoformat(), features=features, audience=lab.audience_changes(report['samples']),
                 tone=tone, wallDay=report['wall'].get('day'), peers=peers, tests=tests, models=models,
                 changes=changes, checked=checked, rates=rates, gaps=gaps,measurements=measurements,organicOnly=True,
                 trialCount=len(completed), wins=sum(t['actual']>t['baseline'] for t in completed),
                 plan=lab.plan(report,features,peers,models,tests))
    db.execute('INSERT OR REPLACE INTO lab_runs VALUES(?,?,?,?)',
               (gid,today.isoformat(),time.time(),json.dumps(state,ensure_ascii=False)))
    # Daily summaries roll off, historical model versions remain available for validation.
    db.execute('DELETE FROM lab_runs WHERE gid=? AND day<?',(gid,(today-timedelta(days=89)).isoformat()))
    db.execute('DELETE FROM lab_models WHERE gid=? AND day<?',(gid,(today-timedelta(days=760)).isoformat()))
    return state


def status(db,gid):
    row = db.execute('SELECT enabled FROM lab_groups WHERE gid=?',(gid,)).fetchone()
    jobs = [dict(kind=k,due=d,retries=r) for k,d,r in db.execute(
        'SELECT kind,due,retries FROM lab_jobs WHERE gid=? ORDER BY due',(gid,))]
    events = [dict(kind=k,stamp=s,status=v,detail=t) for k,s,v,t in db.execute(
        'SELECT kind,stamp,status,detail FROM lab_events WHERE gid=? ORDER BY id DESC LIMIT 20',(gid,))]
    history = []
    latest = None
    for stamp, raw in db.execute('SELECT stamp,payload FROM lab_runs WHERE gid=? ORDER BY day DESC LIMIT 30',(gid,)):
        run = json.loads(raw)
        if latest is None:
            latest = dict(run,stamp=stamp)
        history.append(dict(day=run['day'],count=run['features']['count'],
                            points=min(30,run['models']['members']['series'])))
    backup_day = db.execute("SELECT max(stamp) FROM lab_events WHERE gid=0 AND status='ok'").fetchone()[0]
    return dict(enabled=bool(row and row[0]),jobs=jobs,events=events,latest=latest,
                sources=luna_tracking.sources(db,gid),
                history=history[::-1],backup=backup_day,
                groups=db.execute('SELECT count(DISTINCT gid) FROM lab_runs').fetchone()[0])
