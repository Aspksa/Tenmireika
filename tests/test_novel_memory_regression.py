"""Release cases for time-scoped writing, long memory and comparison provenance."""
import json
from unittest import TestCase
from unittest.mock import patch

from tests import test_books


class NovelMemoryRegression(TestCase):
    setUp=test_books.BookWorkshop.setUp
    start=test_books.BookWorkshop.start
    stop=test_books.BookWorkshop.stop
    request=test_books.BookWorkshop.request

    def add(self, ident, chapter, text, facts=None, title='Сцена'):
        current=self.request('get',id=ident)
        result=self.request('acceptEdited',id=ident,book_version=current['book']['version'],
                            chapter=chapter,title=title,text=text,facts=facts or {})
        if result.get('needs_confirmation'):
            result=self.request('accept',id=ident,revision=result['draft']['revision'],confirm_conflicts=True)
        return result['parts'][-1]

    @patch('server.completion')
    def test_past_preview_excludes_later_prose_facts_synopsis_and_witness(self, model):
        first=self.request('create',title='Две короны',premise='СПОЙЛЕР_СИНОПСИСА')['book']['id']
        foreign=self.request('create',title='Другая рукопись')['book']['id']
        earlier=self.add(first,1,'До рассвета печать была у Миры.',
                         {'Не знает · Мира · Личность Лисы':'не знает',
                          'Предмет · Печать':'у Миры','Псевдоним · Тэнри':'Лиса'},'До раскрытия')
        secret=self.add(first,1,'КОД_БУДУЩЕГО Рядом с Мирай вскрыли печать.',
                         {'Знает · Мира · Личность Лисы':'Тэнри',
                          'Предмет · Печать':'у Антона'},'Раскрытие')
        unrelated=self.add(foreign,1,'СЕКРЕТ_ДРУГОЙ_КНИГИ')
        cue=dict(id=first,prompt='Воспоминание: Мира и Лиса встречаются у печати.')
        self.request('scenePreview',**cue,status=409)
        self.request('scenePreview',**cue,memoryAnchor=f'after:{unrelated["id"]}',status=400)
        past={**cue,'memoryAnchor':f'before:{secret["id"]}'}
        preview=self.request('scenePreview',**past)
        body=json.loads(preview['body'])
        self.assertEqual(preview['timeScope']['partId'],secret['id'])
        self.assertEqual(preview['timeScope']['side'],'before')
        self.assertTrue(body['historic_memory'])
        self.assertEqual(body['last_accepted'],earlier['text'])
        self.assertFalse(body['premise'])
        self.assertNotIn('СПОЙЛЕР_СИНОПСИСА',preview['body'])
        self.assertNotIn('КОД_БУДУЩЕГО',preview['body'])
        self.assertNotIn('у Антона',preview['body'])
        self.assertNotIn('СЕКРЕТ_ДРУГОЙ_КНИГИ',preview['body'])
        self.assertEqual(body['character_knowledge'][0]['state'],'unknown')
        self.assertEqual(body['confirmed_identities'][0]['witnesses'],[])
        after=dict(past,memoryAnchor=f'after:{secret["id"]}')
        after_body=json.loads(self.request('scenePreview',**after)['body'])
        self.assertIn('КОД_БУДУЩЕГО',str(after_body))
        self.assertEqual(after_body['confirmed_identities'][0]['witnesses'],['Мира'])
        self.request('generate',**after,token=preview['token'],cloud=True,status=409)
        model.assert_not_called()
        model.return_value=json.dumps({'text':'Мира взяла оттиск.',
                                       'facts':{'Предмет · Печать':'у Тэнри'},
                                       'aftermath':'Запись, которая не должна попасть в настоящее.'})
        generated=self.request('generate',**past,token=preview['token'],cloud=True)
        self.assertEqual(generated['draft']['memory_anchor'],past['memoryAnchor'])
        self.assertEqual(generated['draft']['facts'],{})
        accepted=self.request('accept',id=first,revision=generated['draft']['revision'])
        self.assertEqual(accepted['parts'][-1]['memory_anchor'],past['memoryAnchor'])
        self.assertEqual(accepted['canon']['Предмет · Печать']['value'],'у Антона')
        current=self.request('scenePreview',id=first,prompt='Дальше.')
        self.assertNotIn('Мира взяла оттиск',current['body'])
        self.assertNotIn('Запись, которая не должна',current['body'])
        self.request('scenePreview',id=first,prompt='Ещё сцена.',
                     memoryAnchor=f'after:{accepted["parts"][-1]["id"]}',status=400)
        model.assert_called_once()

    @patch('server.completion')
    def test_distant_effect_and_threads_remain_separate_from_old_values(self, model):
        ident=self.request('create',title='Письмо')['book']['id']
        old=self.add(ident,1,'Мать отказала в аудиенции.',
                     {'Последствие · Аудиенция':'После отказа аудиенция возможна только через секретаря.',
                      'Начало линии · Письмо':'Письмо запечатано.',
                      'Предмет · Ключ':'у Анны'})
        for chapter in range(2,12):
            self.add(ident,chapter,'Тихий день во дворце.')
        now=self.add(ident,12,'К вечеру канцелярия опустела.',
                     {'Предмет · Ключ':'у Миры','Начало линии · Рыбалка':'Антон обещал принести удочки.'})
        prompt='Дочь снова просит аудиенцию, чтобы вручить письмо и ключ.'
        memory=self.request('sceneContext',id=ident,prompt=prompt)
        self.assertEqual(memory['olderConsequences'][0]['partId'],old['id'])
        self.assertEqual(memory['storyThreads'][0]['title'],'Письмо')
        history=next(row for row in memory['factHistory'] if row['key']=='Предмет · Ключ')
        self.assertEqual(history['current']['partId'],now['id'])
        self.assertEqual(history['previous'][0]['value'],'у Анны')
        self.assertEqual(history['current']['value'],'у Миры')
        preview=self.request('scenePreview',id=ident,prompt=prompt)
        body=json.loads(preview['body'])
        self.assertIn('через секретаря',str(body['older_consequences']))
        self.assertNotIn('у Анны',preview['body'])
        self.assertNotIn('Рыбалка',str(body['open_story_threads']))
        self.assertNotIn('factHistory',body)
        only=next(row['key'] for row in preview['choices'] if row['key'].startswith('older-'))
        removed=self.request('scenePreview',id=ident,prompt=prompt,omit=[only])
        self.assertEqual(json.loads(removed['body'])['older_consequences'],[])
        self.add(ident,12,'Мира нашла отправителя.',{'Конец линии · Письмо':'Отправитель найден.'})
        closed=self.request('sceneContext',id=ident,prompt=prompt)
        self.assertNotIn('Письмо',[row['title'] for row in closed['storyThreads']])
        model.assert_not_called()

    def test_historical_manual_notes_survive_save_but_never_modify_current_canon(self):
        ident=self.request('create',title='Зима')['book']['id']
        part=self.add(ident,1,'Мира у ворот.',{'Место · Мира':'ворота'})
        snap=self.request('save',id=ident,text='Мира раньше жила у реки.',
                          memoryAnchor=f'before:{part["id"]}',facts={'Место · Мира':'у реки'})
        self.assertEqual(snap['draft']['facts'],{'Место · Мира':'у реки'})
        self.request('accept',id=ident,revision=snap['draft']['revision'],confirm_conflicts=True,status=409)
        self.stop()
        self.start()
        self.assertEqual(self.request('get',id=ident),snap)
        self.assertEqual(snap['canon']['Место · Мира']['value'],'ворота')
