let lastAudit=null,labRevision=0,labAiConfigured=null;
fetch('/api/status',{cache:'no-store'}).then(r=>r.ok?r.json():null).then(s=>{if(s)labAiConfigured=!!s.configured}).catch(()=>{});
function showGenerateNotice(text,ok){
 const box=$('generateNotice');
 if(box){box.textContent=text;box.className='notice '+(ok?'good':'bad');box.hidden=false}
 message('message',text,ok);
}
$('dsl').addEventListener('input',()=>{
 labRevision++;lastAudit=null;
 if($('auditStatus')){$('auditStatus').textContent='Повторите аудит изменённого контракта.';$('auditStatus').className='notice';}
 $('proof').textContent='Повторите аудит изменённого контракта.';
 $('traces').replaceChildren();
 $('fingerprint').textContent='SHA-256: —';
 $('modelresult').textContent='Повторите исследование графа.';
 $('experimentResult').textContent='Повторите проверку изменённого контракта.';
});
function labSnapshot(){return {raw:$('dsl').value,revision:labRevision}}
function labCurrent(s){return s.raw===$('dsl').value&&s.revision===labRevision}
function parsed(){
 const raw=$('dsl').value.trim();
 if(!raw)throw Error('Сначала соберите контракт в конструкторе.');
 try{return JSON.parse(raw)}catch{throw Error('Некорректный JSON DSL — проверьте синтаксис в конструкторе.')}
}
$('generate').onclick=async()=>{
 if(labAiConfigured===false){
  showGenerateNotice('GigaChat не подключён в локальном режиме. Нажмите «Разобрать без AI» рядом, чтобы заполнить поля автоматически.',false);
  return;
 }
 const b=$('generate');b.disabled=true;
 try{
  const fields=['intent','kind','amount','deadline','trap','dsl'],snapshot=fields.map(k=>$(k).value);
  const r=await api('generate',{intent:snapshot[0]});
  if(fields.some((k,i)=>$(k).value!==snapshot[i])){showGenerateNotice('Параметры изменились. Повторите запрос AI.',false);return}
  if(r.questions){showGenerateNotice(r.questions.join(' • '),false);return}
  const c=r.proposal;$('kind').value=c.kind;$('amount').value=c.amount/100;$('deadline').value=c.deadline;$('trap').value='';showGenerateNotice('AI предложил параметры. Сверьте их и нажмите «Собрать и проверить».',true)
 }catch(e){showGenerateNotice(e.message,false)}
 finally{b.disabled=false}
};
function node(tag,t,cls){const d=document.createElement(tag);d.textContent=t;if(cls)d.className=cls;return d}
function renderAudit(r){
 lastAudit=r;
 const badTrace=r.traces?.find(t=>!['paid','refunded'].includes(t.final))||r.traces?.[0];
 const badStep=badTrace?.steps?.[0];
 if($('auditStatus')){
  if(r.verdict.ok){
   message('auditStatus','Аудит пройден: нарушений не найдено.',true);
  }else{
   const rule=r.verdict.errors?.[0]||r.checks.find(c=>!c.ok)?.name||'Контракт отклонён';
   const ex=badStep?` · Пример (${badTrace.name}): день ${badStep.day??0}, ${badStep.actor||'—'} / ${badStep.event||'—'} → ${badStep.to||'—'}`:'';
   message('auditStatus','Нарушение: '+rule+ex,false);
  }
 }
 $('proof').replaceChildren();
 const orderedChecks=[...r.checks].sort((a,b)=>Number(a.ok)-Number(b.ok));
 for(const c of orderedChecks){const d=node('div',(c.ok?'✓ ':'× ')+c.name);d.append(node('p',c.detail));$('proof').append(d)}
 $('traces').replaceChildren();
 for(const e of r.verdict.errors)$('traces').append(node('div',e,'notice bad'));
 for(const t of r.traces){const d=node('div','','trace');d.append(node('b',t.name+' → '+t.final));for(const s of t.steps)d.append(node('div',`День ${s.day??0} · ${s.actor||'—'} / ${s.event||'—'} · ${s.from||'—'} → ${s.to||'—'}`));$('traces').append(d)}
 $('fingerprint').textContent='SHA-256: '+r.fingerprint;
}
$('audit').onclick=async()=>{try{const snapshot=labSnapshot(),r=await api('audit',{contract:parsed()});if(labCurrent(snapshot))renderAudit(r)}catch(e){if($('auditStatus'))message('auditStatus',e.message,false);$('traces').textContent=e.message}};
$('repair').onclick=async()=>{try{const snapshot=labSnapshot(),r=await api('repair',{contract:parsed()});if(!labCurrent(snapshot))return;if(!await window.rgConfirm('Заменить черновик?', 'Заменить', r.warning)||!labCurrent(snapshot))return;contract=null;$('dsl').value=JSON.stringify(r.contract,null,2);$('dsl').dispatchEvent(new Event('input'));$('verdict').textContent='Черновик исправлен — повторите проверку';renderAudit(r.after)}catch(e){if($('auditStatus'))message('auditStatus',e.message,false);$('traces').textContent=e.message}};
$('export').onclick=async()=>{try{const snapshot=labSnapshot(),c=parsed(),r=await api('audit',{contract:c});if(!labCurrent(snapshot))return;const url=URL.createObjectURL(new Blob([JSON.stringify({contract:c,audit:r},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='rubleguard-audit.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){$('traces').textContent=e.message}};
