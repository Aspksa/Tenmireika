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
  let draftText, draftTitle, chapterContent, lastContext = '', pending = 0, restoring = 0;
  let sourceVisit = null;
  let partPages = new Map();
  const rawProse = new WeakMap();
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
        rawProse.set(node,content);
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
    if (restoring || sourceVisit || !room.open || !currentPage()?.getClientRects().length || context()!==lastContext) return;
    const bounds=room.getBoundingClientRect();
    const top = bounds.top + 20;
    const nodes = [...currentPage().querySelectorAll('[data-read-anchor]')];
    const visible = nodes.find(node => {
      const rect=node.getBoundingClientRect();
      return rect.bottom>=top && (!Number.isFinite(bounds.bottom) || rect.top<bounds.bottom);
    });
    if (!visible) return; // Scrolling into tool panels is not a new reading position.
    const anchor = top-visible.getBoundingClientRect().top;
    const record = {y:Math.round(room.scrollTop), anchor:visible?.dataset.readAnchor || '', offset:anchor || 0};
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
  room.addEventListener('close', () => {
    lastContext='';
    endSource();
  });
  function withoutSaving(scroll) {
    restoring++;
    try { scroll(); }
    finally { requestAnimationFrame(()=>{restoring--;}); }
  }
  function beforeNavigate() {
    savePosition();
  }
  function endSource() {
    if (!sourceVisit) return false;
    const previous=sourceVisit.chapter;
    sourceVisit=null;
    if (sourceBack) sourceBack.hidden=true;
    if (chapterPage && chapters.has(previous) && chapter!==previous) {
      chapter=previous;
      selector.value=chapter;
      fillChapter();
    }
    return true;
  }
  function restore(nextTab=tab, force=false, pageStart=false) {
    if (nextTab!==tab && endSource()) lastContext='';
    tab=nextTab;
    const key=context();
    if (!key || !room.open || !currentPage()?.getClientRects().length) {
      lastContext=''; return;
    }
    if (!force && key===lastContext) return;
    lastContext=key;
    const mark=bookmark(book);
    const point=tab==='booksTabCanon' ? mark.chapters?.[chapter] : mark.draft;
    const page=currentPage();
    const node=point?.anchor && [...page.querySelectorAll('[data-read-anchor]')].find(
      item=>item.dataset.readAnchor===point.anchor);
    const roomTop=room.getBoundingClientRect().top + 20;
    withoutSaving(()=>{
      room.scrollTop=node ? room.scrollTop+node.getBoundingClientRect().top-roomTop+(point.offset||0) :
        Number.isFinite(point?.y) ? point.y : (pageStart ? room.scrollTop+page.getBoundingClientRect().top-roomTop : 0);
    });
  }
  function fillChapter() {
    chapterPage.replaceChildren();
    partPages=new Map();
    chapterPage.append(make('h3','Глава '+chapter));
    for (const [index,part] of chapters.get(chapter).entries()) {
      if (index) {
        const seam = make('div','⁂');
        seam.className='book-page-seam';
        seam.setAttribute('aria-hidden','true');
        chapterPage.append(seam);
      }
      const section=make('section');
      if (part.title) section.append(make('h4',part.title));
      prose(section,part.text,'part'+part.id);
      partPages.set(String(part.id),section);
      chapterPage.append(section);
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
    if (!sameBook) { savePosition(); sourceVisit=null; lastContext=''; }
    book=nextBook;
    chapters=next;
    chapterContent=content;
    partsRoot.replaceChildren();
    chapterPage=null; sourceBack=null;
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
      const selectedChapter=selector.value;
      savePosition();
      endSource();
      chapter=selectedChapter;
      selector.value=chapter;
      remember({chapter});
      fillChapter();
      restore('booksTabCanon',true);
    });
    label.append(selector);
    chapterPage=make('article');
    chapterPage.className='book-page';
    chapterPage.setAttribute('aria-label','Текст главы');
    sourceBack=make('button','К месту чтения');
    sourceBack.type='button';
    sourceBack.className='books-action books-quiet';
    sourceBack.hidden=!sourceVisit;
    sourceBack.onclick=returnFromSource;
    partsRoot.append(label,sourceBack,chapterPage);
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
  function sourcePart(partId,targetChapter) {
    if (!chapterPage || !room.open || tab!=='booksTabCanon' ||
        !chapterPage.getClientRects().length) return null;
    const requested=String(targetChapter);
    const part=chapters.get(requested)?.find(item=>String(item.id)===String(partId));
    if (!part) return null;
    if (!sourceVisit) {
      savePosition();
      sourceVisit={chapter};
    }
    if (chapter!==requested) {
      chapter=requested;
      selector.value=chapter;
      fillChapter();
    }
    lastContext=context();
    if (sourceBack) sourceBack.hidden=false;
    return {part,section:partPages.get(String(partId))};
  }
  function focusSource(target) {
    target.tabIndex=-1;
    target.focus({preventScroll:true});
    withoutSaving(()=>target.scrollIntoView({block:'center',behavior:'instant'}));
  }
  function returnFromSource() {
    if (!endSource()) return false;
    restore(tab,true);
    return true;
  }
  function goToPart(partId,targetChapter,paragraph) {
    if (!Number.isInteger(paragraph) || paragraph<1) return false;
    const source=sourcePart(partId,targetChapter);
    const target=source?.section.querySelectorAll('[data-read-anchor]')[paragraph-1];
    if (!target) { if (source) returnFromSource(); return false; }
    focusSource(target);
    return true;
  }
  const lines = value=>value.replace(/\r\n?/g,'\n');
  function goToSource(partId,targetChapter,ref={}) {
    const source=sourcePart(partId,targetChapter);
    if (!source) return {opened:false,exact:false};
    const {part,section}=source;
    const needle=typeof ref?.quote==='string' ? lines(ref.quote).trim() : '';
    const raw=lines(String(part.text || ''));
    const at=needle ? raw.indexOf(needle) : -1;
    // Do not infer a neighboring paragraph from text spanning renderer boundaries,
    // a duplicate substring, or words quoted from a canon fact rather than prose.
    const manuscript=['memory','text','manuscript'].includes(ref?.kind) ||
      ['text','manuscript'].includes(ref?.sourceType);
    const target=manuscript && ref?.kind!=='fact' && ref?.sourceType!=='fact' && at>=0 &&
      raw.indexOf(needle,at+1)<0 &&
      [...section.querySelectorAll('[data-read-anchor]')].find(
        node=>rawProse.get(node)?.includes(needle));
    focusSource(target || section);
    return {opened:true,exact:Boolean(target)};
  }
  function readDraft() {
    if (!room.open || draftPage.hidden || !draftPage.getClientRects().length) return false;
    endSource();
    restore('booksTabWrite',true,true);
    return true;
  }
  function readChapter(requested) {
    const value=String(requested);
    if (!room.open || !chapterPage?.getClientRects().length || !chapters.has(value)) return false;
    const wasSource=endSource();
    if (!wasSource && value!==chapter) savePosition();
    if (value!==chapter) {
      chapter=value;
      selector.value=chapter;
      fillChapter();
    }
    remember({chapter});
    restore('booksTabCanon',true,true);
    return true;
  }
  window.tenBookReader={render,draft,restore,beforeNavigate,goToPart,goToSource,returnFromSource,
    readDraft,readChapter};
})();
