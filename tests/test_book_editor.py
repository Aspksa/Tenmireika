import json
from unittest.mock import patch

from tests import test_books
import book_editor
from book_rubrics import MODES


class EditorHTTPTests(test_books.BookWorkshop):
    # Reuse the server fixture, not the base suite's test cases.
    test_capture_is_local_and_preserves_book_draft = None
    test_begin_first_scene_from_saved_premise = None
    test_accept_edited_text_and_new_conflicts_in_one_step = None
    test_scene_tones_keep_same_author_event_and_single_pov = None
    test_scene_style_notes_local_isolated_and_not_canon = None
    test_shelf_editor_canon_and_restart = None
    test_generation_only_after_consent_and_same_book = None
    test_stale_tab_cannot_overwrite_and_invalid_facts_do_not_save = None

    def setUp(self):
        super().setUp()
        self.a=self.request('create',title='Невидимое заглавие',premise='Секрет замысла')['book']['id']
        self.b=self.request('create',title='Соседняя книга',premise='Другой мир')['book']['id']
        for ident, text in [(self.a,'В зале погасли свечи.'),(self.b,'Не отправлять Другой Роман.')]:
            part=self.request('save',id=ident,chapter=1,text=text,
                              facts={'знание читателя':'тайный канон'})['draft']
            self.request('accept',id=ident,revision=part['revision'])

    def offer(self, mode, **kwargs):
        params=dict(id=self.a,mode=mode,**kwargs)
        return params,self.request('editorPreview',**params)

    @staticmethod
    def reply(quote='В зале погасли свечи.',replacement=None,alternatives=None):
        return json.dumps(dict(findings=[dict(quote=quote,issue='Сделать выбор заметнее.',
                                              options=['Дать паузу','Добавить решение'])],
                               alternatives=alternatives or [],replacement=replacement))

    @patch('server.completion')
    def test_all_modes_and_no_manuscript_mutation(self, model):
        model.return_value=self.reply(alternatives=[
            dict(title=name,benefit='Результат',cost='Последствие') for name in
            ('Ожидаемый','Неожиданный, но подготовленный','Тихий, но болезненный')])
        state=self.request('editor',id=self.a)
        self.assertEqual([x['id'] for x in state['modes']],list(range(1,17)))
        self.assertTrue(all('instruction' not in x for x in state['modes']))
        originals=self.request('get',id=self.a)
        instructions=set()
        for mode in range(1,16):
            params,preview=self.offer(mode,text='В зале погасли свечи.')
            result=self.request('editorRun',**params,cloud=True,token=preview['token'])
            self.assertEqual(result['report']['mode'],mode)
            self.assertEqual(result['report']['findings'][0]['quote'],'В зале погасли свечи.')
            messages=model.call_args.args[2]
            self.assertEqual(messages[-1]['content'],preview['text'])
            self.assertEqual(preview['characterCount'],len(preview['text']))
            instructions.add(messages[0]['content'])
        self.assertEqual(len(instructions),15)
        self.assertEqual(model.call_count,15)
        self.assertEqual(self.request('editor',id=self.a)['history'][0]['mode'],15)
        self.assertEqual(len(self.request('editor',id=self.a)['history']),book_editor.HISTORY_LIMIT)
        self.assertFalse(self.request('editor',id=self.b)['history'])
        self.assertEqual(self.request('get',id=self.a),originals)
        self.request('editorPreview',id=self.a,mode=16,status=400)

    @patch('server.completion')
    def test_blind_preview_exact_consent_and_missing_quote(self, model):
        self.request('save',id=self.a,text='Невидимый черновик.')
        params,preview=self.offer(14,focus='Грядущий поворот',text='Невидимый черновик.',selection='Невидимый')
        for not_sent in ('Невидимое заглавие','Секрет замысла','тайный канон','Невидимый',
                         'Грядущий поворот','Другой Роман'):
            self.assertNotIn(not_sent,preview['text'])
        self.assertIn('В зале погасли свечи.',preview['text'])
        self.request('editorRun',**params,token=preview['token'],status=400)
        self.request('editorRun',**dict(params,mode=13),token=preview['token'],cloud=True,status=409)
        self.request('editorRun',**params,token=preview['token'],cloud=True,origin='http://elsewhere.test',status=403)
        model.assert_not_called()
        model.return_value=self.reply(quote='Цитата, которой в тексте нет')
        report=self.request('editorRun',**params,token=preview['token'],cloud=True)['report']
        self.assertEqual(report['findings'][0]['quote'],'')
        self.assertEqual(report['unverifiedCount'],1)

    @patch('server.completion')
    def test_exact_replacement_and_local_protection(self, model):
        before='Свечи погасли. Она запомнила тишину.'
        selected='Свечи погасли.'
        source=self.request('save',id=self.a,text=before)['draft']
        params,preview=self.offer(15,text=before,selection=selected)
        model.return_value=self.reply(quote=selected,replacement=dict(quote=selected,text='Зал погрузился во тьму.'))
        report=self.request('editorRun',**params,cloud=True,token=preview['token'])['report']
        self.assertEqual(report['source'],selected)
        self.assertEqual(report['replacement'],'Зал погрузился во тьму.')
        self.assertEqual(self.request('get',id=self.a)['draft']['text'],before)
        self.request('editorLock',id=self.a,line=selected)
        self.assertFalse(self.request('editor',id=self.b)['locks'])
        self.assertEqual(self.request('editorCheck',id=self.a,before=before,text='Она запомнила тишину.')['missing'],[selected])
        params,preview=self.offer(15,text=before,selection=selected)
        self.assertFalse(self.request('editorRun',**params,cloud=True,token=preview['token'])['report']['replacement'])
        self.request('save',id=self.a,text='Без свечей.',revision=source['revision'],status=409)
        model.return_value=json.dumps({'title':'Правка','text':'Она запомнила тишину.','facts':{}})
        self.request('generate',id=self.a,text=before,revision=source['revision'],cloud=True,status=409)
        self.stop()
        self.start()
        self.assertEqual(self.request('editor',id=self.a)['locks'],[selected])
        self.assertEqual(self.request('get',id=self.a)['draft']['text'],before)
        self.assertEqual(model.call_count,3)
        self.request('editorLock',id=self.a,line=selected,remove=True)
        self.request('save',id=self.a,text='Теперь без свечей.',revision=source['revision'])
        self.assertEqual(model.call_count,3)
        self.assertEqual(set(MODES),set(range(1,17)))

    def test_context_end_voice_neighbors_and_blind(self):
        old = 'Старый принятый эпизод.'
        # First accepted part is in chapter 1; create chapter 2 separately.
        first=self.request('save',id=self.a,chapter=2,text='Соседняя часть главы: совет.')
        self.request('accept',id=self.a,revision=first['draft']['revision'])
        long = 'Начало не должно войти. ' + 'Описание. '*1770 + '\n\n— Подруга, стой!\nЛиса обернулась.\n\nПоследний абзац главы.'
        _,ending=self.offer(13,text=long,chapter=2)
        ctx=json.loads(ending['text'])
        self.assertIn('Конец',ending['contextLabel'])
        self.assertIn('Последний абзац главы.',ctx['черновик_фрагмент'])
        self.assertNotIn('Начало не должно войти.',ctx['черновик_фрагмент'])
        self.assertEqual(ctx['принятые_фрагменты'],['Соседняя часть главы: совет.'])
        _,voice=self.offer(7,text=long,chapter=2)
        lines=json.loads(voice['text'])['реплики_и_ремарки']
        self.assertTrue(any('— Подруга, стой!' in line and 'Лиса обернулась.' in line for line in lines))
        self.assertNotIn('Начало не должно войти.',str(lines))
        _,side=self.offer(2,text='Героиня решила остаться.',chapter=2)
        self.assertIn('соседних частей',side['contextLabel'])
        self.assertEqual(len(json.loads(side['text'])['принятые_фрагменты']),2)
        _,blind=self.offer(14,text=old,chapter=2)
        self.assertEqual(list(json.loads(blind['text'])),['только_принятый_текст'])
        self.assertNotIn(old,blind['text'])

    @patch('server.completion')
    def test_addresses_disambiguate_and_claims_require_evidence(self, model):
        text = '### Вечер\n\n— Свечи погасли.\n— Тогда подождём.\n\nСвечи погасли. Но фонарь светил.'
        data,preview=self.offer(15,text=text,chapter=1)
        model.return_value=json.dumps({'findings':[
            {'kind':'conflict','quote':'Свечи погасли.','counterquote':'Но фонарь светил.','issue':'Сверь свет между репликами.'},
            {'kind':'conflict','quote':'Свечи погасли.','counterquote':'Несуществующая фраза','issue':'Не подтверждено.'},
            {'kind':'suggestion','quote':'','issue':'Сделать речь короче.'},
            {'kind':'fact','quote':'В зале погасли свечи.','issue':'Наблюдаемое событие.'}]})
        result=self.request('editorRun',**data,token=preview['token'],cloud=True)['report']
        linked,weak,opinion,fact=result['findings']
        self.assertEqual((linked['kind'],linked['citationCount'],linked['counterCitationCount']),('conflict',2,1))
        self.assertEqual([x['paragraph'] for x in linked['citations']],[2,4])
        self.assertEqual([x['origin'] for x in linked['citations']],['draft','draft'])
        self.assertEqual(weak['kind'],'hypothesis')
        self.assertEqual(weak['counterquote'],'')
        self.assertEqual(opinion['kind'],'suggestion')
        self.assertEqual(fact['kind'],'fact')
        self.assertEqual(fact['citations'][0]['origin'],'accepted')
        self.assertEqual(fact['citations'][0]['chapter'],1)
        self.assertIsNotNone(fact['citations'][0]['partId'])
        self.assertEqual(result['unverifiedCount'],1)

    @patch('server.completion')
    def test_clean_review_is_valid_but_empty_payload_is_not(self, model):
        params,preview=self.offer(1,text='Она не отступила.')
        model.return_value='{"status":"no_findings","summary":"Выбор показан ясно.","findings":[]}'
        result=self.request('editorRun',**params,cloud=True,token=preview['token'])['report']
        self.assertEqual(result['status'],'no_findings')
        self.assertEqual(result['findings'],[])
        # The clean outcome is saved in history rather than treated as provider failure.
        self.assertEqual(self.request('editor',id=self.a)['history'][0]['status'],'no_findings')
        model.return_value='{}'
        self.request('editorRun',**params,cloud=True,token=preview['token'],status=502)
        self.assertEqual(len(self.request('editor',id=self.a)['history']),1)
        self.assertEqual(model.call_count,2)
