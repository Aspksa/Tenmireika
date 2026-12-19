"""Run from the repository root with python -m tests.interface."""
from contextlib import contextmanager
from pathlib import Path
from shutil import which

from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from server import ClientError, create_server


@contextmanager
def running_server(key=''):
    sample_rates = {
        'GigaChat/GigaChat-4-708B-A41': ('0','0'),
        'deepseek-ai/DeepSeek-V4.1-Flash-1214': ('24.4122','122'),
        'qwen/qwen3.7-flash': ('5.34','23.14'),
    }
    with TemporaryDirectory() as directory, patch('literary_models.rates',return_value=sample_rates):
        with create_server(0, Path(directory) / 'test.sqlite3', key) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield f'http://127.0.0.1:{server.server_port}'
            finally:
                server.shutdown()
                thread.join()


def check_cloud(page):
    with running_server('dummy-test-key') as url, patch('server.completion') as completion:
        completion.return_value = 'Ответ модели'
        page.goto(url)
        expect(page.locator('#mode')).to_have_text('Cloud.ru')
        state = page.request.get(url + '/api/state')
        assert 'dummy-test-key' not in state.text()
        assert page.request.get(url + '/data/tenmireika.sqlite3').status == 404
        assert page.request.get(url + '/server.py').status == 404
        assert page.request.post(url + '/api/turn', data={},
                                 headers={'Origin': 'https://example.org'}).status == 403
        page.click('#scope')
        page.get_by_text('Дизайн', exact=True).click()
        page.fill('#query', 'Проверка')
        page.set_input_files('#file', {
            'name': 'wrong.png', 'mimeType': 'image/png', 'buffer': b'invalid'
        })
        page.click('#send')
        expect(page.locator('#notice')).to_contain_text('Удалите')
        completion.assert_not_called()
        page.click('#remove')
        page.click('#send')
        expect(page.locator('#messages')).to_contain_text('Ответ модели')
        assert 'Дизайн' in completion.call_args.args[2][0]['content']
        page.reload()
        expect(page.locator('#messages')).to_contain_text('Ответ модели')
        completion.side_effect = ClientError(502, 'Ошибка API')
        page.fill('#query', 'Повторить')
        page.click('#send')
        expect(page.locator('#notice')).to_have_text('Ошибка API')
        expect(page.locator('#query')).to_have_value('Повторить')
        expect(page.locator('#send')).to_be_enabled()



def check_sources(page):
    from tests.test_luna import sample_vk
    with running_server('test-key') as url, patch('server.completion') as completion, \
            patch('vk_community.request_vk', side_effect=sample_vk):
        completion.return_value = 'Готово'
        page.goto(url)
        expect(page.locator('#mode')).to_have_text('Cloud.ru')
        file = {'name': 'notes.md', 'mimeType': 'text/markdown', 'buffer': b'Python\nprivate-end'}
        page.set_input_files('#file', file)
        page.click('#send')
        expect(page.locator('#messages')).to_contain_text('Разработка')
        completion.assert_not_called()
        page.set_input_files('#file', file)
        page.fill('#query', 'Что в конце?')
        page.check('#readWithAI')
        page.click('#send')
        expect(page.locator('#preview')).to_contain_text('private-end')
        page.click('#reviewCancel')
        completion.assert_not_called()
        expect(page.locator('#query')).to_have_value('Что в конце?')
        page.click('#send')
        page.click('#reviewSend')
        expect(page.locator('#messages')).to_contain_text('Готово')
        assert 'private-end' in completion.call_args.args[2][-1]['content']
        assert 'private-end' not in page.request.get(url+'/api/state').text()
        page.click('#new')
        page.click('#addGroup')
        page.fill('#vkKey', 'g42')
        page.click('#vkConnect')
        page.click('#vkAdvanced summary')
        page.fill('#vkStatsKey', 'private-user-key')
        page.click('#vkStatsForm button')
        expect(page.locator('#vkChart svg')).to_be_visible()
        page.select_option('#vkRange', '7')
        page.click('#askVk')
        expect(page.locator('#attachment')).to_contain_text('Группа 42')
        page.click('#send')
        expect(page.locator('#preview')).to_contain_text('Охват')
        expect(page.locator('#preview th').nth(1)).to_have_text('Охват')
        expect(page.locator('#preview tbody tr')).to_have_count(8)
        assert completion.call_count == 1
        page.click('#reviewSend')
        expect(page.locator('#messages')).to_contain_text('Готово')
        payload = completion.call_args.args[2][-1]['content']
        assert 'Группа 42' not in payload and 'private-user-key' not in payload and 'g42' not in payload
        assert '199' in payload and '193' in payload and '192' not in payload and '542' in payload
        assert completion.call_count == 2
        page.click('#new')
        page.set_viewport_size({'width': 360, 'height': 740})
        page.click('#showChat')
        page.set_input_files('#file', dict(file, buffer=b'x'*12000+b'last-line'))
        page.check('#readWithAI')
        page.click('#send')
        expect(page.locator('#reviewCost')).to_contain_text('Запросов — 3')
        expect(page.locator('#preview')).to_contain_text('last-line')
        assert page.locator('#review').evaluate('el => el.scrollWidth <= el.clientWidth')
        page.click('#reviewSend')
        expect(page.locator('#messages')).to_contain_text('Готово')
        assert completion.call_count == 5
        page.set_viewport_size({'width': 1366, 'height': 768})


