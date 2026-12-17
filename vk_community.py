"""Read-only connection to up to 100 VK communities. No message content is retained."""
import json
import re
from http.client import HTTPException
from datetime import datetime, time, timedelta

import luna
from threading import Lock
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from project_settings import protect_secret, read_secret, write_private


class VKError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request_vk(method, key, **params):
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
    if type(group.get('id')) is not int or not isinstance(group.get('name'), str):
        raise VKError('Неверные данные сообщества.')
    members = group.get('members_count')
    return {'id': group['id'], 'name': group['name'],
            'members': members if type(members) is int else None}


def token(value):
    if not isinstance(value, str) or not re.fullmatch(r'[!-~]{1,8192}', value.strip()):
        raise VKError('Введите ключ доступа без пробелов.')
    return value.strip()


def member_sample(key, gid):
    members = request_vk('groups.getMembers', key, group_id=gid, count=1000, sort='id_asc')
    if not isinstance(members, dict) or not isinstance(members.get('items'), list):
        raise VKError('ВК не вернул список участников.')
    ids = [item.get('id') if isinstance(item, dict) else item for item in members['items'][:1000]]
    ids = [str(uid) for uid in ids if type(uid) is int and uid > 0]
    if not ids:
        raise VKError('Нет доступных участников для анализа.')
    people = request_vk('users.get', key, user_ids=','.join(ids),
                        fields='city,interests,activities,music,books,movies,games')
    if not isinstance(people, list):
        raise VKError('ВК не вернул данные открытых анкет.')
    return {'requested': len(ids), **luna.audience(people)}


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


class Community:
    LIMIT = 100

    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.groups = {}
        self.protected = {}
        self.warning = False
        self.analytics = luna.Analytics(path.with_suffix('.sqlite3'))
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
                'group': selected or next((v[0] for v in self.groups.values()), None)}

    def state(self):
        with self.lock:
            return self._summary()

    def _store(self, group, key):
        gid = group['id']
        day = luna.today().isoformat()
        if group['members'] is not None:
            self.analytics.record(gid, 'members', {day: {'members': group['members']}})
        else:
            day = None
        self._save({**self.groups, gid: (group, key, day)})
        return self._summary(group)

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
            if action == 'disconnect':
                self._save({i: value for i, value in self.groups.items() if i != gid})
                self.analytics.forget(gid)
                return self._summary()
            if action == 'refresh':
                updated = group_info(key)
                if updated['id'] != gid:
                    raise VKError('ВК вернул другую группу.')
                return self._store(updated, key)
            if action == 'unread':
                result = request_vk('messages.getConversations', key, filter='unread', count=1)
                if not isinstance(result, dict) or type(result.get('count')) is not int:
                    raise VKError('Не удалось получить число диалогов.')
                return {'unread': result['count']}
            if action == 'audience':
                sample = member_sample(key, gid)
                self.analytics.record(gid, 'audience', {luna.today().isoformat(): sample})
            elif action == 'statistics':
                periods = stats(token(data.get('userKey')), gid)
                self.analytics.record(gid, 'stats', periods)
            elif action != 'report':
                raise ValueError
            return self.analytics.report(gid)
