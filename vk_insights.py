"""Local analytics. Only aggregate values and public post identifiers leave this module."""
import re
from collections import Counter
from datetime import datetime, timedelta
from statistics import mean, median

import luna


def number(value):
    return value if type(value) is int and value >= 0 else None


def sentiment(comments):
    """Count lexical signals only. Do not retain comment text or authors."""
    counts = Counter()
    for item in comments:
        if not isinstance(item, dict) or item.get('deleted'):
            continue
        text = item.get('text')
        if not isinstance(text, str) or not text.strip():
            continue
        text = text.lower().replace('ё', 'е')
        positive = re.search(r'\b(спасибо|класс|супер|отличн|крут|нравится|красив|прекрасн)|[👍❤🔥]', text)
        negative = re.search(r'\b(ужас|отврат|плох|кошмар|ненавиж|разочар|не нравится|обман)|👎', text)
        if 'не нравится' in text:
            positive = False
        counts['mixed' if bool(positive) == bool(negative) else 'positive' if positive else 'negative'] += 1
    return counts


def publications(items, gid, members):
    posts = {}
    for item in items[:30]:
        if not isinstance(item, dict) or item.get('owner_id') != -gid or item.get('is_deleted'):
            continue
        pid, stamp = number(item.get('id')), number(item.get('date'))
        if not pid or not stamp or pid in posts:
            continue
        try:
            when = datetime.fromtimestamp(stamp, luna.MSK)
        except (ValueError, OverflowError, OSError):
            continue
        if when.date() > luna.today():
            continue
        media = item.get('attachments')
        media = [a for a in media if isinstance(a,dict)] if isinstance(media,list) else []
        kinds = [a.get('type') for a in media]
        fmt = ('Видео' if 'video' in kinds else 'Фото' if 'photo' in kinds
               else 'Другое' if kinds else 'Текст')
        text = item.get('text')
        text = text.strip() if isinstance(text,str) else ''
        first = text.split('\n',1)[0].strip()
        headline = ('Вопрос' if '?' in first else 'С числом' if re.match(r'^\d',first)
                    else 'Отдельная строка' if '\n' in text and len(first)<=100 else 'Без заголовка')
        tags = [label for label, pattern in luna.TOPICS.items()
                if isinstance(text, str) and re.search(pattern, text.lower())]
        # Extract observable signals here, before discarding the text and poll answers.
        part = re.match(r'^(?:часть|выпуск)\s*№?\s*([123])\b', first, re.I)
        choice = any(a.get('type')=='poll' and isinstance(a.get('poll'),dict)
                     and isinstance(a['poll'].get('answers'),list) and len(a['poll']['answers'])==2 for a in media)
        post = {'id': pid, 'published':stamp, 'day': when.date().isoformat(), 'hour': when.hour, 'time': when.strftime('%H:%M'),
                'part':int(part[1]) if part else None, 'choice':choice,
                'share':bool(re.search(r'\b(?:поделитесь\s+(?:постом|записью)|сделайте\s+репост)\b',text,re.I)),
                'weekday': when.weekday(), 'format': fmt, 'topics': tags,
                'length': 'До 200 знаков' if len(text)<200 else '200–799 знаков' if len(text)<800 else 'От 800 знаков',
                'headline': headline, 'slot': f'{when.hour//4*4:02}–{when.hour//4*4+3:02} ч',
                'emoji': 'Есть' if re.search(r'[\U0001f300-\U0001faff\u2600-\u27bf]',text) else 'Нет',
                'hashtags': 'Есть' if re.search(r'(?<!\w)#\w+',text) else 'Нет'}
        for field in ('views', 'likes', 'comments', 'reposts'):
            source = item.get(field)
            post[field] = number(source.get('count')) if isinstance(source, dict) else None
        actions = [post[key] for key in ('likes', 'comments', 'reposts')]
        post['er'] = round(100 * sum(actions) / members, 3) if members and None not in actions else None
        posts[pid] = post
    return sorted(posts.values(), key=lambda p: (p['day'], p['hour'], p['id']), reverse=True)