def check_learning(page):
    with running_server() as url:
        page.goto(url)
        page.click('#search')
        page.fill('#filter', 'Python')
        page.press('#filter', 'Enter')
        page.fill('#query', 'Что такое Kubernetes?')
        page.click('#send')
        expect(page.locator('#total')).to_have_text('109 тем')
        page.reload()
        expect(page.locator('#total')).to_have_text('109 тем')
        page.wait_for_function("() => targets.some(t => t.topic === 'Kubernetes')")
        page.click('#search')
        page.fill('#filter', 'kubernetes')
        expect(page.locator('#results')).to_contain_text('Kubernetes · Разработка')
        page.press('#filter', 'Enter')
        page.click('#sectionInfo')
        page.click('#topicList .learned button')
        expect(page.locator('#total')).to_have_text('108 тем')
        page.reload()
        expect(page.locator('#mode')).to_have_text('Локально')
        expect(page.locator('#total')).to_have_text('108 тем')


def check_settings(page):
    with running_server() as url, patch('server.chat_models') as catalog, \
            patch('server.completion') as completion:
        catalog.return_value = ['provider/model-a', 'provider/model-b']
        completion.return_value = 'Готово'
        page.goto(url)
        page.click('#settings')
        page.fill('#apiKey', 'sample-secret')
        expect(page.locator('#enabled')).to_be_checked()
        page.select_option('#models', 'provider/model-a')
        page.click('#savePrefs')
        expect(page.locator('#preferences')).not_to_be_visible()
        expect(page.locator('#mode')).to_have_text('Cloud.ru')
        page.reload()
        expect(page.locator('#mode')).to_have_text('Cloud.ru')
        page.click('#mode')
        expect(page.locator('#apiKey')).to_have_value('')
        expect(page.locator('#models')).to_have_value('provider/model-a')
        page.select_option('#models', 'provider/model-b')
        page.click('#savePrefs')
        expect(page.locator('#preferences')).not_to_be_visible()
        page.fill('#query', 'Проверка')
        page.set_input_files('#file', {
            'name': 'wrong.png', 'mimeType': 'image/png', 'buffer': b'invalid'
        })
        page.click('#send')
        expect(page.locator('#notice')).to_contain_text('Удалите')
        completion.assert_not_called()
        page.click('#remove')
        page.click('#send')
        expect(page.locator('#messages')).to_contain_text('Готово')
        assert completion.call_args.args[:2] == ('sample-secret', 'provider/model-b')
        assert 'sample-secret' not in page.request.get(url + '/api/state').text()
        assert 'sample-secret' not in str(page.context.storage_state())
        assert page.request.get(url + '/test.cloud.json').status == 404
        assert page.request.post(url + '/api/settings', data={},
                                 headers={'Origin': 'https://example.org'}).status == 403
        page.set_viewport_size({'width': 375, 'height': 680})
        page.click('#settings')
        page.once('dialog', lambda dialog: dialog.accept())
        page.click('#forgetKey')
        expect(page.locator('#mode')).to_have_text('Локально')
        assert not page.request.get(url + '/api/state').json()['hasKey']
        catalog.side_effect = ClientError(502, 'Нет связи')
        page.click('#settings')
        expect(page.locator('#catalogStatus')).to_contain_text('недоступен')
        page.select_option('#models', '')
        page.fill('#manualModel', 'test/manual')
        page.click('#savePrefs')
        expect(page.locator('#preferences')).not_to_be_visible()
        assert page.request.get(url + '/api/state').json()['selectedModel'] == 'test/manual'


