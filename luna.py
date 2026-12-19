"""Aggregate VK statistics and replay an adaptive one-day forecast per community."""
import json
import re
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from statistics import mean

import luna_manager
import luna_store
import luna_tracking

MSK = timezone(timedelta(hours=3))
TOPICS = {
    'Музыка': r'музык|гитар|концерт|вокал|музыкан|music|джаз|рок-н-ролл',
    'Кино и сериалы': r'кино|фильм|сериал|аниме|movie|cinema',
    'Чтение': r'книг|литератур|чтени|поэзи|фантастик|books',
    'Игры': r'игр[аыоу]|гейм|киберспорт|games|gaming',
    'Спорт': r'спорт|бег\b|футбол|фитнес|йог[аи]|хокке|плавани|велосипед',
    'Технологии': r'программир|робототех|нейросет|компьютер|python|javascript|технологи',
    'Путешествия': r'путешеств|туризм|поход|travel',
    'Искусство': r'рисова|фотограф|живопис|искусств|дизайн|танц|театр',
    'Кулинария': r'кулинар|рецепт|выпечк|готовить|cooking',
    'Образование': r'обучени|изучени|наук[аи]|язык|образовани',
    'Природа и животные': r'природ|животн|садовод|собак|кошк|рыбалк',
}
MEDIA_FIELDS = {'music': 'Музыка', 'books': 'Чтение', 'movies': 'Кино и сериалы', 'games': 'Игры'}
METRICS = {
    'reach': ('reach', 'reach_subscribers', 'mobile_reach'),
    'visitors': ('visitors', 'views', 'mobile_views'),
    'activity': ('likes', 'comments', 'copies', 'hidden', 'subscribed', 'unsubscribed'),
}


def today():
    return datetime.now(MSK).date()


def audience(profiles):
    """Count once per topic per profile. Never persist free text or rare buckets."""
    topics, cities = Counter(), Counter()
    seen = set()
    demographics = {key: Counter() for key in ('ages', 'sexes', 'countries', 'activity')}
    now = today()
    blocked = set()
    filled = matched = located = 0
    for person in profiles:
        if not isinstance(person, dict):
            continue
        uid = person.get('id')
        if type(uid) is not int or uid in seen:
            continue
        if person.get('deactivated') == 'banned':
            blocked.add(uid)
        if person.get('deactivated') or person.get('is_closed'):
            continue
        seen.add(uid)
        country = person.get('country')
        if isinstance(country, dict) and isinstance(country.get('title'), str):
            demographics['countries'][country['title'][:60]] += 1
        sex = person.get('sex')
        if type(sex) is int and sex in (1, 2):
            demographics['sexes']['Женщины' if sex == 1 else 'Мужчины'] += 1
        try:
            born = datetime.strptime(str(person.get('bdate')), '%d.%m.%Y').date()
            age = now.year - born.year - ((now.month, now.day) < (born.month, born.day))
            if 0 < age <= 110:
                label = next(name for cap, name in [(17,'До 18'), (24,'18–24'), (34,'25–34'),
                                                     (44,'35–44'), (54,'45–54'), (110,'55+')] if age <= cap)
                demographics['ages'][label] += 1
        except ValueError:
            pass
        seen_info = person.get('last_seen')
        if isinstance(seen_info, dict) and type(seen_info.get('time')) is int and seen_info['time'] > 0:
            try:
                days = (now - datetime.fromtimestamp(seen_info['time'], MSK).date()).days
                if days >= 0:
                    label = 'За 30 дней' if days < 30 else 'Раньше'
                    demographics['activity'][label] += 1
            except (ValueError, OverflowError, OSError):
                pass
        city = person.get('city')
        if isinstance(city, dict) and isinstance(city.get('title'), str):
            cities[city['title'][:60]] += 1
            located += 1
        values = {k: v.strip().lower() for k, v in person.items()
                  if k in ('interests', 'activities', *MEDIA_FIELDS) and isinstance(v, str)
                  and len(v.strip()) >= 2 and v.strip().lower() not in ('нет', 'не указано', 'нету')}
        if not values:
            continue
        filled += 1
        text = ' '.join(values.values())
        tags = {label for name, label in MEDIA_FIELDS.items() if name in values}
        tags.update(label for label, pattern in TOPICS.items() if re.search(pattern, text))
        topics.update(tags)
        matched += bool(tags)

    def common(counts):
        return [{'name': name, 'count': count} for name, count in counts.most_common(10) if count >= 5]

    return {'sample': len(seen), 'filled': filled, 'matched': matched, 'located': located,
            'topics': common(topics), 'cities': common(cities),
            'blocked': len(blocked) if len(blocked) >= 5 else None,
            'demographics': {k: {'total': sum(v.values()), 'items': common(v)}
                             for k, v in demographics.items()}}


