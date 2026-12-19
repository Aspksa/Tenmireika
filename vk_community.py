"""Read-only connection to up to 100 VK communities. No message content is retained."""
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, time, timedelta
from http.client import HTTPException
from threading import Event, Lock
from time import sleep, monotonic
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

import luna
import luna_tracking
import vk_insights
from luna_worker import Worker
from project_settings import protect_secret, read_secret, write_private


class VKError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


_rate_lock = Lock()
_next_request = 0.0


def request_vk(method, key, **params):
    global _next_request
    with _rate_lock:
        sleep(max(0, _next_request-monotonic()))
        _next_request = monotonic()+.4
    payload = urlencode(dict(params, access_token=key, v='5.199')).encode()
    request = Request('https://api.vk.com/method/' + method, payload)
    try:
        with build_opener(NoRedirect).open(request, timeout=12) as result:
            data = json.load(result)
        if 'error' in data:
            code = data['error']['error_code']
            messages = {
                5: 'Ключ ВК недействителен или истёк.',
                6: 'Слишком много запросов. Повторите позже.',
                7: 'У ключа ВК недостаточно прав.',
                15: 'Нет доступа. Проверьте права ключа сообщества.',
                27: 'Нужен действующий ключ сообщества ВК.',
                917: 'Нет доступа к сообщениям сообщества.',
            }
            raise VKError(messages.get(code, 'ВК отклонил запрос. Проверьте ключ и права.'))
        return data['response']
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        raise VKError('Не удалось получить ответ от ВК. Попробуйте позже.') from None


def group_info(key):
    # With a community token and no group_id, VK returns its own community.
    response = request_vk('groups.getById', key, fields='members_count')
    groups = response.get('groups') if isinstance(response, dict) else response
    if not isinstance(groups, list) or len(groups) != 1 or not isinstance(groups[0], dict):
        raise VKError('ВК не вернул данные сообщества.')
    group = groups[0]
    if type(group.get('id')) is not int or group['id'] <= 0 or not isinstance(group.get('name'), str):
        raise VKError('Неверные данные сообщества.')
    members = group.get('members_count')
    return {'id': group['id'], 'name': group['name'],
            'members': vk_insights.number(members)}


def token(value):
    if not isinstance(value, str) or not re.fullmatch(r'[!-~]{1,8192}', value.strip()):
        raise VKError('Введите ключ доступа без пробелов.')
    return value.strip()


def member_sample(key, gid, cancelled=None):
    members = request_vk('groups.getMembers', key, group_id=gid, count=1000, sort='id_asc')
    if not isinstance(members, dict) or not isinstance(members.get('items'), list):
        raise VKError('ВК не вернул список участников.')
    ids = [item.get('id') if isinstance(item, dict) else item for item in members['items'][:1000]]
    ids = list(dict.fromkeys(str(uid) for uid in ids if type(uid) is int and uid > 0))
    if not ids:
        raise VKError('Нет доступных участников для анализа.')
    if cancelled and cancelled():
        return
    people = request_vk('users.get', key, user_ids=','.join(ids),
                        fields='sex,bdate,country,last_seen,city,interests,activities,music,books,movies,games')
    if not isinstance(people, list):
        raise VKError('ВК не вернул данные открытых анкет.')
    allowed = set(ids)
    profiles = [p for p in people if isinstance(p, dict) and str(p.get('id')) in allowed]
    return {'requested': len(ids), **luna.audience(profiles)}


def stats(key, gid):
    end = luna.today()
    midnight = datetime.combine(end, time.min, tzinfo=luna.MSK)
    response = request_vk('stats.get', key, group_id=gid, interval='day',
                          timestamp_from=int((midnight - timedelta(days=90)).timestamp()),
                          timestamp_to=int(midnight.timestamp()) - 1, intervals_count=90,
                          stats_groups='reach,visitors,activity', extended=1)
    periods = luna.normalize_stats(response, end) if isinstance(response, list) else {}
    if not periods:
        raise VKError('Нет статистики за последние 90 полных дней. Проверьте права на статистику.')
    return periods


