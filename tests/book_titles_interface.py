"""Browser check for new-novel title preview, manual override and local creation."""
from os import environ
from shutil import which
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tests.interface import running_server


def check(page, url):
    page.goto(url)
    page.click('#openBooks')
    form=page.locator('#booksCreate')
    expect(form).to_be_visible()
    premise=form.get_by_label('О чём роман?')
    title=form.get_by_label('Рабочее название')
    create=form.get_by_role('button',name='Создать роман')
    expect(create).to_be_disabled()
    premise.fill('Королева-мать владеет магией огня. Дочь наследует корону.')
    expect(title).to_have_value('Пламя двух корон')
    expect(title).to_have_attribute('data-autoname','true')
    premise.fill('')
    expect(title).to_have_value('')
    expect(create).to_be_disabled()
    premise.fill('Наследница и королева-мать правят огнём.')
    title.fill('Совет у камина')
    page.wait_for_timeout(350)  # A pending preview cannot replace the author's title.
    expect(title).to_have_value('Совет у камина')
    create.click()
    expect(page.locator('#booksTitle')).to_have_text('Совет у камина')
    page.locator('#booksNew > summary').click()
    expect(premise).to_have_value('')
    expect(title).to_have_value('')
    premise.fill('На орбите нашли след тайного заговора.')
    expect(title).to_have_value('Тайна пустой орбиты')
    create.click()
    expect(page.locator('#booksTitle')).to_have_text('Тайна пустой орбиты')
    expect(page.locator('#booksList')).to_contain_text('Совет у камина')


if __name__ == '__main__':
    with sync_playwright() as pw,patch('server.completion') as model:
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            for width in (320,390,1440):
                page=browser.new_page(viewport=dict(width=width,height=900),reduced_motion='reduce')
                try:
                    page.set_default_timeout(6500)
                    with running_server('mock-only') as url:
                        check(page,url)
                finally:
                    page.close()
            model.assert_not_called()
        finally:
            browser.close()
    print('Подбор названия, ручной ввод и создание проверены на трёх ширинах.')