def normalize_stats(periods, end):
    rows = {}
    for period in periods:
        if not isinstance(period, dict):
            continue
        start = period.get('period_from')
        try:
            if isinstance(start, str) and '-' in start:
                day = date.fromisoformat(start[:10])
            else:
                day = datetime.fromtimestamp(int(start), MSK).date()
        except (ValueError, TypeError, OSError, OverflowError):
            continue
        if not end - timedelta(days=90) <= day < end:
            continue
        row = {}
        for group, fields in METRICS.items():
            source = period.get(group)
            if isinstance(source, dict):
                row.update({name: source[name] for name in fields
                            if type(source.get(name)) is int and source[name] >= 0})
        if row:
            rows[day.isoformat()] = row
    return rows


def forecast(points):
    """Walk forward without future data. Favor experts with lower recent absolute error."""
    if len(points) < 5:
        return None
    values = []
    losses = [0., 0., 0.]
    errors = []
    weights = [1/3] * 3

    def predict():
        latest = values[-1]
        estimates = (latest, mean(values[-3:]), max(0, latest + (latest - values[-4]) / 3))
        return estimates, sum(w * v for w, v in zip(weights, estimates))

    previous = None
    for stamp, value in points:
        day = date.fromisoformat(stamp)
        if previous and (day - previous).days != 1:
            values.clear()
        if len(values) >= 4:
            estimates, prediction = predict()
            errors.append(abs(value - prediction))
            losses = [.8*loss + .2*abs(value-estimate) for loss, estimate in zip(losses, estimates)]
            # Half a count is the rounding tolerance for our integer targets.
            scores = [1/(.5+loss)**2 for loss in losses]
            weights = [score/sum(scores) for score in scores]
        previous = day
        values.append(value)
    if not errors or len(values) < 5:
        return None
    return {'date': (previous + timedelta(days=1)).isoformat(), 'estimate': round(predict()[1]),
            'mae': round(mean(errors), 1), 'checks': len(errors),
            'weights': [round(weight, 3) for weight in weights]}


