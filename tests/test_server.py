import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import server


class ServerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'data' / 'test.sqlite3'
        server.initialize(self.path)
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)

    def test_persistence(self):
        local = dict(question='Проекты', answer='Команда', links=[1, 2], scope=0)
        first = server.process_turn(self.db, local, '', '')
        other = server.process_turn(self.db, local, '', '')
        server.process_turn(self.db, dict(local, id=first['id'], scope=2), '', '')
        server.initialize(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            chats = server.history(db)
        self.assertEqual([c['id'] for c in chats], [first['id'], other['id']])
        self.assertEqual(len(chats[0]['messages']), 4)
        self.assertEqual(chats[0]['scope'], 2)
        self.assertEqual(chats[0]['messages'][1]['links'], [1, 2])

    @patch('server.build_opener')
    def test_cloud(self, opener):
        def answer():
            return io.BytesIO(b'{"choices":[{"message":{"content":"OK"}}]}')
        call = opener.return_value.open
        call.side_effect = lambda *a, **kw: answer()
        turn = dict(question='Как начать?', context='Разработка', cloud=True)
        result = server.process_turn(self.db, turn, 'test-key', 'test-model')
        self.assertEqual(result['answer'], 'OK')
        local = dict(question='secret.txt', answer='Файл', links=[], id=result['id'])
        server.process_turn(self.db, local, 'test-key', 'test-model')
        turn.update(id=result['id'], question='А дальше?')
        server.process_turn(self.db, turn, 'test-key', 'test-model')
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, server.ENDPOINT)
        self.assertEqual(request.get_header('Authorization'), 'Bearer test-key')
        payload = json.loads(request.data)
        self.assertEqual(payload['model'], 'test-model')
        self.assertIn('Разработка', payload['messages'][0]['content'])
        self.assertEqual([m['content'] for m in payload['messages'][1:]],
                         ['Как начать?', 'OK', 'А дальше?'])
        self.assertNotIn('test-key', str(server.history(self.db)))

    @patch('server.build_opener')
    def test_rejection(self, opener):
        opener.return_value.open.side_effect = HTTPError(
            server.ENDPOINT, 401, 'private-key', {}, io.BytesIO(b'private-key'))
        turn = dict(question='Привет', context='Вся карта', cloud=True)
        with self.assertRaises(server.ClientError) as error:
            server.process_turn(self.db, turn, 'private-key', 'test-model')
        self.assertIn('401', str(error.exception))
        self.assertNotIn('private-key', str(error.exception))
        self.assertEqual(server.history(self.db), [])
        with self.assertRaises(server.ClientError):
            server.process_turn(self.db, turn, '', 'test-model')
        self.assertEqual(opener.return_value.open.call_count, 1)


if __name__ == '__main__':
    unittest.main()
