"""Browser smoke test for local shelf search, trash, and restore."""
import json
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

    book=post('create',title='Зелёные звёзды')['book']
    for i in range(5):
        post('create',title=f'Другой роман {i+1}')
    post('acceptEdited',id=book['id'],book_version=book['version'],title='Утро',
         text='Ветер стучал в окно.',facts={'Место · Антон':'башня'})
    page.add_init_script('localStorage.setItem("tenmireika.books.last",'+json.dumps(book['id'])+')')
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(url)
    page.click('#openBooks')
    shelf=page.locator('.books-shelf')
    search=shelf.get_by_label('Поиск на полке')
    expect(search).to_be_visible()
    search.fill('ЗЕЛЕНЫЕ')
    expect(shelf.locator('#booksShelfCount')).to_have_text('Найдено: 1 из 6')
    expect(shelf.locator('#booksList button')).to_have_count(1)
    expect(shelf.locator('#booksList button')).to_have_text('Зелёные звёзды')
    search.fill('Квазислово')
    expect(shelf.locator('#booksList')).to_have_text('На полке ничего не найдено.')
    search.fill('')

    manage=shelf.locator('#booksShelfManage')
    manage.locator('summary').first.click()
    assert manage.locator('.books-shelf-actions').evaluate('''el=>{
      const r=el.getBoundingClientRect(), box=el.closest('dialog').getBoundingClientRect();
      return r.left>=box.left && r.right<=box.right && r.width>0;
    }'''),width
    page.click('#booksTrashStart')
    expect(page.locator('#booksTrashConfirmTitle')).to_contain_text('Зелёные звёзды')
    page.click('#booksTrashCancel')
    expect(page.locator('#booksTrashConfirm')).to_be_hidden()
    assert post('trashList')['trash']==[]
    manage.locator('summary').first.click()

    page.click('#booksManual')
    page.locator('#booksEditor textarea[name=text]').fill('Черновик перед корзиной.')
    manage.locator('summary').first.click()
    page.click('#booksTrashStart')
    page.click('#booksTrashApply')
    expect(page.locator('#booksStatus')).to_contain_text('в корзине')
    expect(shelf.locator('#booksList button')).to_have_count(5)
    expect(shelf.locator('#booksList')).not_to_contain_text('Зелёные звёзды')
    assert [row['id'] for row in post('trashList')['trash']]==[book['id']]

    manage.locator('summary').first.click()
    trash=manage.locator('#booksTrash')
    trash.locator('summary').click()
    trash.get_by_role('button',name='Восстановить «Зелёные звёзды»',exact=True).click()
    expect(trash).to_contain_text('Корзина пуста')
    expect(shelf.locator('#booksList button')).to_have_count(6)
    restored=post('get',id=book['id'])
    assert restored['draft']['text']=='Черновик перед корзиной.'
    assert restored['parts'][0]['text']=='Ветер стучал в окно.'
    assert restored['canon']['Место · Антон']['value']=='башня'
    assert not errors,errors


if __name__ == '__main__':
    with sync_playwright() as pw,patch('server.completion') as model:
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            for width in (320,390,1440):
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
    print('Поиск, отмена, корзина и восстановление прошли на трёх ширинах.')
