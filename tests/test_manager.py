from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import luna
import luna_manager
from tests.test_luna import sample_vk
from vk_community import Community, VKError


class ManagerTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'groups.json'
        self.vk = Community(self.path)
        self.today = luna.today()
        with patch('vk_community.request_vk', side_effect=sample_vk):
            for gid in range(1,4):
                self.vk.handle(dict(action='connect', key='g'+str(gid)))

    def day(self, offset):
        return (self.today+timedelta(days=offset)).isoformat()

    def report(self, gid=1):
        return self.vk.handle(dict(action='report', id=gid))['manager']

    def start(self):
        state = self.report()
        return self.vk.handle(dict(action='lunaStart', id=1, advice=state['advice'],
                                   today=self.day(0), baseline=state['baseline'],
                                   goal=state['profile']['goal']))['manager']

    def test_private_profile(self):
        profile = dict(goal='reach',notes='Личная заметка',topic='Велосипеды')
        self.vk.handle(dict(action='lunaSave',id=1,profile=profile))
        self.vk = Community(self.path)
        self.assertEqual(self.report()['profile'],profile)
        self.assertNotIn(profile['notes'],str(self.vk.state()))
        self.assertNotIn(profile['topic'],str(self.vk.handle(dict(action='compare'))))
        self.assertNotIn(profile['notes'],str(self.vk.handle(dict(action='export',id=1))))
        self.assertEqual(self.report(2)['profile'],luna_manager.DEFAULT)
        for invalid in [dict(goal='unknown'),dict(notes='x'*501),dict(topic=3),dict(extra=1)]:
            with self.assertRaises(VKError):
                self.vk.handle(dict(action='lunaSave',id=1,profile={**profile,**invalid}))
        self.vk.handle(dict(action='disconnect', id=1))
        with patch('vk_community.request_vk',side_effect=sample_vk):
            self.vk.handle(dict(action='connect',key='g1'))
        self.assertEqual(self.report()['profile'],luna_manager.DEFAULT)

    def test_measure_without_evidence_does_not_penalize(self):
        with self.assertRaises(VKError):
            self.start()
        self.vk.analytics.record(1, 'members', {self.day(-7):{'members':490}})
        start = self.start()
        self.assertEqual(start['baseline'],11)
        with self.assertRaises(VKError):
            self.start()
        with patch('luna.today',return_value=self.today+timedelta(days=7)):
            self.assertIsNone(self.report()['log'][0]['actual'])
            self.vk.analytics.record(1,'members',{self.day(7):{'members':496}})
            self.vk = Community(self.path)
            result = self.report()
            self.assertEqual(result['log'][0]['actual'],-5)
            self.assertEqual(result['log'][0]['status'],'unverified')
            self.assertEqual(result['action'],start['action'])
            self.assertFalse(self.report(2)['log'])
            self.assertEqual(self.report(2)['action'],start['action'])

    def test_same_day_cancel_and_stale_advice(self):
        self.vk.analytics.record(1,'members',{self.day(-7):{'members':490}})
        state = self.report()
        with self.assertRaises(VKError):
            self.vk.handle(dict(action='lunaStart',id=1,advice='изменённый совет',
                                today=self.day(0),baseline=state['baseline'],goal='growth'))
        trial = self.start()['log'][0]
        self.vk.handle(dict(action='lunaCancel',id=2,trial=trial['id']))
        self.assertEqual(self.report()['log'],[trial])
        self.vk.handle(dict(action='lunaCancel',id=1,trial=trial['id']))
        self.assertFalse(self.report()['log'])

    def test_better_reach_keeps_advice_and_missing_days_wait(self):
        self.vk.handle(dict(action='lunaSave',id=1,profile=dict(goal='reach',notes='',topic='')))
        self.vk.analytics.record(1, 'stats', {self.day(i):{'reach':100} for i in range(-7,0)})
        started = self.start()
        self.assertEqual(started['baseline'],700)
        with patch('luna.today',return_value=self.today+timedelta(days=8)):
            self.vk.analytics.record(1, 'stats', {self.day(i):{'reach':200} for i in range(1,8)})
            self.assertIsNone(self.report()['log'][0]['actual'])
            self.vk.analytics.record(1, 'stats', {self.day(0):{'reach':110}})
            result = self.report()
            self.assertEqual(result['log'][0]['actual'],1310)
            self.assertEqual(result['action'],started['action'])
            self.vk.analytics.record(1, 'stats', {self.day(0):{'reach':500}})
            self.assertEqual(self.report()['log'][0]['actual'],1310)

    def test_stats_week(self):
        rows = {self.day(i):dict(reach=100,likes=5,comments=1,copies=0) for i in range(-7,0)}
        self.assertEqual(luna_manager.week_value(rows,self.today,'reach'),700)
        self.assertEqual(luna_manager.week_value(rows,self.today,'engagement'),6)
        del rows[self.day(-5)]['copies']
        self.assertIsNone(luna_manager.week_value(rows,self.today,'engagement'))
        rows.pop(self.day(-3))
        self.assertIsNone(luna_manager.week_value(rows,self.today,'reach'))

    def test_post_memory(self):
        posts = [dict(id=i,format='Видео' if i < 2 else 'Фото',er=8 if i<2 else 4,
                      topics=['Наука'],day=self.day(-5)) for i in range(4)]
        self.vk.analytics.record(1,'wall',{self.day(-3):dict(posts=posts)})
        posts[0]['er'] = 10
        for gid in (1,2):
            self.vk.analytics.record(gid,'wall',{self.day(0):dict(posts=posts)})
        state = self.report()
        self.assertEqual(state['memory']['posts'],4)
        self.assertEqual(state['topic'],'Наука')
        self.assertEqual(state['memory']['formats'][0],dict(name='Видео',count=2,er=9))
        self.assertEqual(state['memory']['peers'],[])
        self.assertEqual(self.report(3)['memory']['peers'],[dict(name='Видео',groups=2)])
        self.assertEqual(self.report(3)['topic'],'')
        with patch('luna.today',return_value=self.today+timedelta(days=92)):
            self.assertFalse(self.report()['memory']['posts'])

    def test_real_forecasts(self):
        self.vk.analytics.record(1,'members',{self.day(i):{'members':100+i} for i in range(-10,1)})
        self.assertEqual(self.report()['checks'],[])
        with patch('luna.today',return_value=self.today+timedelta(days=7)):
            self.vk.analytics.record(1,'members',{self.day(7):{'members':103}})
            checks = self.report()['checks']
            self.assertEqual(checks,[dict(days=7,issued=self.day(0),target=self.day(7),actual=103,estimate=107)])
            self.assertEqual(self.report(2)['checks'],[])
