const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname,'../public/book-reader-tools.js'),'utf8');
const storageKey = 'tenmireika.reading.appearance.v1';

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.events = {};
    this.dataset = {};
  }
  append(...children) { this.children.push(...children); }
  addEventListener(name, callback) { this.events[name] = callback; }
  change(value) {
    this.value = value;
    this.events.change();
  }
}

function mount({saved, blocked = false, wrapped = false} = {}) {
  const panel = new Element('div');
  const room = new Element('dialog');
  let reflows = 0;
  let stored = saved;
  const localStorage = {
    getItem(key) {
      assert.equal(key, storageKey);
      if (blocked) throw new Error('Storage disabled');
      return stored ?? null;
    },
    setItem(key, value) {
      assert.equal(key, storageKey);
      if (blocked) throw new Error('Storage disabled');
      stored = value;
    }
  };
  const window = wrapped ? {
    tenBookReader: {reflow(apply) { reflows++; apply(); }}
  } : {};
  vm.runInNewContext(source, {
    document: {
      getElementById(id) { return {bookReadAppearanceBody:panel, booksRoom:room}[id]; },
      createElement(tag) { return new Element(tag); }
    },
    window, localStorage
  });
  const control = group => panel.children.find(label=>label.children[1].name === 'book-read-' + group).children[1];
  return {panel,room,control,reflows:()=>reflows,stored:()=>stored};
}

const first = mount({
  saved:'{"size":"large","width":"garbage","spacing":[],"theme":"sepia","extra":5}',
  wrapped:true
});
assert.deepEqual(first.room.dataset, {bookReadSize:'large',bookReadWidth:'regular',bookReadSpacing:'regular',bookReadTheme:'sepia'});
assert.equal(first.reflows(),0);
assert.deepEqual(first.panel.children.map(label=>label.children[0].textContent),
  ['Размер текста','Ширина строки','Межстрочный интервал','Цвет страницы']);
assert.deepEqual(first.panel.children.map(label=>label.children[1].children.length),[3,3,3,3]);
first.control('width').change('narrow');
first.control('spacing').change('loose');
first.control('theme').change('invalid');
assert.equal(first.reflows(),2);
assert.deepEqual(JSON.parse(first.stored()),{size:'large',width:'narrow',spacing:'loose',theme:'sepia'});
assert.deepEqual(mount({saved:first.stored()}).room.dataset,first.room.dataset);

const restricted = mount({blocked:true});
restricted.control('theme').change('light');
assert.equal(restricted.room.dataset.bookReadTheme,'light');
assert.equal(restricted.reflows(),0);
const malformed = mount({saved:'{broken json'});
assert.equal(malformed.room.dataset.bookReadTheme,'dark');
console.log('Reader appearance: defaults, labels, allowlist, persistence, anchor reflow and unavailable storage passed');
