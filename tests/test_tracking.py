from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import luna
import luna_manager as manager
import luna_tracking as tracking
import vk_insights
from tests.test_dashboard import dashboard_vk
from vk_community import Community, VKError


class TrackingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)/'test.vk.json'
        self.vk = Community(path)
        self.analytics = self.vk.analytics
        self.db = sqlite3.connect(self.analytics.path)
        self.addCleanup(self.db.close)
        self.today = luna.today()
        self.now = int(time.time())

    def post(self, pid, stamp, text='Спорт', **fields):
        item = dict(owner_id=-1,id=pid,date=stamp,text=text,likes={'count':5},
                    comments={'count':3},reposts={'count':2},**fields)
        with patch('luna.today',return_value=self.today+timedelta(days=10)):
            return dict(vk_insights.publications([item],1,100)[0],reach=50)

    def record(self, post, stamp, gid=1):
        day = luna.datetime.fromtimestamp(stamp,luna.MSK).date().isoformat()
        self.analytics.record(gid,'wall',{day:dict(members=100,posts=[post])},observed=stamp)

    def test_intraday_history_and_checkpoints(self):
        start = manager.midnight(self.today)
        post = self.post(7,start,'Спорт private-text')
        for i in range(96):
            self.record(dict(post,views=i),start+i*900)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM luna_samples").fetchone()[0],96)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM observations").fetchone()[0],1)
        for h in (24,72):
            self.record(dict(post,views=0),start+h*3600+180)
            self.record(dict(post,views=888),start+h*3600+180)
            self.record(dict(post,views=999),start+h*3600+900)
        report, posts = tracking.measurements(self.db,1,start+73*3600)
        self.assertEqual(report['counts'],{h:1 for h in tracking.HOURS})
        points = report['recent'][0]['points']
        self.assertEqual(points[1]['views'],4)
        self.assertEqual(points[24],dict(views=0,age=1443,reach=50,er=10,perReach=20,
                                         reach_subscribers=None,reach_viral=None,reach_ads=None))
        self.assertEqual(posts[0]['er'],10)
        self.assertNotIn(b'private-text',self.analytics.path.read_bytes())
        self.assertFalse(tracking.measurements(self.db,2,start+73*3600)[1])
        self.analytics.forget(1)
        for name in ('luna_posts','luna_samples','luna_sources'):
            self.assertEqual(self.db.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0],0)

    def test_checkpoint_promotes_more_complete_sample_only_inside_window(self):
        start = self.now - 24 * 3600
        base = self.post(9,start)
        self.record(dict(base,reach=None,views=200),self.now)
        self.record(dict(base,reach=160,reach_ads=0,reach_viral=40,reach_subscribers=120,views=220),
                    self.now+900)
        self.record(dict(base,reach=170,reach_ads=0,reach_viral=50,reach_subscribers=None,views=230),
                    self.now+1200)
        self.record(dict(base,reach=190,reach_ads=20,reach_viral=60,reach_subscribers=130,views=250),
                    self.now+1800)
        result, daily = tracking.measurements(self.db,1,self.now+1800)
        point = result['recent'][0]['points'][24]
        self.assertEqual((point['age'],point['views'],point['reach']), (1455,220,160))
        self.assertEqual([point[x] for x in tracking.REACH_SOURCES], [120,40,0])
        self.assertEqual(daily[0]['reach_ads'],0)
        self.assertEqual(result['counts'][24],1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM luna_samples WHERE pid=9").fetchone()[0],4)

    def test_checkpoint_migrates_an_existing_database(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript("""
                CREATE TABLE luna_samples(gid INTEGER,pid INTEGER,observed INTEGER,checkpoint INTEGER,
                    members INTEGER,reach INTEGER,views INTEGER,likes INTEGER,comments INTEGER,reposts INTEGER,
                    PRIMARY KEY(gid,pid,observed),UNIQUE(gid,pid,checkpoint));
                INSERT INTO luna_samples VALUES(1,2,100,24,500,130,140,2,3,4);
            """)
            tracking.initialize(db)
            tracking.initialize(db)
            self.assertEqual(db.execute("SELECT reach,reach_ads,reach_viral,reach_subscribers FROM luna_samples").fetchone(),
                             (130,None,None,None))

    def test_hypothesis_uses_only_explicitly_unpaid_posts(self):
        import luna_store
        published = self.now - 24 * 3600
        for pid, ads in [(1,0),(2,90),(3,None)]:
            self.record(dict(self.post(pid,published),reach_ads=ads),self.now)
        group = {'id':1,'name':'Тест','members':100}
        report = self.analytics.report(1,group=group,request={'action':'report'})
        with patch('luna_store.time.time',return_value=self.now), patch('luna_store.lab.experiment', wraps=luna_store.lab.experiment) as check, self.db:
            run = luna_store.build(self.db,1,self.today,report,{1:100},'tests')
        self.assertTrue(run['organicOnly'])
        self.assertEqual([[p['id'] for p in call.args[0]] for call in check.call_args_list], [[1],[1]])

    def test_late_first_sighting_no_backfill_or_zero(self):
        post = self.post(1,self.now-25*3600)
        self.record(dict(post,reach=None),self.now)
        report, daily = tracking.measurements(self.db,1,self.now)
        self.assertFalse(daily)
        self.assertFalse(report['recent'][0]['points'])
        self.record(self.post(2,self.now),self.now+1)
        self.assertEqual(tracking.sources(self.db,1)['wall']['missing'],1)
        self.record(dict(post,reach=None),self.now+47*3600)
        report, _ = tracking.measurements(self.db,1,self.now+47*3600)
        self.assertIsNone(report['recent'][-1]['points'][72]['perReach'])

    def test_confirmed_series_and_no_duplicate_credit(self):
        day = self.today
        history = {(day+timedelta(days=d)).isoformat():dict(members=n) for d,n in [(-7,100),(0,110),(7,112)]}
        with self.db:
            state = manager.strategy(self.db,1,history,[],day,[])
            manager.start(self.db,1,state,day)
        for part in range(1,4):
            stamp = self.now+part*3600
            self.record(self.post(part,stamp,f'Часть {part}. Спорт'),stamp+5)
        with self.db:
            for _ in range(2):
                result = manager.strategy(self.db,1,history,[],day+timedelta(days=7),[])
                self.assertEqual(result['log'][0]['status'],'verified')
                self.assertEqual(result['log'][0]['evidence'],[1,2,3])
                self.assertEqual(len(result['log']),1)
                self.assertNotEqual(result['action'],state['action'])

    def test_evidence_scope_and_time(self):
        stamp = self.now
        poll = dict(type='poll',poll=dict(answers=[{},{}]))
        self.record(self.post(1,stamp-1,'Поделитесь постом'),stamp)
        self.record(self.post(2,stamp+60,attachments=[poll]),stamp+70)
        self.record(self.post(3,stamp+61,'Сделайте репост'),stamp+80,gid=2)
        def proof(action):
            return tracking.evidence(self.db,1,action,stamp,stamp+86400)
        self.assertEqual(proof('choice'),[2])
        for code in ('series','share','timing','collab'):
            self.assertFalse(proof(code))
        for pid,hours in ((11,-48),(12,-24),(13,1),(14,2)):
            pub = stamp+hours*3600
            self.record(self.post(pid,pub),pub+5)
        self.assertFalse(proof('timing'))
        self.record(self.post(15,stamp+3700),stamp+3701)
        self.assertEqual(proof('timing'),[11,12,13,15])

    def test_expiry_keeps_late_result_and_frees_slot(self):
        day = self.today
        history = {(day+timedelta(days=d)).isoformat():dict(members=n)
                   for d,n in [(-7,100),(0,110),(2,115),(9,130)]}
        with self.db:
            manager.start(self.db,1,manager.strategy(self.db,1,history,[],day,[]),day)
            at = day+timedelta(days=9)
            state = manager.strategy(self.db,1,history,[],at,[])
            self.assertEqual(state['log'][0]['status'],'expired')
            manager.start(self.db,1,state,at)
            history[(day+timedelta(days=7)).isoformat()] = dict(members=140)
            active, previous = manager.trials(self.db,1,history,at)
            self.assertEqual(active['status'],'active')
            self.assertEqual(previous['late'],30)
            self.assertIsNone(previous['actual'])
            self.assertEqual(previous['status'],'expired')

    def test_migration_and_legacy_results(self):
        path = self.analytics.path.with_name('old.sqlite3')
        with closing(sqlite3.connect(path)) as db,db:
            db.executescript('''CREATE TABLE luna_trials(id INTEGER PRIMARY KEY AUTOINCREMENT,community INTEGER,
              started TEXT,goal TEXT,action TEXT,advice TEXT,baseline REAL,actual REAL);
              CREATE UNIQUE INDEX luna_active ON luna_trials(community) WHERE actual IS NULL;
              INSERT INTO luna_trials VALUES(1,1,'2024-01-01','growth','series','test',10,25);
              INSERT INTO luna_trials VALUES(2,1,'2024-02-01','growth','series','test',10,NULL);''')
        luna.Analytics(path)
        luna.Analytics(path)
        with closing(sqlite3.connect(path)) as db,db:
            expired,old = manager.trials(db,1,{},self.today)
            self.assertEqual(expired['status'],'expired')
            self.assertEqual(old['status'],'unverified')
            self.assertEqual(old['actual'],25)

    def test_autopilot_runs_once_respects_cancel_and_source_errors(self):
        def api(action,**extra):
            return self.vk.handle(dict(id=1,action=action,**extra))
        with patch('vk_community.request_vk',side_effect=dashboard_vk):
            self.vk.handle(dict(action='connect',key='g1'))
            self.analytics.record(1,'members',{(self.today-timedelta(days=7)).isoformat():dict(members=480)})
            api('labSwitch',enabled=True)
            self.vk.worker.execute(1,['analyze'])
            self.assertFalse(api('report')['manager']['log'])
            api('labKey',key='test')
            self.vk.wake.clear()
            self.vk.worker.tick()
            self.vk.worker.execute(1,['analyze'])
            trial, = api('report')['manager']['log']
            self.assertTrue(trial['automatic'])
            self.assertEqual(trial['status'],'active')
            api('lunaCancel',trial=trial['id'])
            self.vk.worker.execute(1,['analyze'])
            self.assertFalse(api('report')['manager']['log'])
            stamp = api('labStatus')['sources']['wall']['stamp']
            with patch('vk_community.request_vk',side_effect=VKError('Недоступно')):
                self.vk.worker.execute(1,['wall'])
            source = api('labStatus')['sources']['wall']
            self.assertEqual(source['stamp'],stamp)
            self.assertTrue(source['failed'])
            self.vk.worker.execute(1,['wall'])
            self.assertIsNone(api('labStatus')['sources']['wall']['failed'])
