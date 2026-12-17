"""Run against the static server described in README.md."""
from shutil import which

from playwright.sync_api import sync_playwright


def check_chat(page):
    page.locator('#suggestions button').first.click()
    assert page.locator('.links button').count() == 16
    page.locator('.links button').nth(1).click()
    assert 'Дизайн' in page.inner_text('#scope')
    page.click('#discuss')
    assert 'Иконки' in page.inner_text('#messages')

    page.click('#new')
    page.click('#search')
    page.fill('#filter', 'Python')
    page.keyboard.press('Enter')
    assert 'Разработка' in page.inner_text('#scope')
    page.fill('#query', 'Покажи связи')
    page.press('#query', 'Enter')
    assert 'Нейросети' in page.inner_text('#messages')
    page.reload()
    assert 'Нейросети' in page.inner_text('#messages')

    page.click('#new')
    page.click('#history')
    assert page.locator('#results button').count() == 2
    page.locator('#results button').last.click()
    assert 'Иконки' in page.inner_text('#messages')

    page.click('#new')
    page.set_input_files('#file', {
        'name': 'test.txt',
        'mimeType': 'text/plain',
        'buffer': 'JavaScript и Типографика'.encode()
    })
    page.get_by_text('test.txt').wait_for()
    page.click('#send')
    assert 'Разработка' in page.inner_text('#messages')
    assert 'Дизайн' in page.inner_text('#messages')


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
    rect = page.locator('#graph').bounding_box()
    page.mouse.click(rect['width']/2, rect['y'] + rect['height']*.30)
    assert 'Проекты' in page.inner_text('#scope')
    page.click('#discuss')
    assert 'Команда' in page.inner_text('#messages')


def check_mobile(page):
    page.click('#new')
    page.set_viewport_size({'width': 390, 'height': 844})
    page.click('#showChat')
    page.click('#scope')
    page.get_by_text('Заметки', exact=True).click()
    page.fill('#query', 'темы')
    page.click('#send')
    assert 'Черновики' in page.inner_text('#messages')
    page.click('#back')
    assert page.is_visible('#graph')


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which('chromium'))
        page = browser.new_page(viewport={'width': 1366, 'height': 768})
        page.set_default_timeout(5000)
        errors = []
        page.on('pageerror', lambda error: errors.append(error.stack))
        page.goto('http://127.0.0.1:3000')
        check_chat(page)
        check_map(page)
        check_mobile(page)
        assert not errors, errors
        browser.close()
        print('OK')
