// Compatibility entry point for Quality CI. The voice feature was removed.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../frontend/site.js'),'utf8');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
assert.doesNotMatch(html,/id="(?:quickVoice|quickMic|startVoice)"/);
assert.doesNotMatch(src,/getUserMedia|speechSynthesis|\/api\/account\/speech/);
class Elem{
 constructor(tag,text,cls){this.tag=tag;this.textContent=text;this.className=cls;this.dataset={};this.children=[]}
 append(...nodes){this.children.push(...nodes)}
}
const context={E:(...args)=>new Elem(...args)};
vm.createContext(context);
const start=src.indexOf('function renderProgress('),end=src.indexOf('function render(t)',start);
assert.ok(start>=0&&end>start);
vm.runInContext(src.slice(start,end),context);
function states(task){
 const host=new Elem('div');context.host=host;context.task=task;
 vm.runInContext('renderProgress(host,task)',context);
 return host.children[0]?.children[1].children.map(x=>x.dataset.state)||[];
}
const terms={kind:'delivery',amount:4500000,deadline:7};
assert.deepEqual(states({status:'interviewing',terms}),[]);
assert.deepEqual(states({status:'queued',terms}),['done','pending','pending','pending','pending']);
assert.deepEqual(states({status:'running',terms,candidate:{},verified:false}),['done','done','review','pending','pending']);
assert.deepEqual(states({status:'needs_review',terms,candidate:{},verified:true,critic:true,require_llm_review:true,llm_review:{decision:'review'}}),['done','done','done','review','pending']);
assert.deepEqual(states({status:'ready',terms,candidate:{},verified:true,critic:true,simulated:true}),['done','done','done','done','done']);
console.log('PASS: no voice controls; audit progress follows real task state');
