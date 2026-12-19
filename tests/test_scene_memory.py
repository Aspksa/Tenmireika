"""Small local scenario suite: behavior matters more than prompt length."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from tests import test_books
import books


class StoryMemoryScenarios(unittest.TestCase):
    setUp = test_books.BookWorkshop.setUp
    start = test_books.BookWorkshop.start
    stop = test_books.BookWorkshop.stop
    request = test_books.BookWorkshop.request

    def book(self, title='Речной город'):
        return self.request('create',title=title,premise='Утро у реки.')['book']['id']

    def part(self, ident, chapter, text, facts=None, title=''):
        now = self.request('get',id=ident)
        return self.request('acceptEdited',id=ident,book_version=now['book']['version'],
                            chapter=chapter,title=title,text=text,facts=facts or {})

    @staticmethod
    def answer(text='Она остановилась.', **kw):
        return json.dumps(dict(dict(title='Пауза',text=text,facts={}),**kw),ensure_ascii=False)

    @patch('server.completion')
    def test_commands_preserve_old_text_and_use_previous_consequence(self, model):
        b=self.book()
        model.return_value=self.answer('Она заперла ворота.',aftermath='Из-за замка гости остались снаружи.')
        d=self.request('generate',id=b,prompt='Она запирает ворота.',cloud=True)['draft']
        self.assertEqual(d['context']['intent'],'write')
        accepted=self.request('accept',id=b,revision=d['revision'])
        self.assertEqual(accepted['parts'][0]['aftermath'],'Из-за замка гости остались снаружи.')
        self.stop()
        self.start()
        self.assertEqual(self.request('sceneContext',id=b,prompt='Дальше')['aftermath']['partId'],
                         accepted['parts'][0]['id'])
        draft=self.request('save',id=b,prompt='Дальше.',text='У калитки ждал гость.',
                           facts={'Место · гость':'калитка'})['draft']
        model.return_value=self.answer('Гость постучал.',facts={'Состояние · гость':'ждёт ответа'})
        moved=self.request('generate',id=b,revision=draft['revision'],cloud=True)
        self.assertEqual(moved['draft']['text'],'У калитки ждал гость.\n\nГость постучал.')
        self.assertEqual(moved['draft']['facts']['Место · гость'],'калитка')
        context=json.loads(model.call_args.args[2][1]['content'])
        self.assertEqual(context['preceding_consequence']['text'],'Из-за замка гости остались снаружи.')
        self.assertIn('только новые абзацы',model.call_args.args[2][0]['content'])
        original=moved['parts']
        model.return_value=self.answer('Гость подал знак и отступил.')
        rev=moved['draft']['revision']
        rewrite=self.request('generate',id=b,prompt='Перепиши спокойнее',revision=rev,cloud=True)
        self.assertEqual(rewrite['parts'],original)
        self.assertEqual(rewrite['draft']['context']['intent'],'rewrite')
        self.assertIn('не двигай сюжет',model.call_args.args[2][0]['content'])
        self.assertEqual(self.request('sceneContext',id=b,prompt='Добавь короткий разговор')['intent'],'insert')
        self.request('generate',id=b,prompt='Перепиши главу 1',revision=rewrite['draft']['revision'],
                     cloud=True,status=409)
        self.assertEqual(model.call_count,3)
        self.assertEqual(self.request('get',id=b)['parts'],original)

    @patch('server.completion')
    def test_old_reference_and_typed_memories_from_this_book_only(self, model):
        b=self.book()
        other=self.book('Другой роман')
        earlier=self.part(b,1,'В морозной башне Анна дала клятву вернуть янтарное кольцо.',
                          {'Не знает · Дочь · Кольцо':'кольцо спрятано в башне',
                           'Знает · Мира · Кольцо':'кольцо спрятано в башне',
                           'Предмет · ключ':'у Миры','Место · Дочь':'сад','Время · сцена':'утро'})
        self.part(other,1,'Янтарное кольцо НЕ ИЗ ЭТОЙ КНИГИ.')
        for text in ['Солнце вышло.','Принесли письма.','Обед уже остыл.','Она закрыла ставни.']:
            self.part(b,1,text)
        before=self.request('get',id=b)
        memory=self.request('sceneContext',id=b,prompt='Напомни, кому обещали янтарное кольцо.')
        self.assertIn(earlier['parts'][0]['id'],[r['partId'] for r in memory['references']])
        self.assertTrue(any('клятву' in r['quote'] for r in memory['references']))
        self.assertNotIn('НЕ ИЗ ЭТОЙ',str(memory))
        self.assertEqual({row['owner']:row['state'] for row in memory['knowledge']},{'Мира':'known','Дочь':'unknown'})
        self.assertEqual({row['kind'] for row in memory['world']},{'location','object','time'})
        self.assertEqual(self.request('get',id=b),before)
        model.assert_not_called()
        model.return_value=self.answer()
        self.request('generate',id=b,prompt='Пусть Дочь увидит ключ и спросит про янтарное кольцо.',cloud=True)
        payload=json.loads(model.call_args.args[2][1]['content'])
        self.assertEqual(payload['character_knowledge'],memory['knowledge'])
        self.assertIn('не даёт персонажу знаний',model.call_args.args[2][0]['content'])
        self.assertNotIn('НЕ ИЗ ЭТОЙ',model.call_args.args[2][1]['content'])

    @patch('server.completion')
    def test_ring_characters_are_mentioned_and_bound_to_the_current_book(self, model):
        first=self.book()
        other=self.book('Другой роман')
        data=self.part(first,1,'Дочь навестила королеву-мать.',
                       {'Персонаж · Королева-мать':'25 хвостов','Персонаж · Дочь':'20 хвостов',
                        'Персонаж · Антон':'лекарь'})
        self.part(other,1,'У неё семь хвостов.',{'Персонаж · Королева-мать':'7 хвостов'})
        result=self.request('sceneContext',id=first,prompt='Королева-мать зовёт дочь.')
        heroes=result['characters']
        self.assertEqual({x['owner'] for x in heroes},{'Королева-мать','Дочь'})
        self.assertTrue(all(x['partId']==data['parts'][0]['id'] for x in heroes))
        self.assertNotIn('7 хвостов',str(heroes))
        self.assertEqual(self.request('sceneContext',id=first,prompt='Ночь у озера.')['characters'],[])
        model.assert_not_called()

    @patch('server.completion')
    def test_ambiguity_requests_one_specific_answer_before_cloud(self, model):
        b=self.book()
        self.part(b,1,'Две родственницы вошли во двор.',
                  {'Псевдоним · Старшая сестра':'Лена','Псевдоним · Младшая сестра':'Лена'})
        m=self.request('sceneContext',id=b,prompt='Утром приходит Лена.')
        self.assertIn('Старшая сестра',m['question'])
        self.assertIn('Младшая сестра',m['question'])
        self.request('generate',id=b,prompt='Утром приходит Лена.',cloud=True,status=409)
        model.assert_not_called()
        self.assertEqual(self.request('sceneContext',id=b,prompt='Утром приходит старшая сестра Лена.')['question'],'')
        model.return_value=self.answer()
        self.request('generate',id=b,prompt='Утром приходит старшая сестра Лена.',cloud=True)
        self.assertEqual(model.call_count,1)

    @patch('server.completion')
    def test_impact_later_only_and_knowledge_flip_preserves_source_history(self, model):
        b=self.book()
        earlier=self.part(b,1,'До ссоры кольцо лежало в шкатулке.')
        earlier_id=earlier['parts'][0]['id']
        source=self.part(b,1,'Анна оставила кольцо в саду.',
                         {'Предмет · кольцо':'в саду','Не знает · Дочь · Кольцо':'хранится в саду'})
        sid=source['parts'][-1]['id']
        later=self.part(b,2,'Мира нашла кольцо в саду и позвала стражу.',
                        {'Предмет · кольцо':'у Миры'})
        later=self.request('accept',id=b,revision=later['draft']['revision'],confirm_conflicts=True)
        late_id=later['parts'][-1]['id']
        target=self.request('sceneImpact',id=b,partId=sid,change='Кольцо оставили в гостиной.')
        self.assertEqual(target['target']['partId'],sid)
        self.assertEqual(target['checked'],1)
        self.assertEqual([p['partId'] for p in target['items']],[late_id])
        self.assertNotIn(earlier_id,[p['partId'] for p in target['items']])
        self.assertEqual(self.request('get',id=b),later)
        flip=self.part(b,2,'Дочь наконец узнала, где было кольцо.',
                       {'Знает · Дочь · Кольцо':'хранится в саду'})
        self.assertTrue(flip['needs_confirmation'])
        self.assertIn('Знание меняется',flip['draft']['warnings'][0])
        done=self.request('accept',id=b,revision=flip['draft']['revision'],confirm_conflicts=True)
        self.assertIn('Не знает · Дочь · Кольцо',done['parts'][1]['changes'])
        known=self.request('sceneContext',id=b,prompt='Дочь идёт за кольцом.')['knowledge']
        self.assertEqual([(x['owner'],x['state']) for x in known],[('Дочь','known')])
        model.assert_not_called()

    def test_aftermath_migration_keeps_old_style_table(self):
        path=self.db.with_name('old-style.sqlite3')
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE novel_scene_style(part_id INTEGER PRIMARY KEY,tone TEXT NOT NULL,pov TEXT NOT NULL)')
            db.execute("INSERT INTO novel_scene_style VALUES(1,'warm','Мира')")
            books.initialize(db)
            books.initialize(db)
            self.assertEqual(db.execute('SELECT part_id,tone,pov,aftermath,memory_anchor FROM novel_scene_style').fetchone(),
                             (1,'warm','Мира','',''))
