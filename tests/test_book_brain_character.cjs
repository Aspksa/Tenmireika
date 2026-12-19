'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname,'../public/book-brain.js'),'utf8');
class Element {
  constructor(tag) {
    this.tag=tag; this.children=[]; this.attrs={}; this.open=false; this.hidden=false;
    this.classList={add(){}}; this.clientWidth=320;
  }
  append(...els) { this.children.push(...els); }
  replaceChildren(...els) { this.children=els; }
  setAttribute(name,value) { this.attrs[name]=value; }
  querySelector() { return null; }
  addEventListener() {}
  focus() {}
}
const anchor=new Element('details'), body=new Element('div');
const document={
  createElement: tag=>new Element(tag), createElementNS: (_,tag)=>new Element(tag),
  getElementById: id=>({bookBrain:anchor,bookBrainBody:body})[id],
};
const window={};
vm.runInNewContext(source,{window,document,requestAnimationFrame:fn=>fn()});
const brain=window.tenBookBrain;
const calls=[];
function setBook(id,reply) {
  brain.update({id,revision:1,form:()=>({prompt:'Канон'}),api(action,args){
    calls.push({action,...args});
    return reply(args);
  }});
}
const find=(node,match)=>match(node) ? node : node.children.map(child=>find(child,match)).find(Boolean);
const selected=()=>find(body,node=>node.tag==='g' && node.attrs['aria-pressed']==='true')?.attrs['aria-label'];
const status=()=>find(body,node=>node.attrs.role==='status')?.textContent;
const tick=()=>new Promise(resolve=>setImmediate(resolve));

const person={id:'a',label:'Алёна  Севера',kind:'character'};
const other={id:'b',label:'Мирай',kind:'character'};
const edge={from:'a',to:'x',confirmed:true,partId:4,chapter:2,quote:'Source.'};
const full={nodes:[other,person],edges:[edge]};
(async ()=>{
  assert.equal(brain.openCharacter('Мирай'),false);
  setBook('first',args=>args.full ? full : {nodes:[person],edges:[{...edge,confirmed:false}]});
  assert.equal(anchor.open,false);
  assert.equal(brain.openCharacter('  АЛЕНА\t СЕВЕРА '),true);
  await tick();
  assert.equal(anchor.open,true);
  assert.equal(selected(),'Алёна  Севера');
  assert.deepEqual(calls.splice(0).map(call=>[call.action,call.full,('cloud' in call)]),
    [['bookGraph',false,false],['bookGraph',true,false]]);

  setBook('ambiguous',()=>({nodes:[other,person,{...person,id:'z',label:'АЛЕНА СЕВЕРА'}],
    edges:[edge,{...edge,from:'z'}]}));
  brain.openCharacter('Алёна Севера');
  await tick();
  assert.match(status(),/несколько героев/);
  assert.equal(selected(),undefined,'ambiguous result must not pick a hero');
  assert.equal(calls.splice(0).length,1);

  setBook('empty',()=>({nodes:[person],edges:[],hypotheses:[edge]}));
  brain.openCharacter('Алёна Севера');
  await tick();
  assert.match(status(),/Не нашла подтверждённых/);
  assert.deepEqual(calls.splice(0).map(c=>c.full),[false,true]);

  let release;
  setBook('old',()=>new Promise(resolve=>{ release=resolve; }));
  brain.openCharacter('Мирай');
  setBook('new',()=>full);
  brain.openCharacter('Алёна Севера');
  release({nodes:[other],edges:[{...edge,from:other.id}]});
  await tick();
  assert.equal(selected(),'Алёна  Севера');
  assert.deepEqual(calls.splice(0).map(c=>[c.id,c.full]),[['old',false],['new',false]]);

  let sameRelease;
  setBook('queued',()=>new Promise(resolve=>{ sameRelease=resolve; }));
  brain.openCharacter('Мирай');
  brain.openCharacter('Алёна Севера');
  sameRelease(full);
  await tick();
  assert.equal(selected(),'Алёна  Севера');
  assert.deepEqual(calls.map(c=>[c.id,c.full]),[['queued',false]]);
  console.log('Brain character: exact evidence, ambiguity, full fallback, newer request and book switch passed.');
})().catch(err=>{ console.error(err); process.exitCode=1; });
