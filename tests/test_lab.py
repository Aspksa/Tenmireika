import json
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import luna
import luna_lab as lab
import luna_store as store
from tests.test_dashboard import dashboard_vk, stamp
from vk_community import Community, VKError


class LearningTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'test.vk.json'
        self.vk = Community(self.path)
        self.worker = self.vk.worker
        with patch('vk_community.request_vk',side_effect=dashboard_vk):
            self.vk.handle(dict(action='connect',key='g1'))

    def status(self):
        return self.vk.handle(dict(action='labStatus',id=1))

    def enable(self):
        self.vk.handle(dict(action='labSwitch',id=1,enabled=True))
        self.vk.wake.clear()

    def test_schedule_and_key_lifetime(self):
        self.enable()
        with patch('vk_community.request_vk',side_effect=dashboard_vk) as api:
            self.worker.tick()
            self.assertNotIn('wall.get',[r.args[0] for r in api.call_args_list])
            self.assertTrue(self.status()['latest'])
            self.vk.handle(dict(action='labKey',key='private-key',id=1))
            self.vk.wake.clear()
            self.worker.tick()
            n = api.call_count
            self.worker.tick()
            self.assertEqual(api.call_count,n)
            self.assertIn('wall.get',[r.args[0] for r in api.call_args_list])
            self.assertIn('stats.get',[r.args[0] for r in api.call_args_list])
            self.assertTrue(self.status()['key'])
            self.assertNotIn('private-key',json.dumps(self.status()))
        restored = Community(self.path).handle(dict(action='labStatus',id=1))
        self.assertTrue(restored['enabled'])
        self.assertFalse(restored['key'])
        for path in self.path.parent.rglob('*.sqlite3'):
            for private in (b'private-text',b'private-comment',b'private-key'):
                self.assertNotIn(private,path.read_bytes())
        self.assertEqual(len(list(self.path.parent.glob('*.backups/*.sqlite3'))),1)

    def test_stop_in_flight(self):
        self.enable()

        def cancel(method,key,**kwargs):
            self.vk.handle(dict(action='labSwitch',enabled=False,id=1))
            return {'groups':[{'id':1,'name':'Новая','members_count':9999}]}

        with patch('vk_community.request_vk',side_effect=cancel):
            self.worker.execute(1,['members'])
        self.assertFalse(self.status()['enabled'])
        self.assertEqual(self.vk.state()['group']['members'],501)

    def test_backoff_and_recovery(self):
        self.enable()
        with patch('vk_community.request_vk',side_effect=VKError('Нет доступа.')):
            self.worker.execute(1,['members'])
        self.assertTrue(self.status()['events'][0]['status']=='error')
        first = next(j for j in self.status()['jobs'] if j['kind']=='members')
        self.assertEqual(first['retries'],1)
        with patch('vk_community.request_vk',side_effect=dashboard_vk):
            self.worker.execute(1,['members'])
        self.assertEqual(self.status()['events'][0]['status'],'ok')
        self.assertIn('восстановлена',self.status()['events'][0]['detail'])
        self.assertEqual(next(j for j in self.status()['jobs'] if j['kind']=='members')['retries'],0)

    def test_offline_training_and_removal(self):
        self.vk.analytics.record(1,'members',{stamp(i):{'members':500-i} for i in range(60)})
        self.vk.handle(dict(action='labRun',id=1))
        with patch('vk_community.request_vk') as api:
            self.worker.tick()
            api.assert_not_called()
        result = self.status()['latest']
        self.assertEqual(result['models']['members']['series'],60)
        self.assertGreater(len(result['models']['members']['forecasts']),2)
        self.vk.handle(dict(action='disconnect',id=1))
        with closing(sqlite3.connect(self.vk.analytics.path)) as db:
            self.assertIsNone(store.status(db,1)['latest'])
            self.assertFalse(store.versions(db,1))

    def test_seven_horizons_and_gaps(self):
        history = {stamp(i):dict(members=1000-i,views=5,reach=10,likes=1,comments=0,copies=0,
                                 unsubscribed=0) for i in range(760)}
        result = lab.train(history,luna.today(),{})
        for values in result.values():
            self.assertEqual(tuple(p['days'] for p in values['forecasts']),lab.HORIZONS)
            for forecast in values['forecasts']:
                self.assertLessEqual(forecast['low'],forecast['estimate'])
                self.assertLessEqual(forecast['estimate'],forecast['high'])
        self.assertEqual(result['engagement']['forecasts'][0]['estimate'],10)
        del history[stamp(3)]
        self.assertFalse(lab.train(history,luna.today(),{})['members']['forecasts'])

    def test_pairs_and_success(self):
        posts = [dict(id=i,topics=['Спорт'],day=stamp(2),format='Фото',slot='12–15 ч',
                      emoji='Есть' if i%2 else 'Нет',er=10 if i%2 else 1)
                 for i in range(lab.TARGET_PAIRS*2)]
        result = lab.experiment(posts,'emoji')
        self.assertTrue(result['signal'])
        self.assertEqual(result['pairs'],lab.TARGET_PAIRS)
        self.assertFalse(lab.experiment(posts[:-2],'emoji')['signal'])
        self.assertIsNotNone(lab.success(posts,'Фото'))
        self.assertIsNone(lab.success(posts[:15],'Фото'))
        for p in posts[::2]:
            p['topics'] = ['Природа']
        self.assertEqual(lab.experiment(posts,'emoji')['pairs'],0)

    def test_library_and_audience(self):
        posts = [dict(topics=['Спорт'],format=f,er=v) for f,v in [('Фото',2),('Видео',3)]*3]
        catalog = {i:posts for i in range(1,5)}
        result = lab.library(1,catalog,{1:42,2:80,3:200,4:13000})
        self.assertEqual(result,dict(similar=2,formats=[dict(name='Видео',count=2)]))
        samples = [dict(day=stamp(10-n),sample=10,requested=12,filled=10,
                        topics=[dict(name='Спорт',count=n)]) for n in (5,8)]
        self.assertEqual(lab.audience_changes(samples)['changes'][0]['delta'],30)

    def test_autopilot_without_browser(self):
        from server import create_server
        from threading import Thread
        self.enable()
        with patch('vk_community.request_vk',side_effect=dashboard_vk), \
                create_server(0,self.path.parent/'test.sqlite3') as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                for _ in range(150):
                    state = server.vk.handle(dict(action='labStatus',id=1))
                    if state['latest']:
                        break
                    server.vk.stopped.wait(.02)
                self.assertTrue(state['latest']['audience']['sample'])
                self.assertTrue(state['backup'])
                self.assertTrue(all(j['due'] for j in state['jobs'] if j['kind'] not in store.USER_KEY))
            finally:
                server.shutdown()
                thread.join()

    def test_revocation_during_wall(self):
        self.enable()
        self.vk.handle(dict(action='labKey',key='test',id=1))

        def cancel(method,key,**kwargs):
            self.vk.handle(dict(action='labKey',key='',id=1))
            return dashboard_vk(method,key,**kwargs)

        with patch('vk_community.request_vk',side_effect=cancel) as api:
            self.worker.execute(1,['wall'])
            self.assertEqual(api.call_count,1)
        self.assertFalse(self.vk.analytics.records(1)[2])
        self.assertFalse(self.status()['events'])

    def test_frozen_model_and_rollback(self):
        import random
        rng = random.Random(3)
        history = {stamp(79-i):dict(members=rng.randrange(50)) for i in range(80)}
        frozen = dict(weights=[.1,.7,.1,.1],method='Смесь')
        for age,expected in [(1,False),(30,True)]:
            old = {('members',1):[(luna.today()-timedelta(days=age),frozen)]}
            prediction = lab.train(history,luna.today(),old)['members']['forecasts'][0]
            self.assertEqual(prediction['rollback'],expected)
            if expected:
                self.assertEqual(prediction['weights'],frozen['weights'])

    def test_forecast_validation(self):
        self.vk.analytics.record(1,'members',{stamp(i):{'members':500-i} for i in range(60)})
        self.vk.handle(dict(action='labRun',id=1))
        self.worker.tick()
        self.assertFalse(self.status()['latest']['checked'])
        future = luna.today()+timedelta(days=3)
        with patch('luna.today',return_value=future):
            self.vk.analytics.record(1,'members',{stamp(i):{'members':503-i} for i in range(3)})
            self.vk.handle(dict(action='labRun',id=1))
            self.worker.tick()
            checked = self.status()['latest']['checked']
            self.assertEqual([(p['days'],p['actual']) for p in checked],[(1,501),(3,503)])

    def test_isolated_groups_and_deduplication(self):
        with patch('vk_community.request_vk',side_effect=dashboard_vk):
            self.vk.handle(dict(action='connect',key='g2'))
            self.enable()
            self.vk.handle(dict(action='labKey',key='first',id=1))
            self.vk.wake.clear()
            self.worker.tick()
        self.assertEqual(self.status()['latest']['features']['count'],15)
        other = self.vk.handle(dict(action='labStatus',id=2))
        self.assertFalse(other['enabled'] or other['key'] or other['latest'])
        post = self.vk.analytics.records(1)[2]['posts'][0]
        self.vk.analytics.record(1,'wall',{stamp(1):dict(posts=[dict(post,er=999)])})
        with closing(sqlite3.connect(self.vk.analytics.path)) as db:
            items = store.catalog(db,luna.today())[1]
            self.assertEqual(len(items),15)
            self.assertNotIn(999,[p['er'] for p in items])
