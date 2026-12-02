'use strict';
const $=id=>document.getElementById(id), E=(tag,text,cls)=>{let e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
let user=null, tasks=[], selected=null, registration=false,busy=false,configured=false,refreshSeq=0,polling=false,archiveOffset=0;
const kinds={delivery:'Поставка',service:'Услуги',milestone:'Этап работ',deposit:'Оплата за возврат имущества',conditional:'Внешнее условие'};
const roles={delivery:'Покупатель',service:'Покупатель',milestone:'Покупатель',deposit:'Покупатель',conditional:'Доверенный источник'};
const states={interviewing:'Интервью',queued:'В очереди',running:'Агент работает',ready:'Готов к подтверждению',needs_review:'Нужна ручная проверка',monitoring:'Контроль срока',completed:'Завершено',failed:'Остановлено',cancelled:'Отменено'};
const toolNames={compose_contract:'Создание DSL',verify_contract:'Верификация',critic:'Критика',repair_contract:'Исправление',simulate_contract:'Симуляция',search_knowledge:'Поиск источников',finish:'Итоговый допуск'};
function cents(value) {
 const parts = /^(\d+)(?:[.,](\d{1,2}))?$/.exec(String(value).trim());
 if (!parts) throw Error('Введите сумму в рублях с точностью до копейки.');
 const amount = Number(parts[1]) * 100 + Number((parts[2] || '').padEnd(2, '0'));
 if (!Number.isSafeInteger(amount) || amount <= 0 || amount > 100000000000000) {
  throw Error('Допустимая сумма от одной копейки до 1 трлн рублей.');
 }
 return amount;
}
const rub=n=>new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB'}).format(n/100);
async function api(path,data){const r=await fetch(path,{credentials:'same-origin',...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,...(user&&path.startsWith('/api/account/')?{owner_id:user.id}:{})})})});let d;try{d=await r.json()}catch{throw Error(`Сервер недоступен или перегружен (HTTP ${r.status})`)}if(!r.ok){let e=Error(d.error||'Ошибка запроса');e.status=r.status;throw e}return d}
function msg(t,err=false){$('status').textContent=t;$('status').classList.toggle('error',err)}
function button(text,fn,primary=false){let b=E('button',text,primary?'primary':'quiet');b.type='button';b.onclick=()=>action(fn);return b}
async function action(fn){if(busy)return;busy=true;msg('Выполняется…');try{await fn();msg('')}catch(e){msg(e.message,true)}finally{busy=false}}
function openAuth(){$('authError').textContent='';$('loginDialog').showModal()}
$('account').onclick=()=>user?action(async()=>{await api('/api/account/logout',{});user=null;tasks=[];selected=null;await refreshUser()}):openAuth();$('guestLogin').onclick=openAuth;$('closeAuth').onclick=()=>$('loginDialog').close();$('authSwitch').onclick=()=>{registration=!registration;$('authTitle').textContent=registration?'Регистрация':'Вход';$('authSubmit').textContent=registration?'Создать аккаунт':'Войти';$('authSwitch').textContent=registration?'Уже есть аккаунт':'Создать аккаунт';$('password').autocomplete=registration?'new-password':'current-password'};
$('auth').onsubmit=async e=>{e.preventDefault();$('authSubmit').disabled=true;try{const d=await api('/api/account/'+(registration?'register':'login'),{login:$('login').value,password:$('password').value});user=d.user;$('password').value='';$('loginDialog').close();await refreshUser()}catch(e){$('authError').textContent=e.message}finally{$('authSubmit').disabled=false}};
async function refreshUser(){user=(await api('/api/account/me')).user;$('account').textContent=user?'Выйти · '+user.login:'Войти';$('guest').hidden=!!user;$('work').hidden=!user;if(user){await refresh(true);await refreshWatch(true)}else{$('watchHistory').replaceChildren();$('watchSummary').textContent='';$('sourceToken').value='';if($('sourceDialog').open)$('sourceDialog').close();$('tasks').replaceChildren();$('detail').replaceChildren();$('detail').hidden=true;$('empty').hidden=false}}
function showTerms(host,t){const g=E('div',undefined,'term-grid');for(const [label,value] of [['Сценарий',kinds[t.kind]],['Сумма',rub(t.amount)],['Срок возврата',t.deadline+' дн.'],['Подтверждает',roles[t.kind]],['При успехе','Выплата продавцу'],['При просрочке','Возврат покупателю']]){let v=E('div');v.append(E('small',label),E('strong',value));g.append(v)}host.append(g);if(t.kind==='deposit')host.append(E('p','Это оплата за возврат имущества, не классический возвратный залог.','muted'))}
function jsonBox(host,title,value){let d=E('details');d.append(E('summary',title),E('pre',JSON.stringify(value,null,2)));host.append(d)}
async function refresh(force=false){if(!user)return;let id=user.id,seq=++refreshSeq;let result;try{result=await api($('taskView').value==='archive'?'/api/account/agent-tasks/archive?offset='+archiveOffset:'/api/account/agent-tasks')}catch(e){if(e.status===401&&user&&user.id===id){user=null;tasks=[];selected=null;await refreshUser();return}throw e}if(!user||user.id!==id||seq!==refreshSeq)return;let old=tasks.find(t=>t.id===selected);tasks=result.tasks;$('archiveNext').hidden=$('taskView').value!=='archive'||tasks.length<100;$('archivePrev').hidden=$('taskView').value!=='archive'||archiveOffset===0;if(!tasks.some(t=>t.id===selected))selected=tasks[0]?.id||null;let t=tasks.find(t=>t.id===selected);$('tasks').replaceChildren();for(const a of tasks){let b=E('button',kinds[a.terms?.kind||a.proposal?.kind]||'Новая сделка','task-item'+(a.id===selected?' active':''));b.append(E('small',(a.origin?.kind==='proactive'?'Автоаудит · ':'')+(states[a.status]||a.status)));b.onclick=()=>{selected=a.id;refresh(true).catch(e=>msg(e.message,true))};$('tasks').append(b)}if(force||!old||JSON.stringify(old)!==JSON.stringify(t))render(t)}
function render(t){$('empty').hidden=!!t;$('detail').hidden=!t;if(!t)return;let host=$('detail');host.replaceChildren();let top=E('div',undefined,'row');top.append(E('h3',states[t.status]||t.status),E('span',t.mode==='gigachat'?'GigaChat':'Локальный · без LLM','pill'));host.append(top);if(t.total_failures)host.append(E('p','Ошибок за всё время: '+t.total_failures+' · подряд: '+(t.failures||0),'muted'));if(t.recoveries)host.append(E('p','Восстановлений после сбоя: '+t.recoveries,'muted'));if(t.origin?.kind==='proactive')host.append(E('p','Автоматическая задача мониторинга: '+t.origin.name+'. Исходный сохранённый контракт не изменён.','muted'));
 const send=async(path,data)=>{await api('/api/account/'+path,{id:t.id,...data});await refresh(true)};
 if(t.status==='interviewing'){
 for(const m of t.messages){host.append(E('div',m.user,'bubble user'));for(const q of m.questions)host.append(E('div',q,'bubble'));if(m.proposal)host.append(E('div','Параметры собраны. Проверьте предложение.','bubble'))}
 if(!t.messages.length)host.append(E('div',t.questions.join('\n'),'bubble'));
 {const input=E('textarea');input.placeholder=t.mode==='gigachat'?'Например: 150 000 рублей после поставки, возврат через 7 дней':'Поставка на 150 000 рублей';
 if(t.mode==='offline')host.append(E('p','Локальный разбор по шаблону. Опишите сделку словами «Поставка на 150 000 рублей», затем ответьте на вопрос о сроке. Для других условий доступна форма.','muted'));input.setAttribute('aria-label','Описание или уточнение сделки');host.append(input);let acts=E('div',undefined,'actions');acts.append(button('Отправить',()=>send('interview/message',{revision:t.revision,message:input.value}),true));host.append(acts)}
 let manual=E('details');manual.open=t.mode==='offline'&&!t.messages.length;manual.append(E('summary','Указать параметры вручную'));let kind=E('select');for(const [k,v] of Object.entries(kinds)){let o=E('option',v);o.value=k;kind.append(o)}let amount=E('input');amount.type='number';amount.min='0.01';amount.step='0.01';amount.value=t.proposal?t.proposal.amount/100:150000;let deadline=E('input');deadline.type='number';deadline.min=1;deadline.max=365;deadline.value=t.proposal?.deadline||7;if(t.proposal)kind.value=t.proposal.kind;for(const [name,field] of [['Тип',kind],['Сумма, ₽',amount],['Срок, дни',deadline]]){let l=E('label',name);l.append(field);manual.append(l)}manual.append(button('Сохранить параметры',()=>send('interview/message',{revision:t.revision,terms:{kind:kind.value,amount:cents(amount.value),deadline:Number(deadline.value)}})));host.append(manual);
 if(t.proposal){showTerms(host,t.proposal);let lab=E('details');lab.append(E('summary','Демонстрационная ловушка (не обязательна)'));let trap=E('select');for(const [k,v] of [['','Нет'],['deadlock','Нет возврата'],['unauthorized','Подмена роли'],['double','Повторная выплата']]){let o=E('option',v);o.value=k;trap.append(o)}lab.append(trap);host.append(lab,button('Подтвердить условия и запустить агента',()=>send('interview/confirm',{revision:t.revision,trap:trap.value||null}),true))}
 }else{if(t.terms)showTerms(host,t.terms);if(t.error)host.append(E('p',t.error,'error'));if(t.status==='queued'||t.status==='running')host.append(E('p','Задача выполняется на сервере. Можно закрыть сайт.','muted'));if(t.steps?.length){
 const rejected=t.steps.find(step=>step.tool==='verify_contract' && step.observation?.ok===false);
 const repaired=t.steps.some(step=>step.tool==='repair_contract' && step.observation?.repaired);
 if(rejected){
  const reason=(rejected.observation.errors || []).join(' · ');
  host.append(E('p','Исходный контракт отклонён. '+reason,'bubble'));
  if(repaired)host.append(E('p','Агент исправил правила. '+(t.status==='ready'?'Исправленная версия прошла повторную проверку.':'Результат повторной проверки доступен в журнале.'),'muted'));
 }
 host.append(E('h3','Журнал инструментов'));for(const [i,s] of t.steps.entries())jsonBox(host,`${i+1}. ${toolNames[s.tool]||s.tool} · ${s.elapsed_ms??0} мс`,s.observation)}if(t.llm_review)host.append(E('div','Независимый LLM-критик: '+t.llm_review.decision+'\n'+t.llm_review.notes.join('\n'),'bubble'));if(t.candidate)jsonBox(host,'Контракт DSL',t.candidate);if(t.status==='ready'){host.append(E('p','Контракт допущен. Для демонстрации время сделки ускорено: секунды вместо дней.'));let timer=E('select');for(const sec of [15,60,120,300]){const opt=E('option',sec+' сек.');opt.value=sec;timer.append(opt)}if(t.terms.kind==='conditional')timer.value='120';let label=E('label','Демо-таймер');label.append(timer);host.append(label,button('Запустить виртуальное исполнение',()=>send('agent-tasks/approve',{seconds:Number(timer.value)}),true))}if(t.monitor){let g=E('div',undefined,'term-grid');for(const [k,v] of [['Резерв',t.monitor.balances?.escrow??(t.monitor.state==='locked'?t.terms.amount:0)],['Покупателю',t.monitor.balances?.buyer??0],['Продавцу',t.monitor.balances?.seller??0]]){let item=E('div');item.append(E('small',k),E('strong',rub(v)));g.append(item)}host.append(g,E('p','Состояние: '+({locked:'В резерве',paid:'Выплачено',refunded:'Возврат'}[t.monitor.state]||t.monitor.state)));if(t.monitor.pending_event&&t.status!=='completed')host.append(E('p','Событие принято. Worker обработает его самостоятельно.','muted'));if(t.status==='monitoring'&&!t.monitor.pending_event)host.append(button('Подтвердить событие в песочнице',()=>send('agent-tasks/enqueue-event',{event_id:'confirm-'+t.id}),true));if(t.status==='needs_review'&&t.monitor.state==='locked'){host.append(E('p','Резерв сохранён. После устранения технического сбоя можно повторить проверку и исполнение без изменения условий.','muted'),button('Возобновить проверку резерва',()=>send('agent-tasks/retry-monitor',{}),true))}if(t.monitor.audit_count)host.append(E('p','Фоновые проверки: '+t.monitor.audit_count,'muted'));if(t.status==='monitoring'&&!t.monitor.pending_event&&t.terms.kind==='conditional')host.append(button('Получить ключ внешнего события',async()=>{const r=await api('/api/account/agent-tasks/source-key',{id:t.id});$('sourceToken').value=r.token;$('sourceDialog').showModal()}));if(t.monitor.trace)jsonBox(host,'Журнал исполнения',t.monitor.trace)} }
 if($('taskView').value==='active'&&['completed','failed','cancelled'].includes(t.status)&&t.monitor?.state!=='locked')host.append(button('Перенести в архив',()=>send('agent-tasks/archive',{})));
 if(!t.monitor&&['interviewing','queued','running','ready','needs_review'].includes(t.status)){let actions=E('div',undefined,'actions');actions.append(button('Отменить задачу',()=>send('agent-tasks/cancel',{})));host.append(actions)}
}
$('start').onclick=()=>action(async()=>{let t=await api('/api/account/interview/start',{mode:$('mode').value});$('taskView').value='active';archiveOffset=0;selected=t.id;await refresh(true)});$('reload').onclick=()=>action(()=>refresh(true));$('bench').onclick=()=>action(async()=>{const r=await api('/api/benchmark',{});let h=$('benchResult');h.replaceChildren(E('h3',r.correct+' / '+r.total+' верных вердиктов'),E('p',r.property_passed+' / '+r.property_checks+' проверок свойств прошли. Контракты без выхода отклонены: '+r.deadlocks_rejected+' / '+r.deadlocks+'.'),E('p','Синтетический набор. Результат работы верификатора.','muted'));jsonBox(h,'Результаты по сделкам',r.rows)});
function applyHomeTheme(dark) {
 document.body.classList.toggle('dark',dark);
 $('theme').setAttribute('aria-pressed',String(dark));
}
try {
 const saved=localStorage.getItem('rg-theme-v10') || localStorage.getItem('rg-site24-theme');
 applyHomeTheme(saved==='dark');
 if(saved && !localStorage.getItem('rg-theme-v10')) localStorage.setItem('rg-theme-v10',saved);
} catch { applyHomeTheme(false); }
$('theme').onclick=()=>{
 const dark=!document.body.classList.contains('dark');
 applyHomeTheme(dark);
 try {localStorage.setItem('rg-theme-v10',dark?'dark':'light')} catch {}
};
window.addEventListener('storage',e=>{if(e.key==='rg-theme-v10')applyHomeTheme(e.newValue==='dark')});