def check_persona_vk(page):
    with running_server('dummy-key') as url, patch('vk_community.request_vk') as vk, \
            patch('server.completion', return_value='Здравствуйте!') as completion:
        vk.side_effect = [{'mask': 1}, {'groups': [{'id': 42, 'name': 'Моя группа', 'members_count': 17}]},
                          {'count': 3, 'items': [{'text': 'private-text'}]}]
        page.goto(url)
        page.click('#search')
        page.fill('#filter', 'Личность')
        page.press('#filter', 'Enter')
        page.click('#configureSection')
        page.fill('#aiName', 'Мира')
        page.fill('#aiStyle', 'Очень кратко')
        page.fill('#aiRules', 'Обращайся на ты')
        page.click('#personaForm [type=submit]')
        expect(page.locator('#preferences')).not_to_be_visible()
        page.reload()
        page.fill('#query', 'Привет')
        page.click('#send')
        expect(page.locator('.sender')).to_have_text('Мира')
        assert 'Обращайся на ты' in completion.call_args.args[2][0]['content']
        page.set_viewport_size({'width': 375, 'height': 700})
        page.click('#search')
        page.fill('#filter', 'ВКонтакте')
        page.press('#filter', 'Enter')
        page.click('#configureSection')
        page.fill('#vkKey', 'sample-vk-token')
        page.click('#vkConnect')
        expect(page.locator('#vkName')).to_have_text('Моя группа')
        expect(page.locator('#memberCount')).to_have_text('17')
        page.click('#vkUnread')
        expect(page.locator('#unreadCount')).to_have_text('3')
        state = page.request.get(url + '/api/state').text()
        assert 'sample-vk-token' not in state and 'private-text' not in state
        assert 'sample-vk-token' not in str(page.context.storage_state())
        assert page.request.get(url + '/test.vk.json').status == 404
        assert page.request.post(url + '/api/vk', data={'action': 'disconnect'},
                                 headers={'Origin': 'https://example.org'}).status == 403
        page.once('dialog', lambda dialog: dialog.accept())
        page.click('#vkDisconnect')
        expect(page.locator('#vkStatus')).to_have_text('Не подключено')
        assert completion.call_count == 1


