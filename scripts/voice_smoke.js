// Browser API mocks: tests lifecycle, not acoustic accuracy or physical permissions.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync(require('node:path').join(__dirname,'../frontend/site.js'),'utf8');
const block=src.slice(src.indexOf('const VOICE_SECONDS=60'),src.indexOf('function followup'));
const tick=()=>new Promise(r=>setImmediate(r));
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}
class Elem{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.isConnected=true;this.value='';this.maxLength=2000}
 append(...nodes){for(const node of nodes){this.children=this.children.filter(x=>x!==node);this.children.push(node)}}
 querySelector(tag){return this.children.find(x=>x.tag===tag)}
 setAttribute(){}
 closest(){return null}
 focus(){}
}
(async()=>{
 const host=new Elem('div'),input=new Elem('textarea'),track={stopped:false,stop(){this.stopped=true}};
 const permission=deferred(),response=deferred();let processor,spoken=[],timerId=0;const timers=new Map();
 class Audio{
  constructor(){this.sampleRate=16000;this.state='running';this.destination={}}
  resume(){return Promise.resolve()}
  close(){this.state='closed';return Promise.resolve()}
  createMediaStreamSource(){return {connect(){},disconnect(){}}}
  createScriptProcessor(){processor={connect(){},disconnect(){}};return processor}
  createGain(){return {gain:{value:1},connect(){},disconnect(){}}}
 }
 const synth={getVoices:()=>[{lang:'ru-RU',localService:true}],resume(){},speak(u){spoken.push(u)},cancel(){}};
 const context={window:{isSecureContext:true,AudioContext:Audio,speechSynthesis:synth,SpeechSynthesisUtterance:class {},addEventListener(){}},navigator:{mediaDevices:{getUserMedia:()=>permission.promise}},user:{id:'u'},busy:false,E:(tag,text)=>new Elem(tag,text),$:id=>id==='quickVoice'?host:input,fetch:()=>response.promise,AbortController,btoa:s=>Buffer.from(s,'binary').toString('base64'),Float32Array,Uint8Array,DataView,setTimeout:f=>{timers.set(++timerId,f);return timerId},clearTimeout:id=>timers.delete(id),SpeechSynthesisUtterance:class {constructor(text){this.text=text}}};
 vm.createContext(context);vm.runInContext(block,context);
 const mic=host.querySelector('button'),cancel=host.children[1];
 const pending=mic.onclick();assert.equal(mic.disabled,true);assert.equal(cancel.hidden,false);assert.equal(vm.runInContext('voiceBusy()',context),true);
 permission.resolve({getTracks:()=>[track]});await pending;assert.match(mic.textContent,/Завершить/);assert.equal(mic.disabled,false);
 assert.equal(vm.runInContext('voiceBusy()',context),true);
 for(let i=0;i<80;i++)processor.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(8000).fill(.2)}});
 assert.equal(vm.runInContext('voiceBusy()',context),true);assert.match(host.children[2].textContent,/40 \/ 60/);
 await mic.onclick();assert.equal(track.stopped,true);assert.equal(vm.runInContext('voiceBusy()',context),true);
 response.resolve({ok:true,json:async()=>({text:'четырнадцать тысяч рублей'})});await tick();await tick();
 assert.equal(input.value,'четырнадцать тысяч рублей');assert.equal(vm.runInContext('voiceBusy()',context),false);assert.equal(mic.disabled,false);
 const tts=new Elem('div');context.tts=tts;vm.runInContext("voiceOutput(tts,()=>('Русский ответ. '.repeat(60)))",context);
 const [play,stop]=tts.children[0].children;play.onclick();assert.equal(vm.runInContext('voiceBusy()',context),true);assert.ok(spoken[0].text.length<=220);
 for(let i=0;i<spoken.length;i++){spoken[i].onend()}
 assert.ok(spoken.length>1);assert.equal(vm.runInContext('voiceBusy()',context),false);assert.equal(play.disabled,false);
 play.onclick();stop.onclick();assert.equal(vm.runInContext('voiceBusy()',context),false);
 const delayed=deferred();context.navigator.mediaDevices.getUserMedia=()=>delayed.promise;
 const waiting=mic.onclick();cancel.onclick();track.stopped=false;delayed.resolve({getTracks:()=>[track]});await waiting;assert.equal(track.stopped,true);assert.equal(vm.runInContext('voiceBusy()',context),false);
 assert.match(src,/async function refresh\(force=false\)\{if\(!user\|\|voiceBusy\(\)\)return/);
 assert.match(src,/seq!==refreshSeq\|\|voiceBusy\(\)/);
 console.log('PASS: permission pending, capture, transcription, late permission cancellation, chunked playback, refresh guards (mock browser APIs)');
})().catch(e=>{console.error(e);process.exitCode=1});

// Preserve audit progress regression checks alongside restored voice tests.
{
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../frontend/site.js'),'utf8');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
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
console.log('PASS: audit progress follows real task state');

}
