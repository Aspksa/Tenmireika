"""Per-community strategy, local experiments and prospective forecast checks."""
from collections import defaultdict
from datetime import date, timedelta
import json
from statistics import median

# Codes are persistent. Each intervention is evaluated against its own objective.
ACTIONS = {
    'growth': {
        'series': 'Начните серию из трёх полезных публикаций. В первой покажите результат и предложите подписаться ради продолжения.',
        'partner': 'Предложите смежному сообществу совместный разбор. Дайте читателям повод перейти в группу и подписаться.',
        'guide': 'Закрепите путеводитель по лучшим материалам. В конце объясните, что получит новый подписчик на этой неделе.',
    },
    'reach': {
        'share': 'Подготовьте памятку, которой удобно поделиться. Опубликуйте её в привычное время и отследите репосты.',
        'timing': 'Перенесите два обычных поста в другой час. Сохраните тему, формат и частоту публикаций.',
        'collab': 'Сделайте совместную публикацию с экспертом и предложите ему поделиться ею со своей аудиторией.',
    },
    'engagement': {
        'choice': 'Предложите два варианта решения одной задачи. Попросите выбрать в комментариях и объяснить свой выбор.',
        'answers': 'Соберите вопросы подписчиков и опубликуйте разбор трёх частых вопросов с приглашением к обсуждению.',
        'case': 'Покажите незавершённый пример и попросите предложить следующий шаг. На следующий день разберите ответы.',
    },
}
DEFAULT = {'topic': '', 'goal': 'growth', 'notes': ''}


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS luna_memory (
            community INTEGER PRIMARY KEY, profile TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS luna_trials (
            id INTEGER PRIMARY KEY AUTOINCREMENT, community INTEGER NOT NULL, started TEXT NOT NULL,
            goal TEXT NOT NULL, action TEXT NOT NULL, advice TEXT NOT NULL, baseline REAL NOT NULL,
            actual REAL);
        CREATE UNIQUE INDEX IF NOT EXISTS luna_active ON luna_trials(community) WHERE actual IS NULL;
        CREATE TABLE IF NOT EXISTS luna_predictions (
            community INTEGER, issued TEXT, target TEXT, estimate INTEGER NOT NULL,
            PRIMARY KEY(community, issued, target));
        CREATE INDEX IF NOT EXISTS luna_wall ON observations(category, day);
    ''')


def forget(db, gid):
    for table in ('luna_memory', 'luna_trials', 'luna_predictions'):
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


def trials(db, gid, history, today):
    rows = db.execute('''SELECT id,started,goal,action,advice,baseline,actual FROM luna_trials
                         WHERE community=? ORDER BY id DESC LIMIT 50''', (gid,)).fetchall()
    result = []
    for trial_id, started, goal, action, advice, baseline, actual in rows:
        end = date.fromisoformat(started) + timedelta(days=7)
        if actual is None and end <= today:
            actual = week_value(history, end, goal)
            if actual is not None:
                db.execute('UPDATE luna_trials SET actual=? WHERE id=? AND actual IS NULL',
                           (actual, trial_id))
        result.append(dict(id=trial_id, started=started, end=end.isoformat(), goal=goal, action=action,
                           advice=advice, baseline=baseline, actual=actual))
    return result


def choose_action(goal, log):
    # Beta(1,1) prior. A tie is half a success. Untried actions outrank failed ones.
    scores = {}
    for code in ACTIONS[goal]:
        past = [t for t in log if t['goal']==goal and t['action']==code and t['actual'] is not None]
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


def start(db, gid, state, today):
    if state['baseline'] is None or any(t['actual'] is None for t in state['log']):
        raise ValueError
    db.execute('''INSERT INTO luna_trials(community,started,goal,action,advice,baseline)
                  VALUES(?,?,?,?,?,?)''', (gid,today.isoformat(),state['profile']['goal'],
                                           state['action'],state['advice'],state['baseline']))
