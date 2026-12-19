"""Browser test of the two separate journeys: idea vs authorised draft."""
import json
from os import environ
from shutil import which
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from tests.interface import running_server


def check(page,url,model):
    before=model.call_count
    book=page.request.post(url+'/api/books', data={'action':'create','title':'Две короны'},
                           headers={'Origin':url}).json()['book']
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+repr(book['id'])+')')
    page.goto(url)
    page.click('#openBooks')
    prompt=page.locator('#booksEditor textarea[name=prompt]')
    prompt.fill('А если дочь уйдёт?')
    page.click('#booksGenerate')
    expect(page.locator('#bookSceneLogic')).to_contain_text('вариант для обсуждения')
    expect(page.locator('#bookSceneSend')).to_be_disabled()
    assert model.call_count==before
    page.click('#bookSceneCancel')
    prompt.fill('Начни сцену с «Утро настало».')
    page.click('#booksGenerate')
    expect(page.locator('#bookSceneLogic')).to_contain_text('Условия задания')
    expect(page.locator('#bookSceneSend')).to_be_enabled()
    page.click('#bookSceneSend')
    review=page.locator('#booksLogicReview')
    expect(review).to_be_visible()
    review.locator('summary').click()
    expect(review).to_contain_text('Сцена начинается')
    expect(review).to_contain_text('Есть опора')
    assert model.call_count==before+1
    assert page.locator('#booksRoom').evaluate('el=>el.scrollWidth<=el.clientWidth+2')


if __name__ == '__main__':
    with sync_playwright() as pw,patch('server.completion') as model:
        model.return_value=json.dumps({'text':'Утро настало.\n\nТэнри открыла окно.'})
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            for width in (320,390,1440):
                page=browser.new_page(viewport=dict(width=width,height=900),reduced_motion='reduce')
                try:
                    page.set_default_timeout(6500)
                    with running_server('mock-only') as url:
                        check(page,url,model)
                finally:
                    page.close()
        finally:
            browser.close()
    print('Идея, условия и локальная проверка черновика прошли на трёх ширинах.')
