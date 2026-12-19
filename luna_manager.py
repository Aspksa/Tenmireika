"""Per-community strategy, local experiments and prospective forecast checks."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
import json
from statistics import median

import luna_tracking as tracking

# Codes are persistent. Each intervention is evaluated against its own objective.
ACTIONS = {
    'growth': {
        'series': 'Выпустите три поста на одну тему. Начинайте заголовки со слов «Часть 1», «Часть 2», «Часть 3».',
        'partner': 'Предложите смежному сообществу совместный разбор. Дайте читателям повод перейти в группу и подписаться.',
        'guide': 'Закрепите путеводитель по лучшим материалам. В конце объясните, что получит новый подписчик на этой неделе.',
    },
    'reach': {
        'share': 'Добавьте к публикации призыв «Поделитесь постом» или «Сделайте репост».',
        'timing': 'Перенесите два поста одной темы и формата с привычного часа прошлой недели на один новый час.',
        'collab': 'Сделайте совместную публикацию с экспертом и предложите ему поделиться ею со своей аудиторией.',
    },
    'engagement': {
        'choice': 'Опубликуйте опрос ВК с двумя вариантами ответа.',
        'answers': 'Соберите вопросы подписчиков и опубликуйте разбор трёх частых вопросов с приглашением к обсуждению.',
        'case': 'Покажите незавершённый пример и попросите предложить следующий шаг. На следующий день разберите ответы.',
    },
}
DEFAULT = {'topic': '', 'goal': 'growth', 'notes': ''}
OBSERVABLE = {code:text for actions in ACTIONS.values() for code,text in actions.items()
              if code in ('series','share','timing','choice')}
AUTO = {'growth':('series','share'), 'reach':('share','timing'), 'engagement':('choice','series')}


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS luna_memory (
            community INTEGER PRIMARY KEY, profile TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS luna_trials (
            id INTEGER PRIMARY KEY AUTOINCREMENT, community INTEGER NOT NULL, started TEXT NOT NULL,
            goal TEXT NOT NULL, action TEXT NOT NULL, advice TEXT NOT NULL, baseline REAL NOT NULL,
            actual REAL, status TEXT NOT NULL DEFAULT 'active', since INTEGER,
            automatic INTEGER NOT NULL DEFAULT 0, evidence TEXT NOT NULL DEFAULT '[]', late REAL);
        CREATE TABLE IF NOT EXISTS luna_pause (community INTEGER PRIMARY KEY, resume TEXT);
        CREATE TABLE IF NOT EXISTS luna_predictions (
            community INTEGER, issued TEXT, target TEXT, estimate INTEGER NOT NULL,
            PRIMARY KEY(community, issued, target));
        CREATE INDEX IF NOT EXISTS luna_wall ON observations(category, day);
    ''')
    if 'status' not in {row[1] for row in db.execute('PRAGMA table_info(luna_trials)')}:
        # Old trials have no timestamp or proof of execution. Preserve their results for display.
        db.executescript('''BEGIN IMMEDIATE;
            DROP INDEX IF EXISTS luna_active;
            ALTER TABLE luna_trials ADD COLUMN status TEXT NOT NULL DEFAULT 'active';
            ALTER TABLE luna_trials ADD COLUMN since INTEGER;
            ALTER TABLE luna_trials ADD COLUMN automatic INTEGER NOT NULL DEFAULT 0;
            ALTER TABLE luna_trials ADD COLUMN evidence TEXT NOT NULL DEFAULT '[]';
            ALTER TABLE luna_trials ADD COLUMN late REAL;
            UPDATE luna_trials SET status='unverified' WHERE actual IS NOT NULL;
            COMMIT;''')
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS luna_active ON luna_trials(community) WHERE status='active'")


def forget(db, gid):
    for table in ('luna_memory', 'luna_trials', 'luna_predictions', 'luna_pause'):
        db.execute(f'DELETE FROM {table} WHERE community=?', (gid,))


def save_profile(db, gid, profile):
    if not isinstance(profile, dict) or set(profile) != set(DEFAULT):
        raise ValueError
    for key, limit in [('topic',80), ('goal',20), ('notes',500)]:
        if not isinstance(profile[key], str) or len(profile[key]) > limit:
            raise ValueError
    if profile['goal'] not in ACTIONS:
        raise ValueError
    clean = {k: v.strip() for k,v in profile.items()}
    db.execute('INSERT OR REPLACE INTO luna_memory VALUES(?,?)', (gid, json.dumps(clean)))


def week_value(history, end, goal):
    # Membership is an instantaneous count. VK activity covers completed days.
    rows = [history.get((end-timedelta(days=i)).isoformat(), {}) for i in range(8)]
    if goal == 'growth':
        if 'members' in rows[0] and 'members' in rows[7]:
            return rows[0]['members'] - rows[7]['members']
        return None
    if not all('reach' in r for r in rows[1:]):
        return None
    reach = sum(r['reach'] for r in rows[1:])
    if goal == 'reach':
        return reach
    fields = ('likes','comments','copies')
    if reach and all(all(k in r for k in fields) for r in rows[1:]):
        return round(100 * sum(r[k] for r in rows[1:] for k in fields) / reach, 3)


def midnight(day):
    return int(datetime.combine(day,time.min,tzinfo=tracking.MSK).timestamp())


def trials(db, gid, history, today):
    rows = db.execute('''SELECT id,started,goal,action,advice,baseline,actual,status,since,automatic,evidence,late
                         FROM luna_trials
                         WHERE community=? ORDER BY id DESC LIMIT 50''', (gid,)).fetchall()
    result = []
    for trial_id, started, goal, action, advice, baseline, actual, status, since, automatic, proof, late in rows:
        end = date.fromisoformat(started) + timedelta(days=7)
        deadline = end+timedelta(days=2)
        evidence = json.loads(proof)
        if status == 'active' and end <= today:
            actual = week_value(history, end, goal) if today < deadline else None
            if actual is not None or today >= deadline:
                if since is not None:
                    evidence = tracking.evidence(db,gid,action,since,midnight(end))
                status = 'expired' if actual is None else 'verified' if evidence else 'unverified'
                db.execute("UPDATE luna_trials SET actual=?,status=?,evidence=? WHERE id=? AND status='active'",
                           (actual,status,json.dumps(evidence),trial_id))
        if status == 'expired' and late is None:
            late = week_value(history,end,goal)
            if late is not None:
                db.execute('UPDATE luna_trials SET late=? WHERE id=? AND late IS NULL',(late,trial_id))
        result.append(dict(id=trial_id, started=started, end=end.isoformat(), goal=goal, action=action,
                           advice=advice, baseline=baseline, actual=actual, status=status,
                           automatic=bool(automatic), evidence=evidence, late=late, deadline=deadline.isoformat()))
    return result


def choose_action(goal, log, options=None):
    # Beta(1,1) prior. A tie is half a success. Untried actions outrank failed ones.
    scores = {}
    for code in options or ACTIONS[goal]:
        past = [t for t in log if t['goal']==goal and t['action']==code and t['status']=='verified']
        wins = sum(t['actual']>t['baseline'] for t in past)
        tied = sum(t['actual']==t['baseline'] for t in past)
        scores[code] = ((wins + .5*tied + 1)/(len(past)+2), -len(past))
    return max(scores, key=scores.get)


def post_memory(db, gid, today):
    start = (today-timedelta(days=90)).isoformat()
    # Read newest snapshots first. A reloaded post contributes only one vote.
    catalog = defaultdict(dict)
    for group, payload in db.execute("""SELECT community,payload FROM observations
            WHERE category='wall' AND day BETWEEN ? AND ? ORDER BY day DESC""",
            (start,today.isoformat())):
        for post in json.loads(payload)['posts']:
            if start <= post['day'] < today.isoformat():
                catalog[group].setdefault(post['id'], post)
    peer_votes = defaultdict(int)
    formats, topics = [], []
    for group, posts in catalog.items():
        by_format, by_topic = defaultdict(list), defaultdict(list)
        for post in posts.values():
            if post['er'] is None:
                continue
            by_format[post['format']].append(post['er'])
            for topic in post['topics']:
                by_topic[topic].append(post['er'])

        def ranked(buckets):
            rows = [dict(name=name, er=median(values), count=len(values))
                    for name,values in buckets.items() if len(values)>=2]
            return sorted(rows, key=lambda row: (-row['er'], -row['count'], row['name']))

        results = ranked(by_format)
        if group == gid:
            formats, topics = results, ranked(by_topic)
        elif len(results)>=2 and results[0]['er'] > results[1]['er']:
            peer_votes[results[0]['name']] += 1
    peers = [{'name': name, 'groups': count} for name,count in peer_votes.items() if count>=2]
    peers.sort(key=lambda row: -row['groups'])
    return {'posts':len(catalog[gid]), 'formats':formats, 'topics':topics, 'peers':peers}


def forecast_checks(db, gid, history, today):
    checks = []
    for issued,target,estimate in db.execute('''SELECT issued,target,estimate FROM luna_predictions
            WHERE community=? AND target<=? ORDER BY target DESC, issued DESC''', (gid,today.isoformat())):
        actual = history.get(target,{}).get('members')
        if actual is not None:
            checks.append(dict(issued=issued, target=target, estimate=estimate, actual=actual,
                               days=(date.fromisoformat(target)-date.fromisoformat(issued)).days))
            if len(checks) == 12:
                break
    return checks


def strategy(db, gid, history, samples, today, name_topics):
    row = db.execute('SELECT profile FROM luna_memory WHERE community=?', (gid,)).fetchone()
    profile = json.loads(row[0]) if row else DEFAULT.copy()
    memory = post_memory(db, gid, today)
    audience = samples[-1]['topics'] if samples else []
    if profile['topic']:
        topic, source = profile['topic'], 'Ваша настройка'
    elif memory['topics'] and memory['topics'][0]['er'] > 0:
        topic, source = memory['topics'][0]['name'], 'Темы публикаций'
    elif name_topics:
        topic, source = name_topics[0], 'Название группы'
    elif audience:
        topic, source = audience[0]['name'], 'Интересы выборки'
    else:
        topic, source = '', 'Укажите тему или загрузите посты'
    log = trials(db, gid, history, today)
    goal = profile['goal']
    code = choose_action(goal,log)
    advice = ACTIONS[goal][code]
    if topic:
        advice = 'Тема «'+topic+'». '+advice
    formats = memory['formats']
    preferred = ''
    basis = ''
    if formats and formats[0]['er'] > 0 and (len(formats)==1 or formats[0]['er']>formats[1]['er']):
        preferred = formats[0]['name']
        basis = 'local'
    elif not formats and memory['peers']:
        preferred = memory['peers'][0]['name']
        basis = 'peers'
    if preferred:
        advice += ' Попробуйте формат «'+preferred+'».'
    weekly = week_value(history,today,'growth')
    prior = week_value(history,today-timedelta(days=7),'growth')
    return dict(profile=profile, topic=topic, source=source, memory=memory, action=code,
                advice=advice, preferred=preferred, basis=basis, baseline=week_value(history,today,goal),
                weekly=weekly, prior=prior, log=log, checks=forecast_checks(db,gid,history,today))


def start(db, gid, state, today, automatic=False):
    if state['baseline'] is None or any(t['status']=='active' for t in state['log']):
        raise ValueError
    since = int(datetime.now(tracking.MSK).timestamp())
    db.execute('''INSERT INTO luna_trials(community,started,goal,action,advice,baseline,since,automatic)
                  VALUES(?,?,?,?,?,?,?,?)''', (gid,today.isoformat(),state['profile']['goal'],
                                           state['action'],state['advice'],state['baseline'],since,automatic))


def cancel(db,gid,trial_id,today):
    cursor = db.execute("DELETE FROM luna_trials WHERE community=? AND id=? AND status='active'",(gid,trial_id))
    if cursor.rowcount:
        db.execute('INSERT OR REPLACE INTO luna_pause VALUES(?,?)',(gid,(today+timedelta(days=7)).isoformat()))


def auto_start(db,gid,state,today,history):
    if state['baseline'] is None or any(t['status']=='active' for t in state['log']):
        return
    if db.execute('SELECT 1 FROM luna_pause WHERE community=? AND resume>?',(gid,today.isoformat())).fetchone():
        return
    goal = state['profile']['goal']
    sources = tracking.sources(db,gid)
    now = datetime.now(tracking.MSK).timestamp()
    for kind in ('wall', 'members' if goal=='growth' else 'stats'):
        source = sources.get(kind)
        if not source or source['failed'] or not source['stamp'] or now-source['stamp'] > 7200:
            return
    code = choose_action(goal,state['log'],AUTO[goal])
    start(db,gid,dict(state,action=code,advice=OBSERVABLE[code]),today,automatic=True)
    state['log'] = trials(db,gid,history,today)
