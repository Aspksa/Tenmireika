"""Browser smoke test for scene recall and context opt-out."""
from os import environ
from shutil import which
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tests.interface import running_server


def check(page, url):
    def post(action, **data):
        response = page.request.post(url+'/api/books', data=dict(action=action, **data),
                                     headers={'Origin': url})
        assert response.ok, response.text()
        return response.json()

    book=post('create',title='Две короны')['book']
    prose='Печать Сумерек треснула в руке у Анны.'
    tail='Антон увидел Печать Сумерек на письме.'
    first=post('acceptEdited',id=book['id'],book_version=book['version'],text=prose,title='Старая тайна')
    result=post('acceptEdited',id=book['id'],book_version=first['book']['version'],text=tail,title='Письмо')
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+repr(book['id'])+')')
    page.goto(url)
    page.click('#openBooks')
    memory=page.locator('#booksSceneMemory')
    page.locator('#booksEditor textarea[name=prompt]').fill('Дальше.')
    memory.locator(':scope > summary').click()
    memory.get_by_role('button',name='Проверить память').click()
    expect(memory.locator('#booksSceneResult')).to_contain_text('по принятой концовке')
    expect(memory.locator('#booksSceneResult')).to_contain_text(prose)
    expect(memory.locator('#booksSceneResult')).not_to_contain_text(tail)
    page.click('#booksGenerate')
    page.click('#bookSceneChoices > summary')
    check_box=page.locator('#bookSceneSourceList li').filter(has_text=prose).get_by_role('checkbox')
    expect(check_box).to_be_checked()
    page.click('#bookSceneExact > summary')
    payload=page.locator('#bookScenePayload')
    expect(payload).to_contain_text(prose)
    check_box.uncheck()
    expect(payload).not_to_contain_text(prose)
    expect(payload).to_contain_text(tail)
    assert post('get',id=book['id'])['parts']==result['parts']


if __name__ == '__main__':
    with sync_playwright() as pw, running_server('mock-only') as url, patch('server.completion') as model:
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            for width in (320,390,1440):
                page=browser.new_page(viewport=dict(width=width,height=900),reduced_motion='reduce')
                try:
                    page.set_default_timeout(6000)
                    check(page,url)
                finally:
                    page.close()
            model.assert_not_called()
        finally:
            browser.close()
    print('Scene recall and context opt-out verified at 320, 390, 1440 px.')
