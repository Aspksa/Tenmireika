import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from project_settings import ProjectSettings
from server import chat_models


class SettingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'settings.json'

    def load(self, key=''):
        return ProjectSettings(self.path, key, 'default/model')

    def test_restart_change_and_delete(self):
        data = dict(key='fake-key', model='vendor/model-1', enabled=True)
        self.load().update(data)
        if os.name == 'nt':
            self.assertNotIn('fake-key', self.path.read_text())
        else:
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        settings = self.load()
        self.assertNotIn('fake-key', str(settings.public()))
        self.assertEqual(settings.snapshot(), ('fake-key', 'vendor/model-1'))
        settings.update(dict(data, model='vendor/model-2', key=''))
        self.assertEqual(self.load().snapshot(), ('fake-key', 'vendor/model-2'))
        settings.update(dict(data, enabled=False, key='new-key'))
        self.assertEqual(self.load().snapshot()[0], '')
        settings.update(dict(data, key=''))
        self.assertEqual(self.load().snapshot()[0], 'new-key')
        settings.update(dict(data, remove=True))
        self.assertFalse(self.load().public()['hasKey'])
        self.assertNotIn('new-key', self.path.read_text())

    def test_invalid_key_and_unwritable_file(self):
        settings = self.load()
        data = dict(key='fake-key', model='vendor/chat', enabled=True)
        for key in ('', 'bad key', 'test\nsecret'):
            with self.assertRaises(ValueError):
                settings.update(dict(data, key=key))
        with patch('project_settings.os.replace', side_effect=OSError):
            with self.assertRaises(OSError):
                settings.update(data)
        self.assertEqual(list(self.path.parent.iterdir()), [])
        self.assertFalse(settings.public()['hasKey'])

    def test_environment_key_not_written(self):
        settings = self.load('session-only')
        settings.update(dict(model='vendor/chat', enabled=True))
        self.assertEqual(settings.snapshot()[0], 'session-only')
        self.assertNotIn('session-only', self.path.read_text())
        self.assertFalse(self.load().public()['hasKey'])

    @patch('server.build_opener')
    def test_only_chat_models(self, opener):
        entries = [
            {'id': 'test/embedding', 'metadata': {'type': 'embedding'}},
            {'id': 'test/speech', 'metadata': {'endpoints': [{'path': '/v1/audio'}]}},
            {'id': 'test/model', 'metadata': {'endpoints': [{'path': '/v1/chat/completions'}]}},
            {'id': 'test/model'},
        ]
        call = opener.return_value.open
        call.return_value = io.BytesIO(json.dumps({'data': entries}).encode())
        self.assertEqual(chat_models(), ['test/model'])
        self.assertIsNone(call.call_args.args[0].get_header('Authorization'))
