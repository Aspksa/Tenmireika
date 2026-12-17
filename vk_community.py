"""Read-only connection to one VK community. No message content is retained."""
import json
import re
from http.client import HTTPException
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
                5: 'Ключ недействителен. Проверьте ключ сообщества.',
                6: 'Слишком много запросов. Повторите позже.',
                7: 'Недостаточно прав у ключа сообщества.',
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


class Community:
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.key = ''
        self.group = None
        self.warning = False
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
                key = read_secret(path, data)
                if not key or not isinstance(data['group'], dict):
                    raise ValueError
                self.key, self.group = key, data['group']
            except (OSError, ValueError, KeyError, TypeError):
                self.warning = True

    def state(self):
        with self.lock:
            return {'group': self.group, 'readError': self.warning}

    def handle(self, data):
        if not isinstance(data, dict):
            raise ValueError
        action = data.get('action')
        with self.lock:
            if action == 'disconnect':
                self.path.unlink(missing_ok=True)
                self.key, self.group, self.warning = '', None, False
                return {'group': None}
            if action == 'connect':
                raw = data.get('key')
                if not isinstance(raw, str) or not re.fullmatch(r'[!-~]{1,8192}', raw.strip()):
                    raise VKError('Введите ключ доступа сообщества без пробелов.')
                key = raw.strip()
                permissions = request_vk('groups.getTokenPermissions', key)
                if not isinstance(permissions, dict) or type(permissions.get('mask')) is not int:
                    raise VKError('Нужен ключ доступа сообщества.')
            elif not self.key:
                raise VKError('Сначала подключите сообщество.')
            elif action == 'refresh':
                key = self.key
            elif action == 'unread':
                # VK requires at least one result. Discard items and keep only the total.
                result = request_vk('messages.getConversations', self.key, filter='unread', count=1)
                if not isinstance(result, dict) or type(result.get('count')) is not int:
                    raise VKError('Не удалось получить число диалогов.')
                return {'unread': result['count']}
            else:
                raise ValueError
            group = group_info(key)
            write_private(self.path, {'group': group, **protect_secret(key)})
            self.key, self.group, self.warning = key, group, False
            return {'group': group}
