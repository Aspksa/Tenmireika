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
        self.assertEqual(original['draft']['captured_note'],'Королева-мать — 25 хвостов.')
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
        self.assertEqual(saved['draft']['captured_note'],'Дочь — 20 хвостов.')
        self.assertFalse(saved['canon'])
        self.request('capture',id=first,note='ё'*4000,revision=saved['draft']['revision'],status=400)
        self.request('capture',id=first,note=' ',revision=saved['draft']['revision'],status=400)
        self.assertEqual(self.request('get',id=first)['draft'],saved['draft'])
        self.stop()
        self.start()
        self.assertEqual(self.request('get',id=first)['draft'],saved['draft'])
        revised=self.request('save',id=first,prompt='Другой замысел.',revision=saved['draft']['revision'])
        self.assertNotIn('captured_note',revised['draft'])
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

    @patch('server.completion')
    def test_scene_tones_keep_same_author_event_and_single_pov(self, model):
        first=self.request('create',title='Тихая долина',premise='Мельница просыпается до рассвета.')
        ident=first['book']['id']
        book=self.request('acceptEdited',id=ident,book_version=first['book']['version'],chapter=1,
                          title='До приезда',text='Анна ждала у двери.',pov='Анна',tone='warm')
        self.assertEqual(book['parts'][0]['pov'],'Анна')
        self.assertEqual(book['parts'][0]['tone'],'warm')
        event='Дочь открывает ставни и находит письмо.'
        revision=None
        messages=[]
        for tone in ('restrained','tense','warm'):
            model.return_value=json.dumps({'title':'Письмо','text':'Она открыла ставни.',
                                           'pov':'дочь','facts':{},'plot_suggestions':['Возможен спор позднее.']})
            state=self.request('generate',id=ident,chapter=1,prompt=event,text='',pov='дочь',
                               tone=tone,revision=revision,cloud=True)
            revision=state['draft']['revision']
            self.assertEqual(state['draft']['tone'],tone)
            self.assertEqual(state['draft']['pov'],'дочь')
            self.assertEqual(state['draft']['plot_suggestions'],['Возможен спор позднее.'])
            self.assertEqual(len(state['parts']),1)
            self.assertFalse(state['canon'])
            messages.append(model.call_args.args[2])
        self.assertEqual(model.call_count,3)
        self.assertEqual(len({m[0]['content'] for m in messages}),3)
        self.assertEqual(len({m[1]['content'] for m in messages}),1)
        context=json.loads(messages[0][1]['content'])
        self.assertEqual(context['author_prompt'],event)
        self.assertEqual(context['pov'],'дочь')
        self.assertEqual(context['previous_pov'],'Анна')
        for rule in ('Одна точка зрения','Войди через действие','Показывай пространство',
                     'послевкусие','не вводи нового родственника'):
            self.assertIn(rule,messages[0][0]['content'])
        self.request('generate',id=ident,tone='automatic',revision=revision,cloud=True,status=400)
        self.assertEqual(model.call_count,3)

    @patch('server.completion')
    def test_scene_style_notes_local_isolated_and_not_canon(self,model):
        first=self.request('create',title='Одна книга')['book']
        other=self.request('create',title='Вторая книга')['book']
        prior=self.request('acceptEdited',id=first['id'],book_version=first['version'],chapter=1,
                           text='В зале воцарилась тишина.',tone='tense',pov='Анна')
        self.request('acceptEdited',id=other['id'],book_version=other['version'],chapter=1,
                     text='Время остановилось.')
        edited=self.request('save',id=first['id'],chapter=1,text='Воцарилась тишина. Время остановилось.')
        self.assertEqual(edited['draft']['tone'],'tense')
        self.assertEqual(edited['draft']['pov'],'')
        self.assertEqual(edited['draft']['style_notes'],[{'phrase':'воцарилась тишина',
                            'parts':[{'id':prior['parts'][0]['id'],'chapter':1}]}])
        self.assertFalse(edited['draft']['warnings'])
        model.assert_not_called()
        self.stop()
        self.start()
        self.assertEqual(self.request('get',id=first['id'])['draft'],edited['draft'])
        model.return_value=json.dumps({'text':'Она прислушалась.','pov':'Слуга','facts':{}})
        result=self.request('generate',id=first['id'],revision=edited['draft']['revision'],cloud=True,pov='Анна')
        self.assertIn('другую точку зрения',result['draft']['warnings'][0])
        self.assertFalse(result['canon'])

    @patch('server.completion')
    def test_selected_craft_rules_reach_one_confirmed_generation_without_mutating_prose(self, model):
        first=self.request('create',title='Две короны')['book']
        ident=first['id']
        accepted=self.request('acceptEdited',id=ident,book_version=first['version'],
                              chapter=1,text='В зале повисла тишина.',pov='Мать')
        first_part=accepted['parts'][0]
        bundle=dict(id=ident,pov='Дочь',prompt='Дочь отдаёт матери ключ и отказывается солгать.')
        preview=self.request('scenePreview',**bundle)
        for rule in ('Одна точка зрения','свою цель','Эмоции через выбор','Подтекст:',
                     'Различай голоса','одну-две детали','не добавляй новую цену магии',
                     'романтическая линия','уже доступные детали','Закончи видимым сдвигом',
                     'близкие повторы'):
            self.assertIn(rule.casefold(),preview['instruction'].casefold(),rule)
        body=json.loads(preview['body'])
        self.assertEqual(body['pov'],'Дочь')
        self.assertEqual(body['previous_pov'],'Мать')
        self.assertEqual(body['author_prompt'],bundle['prompt'])
        model.assert_not_called()
        generated='В зале повисла тишина. Дочь положила ключ на стол. В зале повисла тишина.'
        model.return_value=json.dumps(dict(text=generated,pov='Дочь',facts={}))
        state=self.request('generate',**bundle,cloud=True,token=preview['token'])
        model.assert_called_once()
        self.assertEqual([x['content'] for x in model.call_args.args[2]],
                         [preview['instruction'],preview['body']])
        self.assertEqual(state['draft']['text'],generated)
        self.assertEqual(state['draft']['style_notes'],[dict(phrase='в зале повисла тишина',
                            parts=[dict(id=first_part['id'],chapter=1)],occurrences=2)])
        self.assertEqual(state['parts'],[first_part])
        self.assertFalse(state['draft']['warnings'])
        self.assertFalse(state['canon'])
        accepted_again=self.request('accept',id=ident,revision=state['draft']['revision'])
        self.assertEqual(accepted_again['parts'][1]['text'],generated)
        model.assert_called_once()

    @patch('server.completion')
    def test_local_repetition_without_prior_scene_and_no_automatic_edit(self, model):
        ident=self.request('create',title='Ключ')['book']['id']
        text='На мгновение замерла. Подняла голову и на мгновение, замерла.'
        draft=self.request('save',id=ident,text=text)['draft']
        self.assertEqual(draft['style_notes'],[dict(phrase='на мгновение замерла',parts=[],occurrences=2)])
        self.assertEqual(draft['text'],text)
        self.assertFalse(draft['warnings'])
        clean='На мгновение замерла. Положила ключ на стол.'
        updated=self.request('save',id=ident,text=clean,revision=draft['revision'])['draft']
        self.assertEqual(updated['style_notes'],[])
        model.assert_not_called()

    @patch('server.completion')
    def test_lived_scene_rules_in_preview_and_confirmed_continuation(self, model):
        first=self.request('create',title='Вторая встреча')['book']
        ident=first['id']
        source=self.request('acceptEdited',id=ident,book_version=first['version'],chapter=1,
                            text='Дочь отдала ключ и ушла.',pov='Дочь',
                            facts={'Последствие · Ключ':'Утром дочери нужно попросить ключ обратно.'})
        previous=source['parts'][0]
        bundle=dict(id=ident,pov='Дочь',prompt='Дальше. Утром мать и дочь встречаются снова.')
        preview=self.request('scenePreview',**bundle)
        instruction=preview['instruction']
        for rule in ('не с чистого листа','неверно понятая реплика','Противоречивые чувства',
                     'эмоции догнать его позже','Второстепенные герои заняты',
                     'Мир не замирает','след предыдущей сцены'):
            self.assertIn(rule,instruction)
        self.assertIn('не втискивай все',instruction)
        self.assertIn('не обещание будущей сцены',instruction)
        context=json.loads(preview['body'])
        self.assertEqual(context['last_accepted'],previous['text'])
        self.assertEqual(context['preceding_consequence']['partId'],previous['id'])
        self.assertEqual(context['preceding_consequence']['text'],'Утром дочери нужно попросить ключ обратно.')
        excluded=self.request('scenePreview',**bundle,omit=['consequence','tail'])
        self.assertIsNone(json.loads(excluded['body'])['preceding_consequence'])
        self.assertEqual(json.loads(excluded['body'])['last_accepted'],'')
        self.assertEqual(excluded['instruction'],instruction)
        self.assertEqual(self.request('get',id=ident),source)
        model.assert_not_called()
        text='Дочь протянула руку, но вместо ключа взяла со стола чашку.'
        model.return_value=json.dumps(dict(text=text,pov='Дочь',facts={}))
        state=self.request('generate',**bundle,cloud=True,token=preview['token'])
        model.assert_called_once()
        self.assertEqual([x['content'] for x in model.call_args.args[2]],[instruction,preview['body']])
        self.assertEqual(state['draft']['text'],text)
        self.assertEqual(state['parts'],source['parts'])
        self.assertEqual(state['canon'],source['canon'])

    @patch('server.build_opener')
    def test_cloud_limit_and_invalid_format_have_distinct_errors_and_keep_draft(self, opener):
        from io import BytesIO

        ident=self.request('create',title='Ночь')["book"]["id"]
        saved=self.request('save',id=ident,text='Ручная сцена, которую нельзя потерять.')
        revision=saved['draft']['revision']
        payload=dict(id=ident,revision=revision,prompt='Перепиши сцену.')
        preview=self.request('scenePreview',**payload)
        cloud=opener.return_value.open
        cloud.assert_not_called()
        def upstream(reason, content):
            return BytesIO(json.dumps({'choices':[{'finish_reason':reason,
                                     'message':{'content':content}}]}).encode())
        cloud.side_effect=[
            upstream('length','{"text":"Недописанная сцена'),
            upstream('max_tokens','{"text":"Даже закрытый JSON при сигнале лимита"}'),
            upstream('stop','Просто текст без JSON.'),
            upstream('stop','{"text":"Целая сцена."}'),
        ]
        for count, message in [(1,'лимите ответа'),(2,'лимите ответа'),(3,'в нужном формате')]:
            result=self.request('generate',**payload,token=preview['token'],cloud=True,status=502)
            self.assertIn(message,result['error'])
            self.assertNotIn('Недописанная',result['error'])
            self.assertEqual(self.request('get',id=ident),saved)
            self.assertEqual(cloud.call_count,count)
        result=self.request('generate',**payload,token=preview['token'],cloud=True)
        self.assertEqual(result['draft']['text'],'Целая сцена.')
        self.assertEqual(cloud.call_count,4)
        self.assertEqual(result['parts'],[])