def check_luna(page):
    from tests.test_luna import sample_vk
    with running_server() as url, patch('vk_community.request_vk', side_effect=sample_vk):
        for i in range(1, 100):
            result = page.request.post(url + '/api/vk', headers={'Origin': url},
                                       data={'action': 'connect', 'key': f'g{i}'})
            assert result.ok
        page.goto(url)
        page.click('#vkOrbit')
        expect(page.locator('#groupGrid button')).to_have_count(99)
        page.click('#addGroup')
        page.fill('#vkKey', 'g100')
        page.click('#vkConnect')
        expect(page.locator('#vkName')).to_have_text('Группа 100')
        expect(page.locator('#vkAdd')).to_be_disabled()
        page.click('#vkShow')
        expect(page.locator('#groupGrid button')).to_have_count(100)
        expect(page.locator('#addGroup')).to_be_hidden()
        page.click('#backGroups')
        expect(page.locator('#graph')).to_be_visible()
        page.set_viewport_size({'width': 1366, 'height': 820})
        page.click('#search')
        page.fill('#filter', 'ВКонтакте')
        page.press('#filter', 'Enter')
        page.wait_for_function('() => new Set(targets.map(t=>t.section)).size === 18 && selected === vkSection')
        expect(page.locator('#groupGrid button')).to_have_count(100)
        assert page.evaluate('''() => {
            const circles = Array.from(document.querySelectorAll('#groupGrid button'));
            const rects = circles.map(c=>c.getBoundingClientRect());
            return new Set(circles.map(c=>c.title)).size === 100 && rects.every(a =>
                a.width > 30 && rects.every(b => a === b ||
                    a.left >= b.right || b.left >= a.right || a.top >= b.bottom || b.top >= a.bottom));
        }''')
        page.fill('#groupQuery', 'Группа 25')
        expect(page.locator('#groupGrid button')).to_have_count(1)
        page.click('#groupGrid button')
        expect(page.locator('#vkName')).to_have_text('Группа 25')
        page.click('#vkSample')
        expect(page.locator('#vkBreakdown')).to_contain_text('Кино и сериалы')
        page.click('#vkAdvanced summary')
        page.fill('#vkStatsKey', 'private-user-key')
        page.click('#vkStatsForm button')
        expect(page.locator('#vkInsight')).to_contain_text('Прогноз')
        expect(page.locator('#vkStatsKey')).to_have_value('')
        expect(page.locator('#vkChart svg')).to_be_visible()
        page.select_option('#vkRange', '7')
        expect(page.locator('#vkChart circle')).to_have_count(7)
        page.fill('#vkSearch', 'Группа 85')
        page.click('#vkList button')
        expect(page.locator('#vkName')).to_have_text('Группа 85')
        expect(page.locator('#vkInsight')).not_to_contain_text('Прогноз на')
        expect(page.locator('#vkBreakdown')).not_to_contain_text('Кино и сериалы')
        page.click('#closePrefs')
        page.fill('#groupQuery', '')
        page.locator('#groupRows button').last.click()
        expect(page.locator('#vkName')).to_have_text('Группа 100')
        page.click('#vkShow')
        expect(page.locator('#graph')).to_be_visible()
        expect(page.locator('#count')).to_have_text('18 разделов')
        page.fill('#query', 'Черновик')
        page.click('#expand')
        expect(page.locator('#vkPanel')).to_be_hidden()
        expect(page.locator('#chatPanel')).to_be_hidden()
        page.keyboard.press('Escape')
        expect(page.locator('#query')).to_have_value('Черновик')
        expect(page.locator('#groupGrid button[aria-current=true]')).to_have_text('100')
        expect(page.locator('#query')).to_be_visible()
        expect(page.locator('#groupGrid button')).to_have_count(100)



