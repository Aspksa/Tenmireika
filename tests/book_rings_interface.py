"""Browser smoke test: python -m tests.book_rings_interface (local SQLite, mocked Cloud.ru)."""
import json
from os import environ
from shutil import which
from threading import Event
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tests.interface import running_server


def check(page, url, new_scene, release):
    def post(action, **data):
        response = page.request.post(url+'/api/books', data=dict(action=action, **data),
                                     headers={'Origin':url})
        assert response.ok, response.text()
        return response.json()

    ident = post('create',title='Две короны')['book']['id']
    draft = post('save',id=ident,chapter=1,title='Тайна в зале',text='Сторож открыл окно.\n\nКоролева-мать ждала дочь у трона.',
                 facts={'Персонаж · Королева-мать':'25 хвостов',
                        'Персонаж · Дочь':'20 хвостов',
                        'Родство · Королева-мать · Дочь':'мать'})['draft']
    post('accept',id=ident,revision=draft['revision'])
    post('capture',id=ident,note='Королева-мать зовёт дочь к трону.')
    post('create',title='Чужой роман')
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+json.dumps(ident)+')')
    errors = []
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('dialog',lambda dialog:dialog.accept())
    page.goto(url)
    page.click('#openBooks')
    expect(page.locator('#bookRings')).to_be_visible()
    expect(page.locator('#bookRingsSky')).to_be_hidden()
    brain=page.locator('#bookBrain')
    expect(brain).to_be_visible()
    expect(page.locator('#bookBrainBody')).to_be_hidden()
    brain.locator('summary').first.click()
    graph=brain.locator('.brain-map')
    expect(graph).to_be_visible()
    expect(graph.get_by_role('button',name='Королева-мать')).to_be_visible()
    brain.get_by_role('button',name='К части-источнику').first.click()
    expect(page.locator('#booksParts')).to_contain_text('Королева-мать ждала дочь')
    brain.get_by_role('tab',name='Память').click()
    brain.get_by_role('button',name='Показать память сцены').click()
    expect(brain).to_contain_text('Тайна в зале')
    brain.locator('summary').first.click()
    page.click('#booksTabWrite')
    page.click('#bookRings > summary')
    stage=page.locator('#bookRingsStage')
    details=page.locator('#bookRingsDetails')
    node=lambda name:page.locator(f'#bookRingsSky button[data-node="{name}"]')
    expect(stage).to_have_text('Черновик')
    assert page.locator('#bookRingsSky button[data-node]').count()==10
    node('draft').click()
    expect(details).to_contain_text('Последняя заметка из чата')
    expect(details).to_contain_text('Королева-мать зовёт дочь к трону.')
    node('heroes').click()
    expect(details).to_contain_text('25 хвостов')
    expect(details).to_contain_text('20 хвостов')
    details.locator('li').filter(has_text='25 хвостов').get_by_role('button',name='К связям героя').click()
    expect(brain.locator('.brain-map [aria-pressed=true]')).to_have_attribute('aria-label','Королева-мать')
    expect(page.locator('#bookRingsSky')).to_be_hidden()
    page.click('#bookRings > summary')
    expect(page.locator('#bookBrainBody')).to_be_hidden()
    assert not new_scene.is_set()
    node('canon').click()
    expect(details).to_contain_text('Локальная подборка')
    node('past').click()
    expect(details).to_contain_text('Тайна в зале')
    details.get_by_role('button',name='Открыть источник').first.click()
    expect(page.locator('#booksParts [data-read-anchor]:focus')).to_contain_text('Королева-мать ждала дочь')
    expect(page.locator('#booksRecords')).to_be_visible()
    expect(page.locator('#booksParts')).to_contain_text('Королева-мать ждала дочь')
    node('book').click()
    details.get_by_role('button',name='Глава 1 · частей: 1').click()
    expect(page.locator('#booksParts')).to_contain_text('Тайна в зале')
    node('plan').click()
    expect(details).to_contain_text('зовёт дочь к трону')
    details.get_by_role('button',name='Уточнить замысел').click()
    expect(page.locator('#booksWriting')).to_be_visible()
    page.click('#booksGenerate')
    expect(page.locator('#bookSceneConsent')).to_be_visible()
    assert not new_scene.is_set()
    page.click('#bookSceneChoices > summary')
    cutoff=page.locator('#bookSceneSourceList li').filter(has_text='Конец последней принятой части')
    cutoff.get_by_role('checkbox').uncheck()
    omission=page.locator('#bookSceneSourceList li').filter(has_text='Персонаж · Дочь')
    omission.get_by_role('checkbox').uncheck()
    expect(page.locator('#bookScenePayload')).to_contain_text('"last_accepted": ""')
    page.click('#bookSceneSend')
    try:
        expect(stage).to_have_text('Ждёт ответа Cloud.ru…')
        assert new_scene.wait(4)
        expect(page.locator('#bookRingsRay')).to_be_visible(timeout=500)
    finally:
        release.set()
    expect(stage).to_have_text('Проверь предупреждения')
    stage.click()
    expect(details).to_contain_text('Подбираю материалы на ПК')
    expect(details).to_contain_text('Запрос передан серверу')
    expect(details).to_contain_text('Канон не изменён')
    node('canon').click()
    expect(details).to_contain_text('Включено в последний запрос')
    details.get_by_text('Исключено автором',exact=False).click()
    expect(details).to_contain_text('Персонаж · Дочь')
    brain.locator('summary').first.click()
    brain.get_by_role('tab',name='Развитие').click()
    brain.get_by_role('button',name='Не подошло').click()
    expect(brain).to_contain_text('Отзыв к этому черновику: Не подошло')
    page.click('#bookRings > summary')
    node('check').click()
    expect(details).to_contain_text('В каноне: 25 хвостов')
    expect(details).to_contain_text('В черновике: 24 хвоста')
    expect(details).to_contain_text('Источник канона: глава 1 · Тайна в зале')
    node('reader').click()
    details.get_by_role('button',name='Читать черновик').click()
    expect(page.locator('#booksDraftPage')).to_contain_text('Дочь вошла')
    node('studio').click()
    details.get_by_role('button',name='Открыть редакторскую').click()
    expect(page.locator('#booksStudio')).to_be_visible()
    page.select_option('#studioMode','1')
    page.click('#studioPreview')
    page.click('#studioRun')
    expect(page.locator('#studioReport')).to_contain_text('Выбор показан ясно.')
    expect(details).to_contain_text('Последний открытый разбор')
    page.click('#booksTabWrite')

    def temporary_failure(route):
        if route.request.post_data_json.get('action')=='generate':
            route.fulfill(status=502,json={'error':'Тест: сервис не ответил.'})
        else:
            route.continue_()
    page.route('**/api/books',temporary_failure)
    page.click('#booksEditText')
    page.click('#booksGenerate')
    page.click('#bookSceneSend')
    expect(stage).to_have_text('Действие не завершено')
    expect(page.locator('#bookRingsRay')).to_be_hidden()
    assert node('reader').get_attribute('aria-current') is None
    node('engine').click()
    expect(details).to_contain_text('Тест: сервис не ответил')
    node('reader').click()
    details.get_by_role('button',name='Читать черновик').click()
    expect(page.locator('#booksDraftPage')).to_contain_text('Дочь вошла')
    page.unroute('**/api/books',temporary_failure)

    page.check('#booksConfirm')
    page.click('#booksAccept')
    expect(stage).to_have_text('Часть принята')
    stage.click()
    expect(details).to_contain_text('Часть принята · новых или изменённых фактов')
    page.fill('#booksEditor textarea[name=prompt]','Другая сцена.')
    expect(stage).to_have_text('Черновик')
    expect(details).not_to_contain_text('Часть принята · новых или изменённых фактов')
    page.get_by_role('button',name='Чужой роман',exact=True).click()
    expect(page.locator('#bookRingsTitle')).to_have_text('Чужой роман')
    expect(details).to_be_hidden()
    node('book').click()
    expect(details).to_contain_text('пока нет принятых частей')
    expect(page.locator('#bookBrainBody')).to_be_hidden()
    brain.locator('summary').first.click()
    expect(brain).to_contain_text('Связей пока нет')
    expect(brain.locator('.brain-map')).to_have_count(0)
    assert not errors, errors
    page.click('#bookRings > summary')
    expect(page.locator('#bookBrainBody')).to_be_hidden()
    for width in (320,390,768,1080,1440):
        page.set_viewport_size(dict(width=width,height=870))
        assert page.locator('#booksRoom').evaluate('el=>el.scrollWidth<=el.clientWidth+2'),width
        assert brain.evaluate('el=>el.scrollWidth <= el.clientWidth+1'),width
        positions=page.evaluate('''() => {
          const guide=document.getElementById('booksGuide').getBoundingClientRect();
          const work=document.getElementById('booksManuscriptColumn').getBoundingClientRect();
          return {right:guide.left>=work.right && Math.abs(guide.top-work.top)<5,
            stacked:guide.bottom<=work.top+2 && Math.abs(guide.left-work.left)<2};
        }''')
        assert positions['right' if width>=1080 else 'stacked'],(width,positions)
        assert page.locator('#bookRingsSky').evaluate('''el=>{
          const hits=[...el.querySelectorAll('button[data-node]')].map(b=>b.getBoundingClientRect());
          const box=el.getBoundingClientRect();
          return hits.every((r,i)=>r.width>0 && r.left>=box.left-1 && r.right<=box.right+1 &&
            hits.every((q,j)=>i===j || r.right<=q.left || r.left>=q.right || r.bottom<=q.top || r.top>=q.bottom));
        }'''),width


if __name__ == '__main__':
    new_scene, release = Event(), Event()
    def model(*args, **kwargs):
        messages = args[2]
        if 'Ты литературный редактор. Напиши одну' in messages[0]['content']:
            new_scene.set()
            assert release.wait(10)
            return json.dumps({'title':'Разговор','text':'Дочь вошла и поклонилась.',
                               'facts':{'Персонаж · Королева-мать':'24 хвоста'}})
        return '{"status":"no_findings","summary":"Выбор показан ясно.","findings":[]}'
    with sync_playwright() as pw, running_server('test-only') as url, patch('server.completion',side_effect=model):
        browser = pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            page = browser.new_page(viewport=dict(width=1440,height=900), reduced_motion='no-preference')
            page.set_default_timeout(5500)
            check(page,url,new_scene,release)
        finally:
            release.set()
            browser.close()
    print('Кольца романа: точный источник, карта героя, отправленный контекст, ошибка, принятие и правая панель на 5 ширинах прошли.')
