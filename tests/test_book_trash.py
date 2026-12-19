"""The shelf hides deleted novels without losing their author data."""
import json
from unittest import TestCase
from unittest.mock import patch
from threading import Event, Thread

from tests import test_books


class BookTrashAPI(TestCase):
    setUp=test_books.BookWorkshop.setUp
    start=test_books.BookWorkshop.start
    stop=test_books.BookWorkshop.stop
    request=test_books.BookWorkshop.request

    @patch('server.completion')
    def test_trash_restore_keep_book_and_invalidate_old_edits(self, model):
        first=self.request('create',title='Письмо')['book']
        sibling=self.request('create',title='Письмо')['book']
        ident=first['id']
        self.request('acceptEdited',id=ident,book_version=first['version'],title='Вступление',
                     text='Дочь открыла дверь.',facts={'Персонаж · Дочь':'20 хвостов'})
        self.request('editorLock',id=ident,line='Она вернулась.')
        saved=self.request('save',id=ident,text='Она вернулась.',prompt='Следующая ночь')
        version=saved['book']['version']
        self.request('trash',id=ident,book_version=version-1,status=409)
        self.request('trash',id=ident,book_version=True,status=400)
        result=self.request('trash',id=ident,book_version=version)
        self.assertEqual([x['id'] for x in result['books']],[sibling['id']])
        self.assertEqual([x['id'] for x in result['trash']],[ident])
        self.assertEqual(set(result['trash'][0]),{'id','title','deleted_at','version'})
        for action in ('get','capture','bookSearch','scenePreview','generate','editor','editorLock','editorPreview','editorRun'):
            self.request(action,id=ident,cloud=True,status=404)
        self.assertEqual(len(self.request('list')['books']),1)
        self.stop()
        self.start()
        archived=self.request('trashList')['trash'][0]
        self.assertEqual(archived['id'],ident)
        self.request('restore',id=ident,book_version=version,status=409)
        restored=self.request('restore',id=ident,book_version=archived['version'])
        self.assertEqual(restored['trash'],[])
        self.assertEqual({x['id'] for x in restored['books']},{ident,sibling['id']})
        actual=self.request('get',id=ident)
        self.assertEqual(actual['parts'],saved['parts'])
        self.assertEqual(actual['canon'],saved['canon'])
        self.assertEqual(actual['draft']['text'],saved['draft']['text'])
        self.assertEqual(actual['draft']['prompt'],saved['draft']['prompt'])
        self.assertNotEqual(actual['draft']['revision'],saved['draft']['revision'])
        self.assertIn('Она вернулась.',self.request('editor',id=ident)['locks'])
        self.request('save',id=ident,text='Старая вкладка',revision=saved['draft']['revision'],status=409)
        self.assertEqual(self.request('get',id=sibling['id'])['parts'],[])
        model.assert_not_called()

    @patch('server.completion')
    def test_inflight_generation_cannot_write_into_trashed_novel(self, model):
        first=self.request('create',title='Черновик')['book']
        ident=first['id']
        saved=self.request('save',id=ident,text='Ручной текст.')
        started,release=Event(),Event()
        result=[]
        errors=[]

        def respond(*args, **kwargs):
            started.set()
            assert release.wait(5)
            return json.dumps({'text':'Не должно сохраниться.'})

        def generate():
            try:
                result.append(self.request('generate',id=ident,revision=saved['draft']['revision'],
                                           prompt='Перепиши сцену.',cloud=True,status=409))
            except Exception as error:
                errors.append(error)

        model.side_effect=respond
        worker=Thread(target=generate)
        worker.start()
        try:
            self.assertTrue(started.wait(5))
            trash=self.request('trash',id=ident,book_version=saved['book']['version'])['trash'][0]
        finally:
            release.set()
            worker.join(6)
        self.assertFalse(errors,errors)
        self.assertTrue(result)
        self.request('restore',id=ident,book_version=trash['version'])
        self.assertEqual(self.request('get',id=ident)['draft']['text'],'Ручной текст.')

    def test_existing_database_is_migrated_without_losing_existing_book(self):
        import sqlite3
        self.stop()
        old=self.db.with_name('before-trash.sqlite3')
        with sqlite3.connect(old) as db:
            db.executescript("""CREATE TABLE novels(id TEXT PRIMARY KEY,title TEXT NOT NULL,premise TEXT NOT NULL,
                                 version INTEGER NOT NULL DEFAULT 0,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
                                 INSERT INTO novels(id,title,premise) VALUES ('old','Старый роман','Мир и герои');""")
        self.db=old
        self.start()
        self.assertEqual(self.request('get',id='old')['book']['title'],'Старый роман')
        self.assertEqual(self.request('trashList')['trash'],[])