def check_dashboard(page):
    from tests.test_dashboard import dashboard_vk
    with running_server() as url, patch('vk_community.request_vk', side_effect=dashboard_vk), \
            patch('vk_community.sleep'):
        for i in [1, 2]:
            assert page.request.post(url+'/api/vk', headers={'Origin':url},
                                     data={'action':'connect','key':f'g{i}'}).ok
        page.goto(url)
        page.locator('#groupRows button').first.click()
        page.click('#vkStar')
        page.click('#vkAuto')
        expect(page.locator('#vkProgress')).to_contain_text('включён')
        page.click('#vkSample')
        expect(page.locator('.distribution')).to_have_count(4)
        page.click('#goWall')
        page.fill('#wallKey','personal-secret')
        page.click('#wallForm button')
        expect(page.locator('#wallStats')).to_contain_text('Максимальный ER')
        expect(page.locator('#wallKey')).to_have_value('')
        expect(page.locator('.heat-grid button')).to_have_count(7)
        page.click('#vkAdvanced summary')
        page.fill('#vkStatsKey','personal-secret')
        page.click('#vkStatsForm button')
        expect(page.locator('#vkChart output')).to_contain_text('Охват')
        page.click('#lunaEdit')
        page.select_option('#lunaGoal', 'reach')
        page.fill('#lunaTopic', 'Городские прогулки')
        page.fill('#lunaNotes', '<b>Личный план</b>')
        page.click('#lunaSave')
        expect(page.locator('#lunaFocus')).to_contain_text('Городские прогулки')
        page.click('#lunaStart')
        expect(page.locator('#lunaTrial')).to_contain_text('Проверяем до')
        page.click('#lunaHistory > summary')
        expect(page.locator('.luna-notes')).to_have_text('<b>Личный план</b>')
        expect(page.locator('.luna-notes b')).to_have_count(0)
        expect(page.locator('#lunaLearned')).to_contain_text('Видео')
        page.locator('#vkList button').last.click()
        expect(page.locator('#lunaFocus')).to_contain_text('Прирост подписчиков')
        expect(page.locator('#lunaTrial')).not_to_contain_text('Проверяем до')
        expect(page.locator('.luna-notes')).to_have_count(0)
        page.locator('#vkList button').first.click()
        expect(page.locator('#lunaTrial')).to_contain_text('Проверяем до')
        page.once('dialog', lambda dialog: dialog.accept())
        page.click('#lunaCancel')
        expect(page.locator('#lunaStart')).to_be_visible()
        page.select_option('#vkMetric','reach')
        page.click('#calendarBlock summary')
        expect(page.locator('#calendar button')).to_have_count(30)
        page.locator('#calendar button').last.click()
        expect(page.locator('#calendar output')).to_contain_text('Охват')
        page.click('#calendarBlock summary')
        page.click('#vkFull')
        expect(page.locator('#vkFull')).to_have_attribute('aria-pressed','true')
        page.click('#compareGroups')
        expect(page.locator('#compareRows button')).to_have_count(2)
        page.check('#starsOnly')
        expect(page.locator('#compareRows button')).to_have_count(1)
        page.click('#closeCompare')
        with page.expect_download() as download:
            page.click('#vkExcel')
        assert download.value.path().read_bytes().startswith(b'PK')
        page.set_viewport_size({'width':375, 'height':760})
        for selector in ('#preferences', '#vkForm', '#vkReport'):
            assert page.locator(selector).evaluate('(el) => el.scrollWidth <= el.clientWidth + 1'), selector
        page.click('#vkAuto')
        expect(page.locator('#vkProgress')).to_contain_text('отключён')
        page.click('#closePrefs')


def check_lab(page):
    from tests.test_dashboard import dashboard_vk
    with running_server() as url, patch('vk_community.request_vk', side_effect=dashboard_vk):
        def action(name, **kwargs):
            result = page.request.post(url+'/api/vk', headers={'Origin':url},data=dict(action=name,**kwargs))
            assert result.ok
            return result.json()

        action('connect',key='g1')
        action('wall',id=1,userKey='temp-key')
        action('statistics',id=1,userKey='temp-key')
        page.goto(url)
        page.locator('#groupRows button').first.click()
        page.click('#openLab')
        expect(page.locator('#labState')).to_have_text('Ручной режим')
        page.click('#labRun')
        expect(page.locator('#labMain')).to_contain_text('Сегодня',timeout=10000)
        page.click('[data-view="content"]')
        expect(page.locator('#labMain')).to_contain_text('Длина текста')
        expect(page.locator('#labMain')).to_contain_text('Первые трое суток')
        page.click('[data-view="models"]')
        page.select_option('#labMain select','engagement')
        expect(page.locator('#labMain')).to_contain_text('365')
        page.click('[data-view="experiments"]')
        expect(page.locator('#labMain')).to_contain_text('Пар с разным ER')
        expect(page.locator('#labMain')).to_contain_text('24,5 часа')
        page.click('[data-view="system"]')
        expect(page.locator('#labMain')).to_contain_text('Журнал')
        expect(page.locator('#labMain')).to_contain_text('Свежесть данных')
        page.click('#labSwitch')
        expect(page.locator('#labSwitch')).to_have_text('Остановить')
        page.click('#labAccess summary')
        page.fill('#labKey','temp-key')
        page.click('#labKeyForm button:first-of-type')
        expect(page.locator('#labRevoke')).to_be_visible()
        expect(page.locator('#labKey')).to_have_value('')
        page.click('#labRevoke')
        expect(page.locator('#labRevoke')).to_be_hidden()
        assert 'temp-key' not in str(action('labStatus',id=1))
        page.click('#labSwitch')
        expect(page.locator('#labSwitch')).to_have_text('Включить автопилот')
        assert not action('labStatus',id=1)['key']
        page.set_viewport_size({'width':350,'height':750})
        for tab in ('system','strategy','models','experiments','content'):
            page.click(f'[data-view="{tab}"]')
            assert page.locator('#lab').evaluate('(el)=>el.scrollWidth<=el.clientWidth+1'),tab
        page.click('#labClose')
        page.click('#closePrefs')


