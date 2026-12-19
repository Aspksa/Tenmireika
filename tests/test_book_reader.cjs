'use strict';

const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

function harness(storage=new Map()) {
  const handlers=new Map();
  let focused;
  function element(tag) {
    return {
      tag,children:[],dataset:{},hidden:false,top:250,
      addEventListener(name,fn){ if (tag==='room') handlers.set(name,fn); },
      append(...items){ this.children.push(...items); },
      replaceChildren(...items){ this.children=items; },
      setAttribute(){},
      getClientRects(){return this.hidden?[]:[{}];},
      getBoundingClientRect(){return {top:tag==='room'?this.top:this.top-room.scrollTop,bottom:tag==='room'?500:this.top+30-room.scrollTop};},
      querySelectorAll(){return this.children.flatMap(child=>[
        ...(child.dataset?.readAnchor?[child]:[]),...(child.querySelectorAll?.() || [])
      ]);},
      focus(){ focused=this; }, scrollIntoView(){ room.scrollTop=500; }
    };
  }
  const room=element('room'), draft=element('article'), parts=element('parts');
  room.open=true; room.scrollTop=0; room.top=0;
  parts.top=0;
  const nodes={booksRoom:room,booksDraftPage:draft,booksParts:parts}, window={};
  const frames=[];
  const sandbox=vm.createContext({
    document:{getElementById:id=>nodes[id],createElement:element,createTextNode:text=>({text})},
    window,requestAnimationFrame:fn=>frames.push(fn),setTimeout:()=>1,clearTimeout(){},
    localStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)}
  });
  for (const script of ['book-reader-index.js','book-reader.js'])
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../public/',script),'utf8'),sandbox);
  const flush=()=>{ while(frames.length) frames.shift()(); };
  return {r:window.tenBookReader,room,draft,parts,storage,focused:()=>focused,flush,
    scroll:y=>{room.scrollTop=y; handlers.get('scroll')(); flush();}};
}

const result={book:{id:5},parts:[
  {id:16,chapter:1,title:'Первые строки',text:'Завязка.\r\n\r\nАнна вышла во двор.\r\n\r\n— Один\r\n— Два\r\n\r\nПовтор. Повтор.'},
  {id:17,chapter:1,title:'Вторая часть',text:'Анна вышла во двор.'},
  {id:18,chapter:2,title:'Другая глава',text:'Другая глава.\n\nНормальное место чтения.'}
]};

const h=harness();
h.r.render(result);
h.r.restore('booksTabCanon');
h.flush();
h.scroll(201);
h.r.draft('Текст черновика','Черновик');
h.r.restore('booksTabWrite');
h.flush();
h.scroll(105);
h.r.beforeNavigate();
h.r.restore('booksTabCanon');
h.flush();

function source(quote,kind='memory') {
  const result=h.r.goToSource(16,1,{quote,kind});
  h.flush();
  assert.ok(result.opened);
  return result.exact;
}
assert.ok(source('Анна вышла во двор.'),'same words in another part do not make this part ambiguous');
assert.equal(h.focused().dataset.readAnchor,'part16:1');
assert.equal(h.room.scrollTop,500);
h.scroll(580); // Scrolling within a source visit is not a permanent bookmark.
assert.equal(source('Повтор.'),false,'two occurrences in the same paragraph are ambiguous');
assert.equal(h.focused().tag,'section');
assert.equal(source('— Один\n— Два'),false,'a quote straddling rendered paragraph boundaries falls back');
assert.equal(source('Анна вышла во двор.','fact'),false,'a canon fact does not prove a prose location');
assert.equal(source('Фразы нет'),false);
assert.equal(h.r.goToSource(999,1,{quote:'Фразы нет',kind:'memory'}).opened,false);
assert.ok(h.r.returnFromSource());
h.flush();
assert.equal(h.parts.children[0].children[0].value,'2');
assert.equal(h.room.scrollTop,201);
assert.ok(source('Анна вышла во двор.'));
h.r.beforeNavigate();
h.r.restore('booksTabWrite');
h.flush();
assert.equal(h.room.scrollTop,105,'canonical source visits do not change draft position');
h.r.restore('booksTabCanon');
h.flush();
h.r.draft('Новый черновик','Черновик');
h.r.render({...result,parts:[...result.parts,{id:20,chapter:3,text:'Новая глава'}]});
h.r.restore('booksTabCanon');
h.flush();
assert.equal(h.room.scrollTop,201,'new data does not move the reader to a newer chapter');
assert.equal(h.parts.children[0].children[0].value,'2');
assert.equal(h.r.goToSource(16,1,{quote:'Анна вышла во двор.',sourceType:'manuscript'}).exact,true);
h.flush();
assert.equal(h.r.readChapter(2),true);
h.flush();
assert.equal(h.room.scrollTop,201,'normal chapter entry uses its own bookmark even after a source visit');
assert.equal(h.r.readChapter(99),false);
assert.equal(h.r.readDraft(),true);
h.flush();
assert.equal(h.room.scrollTop,105,'normal draft entry restores its separate bookmark');

h.r.beforeNavigate();
const reopened=harness(h.storage);
reopened.r.render(result);
reopened.r.restore('booksTabCanon');
reopened.flush();
assert.equal(reopened.room.scrollTop,201);
assert.ok([...h.storage.values()].every(value=>!value.includes('Анна')));
console.log('Reader source and bookmark checks passed');
