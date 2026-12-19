"""Browser smoke test for uncertain, locally found plot evidence."""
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
    prose='Дочь не поклонилась матери. Шагнула к столу.'
    result=post('acceptEdited',id=book['id'],book_version=book['version'],text=prose)
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+repr(book['id'])+')')
    page.goto(url)
    page.click('#openBooks')
    brain=page.locator('#bookBrain')
    brain.locator(':scope > summary').click()
    brain.get_by_role('tab',name='Память').click()
    form=brain.locator('.brain-search')
    form.locator('xpath=..').locator(':scope > summary').click()
    form.get_by_label('Вопрос о романе').fill('Где дочь впервые пошла против матери?')
    form.get_by_role('button',name='Найти').click()
    expect(brain).to_contain_text('косвенные признаки')
    expect(brain).to_contain_text(prose)
    expect(brain).to_contain_text('не доказывает')
    assert post('get',id=book['id'])==result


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
    print('Indirect clues and uncertainty in the local book search verified at 320, 390, 1440 px.')
