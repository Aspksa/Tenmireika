"""Browser smoke test for local repetition notes, with no Cloud.ru calls."""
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

    current = post('create', title='Две короны')
    ident = current['book']['id']
    text = 'На мгновение замерла. Посмотрела в окно и на мгновение замерла.'
    post('save', id=ident, text=text)
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+repr(ident)+')')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    page.click('#openBooks')
    craft = page.locator('#booksCraftNotes')
    expect(craft).to_be_visible()
    assert not craft.evaluate('el=>el.open')
    craft.locator(':scope > summary').click()
    expect(craft.locator('li')).to_have_text('«на мгновение замерла» · в черновике: 2')
    assert post('get', id=ident)['draft']['text'] == text
    assert errors == [], errors


if __name__ == '__main__':
    with sync_playwright() as pw, running_server('mock-only') as url, patch('server.completion') as model:
        browser = pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            for width in (320, 390, 1440):
                page = browser.new_page(viewport=dict(width=width, height=900), reduced_motion='reduce')
                try:
                    check(page, url)
                finally:
                    page.close()
            model.assert_not_called()
        finally:
            browser.close()
    print('Local style notes verified at 320, 390 and 1440 px.')
