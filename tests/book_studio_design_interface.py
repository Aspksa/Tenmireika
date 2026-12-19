"""Verify the writing-studio layout against local demo data, without Cloud.ru."""
from os import environ
from shutil import which
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tests.interface import running_server


def check(page, url, width):
    def post(action, **data):
        result=page.request.post(url+'/api/books', data=dict(action=action, **data),headers={'Origin':url})
        assert result.ok,result.text()
        return result.json()

    if width==320:
        page.goto(url)
        page.click('#openBooks')
        expect(page.locator('#booksWelcome')).to_be_visible()
        expect(page.locator('#booksCreate input[name=title]')).to_be_visible()
        page.click('#booksClose')
    book=post('create',title='Королева-мать',premise='Две королевы и одно письмо.')['book']
    post('create',title='Вечер без короны')
    if width==390:
        for i in range(8):
            post('create',title=f'Длинное название романа {i+1}')
    text='## Один шаг до трона\n\nУтро началось с письма.\n\n— Оставь его здесь, — сказала королева.\n\nНа этот раз дочь не поклонилась.'
    saved=post('acceptEdited',id=book['id'],book_version=book['version'],title='Один шаг до трона',text=text)
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+repr(book['id'])+')')
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(url)
    page.click('#openBooks')
    room=page.locator('#booksRoom')
    expect(room.locator('#booksTitle')).to_have_text('Королева-мать')
    active=room.locator('#booksList button[aria-current=true]')
    expect(active).to_have_text('Королева-мать')
    expect(active.get_by_text('Королева-мать')).to_be_visible()
    expect(active.locator('.books-cover')).to_have_attribute('data-mark','КМ')
    expect(active.locator('.books-cover')).to_have_attribute('aria-hidden','true')
    if width==390:
        assert active.evaluate('''el=>{
          const me=el.getBoundingClientRect(), parent=el.parentElement.getBoundingClientRect();
          return el.parentElement.scrollLeft>0 && me.left>=parent.left-1 && me.right<=parent.right+1;
        }''')
    expect(room.locator('#booksGenerate')).to_have_text('Продолжить')
    assert not room.locator('#booksOptions').evaluate('el=>el.open')
    assert not room.locator('#booksSceneMemory').evaluate('el=>el.open')
    assert not room.locator('#booksNew').evaluate('el=>el.open')
    guide=room.locator('#booksGuide').bounding_box()
    work=room.locator('#booksManuscriptColumn').bounding_box()
    if width>=1080:
        assert guide['x']>=work['x']+work['width'],(width,guide,work)
    else:
        assert guide['y']+guide['height']<=work['y'],(width,guide,work)
    assert room.evaluate('el=>el.scrollWidth<=el.clientWidth+2'),width
    if width in (390,1440) and environ.get('STUDIO_SCREENSHOTS'):
        room.screenshot(path=f"{environ['STUDIO_SCREENSHOTS']}/tenmireika-{width}.png")

    rings=room.locator('#bookRings')
    brain=room.locator('#bookBrain')
    rings.locator(':scope > summary').click()
    expect(rings.locator('#bookRingsSky')).to_be_visible()
    expect(brain.locator('#bookBrainBody')).to_be_hidden()
    brain.locator(':scope > summary').click()
    expect(rings.locator('#bookRingsSky')).to_be_hidden()
    expect(brain.get_by_text('Кто что знал · история отношений',exact=True)).to_have_count(1)
    brain.locator(':scope > summary').click()

    room.locator('#booksTabCanon').click()
    expect(room.locator('#booksParts')).to_contain_text('Утро началось с письма.')
    if width==1440 and environ.get('STUDIO_SCREENSHOTS'):
        rings.locator(':scope > summary').click()
        room.screenshot(path=f"{environ['STUDIO_SCREENSHOTS']}/tenmireika-reading.png")
        rings.locator(':scope > summary').click()
    aa=room.locator('#bookReadAppearance')
    aa.locator(':scope > summary').click()
    aa.get_by_label('Цвет страницы').select_option('sepia')
    expect(room.locator('#booksParts .book-page')).to_have_css('background-color','rgb(239, 224, 189)')
    aa.get_by_label('Вид чтения').select_option('text')
    expect(room.locator('.books-shelf')).to_be_hidden()
    expect(room.locator('.books-guide')).to_be_hidden()
    expect(room.locator('#booksParts')).to_be_visible()
    assert room.evaluate('el=>el.scrollWidth<=el.clientWidth+2'),width
    aa.locator(':scope > summary').click()
    room.locator('#booksTabStudio').click()
    expect(room.locator('.books-shelf')).to_be_visible()
    expect(room.locator('.books-guide')).to_be_visible()
    expect(room.locator('#studioMode')).to_be_visible()
    room.locator('#booksTabWrite').click()
    room.locator('#booksGenerate').click()
    expect(room.locator('#bookSceneConsent')).to_be_visible()
    room.locator('#bookSceneCancel').click()
    if width==1440:
        room.locator('#booksManual').click()
        expect(room.locator('#booksManuscript')).to_be_visible()
        room.locator('textarea[name=text]').fill('Рукопись остаётся локальной.')
        expect(room.locator('#booksDraftState')).to_have_text('Сохранено на ПК.')
        expect(room.locator('#booksDraftState')).to_have_attribute('data-state','saved')
    assert post('get',id=book['id'])['parts']==saved['parts']
    assert not errors,errors


if __name__ == '__main__':
    with sync_playwright() as pw,patch('server.completion') as model:
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            for width in (320,390,768,1080,1440):
                page=browser.new_page(viewport=dict(width=width,height=900),reduced_motion='reduce')
                try:
                    page.set_default_timeout(6500)
                    with running_server('mock-only') as url:
                        check(page,url,width)
                finally:
                    page.close()
            model.assert_not_called()
        finally:
            browser.close()
    print('Studio, navigation, reading, editor and local autosave checked at five widths.')
