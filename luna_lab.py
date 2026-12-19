"""Offline measurements for Luna. Uses only daily counters and aggregate post features."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import comb
from statistics import median, quantiles

HORIZONS = (1, 3, 7, 14, 30, 90, 365)
FIELDS = ('members', 'reach', 'views', 'engagement', 'unsubscribed')
METHODS = ('Последнее значение', 'Среднее недели', 'Недельный цикл', 'Тренд', 'Смесь')
FEATURES = ('format', 'length', 'headline', 'emoji', 'hashtags', 'slot', 'weekday')
DAYS = ('Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс')


def contiguous(history, end, key):
    values = []
    while True:
        row = history.get(end.isoformat(), {})
        value = row.get(key)
        if key == 'engagement' and row.get('reach') and all(k in row for k in ('likes','comments','copies')):
            value = 100 * (row['likes'] + row['comments'] + row['copies']) / row['reach']
        if value is None:
            break
        values.append(value)
        end -= timedelta(days=1)
    return values[::-1]


def candidates(window, days):
    avg = sum(window[-7:])/7
    prior = sum(window[:7])/7
    slope = (avg-prior)/7
    # Damp long extrapolations so one exceptional week cannot dominate a year.
    return (window[-1], avg, window[-7+(days-1)%7], max(0, window[-1]+slope*min(28, days)))


def mix(values, weights):
    return sum(v*w for v,w in zip(values,weights))


def model(values, days, previous=None):
    """Fit on earlier origins, validate on later outcomes, then choose a deployment."""
    if len(values) < max(28, 2*days+26):
        return None
    # Leave a gap between fit and validation origins so all fit outcomes are known.
    stop = len(values)-days
    cut = stop - min(28, (stop-days-14)//2)
    fit = range(max(14, cut-days-55), cut-days+1)
    errors = [0.]*4
    for i in fit:
        choices = candidates(values[i-14:i],days)
        errors = [.85*err+.15*abs(v-values[i+days-1]) for v,err in zip(choices,errors)]
    scores = [1/(.01+err) for err in errors]
    weights = [s/sum(scores) for s in scores]
    versions = [[float(i==j) for j in range(4)] for i in range(4)] + [weights]
    if previous:
        versions.append(previous['weights'])
    residuals = [[] for _ in versions]
    for i in range(cut, stop+1):
        choices = candidates(values[i-14:i],days)
        for out, w in zip(residuals,versions):
            out.append(values[i+days-1]-mix(choices,w))
    mae = [sum(map(abs,r))/len(r) for r in residuals]
    best = min(range(5),key=mae.__getitem__)
    # Reuse a previous version only on dates later than its last training origin.
    rollback = bool(previous and mae[-1] < mae[best])
    idx = -1 if rollback else best
    point = mix(candidates(values[-14:], days),versions[idx])
    q = quantiles(residuals[idx],n=10,method='inclusive')
    return dict(days=days, estimate=round(point,2), low=round(max(0,point+min(0,q[0])),2),
                high=round(point+max(0,q[-1]),2), mae=round(mae[idx],3), checks=len(residuals[idx]),
                method=previous['method'] if rollback else METHODS[best], weights=versions[idx],
                rollback=rollback, scores=[round(n,3) for n in mae])


def train(history, today, versions):
    result = {}
    for key in FIELDS:
        end = today if key == 'members' else today-timedelta(days=1)
        values = contiguous(history,end,key)
        forecasts = []
        for days in HORIZONS:
            # Use a frozen version issued before even the first validation origin.
            cutoff = end-timedelta(days=28+days)
            prior = next((v for d,v in versions.get((key,days),[]) if d<=cutoff), None)
            fitted = model(values,days,prior)
            if fitted:
                fitted['target'] = (end+timedelta(days=days)).isoformat()
                forecasts.append(fitted)
        drift = None
        if len(values)>=14:
            old = sum(values[-14:-7])
            if old:
                drift = round((sum(values[-7:])/old-1)*100,1)
        result[key] = dict(series=len(values), forecasts=forecasts, drift=drift, end=end.isoformat())
    return result


def describe(posts):
    buckets = defaultdict(lambda: defaultdict(list))
    topics = defaultdict(list)
    known = [p for p in posts if p.get('er') is not None]
    for post in known:
        for field in FEATURES:
            label = post.get(field)
            if field=='weekday' and label is not None:
                label = DAYS[label]
            if label is not None:
                buckets[field][label].append(post['er'])
        for topic in post['topics']:
            topics[topic].append(post['er'])

    def stats(groups):
        return sorted([dict(label=k, count=len(v), er=round(median(v),3)) for k,v in groups.items()
                       if len(v)>=2],key=lambda r:-r['er'])

    fatigue = []
    for topic, rates in topics.items():
        if len(rates)>=6 and median(rates[-6:-3])>0 and median(rates[-3:]) < .7*median(rates[-6:-3]):
            fatigue.append(topic)
    return dict(count=len(posts), measured=len(known), topics=stats(topics), fatigue=fatigue,
                features={k:rows for k,v in buckets.items() if (rows:=stats(v))})


def success(posts, fmt):
    """Smoothed historical frequency above a fixed reference from an earlier sample."""
    known = [p for p in posts if p.get('er') is not None]
    if len(known)<16:
        return None
    split = len(known)//2
    threshold = median(p['er'] for p in known[:split])
    sample = [p for p in known[split:] if p['format']==fmt]
    n = len(sample)
    if n<8:
        return None
    wins = sum(p['er']>threshold for p in sample)
    # Wilson interval around the observed fraction.
    z = 1.96
    center = (wins+z*z/2)/(n+z*z)
    half = z*((wins*(1-wins/n)+z*z/4)**.5)/(n+z*z)
    return dict(format=fmt, threshold=round(threshold,3), count=n, wins=wins,
                rate=round(100*(wins+1)/(n+2)), low=round(100*(center-half)), high=round(100*(center+half)))


def test_size():
    """Exact two-sided sign test at .025 per feature, target power 0.8 if win probability is 0.7."""
    for n in range(6,101):
        for k in range(n//2+1,n+1):
            if 2*sum(comb(n,j) for j in range(k,n+1))/2**n <= .025:
                if sum(comb(n,j)*.7**j*.3**(n-j) for j in range(n+1) if j>=k or j<=n-k)>=.8:
                    return n
                break


TARGET_PAIRS = test_size()


def experiment(posts, feature):
    """Exploratory matched pairs. Only compare posts on the same topic, never reuse a post."""
    buckets = defaultdict(lambda: [[],[]])
    for p in posts:
        if (p.get('er') is None or not p.get('topics') or not p.get('slot')
                or p.get(feature) not in ('Есть','Нет')):
            continue
        key = (p['topics'][0],p['format'],p.get('slot'))
        buckets[key][int(p[feature]=='Есть')].append(p)
    wins = losses = 0
    for a,b in buckets.values():
        i = j = 0
        while i<len(a) and j<len(b):
            left,right = a[i],b[j]
            gap = (date.fromisoformat(left['day'])-date.fromisoformat(right['day'])).days
            # Discard only the older unmatched post, keeping the newer one for the next pair.
            if gap < -30:
                i += 1
                continue
            if gap > 30:
                j += 1
                continue
            i += 1
            j += 1
            wins += right['er']>left['er']
            losses += right['er']<left['er']
    n = wins+losses
    probability = None
    if n:
        term = tail = 1
        for j in range(1,min(wins,losses)+1):
            term = term*(n-j+1)//j
            tail += term
        probability = min(1,2*tail/2**n)
    return dict(feature=feature, pairs=n, needed=TARGET_PAIRS, wins=wins,
                p=round(probability,6) if n else None,
                signal=n>=TARGET_PAIRS and probability<=.025)


def audience_changes(samples):
    if not samples:
        return {}
    last = samples[-1]
    result = dict(day=last['day'], sample=last['sample'], requested=last['requested'],
                  filled=last['filled'],blocked=last.get('blocked'),changes=[])
    if len(samples)>1 and samples[0]['filled'] and last['filled']:
        old = samples[0]
        result['since'] = old['day']
        before = {r['name']:r['count']/old['filled'] for r in old['topics']}
        for row in last['topics']:
            name = row['name']
            if name in before:
                diff = 100*(row['count']/last['filled']-before[name])
                result['changes'].append(dict(name=name,delta=round(diff,1)))
    return result


def library(gid, catalog, sizes):
    """Only share aggregate results. Never expose peer posts, notes, names or IDs."""
    def segment(n):
        return 0 if n<1000 else 1 if n<10000 else 2 if n<100000 else 3

    size = sizes.get(gid)
    mine = {t for p in catalog.get(gid,[]) for t in p['topics']}
    votes, similar = Counter(), 0
    for other, posts in catalog.items():
        if other==gid or size is None or sizes.get(other) is None or segment(size)!=segment(sizes[other]):
            continue
        if not any(mine.intersection(p['topics']) for p in posts):
            continue
        similar += 1
        ranked = describe(posts)['features'].get('format',[])
        if len(ranked)>1 and ranked[0]['er']>ranked[1]['er']:
            votes[ranked[0]['label']] += 1
    return dict(similar=similar, formats=[dict(name=k,count=n) for k,n in votes.most_common() if n>=2])


def plan(report, features, peers, forecasts, experiments):
    manager = report['manager']
    active = next((t for t in manager['log'] if t['status']=='active'),None)
    priorities = []
    if active:
        priorities.append('Жду итоговые данные до '+active['deadline']+'.' if report['today']>=active['end']
                          else 'До окончания проверки совета ('+active['end']+') сохраните остальные условия.')
    priorities += report['alerts'] + report['diagnostics']
    if not active and manager['topic'] in features['fatigue']:
        priorities.insert(0,'Сравните другую подачу темы «'+manager['topic']+'» при том же времени выхода.')
    if report['wall'] and (date.fromisoformat(report['today'])-date.fromisoformat(report['wall']['day'])).days>7:
        priorities.insert(0,'Стену не обновляли больше недели. Загрузите свежие посты перед выбором формата.')
    if not active and features['fatigue'] and manager['topic'] not in features['fatigue']:
        priorities.append('Проверьте новую подачу тем со снижением ER — '+', '.join(features['fatigue'])+'.')
    for test in experiments:
        if not active and test['signal']:
            feature = 'эмодзи' if test['feature']=='emoji' else 'хештеги'
            priorities.append(('Проверьте в новом тесте '+feature if test['wins']>test['pairs']/2
                               else 'Попробуйте убрать '+feature)+' при сохранении формата.')
    if not features['measured']:
        priorities.append('Загрузите публикации с доступными счётчиками реакций.')
    if forecasts['members']['series']<8:
        priorities.append('Обновляйте замеры участников ежедневно для оценки роста.')
    formats = features['features'].get('format',[])
    comparison = 'Сравните похожие публикации, меняя один признак.'
    if len(formats)>1 and formats[0]['er']>formats[-1]['er']:
        comparison = ('Сравните «'+formats[0]['label']+'» и «'+formats[-1]['label']+
                      '» по одной теме в одинаковое время. Измерьте ER через сутки.')
    elif peers['formats']:
        comparison = 'Проверьте формат «'+peers['formats'][0]['name']+'» из похожих групп на своей теме.'
    advice = active['advice'] if active else manager['advice']
    if not active and manager['action']=='timing':
        slots = features['features'].get('slot',[])
        if len(slots)>1 and slots[0]['er']>slots[1]['er']:
            advice += ' Лучший интервал по медиане ER — '+slots[0]['label']+' МСК.'
    goal = dict(growth='прирост подписчиков',reach='сумму дневных охватов',
                engagement='реакции на 100 охвата')[active['goal'] if active else manager['profile']['goal']]
    return dict(today=priorities[:3] or [advice], week=advice,
                month=['Зафиксируйте исходный показатель — '+goal+'.',
                       comparison,
                       'Повторите более удачный вариант на другой теме.',
                       'Сопоставьте '+goal+' с началом месяца и пересмотрите план.'])
