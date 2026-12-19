"""Browser smoke test: python -m tests.book_continuity_interface."""
from os import environ
from shutil import which
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tests.interface import running_server


def check(page,url,model):
    def post(action, **data):
        response=page.request.post(url+'/api/books', data=dict(action=action,**data),headers={'Origin':url})
        assert response.ok,response.text()
        return response.json()

    current=post('create',title='Две короны')
    ident=current['book']['id']
    def append(title,text,facts):
        prev=post('get',id=ident)
        result=post('acceptEdited',id=ident,chapter=1,book_version=prev['book']['version'],
                    title=title,text=text,facts=facts)
        if result.get('needs_confirmation'):
            result=post('accept',id=ident,revision=result['draft']['revision'],confirm_conflicts=True)
        return result['parts'][-1]['id']

    append('Первая сцена','Дочь не осмелилась возразить матери. Антон не видел печать.',
           {'Не знает · Антон · Печать':'семейный знак','Боится · Дочь · Королева-мать':'да',
            'Начало линии · Письмо':'В руке было чужое письмо','Место · Антон':'кузня'})
    reveal=append('Тайна в зале','Дочь ослушалась матери и вышла из зала.',
                  {'Знает · Антон · Печать':'увидел её','Доверяет · Дочь · Королева-мать':'да',
                   'Начало линии · Часы':'Антон спрятал часы','Конец линии · Письмо':'Мирай нашла отправителя'})
    snapshot=post('get',id=ident)
    page.add_init_script('localStorage.setItem("tenmireika.books.last","'+ident+'")')
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(url)
    page.click('#openBooks')
    brain=page.locator('#bookBrain')
    brain.locator(':scope > summary').click()
    timeline=brain.locator('details').filter(has=page.get_by_text('Кто что знал · история отношений',exact=True))
    timeline.locator(':scope > summary').click()
    moment=brain.get_by_label('Момент истории')
    moment.select_option(f'before:{reveal}')
    expect(timeline).to_contain_text('Антон · не знает · Печать')
    expect(timeline).not_to_contain_text('Доверяет')
    moment.select_option(f'after:{reveal}')
    expect(timeline).to_contain_text('Антон · знает · Печать')
    expect(timeline).to_contain_text('Доверяет')
    expect(timeline).to_contain_text('Боится')
    brain.get_by_role('tab',name='Память').click()
    threads=brain.locator('details').filter(has=page.get_by_text('Сюжетные линии',exact=True))
    threads.locator(':scope > summary').click()
    expect(threads).to_contain_text('Часы')
    expect(threads).to_contain_text('Письмо')
    expect(threads.get_by_role('button',name='Конец · к части')).to_be_visible()
    search=brain.locator('details').filter(has=page.get_by_text('Поиск по роману',exact=True))
    search.locator(':scope > summary').click()
    brain.get_by_label('Вопрос о романе').fill('Где дочь впервые пошла против матери?')
    search.get_by_role('button',name='Найти').click()
    expect(search).to_contain_text('Дочь ослушалась матери')
    expect(search).to_contain_text('не доказывает')
    brain.get_by_label('Вопрос о романе').fill('Квазисингулярность')
    search.get_by_role('button',name='Найти').click()
    expect(search).to_contain_text('Подходящего источника не найдено')
    assert post('get',id=ident)==snapshot
    page.fill('#booksEditor textarea[name=prompt]','Дальше Антон во дворце.')
    page.click('#booksOptions > summary')
    page.click('#booksFacts > summary')
    page.fill('#booksEditor textarea[name=facts]','Место · Антон: дворец')
    page.click('#booksGenerate')
    expect(page.locator('#bookSceneContinuity')).to_be_visible()
    page.click('#bookSceneContinuity > summary')
    expect(page.locator('#bookSceneContinuity')).to_contain_text('В каноне: кузня')
    expect(page.locator('#bookSceneContinuity')).to_contain_text('В черновике: дворец')
    assert not errors,errors
    model.assert_not_called()
    for width in (320,390,1440):
        page.set_viewport_size(dict(width=width,height=870))
        assert brain.evaluate('el=>el.scrollWidth<=el.clientWidth+1'),width


if __name__=='__main__':
    with sync_playwright() as pw,running_server('mock-only') as url,patch('server.completion') as model:
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            page=browser.new_page(viewport=dict(width=1440,height=900),reduced_motion='reduce')
            page.set_default_timeout(5500)
            check(page,url,model)
        finally:
            browser.close()
    print('Мозг романа: знания до/после, отношения, нити, поиск и предпросмотр прошли на 3 ширинах.')
