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

    def test_learned_topics(self):
        def update(titles, section=2, action='add'):
            return server.update_topics(self.db, dict(section=section, action=action, titles=titles))
        update(['Нейросеть', 'Съёмка'])
        self.assertEqual(len(update(['съемка', 'НЕЙРОСЕТЬ'], 3)), 2)
        server.initialize(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(server.topics(db)[1], {'section': 2, 'title': 'Съёмка'})
        self.assertEqual(len(update(['съёмка'], action='remove')), 1)
        for invalid in [[], ['x'*51], ['Тема', '<script>'], ['\n']]:
            with self.assertRaises(ValueError):
                update(invalid)
        self.assertEqual(len(server.topics(self.db)), 1)
        with self.assertRaises(ValueError):
            update(['Ошибка'], 18)
        for i in range(15):
            update([f'Тема {i}'])
        self.assertEqual(len(server.topics(self.db)), server.MAX_TOPICS)

    @patch('server.completion', return_value='Готово')
    def test_cloud_source_consent_and_history(self, completion):
        source = dict(kind='vk', content='Охват за 2026-03-10 — 18705')
        turn = dict(question='Какой охват?', context='ВК', cloud=True, source=source)
        with self.assertRaises(server.ClientError):
            server.process_turn(self.db, turn, 'key', 'model')
        completion.assert_not_called()
        source['approved'] = True
        result = server.process_turn(self.db, turn, 'key', 'model')
        messages = completion.call_args.args[2]
        self.assertIn(source['content'], messages[-1]['content'])
        self.assertNotIn('18705', messages[0]['content'])
        self.assertNotIn('18705', str(server.history(self.db)))
        del turn['source']
        server.process_turn(self.db, dict(turn,id=result['id']), 'key', 'model')
        self.assertNotIn('18705', str(completion.call_args))

    @patch('server.completion')
    def test_entire_file_and_failure(self, completion):
        content = 'я'*server.CHUNK_SIZE+'🙃'+'b'*server.CHUNK_SIZE+'END'
        turn = dict(question='Найди конец', context='Карта', cloud=True,
                    source=dict(kind='file', content=content, approved=True))
        completion.side_effect = ['first', server.ClientError(502, 'Ошибка API')]
        with self.assertRaisesRegex(server.ClientError, '2 из 3'):
            server.process_turn(self.db, turn, 'key', 'model')
        self.assertFalse(server.history(self.db))
        completion.reset_mock()
        completion.side_effect = ['first', 'second', 'last', 'Итог']
        server.process_turn(self.db, turn, 'key', 'model')
        requests = [call.args[2][-1]['content'] for call in completion.call_args_list]
        self.assertEqual(len(requests), 4)
        self.assertEqual(''.join(text.split('\n', 2)[2] for text in requests[:-1]), content)
        self.assertTrue(all(note in requests[-1] for note in ['first', 'second', 'last']))
        self.assertNotIn('END', str(server.history(self.db)))
        for invalid in ['я'*100001, '\0', ' ']:
            turn['source']['content'] = invalid
            with self.assertRaises((server.ClientError, ValueError)):
                server.process_turn(self.db, turn, 'key', 'model')
        self.assertEqual(completion.call_count, 4)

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
