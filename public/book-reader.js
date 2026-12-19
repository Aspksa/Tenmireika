(() => {
  const room = document.getElementById('booksRoom');
  const draftPage = document.getElementById('booksDraftPage');
  const partsRoot = document.getElementById('booksParts');
  const make = (name, value) => {
    const node = document.createElement(name);
    if (value) node.textContent = value;
    return node;
  };
  let book = '', chapter = '', chapters = new Map(), tab = '', chapterPage, selector;
  let draftText, draftTitle, chapterContent, lastContext = '', pending = 0, restoring = false;
  const setting = id => 'tenmireika.reading.' + id;
  function bookmark(id) {
    try { return JSON.parse(localStorage.getItem(setting(id))) || {}; }
    catch { return {}; }
  }
  function remember(update) {
    if (!book) return;
    try { localStorage.setItem(setting(book), JSON.stringify({...bookmark(book), ...update})); }
    catch { /* Reading remains available without browser storage. */ }
  }
  function appendInline(node, text) {
    for (const token of text.split(/(\*[^*\n]+\*|_[^_\n]+_)/g)) {
      if (/^(\*[^*\n]+\*|_[^_\n]+_)$/.test(token)) node.append(make('em', token.slice(1,-1)));
      else if (token) node.append(document.createTextNode(token));
    }
  }
  function prose(page, text, prefix) {
    // All manuscript content is DOM text; no pasted markup executes.
    const blocks = String(text || '').replace(/\r\n?/g,'\n').trim().split(/\n\s*\n/);
    let cursor = 0;
    for (const block of blocks) {
      if (!block.trim()) continue;
      if (/^\s*(\*\s*\*\s*\*|---+)\s*$/.test(block)) {
        page.append(make('hr')); continue;
      }
      const pendingLines = [];
      const add = (name, content) => {
        const node = make(name);
        appendInline(node, content);
        node.dataset.readAnchor = prefix + ':' + cursor++;
        page.append(node);
      };
      const flush = () => {
        if (pendingLines.length) add('p', pendingLines.splice(0).join('\n'));
      };
      for (const line of block.split('\n')) {
        const heading = line.match(/^#{1,6}\s+(.+)$/);
        if (heading) { flush(); add('h4',heading[1]); }
        else if (/^\s*[—–]\s/.test(line)) { flush(); add('p',line); }
        else pendingLines.push(line);
      }
      flush();
    }
  }
  function currentPage() {
    return tab==='booksTabCanon' ? chapterPage :
      tab==='booksTabWrite' && !draftPage.hidden ? draftPage : null;
  }
  function context() {
    return book && (tab==='booksTabCanon' && chapterPage && chapter ? book+':c:'+chapter :
      tab==='booksTabWrite' && !draftPage.hidden ? book+':draft' : '');
  }
  function savePosition() {
    if (restoring || !room.open || !currentPage()?.getClientRects().length || context()!==lastContext) return;
    const top = room.getBoundingClientRect().top + 20;
    const nodes = [...currentPage().querySelectorAll('[data-read-anchor]')];
    const visible = nodes.find(node => node.getBoundingClientRect().bottom >= top);
    const anchor = visible && Math.max(0, top-visible.getBoundingClientRect().top);
    const record = {y:Math.round(room.scrollTop), anchor:visible?.dataset.readAnchor || '', offset:Math.round(anchor || 0)};
    if (tab==='booksTabCanon') {
      const byChapter = {...bookmark(book).chapters, [chapter]:record};
      const keys = Object.keys(byChapter);
      if (keys.length>100) delete byChapter[keys.find(key=>key!==chapter)];
      remember({chapter,chapters:byChapter});
    } else remember({draft:record});
  }
  room.addEventListener('scroll', () => {
    if (pending) return;
    pending = requestAnimationFrame(() => { pending = 0; savePosition(); });
  }, {passive:true});
  room.addEventListener('close', () => { lastContext=''; });
  function restore(nextTab=tab, force=false) {
    tab=nextTab;
    const key=context();
    if (!key || !room.open || !currentPage()?.getClientRects().length) {
      lastContext=''; return;
    }
    if (!force && key===lastContext) return;
    lastContext=key;
    const mark=bookmark(book);
    const point=tab==='booksTabCanon' ? mark.chapters?.[chapter] : mark.draft;
    restoring=true;
    const page=currentPage();
    const node=point?.anchor && [...page.querySelectorAll('[data-read-anchor]')].find(
      item=>item.dataset.readAnchor===point.anchor);
    const roomTop=room.getBoundingClientRect().top + 20;
    room.scrollTop=node ? room.scrollTop+node.getBoundingClientRect().top-roomTop+(point.offset||0) :
      Number.isFinite(point?.y) ? point.y : 0;
    requestAnimationFrame(()=>{restoring=false;});
  }
  function fillChapter() {
    chapterPage.replaceChildren();
    chapterPage.append(make('h3','Глава '+chapter));
    for (const [index,part] of chapters.get(chapter).entries()) {
      if (index) {
        const seam = make('div','⁂');
        seam.className='book-page-seam';
        seam.setAttribute('aria-hidden','true');
        chapterPage.append(seam);
      }
      if (part.title) chapterPage.append(make('h4',part.title));
      prose(chapterPage,part.text,'part'+part.id);
    }
  }
  function render(result) {
    const nextBook=String(result?.book?.id || '');
    const next=new Map();
    for (const part of result?.parts || []) {
      const key=String(part.chapter);
      if (!next.has(key)) next.set(key,[]);
      next.get(key).push(part);
    }
    const content=JSON.stringify([...next]);
    if (book===nextBook && chapterContent===content) return;
    const sameBook=book===nextBook, oldChapter=chapter;
    const activeReading=sameBook && tab==='booksTabCanon' && lastContext===context();
    const top=room.scrollTop;
    book=nextBook;
    chapters=next;
    chapterContent=content;
    partsRoot.replaceChildren();
    chapterPage=null;
    if (!next.size) {
      chapter='';
      partsRoot.append(make('p','Принятых частей пока нет.'));
      return;
    }
    const values=[...next.keys()].sort((a,b)=>Number(a)-Number(b));
    const selected=sameBook && next.has(oldChapter) ? oldChapter : String(bookmark(book).chapter || '');
    chapter=next.has(selected) ? selected : values.at(-1);
    const label=make('label','Читать главу');
    label.className='book-chapter-choice';
    selector=make('select');
    for (const value of values) {
      const option=make('option','Глава '+value);
      option.value=value; selector.append(option);
    }
    selector.value=chapter;
    selector.addEventListener('change',()=>{
      savePosition();
      chapter=selector.value;
      remember({chapter});
      fillChapter();
      restore('booksTabCanon',true);
    });
    label.append(selector);
    chapterPage=make('article');
    chapterPage.className='book-page';
    chapterPage.setAttribute('aria-label','Текст главы');
    partsRoot.append(label,chapterPage);
    fillChapter();
    if (activeReading && chapter===oldChapter) room.scrollTop=top;
  }
  function draft(text,title) {
    if (draftText===text && draftTitle===title) return;
    draftText=text; draftTitle=title;
    draftPage.replaceChildren();
    if (title) draftPage.append(make('h3',title));
    prose(draftPage,text,'draft');
  }
  function goToPart(partId,targetChapter,paragraph) {
    const requested=String(targetChapter);
    if (!chapterPage || !chapters.get(requested)?.some(part=>part.id===partId) ||
        !Number.isInteger(paragraph) || paragraph<1) return false;
    if (chapter!==requested) {
      savePosition();
      chapter=requested;
      selector.value=chapter;
      remember({chapter});
      fillChapter();
    }
    const anchor='part'+partId+':'+(paragraph-1);
    const target=[...chapterPage.querySelectorAll('[data-read-anchor]')].find(
      item=>item.dataset.readAnchor===anchor);
    if (!target) return false;
    tab='booksTabCanon';
    lastContext=context();
    target.tabIndex=-1;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'center'});
    savePosition();
    return true;
  }
  window.tenBookReader={render,draft,restore,goToPart};
})();