(async()=>{try{let status=await api('/api/status');configured=status.configured;
 if(status.database==='demo-sqlite')$('demoNotice').hidden=false;
 for(const select of [$('mode'),$('watchMode')])select.querySelector('[value="gigachat"]').disabled=!configured;
 $('apiStatus').textContent=configured?'GigaChat настроен · не проверен':'Локальный режим · GigaChat не настроен';$('mode').value=configured?'gigachat':'offline';await refreshUser()}catch(e){msg(e.message,true)}})();setInterval(async()=>{if(busy||!user||polling||document.hidden)return;polling=true;try{await refresh()}catch(e){if(!busy)msg(e.message,true)}finally{polling=false}},2500);

async function workerHealth(){try{const r=await fetch('/api/health',{cache:'no-store'});const d=await r.json();$('workerStatus').textContent=d.worker==='active'?'Worker: '+d.active_workers+' активных':'Worker: нет свежего сигнала';}catch{$('workerStatus').textContent='Worker: недоступен'}}
workerHealth();setInterval(workerHealth,15000);

let watchSeq=0;
async function refreshWatch(force=false){if(!user)return;const uid=user.id,seq=++watchSeq;const d=await api('/api/account/watch');if(!user||user.id!==uid||seq!==watchSeq)return;if(force){$('watchEnabled').checked=d.enabled;$('watchMode').value=d.mode}$('watchBadge').textContent=d.enabled?'Включён':'Выключен';$('watchSummary').textContent='Проверено записей (включая повторные обходы): '+d.scanned+(d.last_scan?' · последний обход '+new Date(d.last_scan*1000).toLocaleTimeString():'');let h=$('watchHistory');h.replaceChildren();if(d.history.length)h.append(E('h3','История мониторинга'));for(const r of d.history){let row=E('div',undefined,'row');row.append(E('small',({safe:'Допустим',invalid:'Требуется ручная проверка',queued:'Создан автоаудит',queued_ai:'Создан AI-аудит'}[r.outcome]||r.outcome)+' · '+r.deal_id));if(r.task_id)row.append(button('Открыть задачу',async()=>{$('taskView').value='active';archiveOffset=0;selected=r.task_id;await refresh(true)}));h.append(row)}}
$('watchSave').onclick=()=>action(async()=>{await api('/api/account/watch/settings',{enabled:$('watchEnabled').checked,mode:$('watchMode').value});await refreshWatch(true)});
$('watchExample').onclick=()=>{$('watchDraft').value=JSON.stringify({version:1,kind:'delivery',amount:15000000,deadline:7,initial:'locked',rules:[{source:'locked',event:'delivery_confirmed',actor:'buyer',window:'before',target:'paid',recipient:'seller'}]},null,2);$('watchName').value='Учебная поставка без возврата'};
$('watchImport').onclick=()=>action(async()=>{let c;try{c=JSON.parse($('watchDraft').value)}catch{throw Error('Некорректный JSON')};await api('/api/account/watch/import',{name:$('watchName').value,contract:c});$('watchDraft').value='';await refreshWatch(true)});
$('closeSource').onclick=()=>$('sourceDialog').close();$('sourceDialog').addEventListener('close',()=>$('sourceToken').value='');
setInterval(()=>{if(user&&!busy&&!document.hidden)refreshWatch().catch(()=>{})},8000);

