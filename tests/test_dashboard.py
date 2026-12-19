import json
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree

import luna
import vk_insights
from tests.test_luna import sample_vk
from vk_community import Community, VKError
from vk_export import workbook


def stamp(i):
    return (luna.today()-timedelta(days=i)).isoformat()


def dashboard_vk(method, key, **params):
    if method == 'wall.get':
        return {'items': [
            {'owner_id': params['owner_id'], 'id': i, 'text': 'спорт и кино private-text',
             'date': int(datetime.fromisoformat(stamp(i)+'T13:00:00+03:00').timestamp()),
             'views': {'count': 200}, 'likes': {'count': 30-i}, 'comments': {'count': 4},
             'reposts': {'count': 1}, 'attachments': [{'type': 'video' if i % 2 else 'photo'}]}
            for i in range(1, 16)]}
    if method == 'stats.getPostReach':
        return [{'post_id': 2, 'reach_total': 111, 'reach_subscribers': 67,
                 'reach_viral': 44, 'reach_ads': 0},
                {'post_id': 3, 'reach_total_count': 55, 'reach_ads': 40}]
    if method == 'wall.getComments':
        return {'items': [{'text': 'Спасибо private-comment'}, {'text': 'не нравится'}]}
    if method == 'users.get':
        return [dict(person, sex=1, bdate='1.1.1990', country={'title':'Россия'},
                     last_seen={'time':int(datetime.now().timestamp())})
                for person in sample_vk(method,key,**params)]
    return sample_vk(method,key,**params)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/'test.vk.json'
        self.vk = Community(self.path)
        with patch('vk_community.request_vk', side_effect=sample_vk):
            self.vk.handle({'action':'connect','key':'g1'})

    def test_diagnostics_and_sidebar(self):
        rows = {stamp(i): dict(reach=100, likes=10, comments=2, copies=1, hidden=0) for i in range(1,15)}
        rows[stamp(1)].update(reach=20, likes=0, comments=0, copies=0, hidden=4)
        self.vk.analytics.record(1, 'stats', rows)
        self.assertEqual(self.vk.state()['flagged'],[1])
        self.assertEqual(len(self.vk.handle({'action':'report'})['diagnostics']),4)
        del rows[stamp(7)]['likes']
        self.assertFalse(vk_insights.diagnostics(rows))

    def test_worker_without_browser(self):
        from server import create_server
        from threading import Event, Thread
        called = Event()

        def refresh(*args, **kwargs):
            called.set()
            return sample_vk(*args, **kwargs)

        self.vk.handle({'action':'schedule','enabled':True})
        tomorrow = luna.today()+timedelta(days=1)
        with patch('luna.today',return_value=tomorrow), patch('vk_community.request_vk', side_effect=refresh), \
                create_server(0, self.path.parent/'test.sqlite3') as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                self.assertTrue(called.wait(3))
                for _ in range(50):
                    if server.vk.state()['groups'][0]['observed'] == tomorrow.isoformat():
                        break
                    server.vk.stopped.wait(.02)
                self.assertEqual(server.vk.state()['groups'][0]['observed'], tomorrow.isoformat())
            finally:
                server.shutdown()
                thread.join()

    def test_calendar_forecasts_and_signals(self):
        rows = {stamp(i): {'members': 200-i, 'reach': 100} for i in range(50)}
        rows[stamp(1)]['reach'] = 40
        self.assertEqual([p['estimate'] for p in vk_insights.projections(rows)], [207,230,290])
        self.assertEqual(vk_insights.digest(rows,7)['reach'],640)
        self.assertEqual(vk_insights.digest(rows,7)['delta'],7)
        self.assertEqual(len(vk_insights.signals(rows)),1)
        rows[stamp(0)]['members'] += 10
        self.assertEqual(len(vk_insights.signals(rows)),2)
        del rows[stamp(3)]
        self.assertFalse(vk_insights.projections(rows))
        self.assertIsNone(vk_insights.digest(rows,7)['reach'])
        self.assertFalse(vk_insights.signals(rows))

    @patch('vk_community.sleep')
    @patch('vk_community.request_vk', side_effect=dashboard_vk)
    def test_posts_privacy_and_export(self, call, sleep):
        self.vk.handle({'action':'audience'})
        report = self.vk.handle({'action':'wall','userKey':'personal-secret'})
        self.assertEqual(report['samples'][0]['demographics']['countries']['total'],18)
        wall = report['wall']
        self.assertEqual(wall['tone'],{'positive':3,'negative':3})
        self.assertEqual(wall['posts'][1]['reach'],111)
        self.assertIsNone(wall['posts'][0]['reach'])
        self.assertEqual(wall['posts'][1]['reach_subscribers'],67)
        self.assertEqual(wall['posts'][1]['reach_viral'],44)
        self.assertEqual(wall['posts'][1]['reach_ads'],0)
        self.assertEqual(wall['posts'][2]['reach'],55)
        self.assertEqual(wall['posts'][2]['reach_ads'],40)
        self.assertIsNone(wall['posts'][2]['reach_viral'])
        self.assertIsNone(wall['posts'][0]['reach_ads'])
        self.assertAlmostEqual(wall['posts'][0]['er'],100*34/501,places=3)
        self.assertEqual(len(wall['posts']),15)
        self.assertGreater(self.vk.handle({'action':'compare'})['groups'][0]['er'],0)
        data = workbook({'name':'=CMD() & <test>', 'id':1}, report)
        with ZipFile(BytesIO(data)) as book:
            for file in book.namelist():
                ElementTree.fromstring(book.read(file))
            self.assertNotIn(b'<f>',book.read('xl/worksheets/sheet1.xml'))
            sheet = book.read('xl/worksheets/sheet3.xml').decode()
            self.assertIn('Рекламный охват',sheet)
            self.assertIn('Вирусный охват',sheet)
        for secret in ('private-comment','private-name','private-text','personal-secret','1.1.1990'):
            self.assertNotIn(secret,json.dumps(report))
            for file in self.path.parent.iterdir():
                self.assertNotIn(secret.encode(),file.read_bytes())
        self.vk.handle({'action':'disconnect'})
        self.assertFalse(self.vk.analytics.report(1)['wall'])

    def test_partial_data(self):
        items = dashboard_vk('wall.get','',owner_id=-1)['items']
        del items[0]['likes']
        items[1]['owner_id'] = -2
        items[2]['date'] = -1
        posts = vk_insights.publications(items,1,100)
        self.assertEqual(len(posts),13)
        self.assertIsNone(posts[0]['er'])
        self.assertIsNone(vk_insights.publications(items,1,0)[1]['er'])
        with patch('vk_community.request_vk',side_effect=[{'items':items},VKError(),VKError()]), \
                patch('vk_community.sleep'):
            wall = self.vk.handle({'action':'wall','userKey':'key'})['wall']
        self.assertEqual(len(wall['warnings']),2)
        self.assertFalse(wall['tone'])

    def test_daily_restart_retry_and_skip(self):
        self.assertFalse(self.vk.state()['daily'])
        self.vk.handle({'action':'schedule','enabled':True})
        vk = Community(self.path)
        self.assertTrue(vk.state()['daily'])
        tomorrow = luna.today()+timedelta(days=1)
        with patch('vk_community.request_vk',side_effect=[VKError(),{'groups':[
                {'id':1,'name':'Обновлено','members_count':511}]}]) as call, \
                patch.object(vk.stopped,'wait',return_value=False):
            vk.collect_due()
            call.assert_not_called()
            with patch('luna.today',return_value=tomorrow):
                vk.collect_due()
                self.assertEqual(vk.state()['failed'],[1])
                vk.collect_due()
                vk.collect_due()
                self.assertEqual(call.call_count,2)
                self.assertEqual(vk.state()['failed'],[])
                self.assertEqual(vk.handle({'action':'report'})['digests'][0]['delta'],10)
        vk.handle({'action':'schedule','enabled':False})
        self.assertFalse(Community(self.path).daily)