def check_columns(page):
    expect(page.locator('#layouts, #overview, #nucleus')).to_have_count(0)
    for width in [921, 1024, 1366]:
        page.set_viewport_size({'width': width, 'height': 768})
        for selector in ('#communities', '#graph', '#query'):
            expect(page.locator(selector)).to_be_visible()
        assert page.evaluate("""() => {
            const [left, center, right] = ['vkPanel','graph','chatPanel'].map(id =>
                document.getElementById(id).getBoundingClientRect());
            return left.right <= center.left && center.right <= right.left &&
                Math.abs(center.left + center.right - innerWidth) < 1 &&
                [...document.querySelectorAll('header,.tools,#groupGrid')].every(el =>
                    el.scrollWidth <= el.clientWidth + 1);
        }""")


def check_chat(page):
    expect(page.locator('#communities')).to_be_visible()
    expect(page.locator('#groupCapacity')).to_have_text('0 / 100')
    page.click('#addGroup')
    expect(page.locator('#vkKey')).to_be_visible()
    page.click('#closePrefs')
    page.locator('#suggestions button').first.click()
    expect(page.locator('.links button')).to_have_count(18)
    page.locator('.links button').nth(1).click()
    assert 'Дизайн' in page.inner_text('#scope')
    page.click('#discuss')
    expect(page.locator('#messages')).to_contain_text('Иконки')

    page.click('#new')
    page.click('#search')
    page.fill('#filter', 'Python')
    page.keyboard.press('Enter')
    assert 'Разработка' in page.inner_text('#scope')
    page.fill('#query', 'Покажи связи')
    page.press('#query', 'Enter')
    expect(page.locator('#messages')).to_contain_text('Нейросети')
    page.reload()
    expect(page.locator('#messages')).to_contain_text('Нейросети')

    page.click('#new')
    page.click('#history')
    assert page.locator('#results button').count() == 2
    page.locator('#results button').last.click()
    expect(page.locator('#messages')).to_contain_text('Иконки')

    page.click('#new')
    page.set_input_files('#file', {
        'name': 'test.txt',
        'mimeType': 'text/plain',
        'buffer': 'JavaScript и Типографика'.encode()
    })
    page.get_by_text('test.txt').wait_for()
    page.click('#send')
    expect(page.locator('#messages')).to_contain_text('Разработка')
    expect(page.locator('#messages')).to_contain_text('Дизайн')


def check_search_and_drafts(page):
    page.click('#new')
    page.click('#search')
    page.fill('#filter', 'И')
    expect(page.locator('#results')).to_contain_text('Иконки · Дизайн')
    expect(page.locator('#results')).to_contain_text('Интерфейсы · Дизайн')
    page.fill('#filter', 'ВК')
    expect(page.locator('#results button').first).to_have_text('ВК')
    page.press('#filter', 'Enter')
    page.click('#sectionInfo')
    expect(page.locator('#topicList li')).to_have_count(6)
    expect(page.locator('#sectionIdea')).to_contain_text('публикаций')
    page.locator('#relatedSections button').last.click()
    expect(page.locator('#scope')).to_contain_text('Аналитика')

    page.fill('#query', 'Черновик <b>текст</b>')
    page.set_input_files('#file', {
        'name': 'draft.txt', 'mimeType': 'text/plain', 'buffer': b'private-content SQL'
    })
    page.click('#discuss')
    expect(page.locator('#messages')).to_contain_text('Отчёты')
    expect(page.locator('#messages')).not_to_contain_text('draft.txt')
    expect(page.locator('#query')).to_have_value('Черновик <b>текст</b>')
    expect(page.locator('#attachment')).to_contain_text('draft.txt')
    page.click('#send')
    expect(page.locator('#messages')).to_contain_text('draft.txt')
    expect(page.locator('#attachment')).to_be_hidden()
    page.click('#new')
    page.click('#history')
    expect(page.locator('#exportChat')).to_be_hidden()
    page.fill('#filter', 'абвгд123')
    expect(page.locator('#results')).to_have_text('Ничего не найдено')
    page.fill('#filter', 'ОТЧЕТЫ')
    expect(page.locator('#results mark').first).to_have_text('Отчёты')
    page.press('#filter', 'Enter')
    expect(page.locator('.answer.found')).to_contain_text('Отчёты')
    page.click('#history')
    page.fill('#filter', 'черновик <b>')
    expect(page.locator('#results mark')).to_have_text('Черновик <b>')
    expect(page.locator('#results b')).to_have_count(0)
    with page.expect_download() as download:
        page.click('#exportChat')
    transcript = download.value.path().read_text(encoding='utf-8-sig')
    assert 'Отчёты' in transcript and 'draft.txt' in transcript
    assert 'private-content' not in transcript
    page.click('#close')


