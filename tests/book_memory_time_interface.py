"""Local end-to-end check: as-of selector and exact send preview."""
from os import environ
from shutil import which
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from tests.interface import running_server


def check(page,url,width):
    def post(action, **data):
        result=page.request.post(url+'/api/books', data=dict(action=action, **data),headers={'Origin':url})
        assert result.ok,result.text()
        return result.json()

    book=post('create',title='Лиса и печать',premise='ПОЗДНИЙ_ЗАМЫСЕЛ')['book']
    initial=post('acceptEdited',id=book['id'],book_version=book['version'],title='Утро',
                 text='Мира молчала у ворот.',facts={'Не знает · Мира · Личность Лисы':'не знает',
                 'Псевдоним · Тэнри':'Лиса'})
    final=post('acceptEdited',id=book['id'],book_version=initial['book']['version'],title='Раскрытие',
               text='ПОЗДНЯЯ_ТАЙНА уже раскрыта.')
    target=final['parts'][-1]['id']
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+repr(book['id'])+')')
    page.goto(url)
    page.click('#openBooks')
    room=page.locator('#booksRoom')
    expect(room.locator('#booksTitle')).to_have_text('Лиса и печать')
    room.locator('textarea[name=prompt]').fill('Воспоминание: Мира и Лиса встречаются у ворот.')
    room.locator('#booksOptions > summary').click()
    anchor=room.locator('select[name=memoryAnchor]')
    anchor.select_option(f'before:{target}')
    expect(room.locator('#booksAnchorHint')).to_be_visible()
    memory=room.locator('#booksSceneMemory')
    memory.locator(':scope > summary').click()
    memory.get_by_role('button',name='Проверить память').click()
    expect(memory.locator('#booksSceneResult')).to_contain_text('До принятой части')
    identity=memory.locator('details').filter(has_text='Имена и свидетели')
    identity.locator('summary').click()
    expect(identity).to_contain_text('Тэнри · Лиса')
    room.locator('#booksGenerate').click()
    expect(room.locator('#bookSceneConsentStatus')).to_contain_text('До принятой части')
    room.locator('#bookSceneExact > summary').click()
    body=room.locator('#bookScenePayload')
    expect(body).to_contain_text('Мира молчала у ворот.')
    expect(body).not_to_contain_text('ПОЗДНЯЯ_ТАЙНА')
    expect(body).not_to_contain_text('ПОЗДНИЙ_ЗАМЫСЕЛ')
    assert room.evaluate('el=>el.scrollWidth<=el.clientWidth+2'), (width,room.evaluate('''root=>{
      const edge=root.getBoundingClientRect().right;
      return [root.scrollWidth,root.clientWidth,[...root.querySelectorAll('*')].filter(e=>{
        const r=e.getBoundingClientRect();return r.width>0 && r.right>edge+1;
      }).slice(0,20).map(e=>[e.id,e.tagName,e.className,e.getBoundingClientRect().width])];
    }'''))
    room.locator('#bookSceneCancel').click()
    expect(room.locator('#booksDraftState')).to_have_text('Сохранено на ПК.')
    assert post('get',id=book['id'])['draft']['memory_anchor']==f'before:{target}'


if __name__ == '__main__':
    with sync_playwright() as pw,patch('server.completion') as model:
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            for width in (320,390,1440):
                page=browser.new_page(viewport=dict(width=width,height=900),reduced_motion='reduce')
                try:
                    page.set_default_timeout(7000)
                    with running_server('mock-only') as url:
                        check(page,url,width)
                finally:
                    page.close()
            model.assert_not_called()
        finally:
            browser.close()
    print('Память на выбранный момент и исключение будущих сцен проверены на трёх ширинах.')
