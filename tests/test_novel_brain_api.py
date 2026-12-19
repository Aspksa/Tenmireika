"""What new brain endpoints show through the running local app."""
import json
from unittest import TestCase
from unittest.mock import patch

from tests import test_books


class NovelBrainAPI(TestCase):
    setUp = test_books.BookWorkshop.setUp
    start = test_books.BookWorkshop.start
    stop = test_books.BookWorkshop.stop
    request = test_books.BookWorkshop.request

    def add(self, ident, text, facts=None, title='Сцена'):
        current=self.request('get',id=ident)
        result=self.request('acceptEdited',id=ident,book_version=current['book']['version'],
                            chapter=1,title=title,text=text,facts=facts or {})
        if result.get('needs_confirmation'):
            result=self.request('accept',id=ident,revision=result['draft']['revision'],confirm_conflicts=True)
        return result['parts'][-1]['id']

    @patch('server.completion')
    def test_timeline_preflight_and_search_use_real_current_book_only(self, model):
        first=self.request('create',title='Две короны')['book']['id']
        other=self.request('create',title='Чужой роман')['book']['id']
        before=self.add(first,'Дочь не осмелилась возразить матери. Антон не видел печать.',
                        {'Не знает · Антон · Печать':'семейный знак','Боится · Дочь · Королева-мать':'да',
                         'Начало линии · Письмо':'В руке было чужое письмо','Место · Антон':'кузня'},'Молчание')
        late=self.add(first,'Дочь ослушалась матери и вышла из зала.',
                      {'Знает · Антон · Печать':'увидел её','Доверяет · Дочь · Королева-мать':'да',
                       'Конец линии · Письмо':'Мирай нашла отправителя'},'Первое возражение')
        self.add(first,'Дочь снова воспротивилась приказу матери.',title='Следующее возражение')
        foreign=self.add(other,'Дочь ослушалась матери. НЕЛЬЗЯ_ПЕРЕНОСИТЬ',title='Другая книга')
        saved=self.request('get',id=first)
        timeline=self.request('bookContinuity',id=first,before=late,prompt='Антон знает печать.',
                              facts={'Место · Антон':'площадь'})
        self.assertEqual(timeline['knowledge'][0]['state'],'unknown')
        self.assertEqual(timeline['knowledge'][0]['source']['partId'],before)
        self.assertEqual({row['kind'] for row in timeline['checks']},{'knowledge','location'})
        self.assertEqual(timeline['threads']['open'][0]['opened']['partId'],before)
        latest=self.request('bookContinuity',id=first,before=late,after=True)
        self.assertEqual(latest['knowledge'][0]['state'],'known')
        self.assertEqual({row['label'].casefold() for row in latest['relations'] if row['current']},{'боится','доверяет'})
        self.assertEqual(latest['threads']['closed'][0]['closed']['partId'],late)
        self.request('bookContinuity',id=first,before=foreign,status=400)
        hits=self.request('bookSearch',id=first,query='Где дочь впервые пошла против матери?')
        self.assertFalse(hits['uncertain'])
        self.assertEqual(hits['references'][0]['partId'],late)
        self.assertNotIn('НЕЛЬЗЯ_ПЕРЕНОСИТЬ',str(hits))
        missing=self.request('bookSearch',id=first,query='Квазисингулярность')
        self.assertTrue(missing['uncertain'])
        self.assertFalse(missing['references'])
        self.assertEqual(self.request('get',id=first),saved)
        model.assert_not_called()

    @patch('server.completion')
    def test_preflight_visible_in_preview_but_not_part_of_cloud_payload(self, model):
        ident=self.request('create',title='Тайна Антона')['book']['id']
        source=self.add(ident,'Антон не знал печать.',{'Не знает · Антон · Печать':'да','Предмет · Ключ':'у Антона'})
        bundle=dict(id=ident,prompt='Антон знает печать.',facts={'Предмет · Ключ':'у Миры'})
        preview=self.request('scenePreview',**bundle)
        self.assertEqual({x['kind'] for x in preview['checks']},{'knowledge','object'})
        self.assertTrue(all(x['before']['source']['partId']==source for x in preview['checks']))
        self.assertNotIn('checks',json.loads(preview['body']))
        model.assert_not_called()
        model.return_value='{"title":"Утро","text":"Он раскрыл окно."}'
        self.request('generate',**bundle,cloud=True,token=preview['token'])
        self.assertEqual(model.call_args.args[2][-1]['content'],preview['body'])
        draft=self.request('get',id=ident)['draft']
        cleared=self.request('bookContinuity',id=ident,prompt='',facts={})
        self.assertFalse(cleared['checks'])
        self.assertEqual(draft['prompt'],'Антон знает печать.')
