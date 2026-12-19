'use strict';

const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

const window={};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../public/book-reader-index.js'),'utf8'),{window});
const {create}=window.tenReaderIndex;
const index=create();
let visits=0;
let offset=0, scale=1, farEdge=25;
const paragraphs=[];
let totalWords=0;
const phrases=[
  'Королева закрыла дверь и прислушалась, но в коридоре уже было тихо.',
  'Мирай чуть улыбнулась и спрятала свёрток между двух толстых старых книг.'
];
assert.equal(index.visible(0,20),null);
assert.equal(index.add(null),false);
assert.equal(index.add({dataset:{}}),false);
for (let i=0;i<1000;i++) {
  const text=phrases[i%phrases.length];
  const height=18+(i%7)*3, gap=i%8;
  const row={top:farEdge,bottom:farEdge+height};
  farEdge=row.bottom+gap;
  totalWords+=text.split(/\s+/).length;
  row.node={textContent:text,dataset:{readAnchor:'part1:'+i}, getBoundingClientRect(){
    visits++;
    return {top:row.top*scale+offset,bottom:row.bottom*scale+offset};
  }};
  paragraphs.push(row);
  assert.equal(index.add(row.node),true);
}
assert.ok(totalWords>=10000 && totalWords<=12000);
assert.equal(index.size,1000);
assert.equal(index.add(paragraphs[0].node),false);
assert.equal(index.get('part1:543'),paragraphs[543].node);
assert.equal(index.get('part1:1000'),null);
assert.equal(visits,0,'registration and direct lookups do not force layout');

let maxVisits=0;
function check(top,bottom) {
  visits=0;
  const found=index.visible(top,bottom);
  const expected=top<bottom && Number.isFinite(top) && Number.isFinite(bottom) &&
    paragraphs.find(row=>row.bottom*scale+offset>top && row.top*scale+offset<bottom);
  assert.equal(found,expected?.node ?? null,`viewport ${top} to ${bottom}`);
  assert.ok(visits<=Math.ceil(Math.log2(index.size+1)),`${visits} geometry reads`);
  maxVisits=Math.max(maxVisits,visits);
}
for (const viewport of [[-900,0],[0,25],[0,26],[25,25],[25,26],[10,Infinity],[NaN,50],[farEdge+1,farEdge+100]]) {
  check(...viewport);
}
for (const row of paragraphs) {
  check(row.top,row.bottom);
  check(row.bottom,row.bottom+0.5);
  check(row.top-0.1,row.top);
}
for (const changed of [{offset:-253.125,scale:0.73},{offset:182.25,scale:1.55}]) {
  ({offset,scale}=changed);
  for (let y=-500;y<farEdge*scale+500;y+=47) check(y,y+23);
}
const other=create();
assert.equal(other.size,0,'chapter and draft have independent indexes');
assert.equal(other.get('part1:0'),null);
console.log(`Reader index: ${totalWords} words, 1000 paragraphs, max ${maxVisits} geometry reads per query`);