class Analytics:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS observations (
                community INTEGER, day TEXT, category TEXT, payload TEXT NOT NULL,
                PRIMARY KEY (community, day, category))""")
            luna_manager.initialize(db)
            luna_store.initialize(db)
            luna_tracking.initialize(db)

    def failed(self, group_id, category):
        with closing(sqlite3.connect(self.path)) as db, db:
            luna_tracking.failed(db,group_id,category,int(time.time()))

    def record(self, group_id, category, rows, *, observed=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany('INSERT OR REPLACE INTO observations VALUES(?,?,?,?)',
                           [(group_id, day, category, json.dumps(row)) for day, row in rows.items()])
            luna_tracking.record(db,group_id,category,rows,int(time.time()) if observed is None else observed)

            if category == 'members' and today().isoformat() in rows:
                self._predict(db, group_id)

    def _predict(self, db, gid):
        """Freeze only estimates made before their target date, never backfill predictions."""
        import vk_insights
        issued = today().isoformat()
        rows = db.execute("""SELECT day,payload FROM observations WHERE community=?
                             AND category='members' AND day<=? ORDER BY day""", (gid,issued))
        history = {day:json.loads(payload) for day,payload in rows}
        estimates = vk_insights.projections(history)
        tomorrow = forecast([(day,row['members']) for day,row in history.items()])
        if tomorrow:
            estimates.append(tomorrow)
        db.executemany('INSERT OR REPLACE INTO luna_predictions VALUES(?,?,?,?)',
                       [(gid,issued,p['date'],p['estimate']) for p in estimates])

    def _manage(self, group, request, history, samples, auto=False):
        gid = group['id']
        action = request['action']
        day = today()
        names = [name for name,pattern in TOPICS.items() if re.search(pattern,group['name'].lower())]
        with closing(sqlite3.connect(self.path)) as db, db:
            if action == 'lunaSave':
                luna_manager.save_profile(db,gid,request.get('profile'))
            elif action == 'lunaCancel':
                trial_id = request.get('trial')
                if type(trial_id) is not int or not 0 < trial_id < 2**63:
                    raise ValueError
                luna_manager.cancel(db,gid,trial_id,day)
            state = luna_manager.strategy(db,gid,history,samples,day,names)
            if auto:
                luna_manager.auto_start(db,gid,state,day,history)
            elif action == 'lunaStart':
                if (request.get('advice') != state['advice'] or request.get('goal') != state['profile']['goal']
                        or request.get('baseline') != state['baseline'] or request.get('today') != day.isoformat()):
                    raise ValueError
                luna_manager.start(db,gid,state,day)
                state['log'] = luna_manager.trials(db,gid,history,day)
            return state

    def daily_enabled(self, enabled=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS schedule (id INTEGER PRIMARY KEY, enabled INTEGER)')
            if enabled is not None:
                db.execute('INSERT OR REPLACE INTO schedule VALUES(1, ?)', (enabled,))
            row = db.execute('SELECT enabled FROM schedule WHERE id=1').fetchone()
            return bool(row and row[0])

    def flagged(self):
        import vk_insights
        start = (today() - timedelta(days=8)).isoformat()
        groups = {}
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute('''SELECT community, day, payload FROM observations
                                 WHERE day>=? AND category IN ('members','stats')''', (start,))
            for gid, day, payload in rows:
                groups.setdefault(gid, {}).setdefault(day, {}).update(json.loads(payload))
        return [gid for gid, history in groups.items() if vk_insights.signals(history)]

    def records(self, group_id):
        history, samples, wall = {}, [], {}
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute('''SELECT day, category, payload FROM observations
                                 WHERE community=? ORDER BY day''', (group_id,))
            for day, category, payload in rows:
                if category == 'wall':
                    wall = {'day': day, **json.loads(payload)}
                elif category == 'audience':
                    samples.append({'day': day, **json.loads(payload)})
                else:
                    history.setdefault(day, {}).update(json.loads(payload))
        return history, samples[-2:], wall

    def report(self, group_id, *, group=None, request=None, auto=False):
        import vk_insights
        history, samples, wall = self.records(group_id)
        models = {}
        for metric in ('members', 'reach', 'visitors'):
            series = [(day, row[metric]) for day, row in history.items() if metric in row]
            model = forecast(series)
            if model:
                models[metric] = model
        result = {'daily': [{'day': day, **row} for day, row in history.items()],
                'samples': samples, 'models': models, 'wall': wall,
                'diagnostics': vk_insights.diagnostics(history),
                'projections': vk_insights.projections(history), 'alerts': vk_insights.signals(history),
                'digests': [vk_insights.digest(history, n) for n in (1, 7)], 'today': today().isoformat()}

        if group is not None:
            result['manager'] = self._manage(group, request, history, samples, auto)
        return result

    def forget(self, group_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DELETE FROM observations WHERE community=?', (group_id,))
            luna_manager.forget(db,group_id)
            luna_store.forget(db,group_id)
            luna_tracking.forget(db,group_id)
