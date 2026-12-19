"""Browser approval flow for the three chosen Cloud.ru profiles."""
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
    page.fill('#booksEditor textarea[name=prompt]','Дочь отдала ключ.')
    page.click('#booksGenerate')
    profile=page.get_by_label('Модель для этой сцены')
    rate=page.locator('#bookSceneModelRate')
    submit=page.locator('#bookSceneSend')
    paid=page.locator('#bookScenePaid')
    expect(profile).to_have_value('free')
    expect(rate).to_contain_text('бесплатно')
    expect(paid).to_be_hidden()
    assert model.call_count==before
    profile.select_option('deepseek')
    expect(rate).to_contain_text('122 ₽')
    expect(submit).to_be_disabled()
    paid.check()
    expect(submit).to_be_enabled()
    profile.select_option('qwen')
    expect(rate).to_contain_text('23.14 ₽')
    expect(paid).not_to_be_checked()
    expect(submit).to_be_disabled()
    assert model.call_count==before
    paid.check()
    submit.click()
    expect(page.locator('#booksStatus')).to_contain_text('Qwen3.7 Flash')
    assert model.call_count==before+1
    assert model.call_args.args[1]=='qwen/qwen3.7-flash'


if __name__ == '__main__':
    with sync_playwright() as pw,patch('server.completion') as model:
        model.return_value=json.dumps({'text':'Дочь закрыла дверь.'})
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
    print('Выбор трёх моделей и отдельное платное подтверждение проверены на трёх ширинах.')
