(() => {
  const room = document.getElementById('booksRoom');
  const draftPage = document.getElementById('booksDraftPage');
  const partsRoot = document.getElementById('booksParts');
  const toolbar = document.getElementById('bookReadTools');
  const contents = document.getElementById('bookReadContents');
  const contentsBody = document.getElementById('bookReadContentsBody');
  const appearance = document.getElementById('bookReadAppearance');
  const table = new Map(), writes = new Set();
  let saveTimer=0, contentsDirty=true, oldParts=[], chapterIndex, draftIndex;
  const newIndex=()=>window.tenReaderIndex.create();
  const make = (name, value) => {
    const node = document.createElement(name);
    if (value) node.textContent = value;
    return node;
  };
  let book = '', chapter = '', chapters = new Map(), tab = '', chapterPage, selector;
  let draftText, draftTitle, lastContext = '', pending = 0, restoring = 0;
  let sourceVisit = null;
  let partPages = new Map();
  const rawProse = new WeakMap();
  const setting = id => 'tenmireika.reading.' + id;
  function bookmark(id) {
    if (table.has(id)) return table.get(id);
    let value={};
    try {
      const row=JSON.parse(localStorage.getItem(setting(id)));
      if (row && typeof row==='object' && !Array.isArray(row)) value=row;
    } catch { /* Invalid or unavailable local storage does not prevent reading. */ }
    if (table.size>=32) {
      const old=table.keys().next().value;
      if (writes.has(old)) flushBookmarks();
      table.delete(old);
    }
    table.set(id,value);
    return value;
  }
  function flushBookmarks() {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer=0;
    for (const id of writes) {
      try { localStorage.setItem(setting(id),JSON.stringify(table.get(id))); } catch {}
    }
    writes.clear();
  }
  function remember(update) {
    if (!book) return;
    table.set(book,{...bookmark(book),...update});
    writes.add(book);
    if (!saveTimer) saveTimer=setTimeout(flushBookmarks,250);
  }
  window.addEventListener?.('pagehide',flushBookmarks);
  document.addEventListener?.('visibilitychange',()=>{ if (document.hidden) flushBookmarks(); });
  function appendInline(node, text) {
    for (const token of text.split(/(\*[^*\n]+\*|_[^_\n]+_)/g)) {
      if (/^(\*[^*\n]+\*|_[^_\n]+_)$/.test(token)) node.append(make('em', token.slice(1,-1)));
      else if (token) node.append(document.createTextNode(token));
    }
  }
  function prose(page, text, prefix, index) {
    // All manuscript content is DOM text; no pasted markup executes.
    const blocks = String(text || '').replace(/\r\n?/g,'\n').trim().split(/\n\s*\n/);
    let cursor = 0;
    for (const block of blocks) {
      if (!block.trim()) continue;
      if (/^\s*(\*\s*\*\s*\*|---+|⁂)\s*$/.test(block)) {
        const divider=make('hr');
        divider.className='book-prose-break';
        page.append(divider); continue;
      }
      const pendingLines = [];
      const add = (name, content, css='') => {
        const node = make(name);
        if (css) node.className=css;
        appendInline(node, content);
        node.dataset.readAnchor = prefix + ':' + cursor++;
        rawProse.set(node,content);
        page.append(node);
        index.add(node);
      };
      const flush = () => {
        if (pendingLines.length) add('p', pendingLines.splice(0).join('\n'));
      };
      for (const line of block.split('\n')) {
        const heading = line.match(/^#{1,6}\s+(.+)$/);
        if (heading) { flush(); add('h5',heading[1],'book-prose-heading'); }
        else if (/^\s*[—–]\s/.test(line)) { flush(); add('p',line,'book-prose-dialogue'); }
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
  function currentIndex() { return tab==='booksTabCanon' ? chapterIndex : draftIndex; }
  function viewport() {
    const bounds=room.getBoundingClientRect();
    const toolBar=toolbar && !toolbar.hidden ? toolbar.getBoundingClientRect() : null;
    const top=toolBar && toolBar.top<=bounds.top+45 && toolBar.bottom>bounds.top+20 ?
      toolBar.bottom+4 : bounds.top+20;
    return {top,bottom:bounds.bottom};
  }
  function savePosition() {
    if (restoring || sourceVisit || !room.open || !currentPage()?.getClientRects().length || context()!==lastContext) return;
    const {top,bottom}=viewport();
    const visible=currentIndex()?.visible(top,bottom);
    if (!visible) return; // Tool areas do not replace the bookmark.
    const record = {y:Math.round(room.scrollTop),anchor:visible.dataset.readAnchor,
      offset:Math.round(top-visible.getBoundingClientRect().top)};
    const saved=bookmark(book);
    const inCanon=tab==='booksTabCanon';
    const old=inCanon ? saved.chapters?.[chapter] : saved.draft;
    if (old?.y===record.y && old.anchor===record.anchor && old.offset===record.offset) return;
    if (inCanon) {
      const byChapter = {...saved.chapters,[chapter]:record};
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
    flushBookmarks();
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
    if (writes.size) flushBookmarks();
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
    syncToolbar();
    const key=context();
    if (!key || !room.open || !currentPage()?.getClientRects().length) {
      lastContext=''; return;
    }
    if (!force && key===lastContext) return;
    lastContext=key;
    const mark=bookmark(book);
    const point=tab==='booksTabCanon' ? mark.chapters?.[chapter] : mark.draft;
    const page=currentPage();
    const node=point?.anchor && currentIndex()?.get(point.anchor);
    const roomTop=viewport().top;
    withoutSaving(()=>{
      room.scrollTop=node ? room.scrollTop+node.getBoundingClientRect().top-roomTop+(point.offset||0) :
        Number.isFinite(point?.y) ? point.y : (pageStart ? room.scrollTop+page.getBoundingClientRect().top-roomTop : 0);
    });
  }
  function fillChapter() {
    chapterPage.replaceChildren();
    partPages=new Map();
    chapterIndex=newIndex();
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
      prose(section,part.text,'part'+part.id,chapterIndex);
      partPages.set(String(part.id),section);
      chapterPage.append(section);
    }
  }
  function render(result) {
    const nextBook=String(result?.book?.id || '');
    const incoming=result?.parts || [];
    if (book===nextBook && incoming.length===oldParts.length &&
        incoming.every((p,i)=>p.id===oldParts[i].id && p.chapter===oldParts[i].chapter &&
          p.title===oldParts[i].title && p.text===oldParts[i].text)) return;
    const sameBook=book===nextBook, oldChapter=chapter;
    oldParts=incoming;
    const next=new Map();
    for (const part of incoming) {
      const key=String(part.chapter);
      if (!next.has(key)) next.set(key,[]);
      next.get(key).push(part);
    }
    const activeReading=sameBook && tab==='booksTabCanon' && lastContext===context();
    const top=room.scrollTop;
    if (!sameBook) { savePosition(); sourceVisit=null; lastContext=''; }
    book=nextBook;
    chapters=next;
    contentsDirty=true;
    if (!sameBook && contents) contents.open=false;
    syncToolbar();
    if (contents?.open) buildContents();
    partsRoot.replaceChildren();
    chapterPage=null; sourceBack=null; chapterIndex=null;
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
    label.hidden=!!contents;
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
    draftIndex=newIndex();
    prose(draftPage,text,'draft',draftIndex);
    syncToolbar();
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
  function syncToolbar() {
    if (!toolbar) return;
    toolbar.hidden=!book || tab==='booksTabStudio' || (!chapters.size && !draftText?.trim());
    if (contents) contents.hidden=!chapters.size;
    if (toolbar.hidden) {
      if (contents) contents.open=false;
      if (appearance) appearance.open=false;
    }
  }
  function buildContents() {
    if (!contentsDirty || !contentsBody) return;
    const list=make('ol');
    list.className='book-contents-list';
    const sender=book;
    function control(label,chapter,partId) {
      const item=make('button',label);
      item.type='button';
      item.onclick=()=>{
        if (book!==sender || item.disabled) return;
        contents.dispatchEvent(new CustomEvent('book-contents-jump',{bubbles:true,detail:{book,chapter,partId}}));
      };
      return item;
    }
    for (const [number,parts] of [...chapters].sort(([a],[b])=>Number(a)-Number(b))) {
      const row=make('li');
      row.append(control('Глава '+number,number,null));
      const sections=make('ol');
      for (const [index,part] of parts.entries()) {
        const entry=make('li');
        entry.append(control(part.title || 'Часть '+(index+1),number,part.id));
        sections.append(entry);
      }
      row.append(sections);
      list.append(row);
    }
    contentsBody.replaceChildren(list);
    contentsDirty=false;
  }
  contents?.addEventListener('toggle',()=>{ if (contents.open) buildContents(); });
  function jumpTo(chapter,partId) {
    const number=String(chapter);
    if (!chapters.has(number) || (partId!=null && !chapters.get(number).some(p=>p.id===partId))) return false;
    if (contents) contents.open=false;
    if (!readChapter(number)) return false;
    const target=partId==null ? chapterPage.querySelector('h3') : partPages.get(String(partId));
    if (!target) return false;
    target.tabIndex=-1;
    target.focus({preventScroll:true});
    withoutSaving(()=>{
      room.scrollTop+=target.getBoundingClientRect().top-viewport().top;
    });
    requestAnimationFrame(savePosition);
    return true;
  }
  function reflow(apply) {
    const active=context();
    if (!room.open || !currentPage()?.getClientRects().length) { apply(); return; }
    const before=viewport();
    const node=currentIndex()?.visible(before.top,before.bottom);
    const offset=node ? node.getBoundingClientRect().top-before.top : 0;
    withoutSaving(()=>{
      apply();
      if (node && context()===active) room.scrollTop+=node.getBoundingClientRect().top-viewport().top-offset;
    });
    requestAnimationFrame(savePosition);
  }
  room.addEventListener('pointerdown',event=>{
    if (!toolbar || toolbar.contains(event.target)) return;
    if (appearance) appearance.open=false;
    if (contents) contents.open=false;
  });
  toolbar?.addEventListener('keydown',event=>{
    if (event.key!=='Escape') return;
    const open=appearance?.open ? appearance : contents?.open ? contents : null;
    if (!open) return;
    event.preventDefault();
    event.stopPropagation();
    open.open=false;
    open.querySelector('summary')?.focus();
  });
  window.tenBookReader={render,draft,restore,beforeNavigate,goToPart,goToSource,returnFromSource,
    readDraft,readChapter,jumpTo,reflow};
})();
