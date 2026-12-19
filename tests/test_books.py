import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server import create_server


class BookWorkshop(unittest.TestCase):
    def setUp(self):
        dir = TemporaryDirectory()
        self.addCleanup(dir.cleanup)
        self.db = Path(dir.name) / 'workshop.sqlite3'
        self.process = None
        self.addCleanup(self.stop)
        self.start()

    def start(self):
        self.process = create_server(0,self.db,'test-only-cloud-key')
        self.url = f'http://127.0.0.1:{self.process.server_port}'
        self.thread = Thread(target=self.process.serve_forever)
        self.thread.start()

    def stop(self):
        if self.process:
            self.process.shutdown()
            self.thread.join()
            self.process.server_close()
            self.process = None

    def request(self, action, status=200, origin=None, **data):
        req = Request(self.url+'/api/books', data=json.dumps(dict(action=action,**data)).encode(),
                      headers={'Origin': origin or self.url, 'Content-Type':'application/json'})
        try:
            response = urlopen(req, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            result = json.load(response)
            self.assertEqual(response.status,status,result)
            return result

    @patch('server.completion')
    def test_capture_is_local_and_preserves_book_draft(self, model):
        first = self.request('create',title='Мать и дочь')['book']['id']
        second = self.request('create',title='Другая история')['book']['id']
        original = self.request('capture',id=first,note='Королева-мать — 25 хвостов.')
        self.assertEqual(original['draft']['prompt'],'Королева-мать — 25 хвостов.')
        self.assertFalse(original['canon'])
        self.assertFalse(original['parts'])
        self.assertFalse(self.request('get',id=second)['draft'])
        draft = self.request('save',id=first,chapter=1,title='Встреча',text='Дочь остановилась.',
                             facts={'дочь — хвосты':'20'},revision=original['draft']['revision'])['draft']
        self.request('capture',id=first,note='Повтор старого запроса.',revision=original['draft']['revision'],status=409)
        saved = self.request('capture',id=first,note='Дочь — 20 хвостов.',revision=draft['revision'])
        self.assertEqual(saved['draft']['prompt'],'Королева-мать — 25 хвостов.\n\nДочь — 20 хвостов.')
        for key in ('text','facts','chapter','title','warnings'):
            self.assertEqual(saved['draft'][key],draft[key])
        self.assertFalse(saved['canon'])
        self.request('capture',id=first,note='ё'*4000,revision=saved['draft']['revision'],status=400)
        self.request('capture',id=first,note=' ',revision=saved['draft']['revision'],status=400)
        self.assertEqual(self.request('get',id=first)['draft'],saved['draft'])
        self.stop()
        self.start()
        self.assertEqual(self.request('get',id=first)['draft'],saved['draft'])
        model.assert_not_called()

    @patch('server.completion')
    def test_begin_first_scene_from_saved_premise(self, model):
        first=self.request('create',title='Тихая река',premise='Мельница просыпается раньше деревни.')
        other=self.request('create',title='Другой роман')['book']['id']
        self.request('generate',id=other,cloud=True,status=400)
        model.assert_not_called()
        model.return_value=json.dumps({'title':'Рассвет','text':'Скрипнуло колесо.','facts':{}})
        result=self.request('generate',id=first['book']['id'],prompt='',cloud=True)
        sent=json.loads(model.call_args.args[2][-1]['content'])
        self.assertIn('первую часть',sent['author_prompt'])
        self.assertEqual(sent['premise'],'Мельница просыпается раньше деревни.')
        self.assertEqual(result['draft']['text'],'Скрипнуло колесо.')
        self.assertEqual(result['draft']['prompt'],'')
        self.assertFalse(result['parts'])

    def test_accept_edited_text_and_new_conflicts_in_one_step(self):
        first=self.request('create',title='Река')
        a=first['book']['id']
        data=dict(id=a,book_version=first['book']['version'],chapter=1,text='Она молчала.',
                  facts={'Анна — знание':'тайна не раскрыта'})
        accepted=self.request('acceptEdited',**data)
        self.assertEqual(accepted['parts'][0]['text'],'Она молчала.')
        self.assertIsNone(accepted['draft'])
        self.request('acceptEdited',**data,status=409)
        self.assertEqual(len(self.request('get',id=a)['parts']),1)
        second=self.request('acceptEdited',id=a,book_version=accepted['book']['version'],chapter=1,
                            text='Она каждый раз говорила о тайне.',facts={'Анна — знание':'тайна раскрыта'},
                            confirm_conflicts=True)
        self.assertTrue(second['needs_confirmation'])
        self.assertIn('тайна не раскрыта',second['draft']['warnings'][0])
        self.assertEqual(len(second['parts']),1)
        self.assertEqual(second['canon']['Анна — знание']['value'],'тайна не раскрыта')
        revision=second['draft']['revision']
        self.request('accept',id=a,revision=revision,status=409)
        final=self.request('accept',id=a,revision=revision,confirm_conflicts=True)
        self.assertEqual(len(final['parts']),2)
        self.assertEqual(final['canon']['Анна — знание']['value'],'тайна раскрыта')

    def test_shelf_editor_canon_and_restart(self):
        a = self.request('create',title='Сэйрэйка',premise='Лесная столица')['book']['id']
        b = self.request('create',title='Миюна')['book']['id']
        self.assertEqual(len(self.request('list')['books']),2)
        draft = self.request('save',id=a,chapter=1,title='Пир',text='Антон вошёл.',
                             facts={'Антон — статус':'женат'})
        self.assertFalse(draft['parts'])
        self.assertFalse(draft['canon'])
        rev = draft['draft']['revision']
        self.stop()
        self.start()
        self.assertEqual(self.request('get',id=a)['draft']['revision'],rev)
        result = self.request('accept',id=a,revision=rev)
        part = result['parts'][0]
        self.assertEqual(part['text'],'Антон вошёл.')
        self.assertEqual(result['canon']['Антон — статус'],dict(value='женат',part_id=part['id']))
        self.assertFalse(self.request('get',id=b)['canon'])
        self.request('accept',id=a,revision=rev,status=409)
        modified = self.request('save',id=a,chapter=2,text='Они развелись.',
                                facts={'антон — статус':'разведён'})
        self.assertIn('женат',modified['draft']['warnings'][0])
        self.request('accept',id=a,revision=modified['draft']['revision'],status=409)
        final = self.request('accept',id=a,revision=modified['draft']['revision'],confirm_conflicts=True)
        self.assertEqual(len(final['parts']),2)
        self.assertEqual(final['parts'][0]['changes'],{'Антон — статус':'женат'})
        self.assertEqual(list(final['canon'].values())[0]['value'],'разведён')

    @patch('server.completion')
    def test_generation_only_after_consent_and_same_book(self, model):
        a=self.request('create',title='Первая')['book']['id']
        b=self.request('create',title='Другая рукопись')['book']['id']
        for ident, text in [(a,'Лиса смотрела на фонарь.'),(b,'ТЕКСТ-ДРУГОЙ-ИСТОРИИ')]:
            draft=self.request('save',id=ident,chapter=1,text=text)['draft']
            self.request('accept',id=ident,revision=draft['revision'])
        self.request('generate',id=a,prompt='дальше',status=400)
        self.request('generate',id=a,prompt='дальше',cloud=True,origin='http://example.org',status=403)
        model.assert_not_called()
        model.return_value=json.dumps({'title':'Следующая часть','text':'Она зажгла огонь.',
                                       'facts':{'Лиса — обещание':'вернуться на рассвете'}})
        draft=self.request('generate',id=a,prompt='дальше',cloud=True)['draft']
        self.assertEqual(draft['text'],'Она зажгла огонь.')
        context=model.call_args.args[2][-1]['content']
        self.assertIn('дальше',context)
        self.assertIn('фонарь',context)
        self.assertNotIn('ТЕКСТ-ДРУГОЙ-ИСТОРИИ',context)
        self.assertNotIn('Другая рукопись',context)
        self.assertFalse(self.request('get',id=a)['canon'])
        model.return_value='Не JSON.'
        self.request('generate',id=a,prompt='дальше',revision=draft['revision'],cloud=True,status=502)
        self.assertEqual(self.request('get',id=a)['draft'],draft)

    def test_stale_tab_cannot_overwrite_and_invalid_facts_do_not_save(self):
        a=self.request('create',title='Роман')['book']['id']
        self.request('save',id=a,text='Сцена.',facts={'Сёмин':'А','семин':'Б'},status=400)
        first=self.request('save',id=a,text='Сначала.')['draft']
        second=self.request('save',id=a,text='Затем.',revision=first['revision'])['draft']
        self.request('save',id=a,text='Потерянная версия.',revision=first['revision'],status=409)
        self.assertEqual(self.request('get',id=a)['draft'],second)
        self.assertEqual(self.request('get',id='0'*32,status=404)['error'],'Роман не найден.')
