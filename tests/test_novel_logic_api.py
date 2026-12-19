"""Language limits, author intent and local recall learning through the app."""
import json
from unittest import TestCase
from unittest.mock import patch

from tests import test_books


class NovelLogicAPI(TestCase):
    setUp=test_books.BookWorkshop.setUp
    start=test_books.BookWorkshop.start
    stop=test_books.BookWorkshop.stop
    request=test_books.BookWorkshop.request

    def add(self, ident, text, facts=None, title='Сцена'):
        current=self.request('get',id=ident)
        result=self.request('acceptEdited',id=ident,book_version=current['book']['version'],
                            chapter=1,title=title,text=text,facts=facts or {})
        if result.get('needs_confirmation'):
            result=self.request('accept',id=ident,revision=result['draft']['revision'],confirm_conflicts=True)
        return result['parts'][-1]

    @patch('server.completion')
    def test_discussion_has_no_token_or_implicit_rewrite(self, model):
        book=self.request('create',title='Лиса')['book']['id']
        before=self.request('save',id=book,text='Это мой черновик.')
        bundle=dict(id=book,revision=before['draft']['revision'],prompt='А если Мира уйдёт?')
        preview=self.request('scenePreview',**bundle)
        self.assertEqual(preview['scenePlan']['mode'],'proposal')
        self.assertIsNone(preview['token'])
        refused=self.request('generate',**bundle,cloud=True,status=409)
        self.assertIn('обсуждение варианта',refused['error'])
        self.assertEqual(self.request('get',id=book),before)
        model.assert_not_called()

    @patch('server.completion')
    def test_prior_ending_protected_and_perception_separate_from_knowledge(self, model):
        ident=self.request('create',title='Ключ')['book']['id']
        source=self.add(ident,'Мирай держала ключ.',
                        {'Предмет · Ключ':'у Мирай','Подозревает · Антон · Печать':'семейный знак'})
        ending='Дворец встретил их тишиной.'
        saved=self.request('save',id=ident,text='Мирай подошла к двери.\n\n'+ending)
        payload=dict(id=ident,revision=saved['draft']['revision'],
                     prompt='Перепиши. Добавь спор, не меняй концовку, глазами Миры.')
        preview=self.request('scenePreview',**payload)
        body=json.loads(preview['body'])
        self.assertIn('ending',{row['kind'] for row in body['scene_requirements']})
        self.assertIn('viewpoint',{row['kind'] for row in body['scene_requirements']})
        self.assertEqual(body['protected_ending'],ending)
        self.assertEqual(body['character_observations'],[])
        seen=self.request('sceneContext',id=ident,prompt='Антон думает о печати.')
        self.assertEqual(seen['observations'][0]['kind'],'suspects')
        self.assertEqual(seen['observations'][0]['partId'],source['id'])
        self.assertFalse(seen['knowledge'])
        model.return_value=json.dumps({'text':'Вот изменённый финал.'})
        failed=self.request('generate',**payload,token=preview['token'],cloud=True,status=409)
        self.assertIn('финальный абзац',failed['error'])
        self.assertEqual(self.request('get',id=ident),saved)
        model.return_value=json.dumps({'text':'Он записал: '+ending})
        self.request('generate',**payload,token=preview['token'],cloud=True,status=409)
        self.assertEqual(self.request('get',id=ident),saved)
        model.return_value=json.dumps({'text':'Мирай передала ключ Антону.\n\n'+ending,
                                       'facts':{'Предмет · Ключ':'у Антона'}})
        updated=self.request('generate',**payload,token=preview['token'],cloud=True)
        review=updated['draft']['logic_review']
        self.assertTrue(any(x['status']=='supported' and 'финал' in x['message'] for x in review))
        self.assertTrue(any(x['status']=='supported' and x.get('quote')=='Мирай передала ключ Антону.' for x in review))
        self.assertEqual(updated['canon']['Предмет · Ключ']['value'],'у Мирай')
        self.assertEqual(model.call_count,3)

    @patch('server.completion')
    def test_explicit_cause_and_opt_out_source_feedback_are_local(self, model):
        book=self.request('create',title='Письмо')['book']['id']
        old=self.add(book,'Секретарь спрятал письмо и ключ в башне.',
                     {'Причина · Отказ в аудиенции · Разговор с секретарём':'да'},'Запертая башня')
        self.add(book,'Мать ждала у окна.',
                 {'Причина · Разговор с секретарём · Пропавшее письмо':'да'})
        self.add(book,'Антон поднял фонарь.')
        prompt='Дочь спорит про аудиенцию, секретаря, пропавшее письмо, ключ и башню.'
        cue=dict(id=book,prompt=prompt)
        before=self.request('sceneContext',**cue)
        self.assertEqual(len(before['causalChains'][0]['steps']),2)
        self.assertIn(old['id'],[x['partId'] for x in before['references']])
        marked=self.request('sceneRecallFeedback',**cue,partId=old['id'],unwanted=True)
        self.assertIn(old['id'],marked['recallFeedback']['marked'])
        self.assertFalse(marked['recallFeedback']['demoted'])
        second=prompt+' Утро.'
        second_mark=self.request('sceneRecallFeedback',id=book,prompt=second,partId=old['id'],unwanted=True)
        self.assertIn(old['id'],second_mark['recallFeedback']['demoted'])
        raw=self.request('scenePreview',**cue)
        body=json.loads(raw['body'])
        self.assertEqual(len(body['confirmed_causal_chains'][0]['steps']),2)
        self.assertNotIn('recallFeedback',body)
        self.assertNotIn('отмечал источник',raw['body'])
        unmarked=self.request('sceneRecallFeedback',**cue,partId=old['id'],unwanted=False)
        self.assertNotIn(old['id'],unmarked['recallFeedback']['marked'])
        self.assertNotIn(old['id'],unmarked['recallFeedback']['demoted'])
        self.request('sceneRecallFeedback',**cue,partId=99999,unwanted=True,status=409)
        model.assert_not_called()

    def test_request_about_telling_one_character_does_not_mean_everyone_knows(self):
        ident=self.request('create',title='Секрет')['book']['id']
        spec=dict(id=ident,prompt='Пусть мать узнает про письмо, но не говорит дочери.')
        preview=self.request('scenePreview',**spec)
        plan=preview['scenePlan']
        self.assertEqual(plan['mode'],'instruction')
        self.assertEqual({row['kind'] for row in plan['requirements']},{'knowledge','withhold'})
        self.assertIn('не говорит дочери',[row['label'] for row in plan['requirements']])
        direct=self.request('scenePreview',id=ident,prompt='Если мать откажется, покажи реакцию дочери.')
        self.assertEqual(direct['scenePlan']['mode'],'instruction')