def projections(history):
    """Extrapolate the median daily gain from complete, recent weeks."""
    end = luna.today()
    weeks = []
    for offset in range(0, 84, 7):
        days = [(end - timedelta(days=i)).isoformat() for i in range(offset, offset + 8)]
        values = [history.get(day, {}).get('members') for day in days]
        if None in values:
            break
        weeks.append((values[0] - values[-1]) / 7)
    if not weeks:
        return []
    last = history[end.isoformat()]['members']
    return [{'days': horizon, 'estimate': max(0, round(last + median(weeks) * horizon)),
             'weeks': len(weeks), 'date': (end + timedelta(days=horizon)).isoformat()}
            for horizon in (7, 30, 90) if len(weeks) * 7 >= horizon / 2]


def digest(history, days):
    """Latest day / rolling week, never fill missing days with zero."""
    end = luna.today()
    rows = [history.get((end - timedelta(days=i)).isoformat(), {}) for i in range(days+1)]
    start, last = rows[-1].get('members'), rows[0].get('members')
    result = {'days': days, 'delta': last - start if None not in (start, last) else None}
    for key in ('reach', 'subscribed', 'unsubscribed', 'likes', 'comments', 'copies'):
        values = [row[key] for row in rows[1:] if key in row]
        result[key] = sum(values) if len(values) == days else None
    return result


def signals(history):
    end = luna.today()
    alerts = []
    rows = [history.get((end - timedelta(days=i)).isoformat(), {}) for i in range(9)]
    if all('reach' in r for r in rows[1:]):
        base = mean(r['reach'] for r in rows[2:])
        if base and rows[1]['reach'] <= .7 * base:
            drop = round(100 * (1 - rows[1]['reach'] / base))
            alerts.append(f'Вчера охват упал на {drop}% к среднему за 7 предыдущих дней. '
                          'Сравните частоту и формат постов, проверьте источники трафика.')
    if all('members' in r for r in rows):
        gains = [a['members'] - b['members'] for a, b in zip(rows, rows[1:])]
        typical = median(abs(n) for n in gains[1:])
        if abs(gains[0]) >= max(5, 3 * typical):
            alerts.append(f'Необычное изменение аудитории за сутки ({gains[0]:+d}). '
                          'Сверьте с рекламными кампаниями и статистикой вступлений и выходов.')
    return alerts


def diagnostics(history):
    """Offer hypotheses only for two adjacent complete weeks with comparable counters."""
    end = luna.today()
    rows = [history.get((end - timedelta(days=i)).isoformat(), {}) for i in range(1, 15)]
    names = ('likes', 'comments', 'copies', 'reach')
    if not all(all(k in row for k in names) for row in rows):
        return []

    def totals(week):
        return sum(row['reach'] for row in week), sum(row[k] for row in week for k in names[:3])

    reach, actions = totals(rows[:7])
    old_reach, old_actions = totals(rows[7:])
    if not old_actions or not old_reach or actions >= old_actions:
        return []
    notes = [f'За 7 полных дней реакций стало меньше на {100*(1-actions/old_actions):.1f}% к предыдущей неделе.']
    if reach < old_reach:
        notes.append(f'Сумма охватов снизилась на {100*(1-reach/old_reach):.1f}%. '
                     'Проверьте частоту выхода постов и объём продвижения.')
    if reach and actions/reach < old_actions/old_reach:
        notes.append('Реакций на 100 охвата стало меньше. Сравните темы и форматы при похожем охвате.')
    if all('hidden' in row for row in rows) and (
            sum(r['hidden'] for r in rows[:7]) > sum(r['hidden'] for r in rows[7:])):
        notes.append('Скрытий стало больше. Проверьте повторяющиеся темы и рекламные публикации.')
    return notes


def compare(history, wall):
    weekly = digest(history, 7)
    posts = wall.get('posts', [])
    rates = [post['er'] for post in posts if post['er'] is not None]
    return {'growth': weekly['delta'], 'reach': weekly['reach'],
            'er': round(mean(rates), 3) if rates else None, 'postDay': wall.get('day'),
            'alerts': signals(history)}