$('taskView').onchange=()=>{archiveOffset=0;selected=null;refresh(true).catch(e=>msg(e.message,true))};
$('archiveNext').onclick=()=>{archiveOffset+=100;selected=null;refresh(true).catch(e=>msg(e.message,true))};
$('archivePrev').onclick=()=>{archiveOffset=Math.max(0,archiveOffset-100);selected=null;refresh(true).catch(e=>msg(e.message,true))};

// Native modal catalog; local search never transmits the query.
const catalog=$('catalog');
function openCatalog(focusSearch=false){$('catalogSearch').value='';filterCatalog();catalog.showModal();if(focusSearch)$('catalogSearch').focus();}
function filterCatalog(){const q=$('catalogSearch').value.trim().toLocaleLowerCase('ru');let count=0;for(const link of catalog.querySelectorAll('.rg-menu-grid a')){link.hidden=!link.textContent.toLocaleLowerCase('ru').includes(q);if(!link.hidden)count++;}$('catalogEmpty').hidden=count>0;}
$('catalogOpen').onclick=()=>openCatalog();$('catalogFind').onclick=()=>openCatalog(true);$('catalogClose').onclick=()=>catalog.close();$('catalogSearch').oninput=filterCatalog;catalog.addEventListener('click',e=>{if(e.target.closest('a'))catalog.close()});
