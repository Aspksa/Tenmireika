import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import server
from vk_community import Community, VKError


class PersonalityTests(unittest.TestCase):
    def test_existing_database_and_sender(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'test.db'
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE turns (id INTEGER PRIMARY KEY, chat, scope, question,
                                        answer, links, cloud, created_at);
                    INSERT INTO turns VALUES(1, 'a', 15, 'Привет', 'Привет', '[]', 0, '');
                """)
                server.initialize(path)
                self.assertEqual(server.history(db)[0]['messages'][1]['sender'], 'Tenmireika')
                profile = dict(name='Мира', character='Весёлая', style='Кратко', rules='Говори на ты')
                server.save_persona(db, profile)
                server.initialize(path)
                self.assertEqual(server.persona(db), profile)
                with patch('server.completion', return_value='Привет!') as call:
                    server.process_turn(db, dict(id='a', scope=16, question='Ты кто?',
                                                cloud=True, context='Личность'), 'test', 'test')
                    system = call.call_args.args[2][0]['content']
                    for text in profile.values():
                        self.assertIn(text, system)
                server.save_persona(db, dict(profile, name='Ася'))
                turn = dict(id='a', scope=17, question='ВК', answer='ВК', links=[16,17])
                server.process_turn(db, turn, '', '')
                self.assertEqual([msg['sender'] for msg in server.history(db)[0]['messages'][1::2]],
                                 ['Tenmireika', 'Мира', 'Ася'])
                with self.assertRaises(ValueError):
                    server.process_turn(db, dict(turn, scope=18), '', '')
                with self.assertRaises(server.ClientError):
                    server.save_persona(db, dict(profile, name='   '))


class CommunityTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / 'test.vk.json'

    @patch('vk_community.request_vk')
    def test_connect_replace_unread_and_disconnect(self, call):
        vk = Community(self.path)
        group = {'id': 42, 'name': 'Моя группа', 'members_count': 500}
        call.side_effect = [{'mask': 1}, {'groups': [group]}, VKError('Ошибка ключа'),
                            {'count': 5, 'items': [{'text': 'private'}]}, [group]]
        result = vk.handle({'action': 'connect', 'key': 'test-token'})
        self.assertEqual(result['group'], {'id': 42, 'name': 'Моя группа', 'members': 500})
        with self.assertRaises(VKError):
            vk.handle({'action': 'connect', 'key': 'invalid'})
        restored = Community(self.path)
        self.assertNotIn('test-token', json.dumps(restored.state()))
        self.assertEqual(restored.handle({'action': 'unread'}), {'unread': 5})
        call.assert_called_with('messages.getConversations', 'test-token', filter='unread', count=1)
        self.assertNotIn('private', self.path.read_text())
        self.assertEqual(restored.handle({'action': 'refresh'}), result)
        restored.handle({'action': 'disconnect'})
        self.assertFalse(self.path.exists())
        self.assertIsNone(restored.state()['group'])

    @patch('vk_community.build_opener')
    def test_vk_error_does_not_expose_secret(self, build):
        vk = Community(self.path)
        opener = build.return_value.open
        opener.return_value.__enter__.return_value.read.return_value = b'{"error":{"error_code":5,"error_msg":"private-token"}}'
        with self.assertRaises(VKError) as error:
            vk.handle({'action': 'connect', 'key': 'private-token'})
        self.assertNotIn('private-token', str(error.exception))
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.vk.com/method/groups.getTokenPermissions')
        self.assertEqual(request.get_method(), 'POST')
        self.assertFalse(self.path.exists())