def wall_sample(key, gid, members, cancelled=None):
    response = request_vk('wall.get', key, owner_id=-gid, filter='owner', count=30)
    if not isinstance(response, dict) or not isinstance(response.get('items'), list):
        raise VKError('Не удалось получить публикации группы.')
    posts = vk_insights.publications(response['items'], gid, members)
    if not posts:
        raise VKError('Нет доступных публикаций сообщества.')
    if cancelled and cancelled():
        return
    warnings = []
    try:
        reach = request_vk('stats.getPostReach', key, owner_id=-gid,
                           post_ids=','.join(str(p['id']) for p in posts))
        if not isinstance(reach, list):
            raise VKError()
        by_id = {r['post_id']: r for r in reach
                 if isinstance(r, dict) and type(r.get('post_id')) is int}
        for post in posts:
            row = by_id.get(post['id'], {})
            total = vk_insights.number(row.get('reach_total'))
            post['reach'] = total if total is not None else vk_insights.number(row.get('reach_total_count'))
            for field in luna_tracking.REACH_SOURCES:
                post[field] = vk_insights.number(row.get(field))
    except VKError:
        warnings.append('Охваты постов недоступны. Проверьте право на статистику.')
    tone = Counter()
    for post in [p for p in posts if p['comments']][:3]:
        if cancelled and cancelled():
            return
        try:
            result = request_vk('wall.getComments', key, owner_id=-gid, post_id=post['id'],
                                count=100, sort='desc')
            if not isinstance(result, dict) or not isinstance(result.get('items'), list):
                raise VKError()
            tone.update(vk_insights.sentiment(result['items'][:100]))
        except VKError:
            warnings.append('Комментарии загружены не полностью. Проверьте доступ к стене.')
            break
    return {'posts': posts, 'members': members, 'tone': tone, 'warnings': warnings}


