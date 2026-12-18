import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import luna
from project_settings import protect_secret, write_private
from vk_community import Community, VKError


def sample_vk(method, key, **params):
    if method == 'groups.getTokenPermissions':
        return {'mask': 1}
    if method == 'groups.getById':
        i = int(key[1:])
        return {'groups': [{'id': i, 'name': f'Группа {i}', 'members_count': 500+i}]}
    if method == 'groups.getMembers':
        return {'items': list(range(1, 21))}
    if method == 'users.get':
        return [{'id': i, 'interests': 'театр и кино, private-text', 'first_name': 'private-name',
                 'is_closed': i > 18, 'city': {'title': 'Москва' if i < 17 else 'Редкий'}}
                for i in range(1, 21)]
    if method == 'stats.get':
        return [{'period_from': (luna.today()-timedelta(days=i)).isoformat(),
                 'activity': {'likes': 10, 'comments': 2, 'copies': 0, 'subscribed': 2},
                 'visitors': {'visitors': 100-i}, 'reach': {'reach': 200-i}}
                for i in range(10)]
    raise AssertionError(method)


class LunaTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'test.vk.json'
        self.vk = Community(self.path)

    def test_backtest(self):
        def series(days):
            return [((luna.today()-timedelta(days=days-i)).isoformat(), 100+i) for i in range(days)]
        self.assertIsNone(luna.forecast(series(4)))
        model = luna.forecast(series(30))
        self.assertEqual(model['checks'], 26)
        self.assertEqual(model['estimate'], 130)
        self.assertEqual(model['date'], luna.today().isoformat())
        self.assertGreater(model['weights'][2], model['weights'][1])
        self.assertIsNone(luna.forecast(series(20)[:14]+series(20)[-3:]))

    @patch('vk_community.request_vk', side_effect=sample_vk)
    def test_migration_limit_and_replacement(self, call):
        one = sample_vk('groups.getById', 'g1')['groups'][0]
        write_private(self.path, {'group': one, **protect_secret('g1')})
        vk = Community(self.path)
        for i in range(2, 101):
            vk.handle({'action': 'connect', 'key': f'g{i}'})
        self.assertEqual(len(vk.state()['groups']), 100)
        with self.assertRaises(VKError):
            vk.handle({'action': 'connect', 'key': 'g101'})
        with self.assertRaises(VKError):
            vk.handle({'action': 'connect', 'id': 42, 'key': 'g29'})
        vk.handle({'action': 'connect', 'id': 42, 'key': 'g42'})
        vk.handle({'action': 'disconnect', 'id': 21})
        with self.assertRaises(VKError):
            vk.handle({'action': 'connect', 'key': 'g2'})
        vk.handle({'action': 'connect', 'key': 'g101'})
        restored = Community(self.path)
        ids = [g['id'] for g in restored.state()['groups']]
        self.assertEqual(len(ids), 100)
        self.assertNotIn(21, ids)
        self.assertIn(1, ids)
        self.assertIn(101, ids)
        self.assertNotIn('g101', json.dumps(restored.state()))

    @patch('vk_community.request_vk', side_effect=sample_vk)
    def test_reports_are_separate_and_aggregate_only(self, call):
        for i in [1,2]:
            self.vk.handle({'action': 'connect', 'key': f'g{i}'})
        self.vk.handle({'action': 'refresh', 'id': 1})
        sample = self.vk.handle({'action': 'audience', 'id': 1})['samples'][0]
        self.assertEqual(sample['sample'], 18)
        self.assertEqual(sample['matched'], 18)
        self.assertEqual(sample['cities'], [{'name': 'Москва', 'count': 16}])
        report = self.vk.handle({'action':'statistics', 'id':1, 'userKey':'personal-secret'})
        self.assertEqual(len(report['daily']), 10)
        self.assertEqual(report['daily'][-1], {'day': luna.today().isoformat(), 'members':501})
        self.assertEqual(report['models']['reach']['estimate'], 200)
        self.assertEqual(report['daily'][0]['copies'], 0)
        self.assertNotIn('unsubscribed', report['daily'][0])
        for file in self.path.parent.iterdir():
            for value in (b'personal-secret', b'private-text', b'private-name'):
                self.assertNotIn(value, file.read_bytes())
        other = self.vk.handle({'action': 'report', 'id': 2})
        self.assertEqual(len(other['daily']), 1)
        self.assertEqual(other['samples'], [])
        self.vk.handle({'action': 'disconnect', 'id': 1})
        self.assertFalse(self.vk.analytics.report(1)['daily'])
        self.assertEqual(self.vk.handle({'action':'report', 'id':2}), other)

    def test_small_sample_and_duplicates(self):
        data = luna.audience([{'id':i,'interests':'спорт'} for i in (0,1,1,2,3)])
        self.assertEqual(data['sample'], 4)
        self.assertFalse(data['topics'])
