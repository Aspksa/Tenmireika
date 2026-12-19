import json
from unittest import TestCase
from unittest.mock import patch

from tests import test_books


class BookBrain(TestCase):
    setUp = test_books.BookWorkshop.setUp
    start = test_books.BookWorkshop.start
    stop = test_books.BookWorkshop.stop
    request = test_books.BookWorkshop.request

    def add_part(self, ident, text, facts=None, title='Сцена'):
        now=self.request('get',id=ident)
        return self.request('acceptEdited',id=ident,book_version=now['book']['version'],
                            chapter=1,text=text,title=title,facts=facts or {})

    @patch('server.completion')
    def test_graph_history_and_semantic_rag_are_read_only_and_book_scoped(self,model):
        a=self.request('create',title='Две короны')['book']['id']
        b=self.request('create',title='Чужой')['book']['id']
        a_old=self.add_part(a,'Дочь промолчала, едва мать подняла взгляд.',
                            {'Родство · Королева-мать · Дочь':'мать','Не знает · Дочь · Печать':'семейная тайна'},
                            'Невысказанный ответ')
        self.add_part(a,'На заре начался дождь.',{'Знает · Дочь · Печать':'её сломали'})
        draft=self.request('get',id=a)['draft']
        self.request('accept',id=a,revision=draft['revision'],confirm_conflicts=True)
        self.add_part(b,'СЕКРЕТ_ДРУГОЙ_КНИГИ: она боялась возразить и промолчала.')
        before=self.request('get',id=a)
        local=self.request('sceneContext',id=a,prompt='Она не осмелилась возразить.')
        hit=next(x for x in local['references'] if x['partId']==a_old['parts'][0]['id'])
        self.assertIn(hit['match'],('semantic','hybrid'))
        self.assertIn('промолчала',hit['quote'])
        graph=self.request('bookGraph',id=a,prompt='Королева-мать видит дочь',full=True)
        self.assertIn('kinship',[e['kind'] for e in graph['edges']])
        self.assertTrue(any(x['key'].startswith('Не знает') and not x['current'] for x in graph['history']))
        self.assertNotIn('СЕКРЕТ_ДРУГОЙ_КНИГИ',str((local,graph)))
        self.assertEqual(self.request('get',id=a),before)
        model.assert_not_called()

    @patch('server.completion')
    def test_preview_removes_exact_context_rejects_stale_and_enforces_cloud_flag(self,model):
        ident=self.request('create',title='Короны',premise='ЗАМЫСЕЛ_КНИГИ')['book']['id']
        self.add_part(ident,'Старое янтарное кольцо в башне.',{'Предмет · кольцо':'в башне'})
        bundle=dict(id=ident,prompt='Антон ищет кольцо.')
        preview=self.request('scenePreview',**bundle)
        self.assertIn('в башне',preview['body'])
        excluded=[row['key'] for row in preview['choices']]
        new=self.request('scenePreview',**bundle,omit=excluded)
        for phrase in ('в башне','ЗАМЫСЕЛ_КНИГИ'):
            self.assertNotIn(phrase,new['body'])
        self.request('generate',**bundle,omit=excluded,token=preview['token'],cloud=True,status=409)
        self.request('generate',**bundle,omit=excluded,token=new['token'],status=400)
        self.request('generate',id=ident,prompt='Новый план.',omit=excluded,token=new['token'],cloud=True,status=409)
        model.assert_not_called()
        model.return_value=json.dumps({'text':'Он метнулся к двери.'})
        result=self.request('generate',**bundle,omit=excluded,token=new['token'],cloud=True)
        sent=model.call_args.args[2]
        self.assertEqual(sent[-1]['content'],new['body'])
        self.assertEqual(sent[0]['content'],new['instruction'])
        self.assertEqual(result['draft']['context']['references'],[])
        self.assertEqual({row['key'] for row in result['draft']['context']['selection'] if not row['selected']},set(excluded))
        self.assertNotIn('selection',json.loads(new['body']))
        self.assertEqual(result['draft']['generation_id'],result['draft']['revision'])

    @patch('server.completion')
    def test_growth_applies_to_one_book_and_edited_revision_cannot_be_rated(self,model):
        a=self.request('create',title='История')['book']['id']
        b=self.request('create',title='Другая история')['book']['id']
        text='Она держала блюдце у двери, смотрела на окно и ждала посланника. На мгновение повисла тишина. Принц вернулся через зал и поставил ключ возле свечи. С лестницы снова послышались шаги.'
        model.return_value=json.dumps({'text':text})
        for i in range(2):
            prior=self.request('get',id=a)['draft']
            revision=prior['revision'] if prior else None
            draft=self.request('generate',id=a,revision=revision,prompt='Принц приходит.',cloud=True)['draft']
            self.request('growthFeedback',id=a,revision=draft['revision'],generation=draft['generation_id'],rating='did_not_fit')
            edited=self.request('save',id=a,revision=draft['revision'],text=text.replace('На мгновение повисла тишина. ',''))['draft']
            self.request('growthFeedback',id=a,revision=edited['revision'],generation=draft['generation_id'],rating='better',status=409)
        diary=self.request('bookGrowth',id=a)
        self.assertEqual(len(diary['lessons']),1)
        lesson=diary['lessons'][0]
        self.assertEqual(lesson['status'],'todo')
        self.assertFalse(self.request('bookGrowth',id=b)['lessons'])
        bundle=dict(id=a,revision=edited['revision'],prompt='Ещё раз.')
        before=self.request('scenePreview',**bundle)
        self.request('growthLesson',id=a,lessonId=lesson['id'],lessonStatus='activate')
        self.request('generate',**bundle,cloud=True,token=before['token'],status=409)
        approved=self.request('scenePreview',**bundle)
        self.assertIn('author_style_habits',approved['body'])
        new=self.request('generate',**bundle,cloud=True,token=approved['token'])['draft']
        self.assertEqual(self.request('bookGrowth',id=a)['lessons'][0]['applications'][0]['generation'],new['generation_id'])
        self.request('growthLesson',id=a,lessonId=lesson['id'],lessonStatus='undo')
        self.assertNotIn('author_style_habits',self.request('scenePreview',id=a,revision=new['revision'])['body'])

    @patch('server.completion')
    def test_bare_continue_recalls_old_source_from_accepted_ending_once(self, model):
        first=self.request('create',title='Письмо под печатью')['book']['id']
        foreign=self.request('create',title='Чужой роман')['book']['id']
        old_text='Печать Сумерек треснула в руке у Анны.'
        old=self.add_part(first,old_text,title='Старая печать')['parts'][0]
        self.add_part(foreign,'Печать Сумерек раскололась. ЧУЖОЙ ТЕКСТ')
        for opening in ('Утро было ясным.','Близилась зима.','Мира выпила чай.'):
            self.add_part(first, opening)
        tail='Антон увидел Печать Сумерек на письме.'
        current=self.add_part(first,tail)
        bundle=dict(id=first,prompt='Дальше.')
        local=self.request('sceneContext',**bundle)
        self.assertTrue(local['recallFromEnding'])
        hits=local['references']
        distant=next(r for r in hits if r['partId']==old['id'])
        self.assertEqual(distant['quote'],old_text)
        self.assertEqual([r['quote'] for r in hits].count(tail),1)
        self.assertNotIn('ЧУЖОЙ ТЕКСТ',str(hits))
        original=self.request('scenePreview',**bundle)
        body=json.loads(original['body'])
        self.assertEqual(body['last_accepted'],tail)
        self.assertNotIn(tail,[r['quote'] for r in body['earlier_sources']])
        source=next(choice for choice in original['choices'] if old_text in choice['value'])
        new=self.request('scenePreview',**bundle,omit=[source['key']])
        self.assertNotIn(old_text,new['body'])
        self.assertEqual(self.request('get',id=first),current)
        self.request('generate',**bundle,omit=[source['key']],cloud=True,token=original['token'],status=409)
        model.assert_not_called()
        model.return_value=json.dumps({'text':'Антон спрятал письмо.'})
        completed=self.request('generate',**bundle,omit=[source['key']],cloud=True,token=new['token'])
        model.assert_called_once()
        self.assertEqual(model.call_args.args[2][-1]['content'],new['body'])
        self.assertEqual(completed['parts'],current['parts'])

    def test_indirect_recall_is_labelled_in_local_preview_and_not_promoted_to_fact(self):
        ident=self.request('create',title='Дочь и корона')['book']['id']
        older=self.add_part(ident,'Дочь не поклонилась матери. Шагнула к столу.')['parts'][0]
        state=self.add_part(ident,'Снаружи падал снег.')
        prompt='Дочь снова пошла против матери.'
        preview=self.request('scenePreview',id=ident,prompt=prompt)
        content=json.loads(preview['body'])
        source=next(x for x in content['earlier_sources'] if x['partId']==older['id'])
        self.assertIn('не подтверждение',source['evidence'])
        self.assertNotIn('evidence',content['canon'])
        self.assertIn('возможные параллели',preview['instruction'])
        self.assertEqual(self.request('get',id=ident),state)