class Community:
    LIMIT = 100

    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.groups = {}
        self.protected = {}
        self.warning = False
        self.analytics = luna.Analytics(path.with_suffix('.sqlite3'))
        self.daily = self.analytics.daily_enabled()
        self.wake = Event()
        self.stopped = Event()
        self.failures = set()
        self.worker = Worker(self)
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
                # Preserve the single-group format until the first successful write.
                entries = data['groups'] if 'groups' in data else [data]
                if not isinstance(entries, list) or not 1 <= len(entries) <= self.LIMIT:
                    raise ValueError
                restored = {}
                for entry in entries:
                    group = entry['group']
                    gid = group['id']
                    if type(gid) is not int or gid in restored or not isinstance(group['name'], str):
                        raise ValueError
                    restored[gid] = (group, token(read_secret(path, entry)), entry.get('observed'))
                    self.protected[gid] = {field: entry[field] for field in ('key','dpapi') if field in entry}
                self.groups = restored
            except (OSError, ValueError, KeyError, TypeError, VKError):
                self.warning = True

    def _save(self, groups):
        protected = {}
        if groups:
            entries = []
            for gid, (group, key, stamp) in groups.items():
                # Keep unchanged DPAPI blobs when collecting daily member counts.
                previous = self.groups.get(gid)
                protected[gid] = self.protected[gid] if previous and previous[1] == key else protect_secret(key)
                entries.append({'group': group, 'observed': stamp, **protected[gid]})
            write_private(self.path, {'groups': entries})
        else:
            self.path.unlink(missing_ok=True)
        self.groups = groups
        self.protected = protected

    def _summary(self, selected=None):
        items = [dict(group, observed=stamp) for group, _, stamp in self.groups.values()]
        return {'groups': items, 'limit': self.LIMIT, 'readError': self.warning,
                'daily': self.daily, 'autopilot': len(self.worker.enabled), 'failed': sorted(self.failures),
                'group': selected or next((v[0] for v in self.groups.values()), None)}

    def state(self):
        with self.lock:
            return dict(self._summary(), flagged=self.analytics.flagged())

    def _store(self, group, key):
        gid = group['id']
        day = luna.today().isoformat()
        if group['members'] is not None:
            self.analytics.record(gid, 'members', {day: {'members': group['members']}})
        else:
            day = None
        self._save({**self.groups, gid: (group, key, day)})
        self.failures.discard(gid)
        return self._summary(group)

    def collect_due(self):
        with self.lock:
            entries = list(self.groups.items())
        for gid, entry in entries:
            with self.lock:
                if not self.daily or self.stopped.is_set():
                    break
                if gid in self.worker.enabled or self.groups.get(gid) is not entry or entry[2] == luna.today().isoformat():
                    continue
            try:
                # A slow VK response must not block other groups or revive a removed key.
                updated = group_info(entry[1])
                with self.lock:
                    if self.groups.get(gid) is entry and self.daily and not self.stopped.is_set():
                        if updated['id'] != gid or updated['members'] is None:
                            raise VKError()
                        self._store(updated, entry[1])
            except (VKError, OSError, sqlite3.Error):
                with self.lock:
                    if self.groups.get(gid) is entry:
                        self.failures.add(gid)
            if self.stopped.wait(.45):
                break

    def schedule(self):
        next_daily = 0
        while not self.stopped.is_set():
            self.wake.clear()
            try:
                if self.daily and monotonic() >= next_daily:
                    self.collect_due()
                    next_daily = monotonic()+3600
                elif not self.daily:
                    next_daily = 0
                self.worker.tick()
                self.worker.error = ''
            except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, ArithmeticError):
                self.worker.error = 'Сбой планировщика. Повтор через 15 секунд.'
            self.wake.wait(15)

    def comparison(self):
        rows = []
        for gid, (group, _, observed) in self.groups.items():
            history, _, wall = self.analytics.records(gid)
            rows.append(dict(group, observed=observed, **vk_insights.compare(history, wall)))
        return {'groups': rows, 'today': luna.today().isoformat()}

    def _report(self, group, data):
        return self.analytics.report(group['id'], group=group, request=data)

    def handle(self, data):
        if not isinstance(data, dict):
            raise ValueError
        action = data.get('action')
        gid = data.get('id')
        if gid is not None and type(gid) is not int:
            raise ValueError
        with self.lock:
            if self.warning:
                raise VKError('Файл подключения ВК не читается. Проверьте резервную копию и учётную запись.')
            if action == 'labPulse':
                return self.worker.summary()
            if action == 'state':
                return dict(self._summary(), flagged=self.analytics.flagged())
            if action == 'schedule':
                if type(data.get('enabled')) is not bool:
                    raise ValueError
                self.daily = self.analytics.daily_enabled(data['enabled'])
                self.wake.set()
                return self._summary()
            if action == 'compare':
                return self.comparison()
            if action == 'connect':
                if gid is None and len(self.groups) >= self.LIMIT:
                    raise VKError('Уже подключено 100 групп. Отключите одну, чтобы добавить другую.')
                key = token(data.get('key'))
                permissions = request_vk('groups.getTokenPermissions', key)
                if not isinstance(permissions, dict) or type(permissions.get('mask')) is not int:
                    raise VKError('Нужен ключ доступа сообщества.')
                group = group_info(key)
                if gid is not None and (gid not in self.groups or gid != group['id']):
                    raise VKError('Ключ принадлежит другой группе. Используйте «Добавить».')
                if gid is None and group['id'] in self.groups:
                    raise VKError('Группа уже подключена. Выберите её для замены ключа.')
                return self._store(group, key)
            if gid is None and len(self.groups) == 1:
                gid = next(iter(self.groups))
            if gid not in self.groups:
                raise VKError('Выберите подключённую группу.')
            group, key, _ = self.groups[gid]
            if action in ('labStatus','labKey','labSwitch','labRun'):
                return self.worker.handle(gid,data)
            if action in ('lunaSave','lunaStart','lunaCancel'):
                try:
                    return self._report(group, data)
                except ValueError:
                    raise VKError('Проверьте настройки Луны и обновите отчёт группы.') from None
            if action == 'export':
                return group, self.analytics.report(gid)
            if action == 'disconnect':
                self._save({i: value for i, value in self.groups.items() if i != gid})
                self.failures.discard(gid)
                self.worker.clear(gid)
                self.analytics.forget(gid)
                return self._summary()
            if action == 'refresh':
                try:
                    updated = group_info(key)
                    if updated['id'] != gid or updated['members'] is None:
                        raise VKError('ВК не вернул число участников выбранной группы.')
                except VKError:
                    self.analytics.failed(gid,'members')
                    raise
                return self._store(updated, key)
            if action == 'unread':
                result = request_vk('messages.getConversations', key, filter='unread', count=1)
                if not isinstance(result, dict) or type(result.get('count')) is not int:
                    raise VKError('Не удалось получить число диалогов.')
                return {'unread': result['count']}
            if action == 'wall':
                entry = self.groups[gid]
            elif action == 'audience':
                sample = member_sample(key, gid)
                self.analytics.record(gid, 'audience', {luna.today().isoformat(): sample})
            elif action == 'statistics':
                try:
                    periods = stats(token(data.get('userKey')), gid)
                except VKError:
                    self.analytics.failed(gid,'stats')
                    raise
                self.analytics.record(gid, 'stats', periods)
            elif action != 'report':
                raise ValueError
            if action != 'wall':
                return self._report(group, data)
        try:
            wall = wall_sample(token(data.get('userKey')), gid, group.get('members'))
        except VKError:
            with self.lock:
                if self.groups.get(gid) is entry:
                    self.analytics.failed(gid,'wall')
            raise
        with self.lock:
            if self.groups.get(gid) is not entry:
                raise VKError('Подключение изменилось. Повторите загрузку.')
            self.analytics.record(gid, 'wall', {luna.today().isoformat(): wall})
            return self._report(group, data)