def check_map(page):
    page.click('#plus')
    page.get_by_text('120%').wait_for()
    page.click('#reset')
    page.get_by_text('100%').wait_for()
    page.click('#expand')
    assert not page.is_visible('.chat')
    page.keyboard.press('Escape')
    page.click('#new')
    page.wait_for_function("""() => {
        const graph = document.getElementById('graph');
        return graph.width === graph.clientWidth;
    }""")
    page.wait_for_function('() => !frame && targets.length > 0')
    assert page.evaluate('''() => sections.every(section => {
        const [x,y] = polar(section.index*step, radius*.45);
        return hit(width/2+x,height/2+y)?.section === section &&
            section.topics.every((topic, j) => {
                const [u,v] = polar(section.index*step + (j-2.5)*iconStep, .975*radius);
                const target = hit(width/2+u,height/2+v);
                return target?.section === section && target.topic === topic;
            });
    })''')
    rect = page.locator('#graph').bounding_box()
    page.mouse.click(rect['x'] + rect['width']/2, rect['y'] + rect['height']*.30)
    assert 'Проекты' in page.inner_text('#scope')
    page.click('#discuss')
    expect(page.locator('#messages')).to_contain_text('Команда')


def check_mobile(page):
    page.click('#new')
    page.set_viewport_size({'width': 320, 'height': 640})
    page.click('#search')
    page.fill('#filter', 'Личность')
    page.press('#filter', 'Enter')
    assert page.evaluate('''() => ['.atlas header', '#selection'].every(selector => {
        const node = document.querySelector(selector);
        return node.scrollWidth <= node.clientWidth;
    })''')
    page.click('#sectionInfo')
    page.keyboard.press('Escape')
    expect(page.locator('#sectionInfo')).to_be_visible()
    page.click('#clear')
    page.set_viewport_size({'width': 390, 'height': 844})
    page.click('#vkOrbit')
    expect(page.locator('#communities')).to_be_visible()
    page.click('#chatTab')
    expect(page.locator('#query')).to_be_visible()
    page.click('#groupTab')
    page.click('#backGroups')
    page.click('#showChat')
    page.click('#scope')
    page.get_by_text('Заметки', exact=True).click()
    page.fill('#query', 'темы')
    page.click('#send')
    expect(page.locator('#messages')).to_contain_text('Черновики')
    page.click('#back')
    assert page.is_visible('#graph')


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which('chromium'))
        page = browser.new_page(viewport={'width': 1366, 'height': 768})
        page.set_default_timeout(5000)
        errors = []
        page.on('pageerror', lambda error: errors.append(error.stack))
        with running_server() as url:
            page.goto(url)
            expect(page.locator('#mode')).to_have_text('Локально')
            check_columns(page)
            check_chat(page)
            check_search_and_drafts(page)
            check_map(page)
            check_mobile(page)
        page.set_viewport_size({'width': 1366, 'height': 768})
        check_cloud(page)
        check_learning(page)
        check_sources(page)
        check_settings(page)
        page.set_viewport_size({'width': 1366, 'height': 768})
        check_persona_vk(page)
        check_luna(page)
        check_dashboard(page)
        page.set_viewport_size({'width':1366, 'height':820})
        check_lab(page)
        assert not errors, errors
        browser.close()
        print('OK')
