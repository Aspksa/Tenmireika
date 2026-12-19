'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../public/books.js'), 'utf8');

function harness() {
  const timers = new Map(), calls = [], nodes = new Map(), fields = new Map(), events = [];
  let tick = 0;
  function element() {
    const attrs = new Map();
    return {
      value: '', textContent: '', hidden: false, children: [], validity: {valid:true},
      classList: {toggle(){}}, addEventListener(){}, querySelectorAll: () => [],
      append(...items){ this.children.push(...items); },
      replaceChildren(...items){ this.children = items; },
      setAttribute(k,v){ attrs.set(k,v); }, getAttribute(k){ return attrs.get(k); },
      focus(){}, scrollIntoView(){}, reportValidity: () => true
    };
  }
  function $(id) {
    if (!nodes.has(id)) nodes.set(id,element());
    return nodes.get(id);
  }
  $('booksRoom').open = true;
  $('booksEditor').elements = {namedItem(name) {
    if (!fields.has(name)) fields.set(name,element());
    return fields.get(name);
  }};
  const box = vm.createContext({
    $,element,serverMode:true,preferences:{hasKey:false},
    window:{addEventListener(){},confirm:()=>false},
    document:{addEventListener(){},dispatchEvent:event=>events.push(event)},
    CustomEvent: class { constructor(type,options){ this.type=type; this.detail=options.detail; } },
    requestAnimationFrame: callback=>callback(),
    setTimeout: fn=>{ const id=++tick; timers.set(id,fn); return id; },
    clearTimeout: id=>timers.delete(id),
    api: (route,payload)=>new Promise((resolve,reject)=>calls.push({route,payload,resolve,reject})),
    fixtures: {book:{id:'b1',title:'Роман',premise:'',version:7},parts:[],canon:{},
      draft:{revision:7,chapter:1,title:'',prompt:'',text:'Исходный текст.',facts:{},warnings:[]}}
  });
  const exec=js=>vm.runInContext(js,box);
  exec(source);
  exec("booksShow(fixtures)");
  const edit=text=>{ $('booksEditor').elements.namedItem('text').value=text; $('booksEditor').oninput(); };
  const drain=()=>new Promise(resolve=>setImmediate(resolve));
  async function fire() {
    for (const [id,fn] of [...timers]) {
      timers.delete(id);
      fn();
    }
    await drain();
  }
  function resolveSave(index,revision) {
    const call=calls[index];
    const {id,action,revision:prior,...values}=call.payload;
    call.resolve({...box.fixtures,book:{...box.fixtures.book,version:revision},
      draft:{...values,revision,warnings:[]}});
  }
  return {$,exec,edit,fire,drain,calls,timers,resolveSave,events,
    text:()=>$('booksEditor').elements.namedItem('text').value};
}

(async () => {
  {
    const h=harness();
    h.edit('Н');
    h.edit('Новый черновик.');
    assert.equal(h.calls.length,0);
    assert.equal(h.timers.size,1,'typing resets the debounce timer');
    await h.fire();
    assert.equal(h.calls.length,1);
    assert.equal(h.calls[0].payload.text,'Новый черновик.');
    assert.equal(h.calls[0].payload.revision,7);
    h.edit('Более свежий текст.');
    await h.fire();
    assert.equal(h.calls.length,1,'wait for the pending save to finish');
    h.resolveSave(0,8);
    await h.drain();
    assert.equal(h.text(),'Более свежий текст.','older response must not repaint the textarea');
    assert.equal(h.timers.size,1,'newer input remains queued');
    await h.fire();
    assert.equal(h.calls[1].payload.revision,8);
    h.resolveSave(1,9);
    await h.drain();
    assert.equal(h.exec('booksDirty()'),false);
    assert.equal(h.$('booksSave').hidden,true);
    assert.deepEqual(h.calls.map(x=>[x.route,x.payload.action]),[['books','save'],['books','save']]);
    assert.ok(h.calls.every(x=>!Object.hasOwn(x.payload,'cloud')));
    assert.equal(h.events.filter(x=>x.detail?.kind==='accepted').length,0);
  }
  {
    const h=harness();
    h.edit('Текст не должен исчезнуть.');
    await h.fire();
    h.calls[0].reject(new Error('Черновик уже изменился.'));
    await h.drain();
    assert.equal(h.text(),'Текст не должен исчезнуть.');
    assert.ok(h.exec('booksDirty()'));
    assert.equal(h.$('booksSave').hidden,false);
    assert.match(h.$('booksDraftState').textContent,/Не сохранилось/);
    assert.equal(h.timers.size,0,'avoid retry loop after conflict');
    assert.deepEqual(h.calls.map(x=>x.payload.action),['save']);
  }
  {
    const h=harness();
    h.edit('Часть для принятия.');
    await h.fire();
    h.$('booksAccept').onclick();
    await h.drain();
    assert.equal(h.calls.length,1,'accept waits for the pending save');
    h.resolveSave(0,8);
    await h.drain();
    assert.equal(h.calls[1].payload.action,'accept');
    assert.equal(h.calls[1].payload.revision,8);
    assert.ok(h.calls.every(x=>!Object.hasOwn(x.payload,'cloud')));
    assert.equal(h.events.filter(x=>x.detail?.kind==='accepted').length,0);
    h.calls[1].resolve(h.exec('({...fixtures,draft:null})'));
    await h.drain();
    assert.equal(h.events.filter(x=>x.detail?.kind==='accepted').length,1);
  }
  console.log('Books autosave: debounce, revisions, unsaved text recovery and explicit acceptance passed.');
})().catch(error=>{ console.error(error); process.exitCode=1; });
