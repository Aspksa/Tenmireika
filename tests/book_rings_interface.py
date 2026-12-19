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
    draft = post('save',id=ident,chapter=1,title='Тайна в зале',text='Королева-мать ждала дочь у трона.',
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
    assert page.locator('#bookRingsSky button').count()==10
    node('draft').click()
    expect(details).to_contain_text('Последняя заметка из чата')
    expect(details).to_contain_text('Королева-мать зовёт дочь к трону.')
    node('heroes').click()
    expect(details).to_contain_text('25 хвостов')
    expect(details).to_contain_text('20 хвостов')
    assert not new_scene.is_set()
    node('canon').click()
    expect(details).to_contain_text('Предпросмотр местной памяти')
    node('past').click()
    expect(details).to_contain_text('Тайна в зале')
    details.get_by_role('button',name='Открыть источник').first.click()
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
    expect(page.locator('#bookScenePayload')).to_contain_text('"last_accepted": ""')
    page.click('#bookSceneSend')
    try:
        expect(stage).to_have_text('Пишет сцену…')
        assert new_scene.wait(4)
        expect(page.locator('#bookRingsRay')).to_be_visible(timeout=500)
    finally:
        release.set()
    expect(stage).to_have_text('Проверь предупреждения')
    brain.locator('summary').first.click()
    brain.get_by_role('tab',name='Развитие').click()
    brain.get_by_role('button',name='Не подошло').click()
    expect(brain).to_contain_text('Отзыв к этому черновику: Не подошло')
    brain.locator('summary').first.click()
    node('check').click()
    expect(details).to_contain_text('в каноне «25 хвостов», в черновике «24 хвоста»')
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
    for width in (320,390,1440):
        page.set_viewport_size(dict(width=width,height=870))
        assert brain.evaluate('el=>el.scrollWidth <= el.clientWidth+1'),width
        assert page.locator('#bookRingsSky').evaluate('''el=>{
          const hits=[...el.querySelectorAll('button')].map(b=>b.getBoundingClientRect());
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
    print('Кольца романа: локальные данные, источники, генерация, проверка, читалка, редакторская и 3 ширины прошли.')
