"""Browser check for the real local reading desk: python -m tests.book_reading_interface."""
from os import environ
from shutil import which

from playwright.sync_api import expect, sync_playwright

from tests.interface import running_server


def check(page, url):
    def post(action, **data):
        result=page.request.post(url+'/api/books', data=dict(action=action,**data),headers={'Origin':url})
        assert result.ok,result.text()
        return result.json()

    current=post('create',title='Долгая дорога')
    book=current['book']['id']
    sample=[]
    for group in range(4):
        text='\n\n'.join(f'{group*250+i:04}. Дорога вилась между холмами, а над башней рассеивалось вечернее облако.'
                         for i in range(250))
        sample.append(text)
        current=post('acceptEdited',id=book,book_version=current['book']['version'],
                     chapter=1,title=f'Переход {group+1}',text=text)
    markup='## Перед рассветом\n\nОна подумала: *Как тихо*.\n\n— Идём.\n\n* * *\n\nДвор пустовал.'
    current=post('acceptEdited',id=book,book_version=current['book']['version'],
                 chapter=2,title='Рассвет',text=markup)
    before=current['parts']
    requests=[]
    page.on('request',lambda req:requests.append(req.post_data_json) if req.url.endswith('/api/books') and req.method=='POST' else None)
    page.add_init_script('localStorage.setItem("tenmireika.books.last","'+book+'")')
    page.goto(url)
    page.click('#openBooks')
    page.click('#booksTabCanon')
    toc=page.locator('#bookReadContents')
    aa=page.locator('#bookReadAppearance')
    room=page.locator('#booksRoom')
    expect(toc).to_be_visible()
    expect(aa).to_be_visible()
    expect(page.locator('#booksParts .book-prose-heading')).to_have_text('Перед рассветом')
    expect(page.locator('#booksParts p em')).to_have_text('Как тихо')
    expect(page.locator('#booksParts .book-prose-dialogue')).to_have_text('— Идём.')
    expect(page.locator('#booksParts .book-prose-break')).to_have_count(1)
    assert sum(len(raw.split()) for raw in sample)==11000
    toc.locator('summary').click()
    toc.get_by_role('button',name='Переход 3',exact=True).click()
    expect(page.locator('#booksParts section:focus')).to_contain_text('Переход 3')
    paragraphs=page.locator('#booksParts [data-read-anchor]')
    expect(paragraphs).to_have_count(1000)
    # A real long chapter: count geometry reads from indexed paragraphs, not
    # a wall-time assertion that would depend on the machine/browser.
    page.evaluate('''() => {
      const original=Element.prototype.getBoundingClientRect;
      window.readGeometry=0;
      Element.prototype.getBoundingClientRect=function() {
        if (this.hasAttribute('data-read-anchor')) window.readGeometry++;
        return original.call(this);
      };
      const room=document.getElementById('booksRoom');
      const target=document.querySelectorAll('#booksParts [data-read-anchor]')[823];
      room.scrollTop+=target.getBoundingClientRect().top-document.getElementById('bookReadTools').getBoundingClientRect().bottom-12;
    }''')
    page.wait_for_function('window.readGeometry>3')
    assert page.evaluate('window.readGeometry')<30
    page.wait_for_function('''() => document.getElementById('bookReadTools').getBoundingClientRect().top <
      document.getElementById('booksRoom').getBoundingClientRect().top+45''')
    aa.locator('summary').click()
    target=paragraphs.nth(823)
    def anchor():
        return target.evaluate('''el=>el.getBoundingClientRect().top-document.getElementById('bookReadTools').getBoundingClientRect().bottom''')
    old=anchor()
    aa.get_by_label('Размер текста').select_option('large')
    assert abs(anchor()-old)<3
    aa.get_by_label('Ширина строки').select_option('narrow')
    assert abs(anchor()-old)<3
    aa.get_by_label('Межстрочный интервал').select_option('compact')
    assert abs(anchor()-old)<3
    aa.get_by_label('Цвет страницы').select_option('sepia')
    expect(room).to_have_attribute('data-book-read-theme','sepia')
    expect(page.locator('#booksParts .book-page')).to_have_css('background-color','rgb(239, 224, 189)')
    expect(toc).not_to_have_attribute('open','')
    aa.get_by_label('Вид чтения').select_option('text')
    expect(room.locator('.books-shelf')).to_be_hidden()
    expect(room.locator('.books-guide')).to_be_hidden()
    assert abs(anchor()-old)<3
    aa.get_by_label('Вид чтения').select_option('desk')
    expect(room.locator('.books-shelf')).to_be_visible()
    assert abs(anchor()-old)<3
    assert all(x['action'] in ('list','get') for x in requests),requests
    for width in (320,390,1440):
        page.set_viewport_size(dict(width=width,height=870))
        assert room.evaluate('el=>el.scrollWidth<=el.clientWidth+2'),width
        assert aa.locator('.book-read-dropdown').evaluate('''el=>{
          const r=el.getBoundingClientRect(), parent=document.getElementById('booksRoom').getBoundingClientRect();
          return r.left>=parent.left && r.right<=parent.right && r.width>0;
        }'''),width
    page.keyboard.press('Escape')
    expect(room).to_be_visible()
    expect(aa.locator('.book-read-dropdown')).to_be_hidden()
    page.click('#booksClose')
    page.reload()
    page.click('#openBooks')
    expect(room).to_have_attribute('data-book-read-size','large')
    expect(room).to_have_attribute('data-book-read-theme','sepia')
    assert post('get',id=book)['parts']==before


if __name__=='__main__':
    with sync_playwright() as pw,running_server() as url:
        browser=pw.chromium.launch(executable_path=environ.get('CHROMIUM_EXECUTABLE') or which('chromium'))
        try:
            page=browser.new_page(viewport=dict(width=1440,height=900),reduced_motion='reduce')
            page.set_default_timeout(5500)
            check(page,url)
        finally:
            browser.close()
    print('Читалка: 11000 слов, книжная вёрстка, оглавление, положение и настройки на 3 ширинах проверены.')
