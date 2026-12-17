const views={workspace:['builder','editor'],sim:['sim'],auditpanel:['auditpanel'],quality:['quality'],deals:['deals']};
const labNav = $('labNav');
const labNavMore = $('labNavMore');
const compactLabNav = matchMedia('(max-width: 760px)');
let labNavDirection = 1;

function updateLabNavControl() {
  if (!compactLabNav.matches) return;
  const maxScroll = labNav.scrollWidth - labNav.clientWidth;
  const hasPrevious = labNav.scrollLeft > 1;
  const hasNext = labNav.scrollLeft < maxScroll - 1;
  labNavMore.disabled = !hasPrevious && !hasNext;
  labNav.toggleAttribute('data-scroll-start', hasPrevious);
  labNav.toggleAttribute('data-scroll-end', hasNext);
  if (!hasPrevious) labNavDirection = 1;
  else if (!hasNext) labNavDirection = -1;
  labNavMore.toggleAttribute('data-backward', labNavDirection < 0);
}

function revealActiveTab() {
  const tab = labNav.querySelector('a.active');
  if (!tab || !compactLabNav.matches) return;
  const frame = labNav.getBoundingClientRect();
  const link = tab.getBoundingClientRect();
  const left = frame.left + 6, right = frame.right - 6;
  if (link.left < left) labNav.scrollLeft += link.left - left;
  else if (link.right > right) labNav.scrollLeft += link.right - right;
  updateLabNavControl();
}

labNav.addEventListener('scroll', updateLabNavControl, {passive:true});
labNavMore.addEventListener('click', () => {
  labNav.scrollBy({
    left: labNavDirection * Math.floor(labNav.clientWidth * .85),
    behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
  });
});
window.addEventListener('rg:preferences', revealActiveTab);

function route() {
  const hash = location.hash.slice(1);
  const key = Object.hasOwn(views,hash) ? hash : 'workspace';
  for (const ids of Object.values(views)) {
    for (const id of ids) $(id).hidden = !views[key].includes(id);
  }
  document.querySelectorAll('aside.nav a[data-view]').forEach(a => {
    a.classList.toggle('active',a.dataset.view === key);
  });
  document.querySelector('.steps').hidden = key !== 'workspace';
  document.querySelector('.layout').classList.toggle('single',key !== 'workspace');
  window.scrollTo({top:0,behavior:'instant'});
  requestAnimationFrame(() => {
    revealActiveTab();
    window.scrollTo({top:0,behavior:'instant'});
  });
}
window.addEventListener('resize',revealActiveTab);
window.addEventListener('hashchange',route);window.addEventListener('load',()=>{if(location.hash)window.scrollTo({top:0,behavior:'instant'})});route();document.querySelectorAll('[data-example]').forEach(b=>b.onclick=()=>{$('intent').value=b.dataset.example;$('intent').dispatchEvent(new Event('input'));$('suggest').click()});
$('modelcheck').onclick=async()=>{try{const snapshot=labSnapshot(),r=await api('modelcheck',{contract:parsed()});if(labCurrent(snapshot))$('modelresult').textContent=JSON.stringify(r,null,2)}catch(e){$('modelresult').textContent=e.message}};
$('experiment').onclick=async()=>{const b=$('experiment');b.disabled=true;$('experimentResult').textContent='Выполняется критика и исправление…';try{const snapshot=labSnapshot(),r=await api('experiment',{contract:parsed()});if(!labCurrent(snapshot))return;$('experimentResult').textContent=JSON.stringify(r,null,2);if(r.accepted&&await window.rgConfirm('Применить проверенный вариант?', 'Применить','Сверьте условия сделки.')&&labCurrent(snapshot)){$('dsl').value=JSON.stringify(r.candidate,null,2);$('dsl').dispatchEvent(new Event('input'));location.hash='workspace'}}catch(e){$('experimentResult').textContent=e.message}finally{b.disabled=false;syncLabControls()}};
const viewLabels={deals:['Мои сделки','Сохраняйте, находите и повторно проверяйте контракты.'],workspace:['Конструктор сделок','Задайте условия, сформируйте контракт и проверьте его.'],sim:['Симулятор платежей','Проверяйте движение виртуальных средств и исключительные события.'],auditpanel:['Центр безопасности','Анализируйте свойства контракта и контрпримеры.'],quality:['Лаборатория качества','Измеряйте точность проверок и исследуйте AI-критику.']};
function viewHeading(){const key=location.hash.slice(1);const view=Object.hasOwn(viewLabels,key)?key:'workspace';
 const prev=$('workspace').dataset.view;
 $('workspace').dataset.view=view;
 if(prev&&prev!==view&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
  for(const el of [$('viewTitle'),$('viewSubtitle')]){
   el.getAnimations().forEach(a=>a.cancel());
   el.animate([{opacity:.48,translate:'0 4px'},{opacity:1,translate:'0 0'}],{duration:190,easing:'ease-out'});
  }
 }
 const v=viewLabels[view];$('viewTitle').textContent=v[0];$('viewSubtitle').textContent=v[1];document.querySelectorAll('aside.nav a[data-view]').forEach(a=>{if(a.classList.contains('active'))a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')})}window.addEventListener('hashchange',viewHeading);viewHeading();
const draftFields=['intent','kind','amount','deadline','trap','dsl'];const draftKey='rg-draft-v4';function draftNotice(t){$('draftStatus').textContent=t}function invalidate(){ $('dsl').dispatchEvent(new Event('input')); $('verdict').className='notice'; for(const k of ['escrow','buyer','seller'])$(k).textContent='—';$('log').textContent='Повторите проверку контракта.';lastAudit=null;$('proof').textContent='Создайте контракт для получения отчёта.';$('traces').replaceChildren();$('fingerprint').textContent='SHA-256: —';$('modelresult').textContent='Запустите исследование достижимости.';$('experimentResult').textContent='Сравнение исходного и исправленного контракта.';}
$('saveDraft').onclick=()=>{try{const data=Object.fromEntries(draftFields.map(k=>[k,$(k).value]));localStorage.setItem(draftKey,JSON.stringify(data));draftNotice('Черновик сохранён в этом браузере.')}catch(e){draftNotice('Не удалось сохранить черновик.')}};
$('loadDraft').onclick=()=>{try{const raw=localStorage.getItem(draftKey);if(!raw){draftNotice('Сохранённого черновика пока нет.');return}const data=JSON.parse(raw);for(const k of draftFields)if(typeof data[k]==='string')$(k).value=data[k];invalidate();location.hash='workspace';draftNotice('Черновик восстановлен. Требуется повторная верификация.')}catch(e){draftNotice('Не удалось открыть черновик.')}};
$('newDraft').onclick=async()=>{if(!await window.rgConfirm('Очистить текущий черновик?', 'Очистить', 'Сохранённая копия останется.'))return;$('intent').value='';$('dsl').value='';$('kind').value='delivery';$('amount').value=15000;$('deadline').value=7;$('trap').value='';invalidate();location.hash='workspace';draftNotice('Новая сделка.');};
$('formatDsl').onclick=()=>{try{$('dsl').value=JSON.stringify(parsed(),null,2);invalidate();draftNotice('JSON отформатирован. Повторите проверку.')}catch(e){draftNotice('Некорректный JSON.')}};
$('downloadDsl').onclick=()=>{try{const blob=new Blob([JSON.stringify(parsed(),null,2)],{type:'application/json'});const u=URL.createObjectURL(blob);const a=document.createElement('a');a.href=u;a.download='rubleguard-contract.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}catch(e){draftNotice('Нет корректного JSON для экспорта.')}};
$('goSim').onclick=()=>{if(!contract){draftNotice('Сначала верифицируйте контракт.');return}location.hash='sim'};
function updateHeader(){const key=location.hash.slice(1)||'workspace';$('headerView').textContent=({workspace:'Конструктор',sim:'Симулятор',auditpanel:'Безопасность',quality:'Метрики',deals:'Мои сделки'})[key]||'Конструктор'}window.addEventListener('hashchange',updateHeader);updateHeader();
function polishView(){const isWorkspace=!location.hash||location.hash==='#workspace';document.querySelector('.viewtools').hidden=!isWorkspace;document.querySelector('.draft-status').hidden=!isWorkspace;document.querySelector('.overview').hidden=!isWorkspace;}
window.addEventListener('hashchange',polishView);polishView();

const viewtoolsMenu = document.querySelector('.viewtools-menu');
const viewtoolsToggle = viewtoolsMenu.querySelector('summary');
function closeViewtools(restoreFocus = false) {
  if (!viewtoolsMenu.open) return;
  viewtoolsMenu.open = false;
  if (restoreFocus) viewtoolsToggle.focus();
}
viewtoolsMenu.addEventListener('click', event => {
  if (event.target.closest('.viewtools-dropdown button')) closeViewtools(true);
}, {capture:true});
viewtoolsMenu.addEventListener('keydown', event => {
  if (event.key !== 'Escape' || !viewtoolsMenu.open) return;
  event.preventDefault();
  event.stopPropagation();
  closeViewtools(true);
});
document.addEventListener('click', event => {
  if (!viewtoolsMenu.contains(event.target)) closeViewtools();
});
document.addEventListener('focusin', event => {
  if (!viewtoolsMenu.contains(event.target)) closeViewtools();
});
window.addEventListener('hashchange', () => closeViewtools());
function updateAmount(){const n=Number($('amount').value);$('dealSummary').textContent=Number.isFinite(n)&&n>0?n.toLocaleString('ru-RU')+' ₽':'—';}
const themeObserver=new MutationObserver(()=>{$('theme').textContent=document.body.classList.contains('light')?'Тёмная тема':'Светлая тема'});themeObserver.observe(document.body,{attributes:true,attributeFilter:['class']});$('theme').textContent=document.body.classList.contains('light')?'Тёмная тема':'Светлая тема';

function setContractTab(raw){$('readableContract').hidden=raw;$('rawRegion').hidden=!raw;$('readTab').setAttribute('aria-pressed',String(!raw));$('rawTab').setAttribute('aria-pressed',String(raw));}
$('readTab').onclick=()=>setContractTab(false);$('rawTab').onclick=()=>setContractTab(true);$('reviewSim').onclick=()=>$('goSim').click();
const readKinds={delivery:['Поставка товара','После подтверждения получения товара'],service:['Приёмка услуги','После подтверждения приёмки услуги'],milestone:['Этап работ','После приёмки этапа работ'],deposit:['Возврат имущества','После подтверждения возврата имущества'],conditional:['Внешнее условие','После подтверждения внешнего условия'],escrow_delivery:['Эскроу-поставка (v2)','После подтверждения получения товара'],milestone_service:['Поэтапная услуга (v2)','После приёмки этапа работ'],rental_deposit:['Аренда с залогом (v2)','После подтверждения возврата имущества'],crowdfund_refund:['Коллективный сбор (v2)','После достижения цели до дедлайна'],conditional_recurring:['Регулярные списания (v2)','После подтверждения шага оракулом']};
function refreshReadable(){let c=null;const raw=$('dsl').value.trim();try{if(raw)c=parsed()}catch(e){};if(!c||typeof c!=='object'||Array.isArray(c)||!Object.hasOwn(readKinds,c.kind)||!Number.isSafeInteger(c.amount)||c.amount<=0||!Number.isInteger(c.deadline)||c.deadline<1||c.deadline>365||!Array.isArray(c.rules))c=null;const fallback=!raw;const kind=c&&c.kind||$('kind').value;const k=readKinds[kind]||['Неизвестный тип','Проверьте правила в JSON'];const n=c?c.amount/100:Number($('amount').value);const day=c?c.deadline:Number($('deadline').value);$('readAmount').textContent=Number.isFinite(n)&&n>0?n.toLocaleString('ru-RU')+' ₽':'—';$('readType').textContent=k[0];$('readStatus').textContent=fallback?'Параметры черновика':c?'Сформированный DSL':'Ошибка формата';$('readCondition').textContent=c?'Правила выплаты — во вкладке JSON DSL.':fallback?k[1]:'Исправьте JSON';$('readDeadline').textContent=c?'Срок в DSL: '+day+' дн. Проверьте наличие правила возврата.':fallback&&day>0?'Возврат через '+day+' дн.':'—';const vs=$('overviewCheck').dataset.verdict;$('readCheck').textContent=vs==='ok'?'Контракт прошёл проверку. Можно открыть симулятор.':vs==='bad'?'Контракт отклонён. Изучите результат проверки.':'Сначала сформируйте контракт, затем запустите проверку.';$('readNote').textContent=fallback?'Предварительный обзор введённых параметров, а не сформированный DSL.':c?'Обзор суммы и срока. Точные правила находятся во вкладке JSON DSL.':'Проверьте синтаксис JSON.';$('reviewSim').disabled=!contract;$('check').disabled=!raw;}

function syncLabControls(){
 const raw=$('dsl').value.trim();
 let hasValidDsl=false;
 if(raw){
  try{const c=JSON.parse(raw);hasValidDsl=!!c&&typeof c==='object'&&!Array.isArray(c)}catch{}
 }
 for(const id of ['audit','repair','export','modelcheck','experiment','l17current']){
  const btn=$(id);
  if(!btn)continue;
  btn.disabled=!hasValidDsl;
  if(!hasValidDsl)btn.title='Сначала соберите контракт в конструкторе';
  else btn.removeAttribute('title');
 }
 for(const id of ['accept','openDispute','arbiterRelease','arbiterRefund','timeout','attack','reset','day','saveSimulation','downloadSession']){
  const btn=$(id);
  if(!btn)continue;
  btn.disabled=!contract;
  if(!contract)btn.title='Сначала проверьте контракт в конструкторе';
  else btn.removeAttribute('title');
 }
 if(typeof syncArbiterButtons==='function')syncArbiterButtons();
 const bar=$('simContractBar');
 if(bar){
  if(contract){
   const kLabel=readKinds[contract.kind]?.[0]||contract.kind;
   bar.textContent=`Активный контракт: ${kLabel} · ${money(contract.amount)} · срок возврата ${contract.deadline} дн.`;
   bar.hidden=false;
  }else{
   bar.textContent='';
   bar.hidden=true;
  }
 }
}
window.syncLabControls=syncLabControls;

function syncLabState(eventName,payload){
 if(eventName==='message'&&payload?.id==='verdict'){
  $('overviewCheck').dataset.verdict=payload.ok?'ok':'bad';
  $('overviewCheck').textContent=payload.ok?'Допущен':'Отклонён';
  $('overviewState').textContent=payload.ok?'Верифицирован':'Черновик';
 }else if(eventName==='dsl'||eventName==='compile'){
  $('overviewCheck').dataset.verdict='none';
  $('overviewCheck').textContent='Не начата';
  $('overviewState').textContent='Черновик';
 }else if(!$('overviewCheck').dataset.verdict){
  $('overviewCheck').dataset.verdict='none';
 }
 const rail=$('simRail');
 rail.dataset.state=contract?state:'draft';
 $('simFinal').textContent=contract&&state==='paid'?'Выплата':contract&&state==='refunded'?'Возврат':contract&&state==='cancelled'?'Отменён':contract&&state==='partial'?'Частичная выплата':contract&&state==='disputed'?'Спор открыт':'Выплата / возврат';
 const steps=document.querySelector('.steps');
 steps.dataset.progress=contract&&['paid','refunded','cancelled'].includes(state)?'simulated':contract?'verified':$('dsl').value.trim()?'drafted':'empty';
 if(!contract){for(const k of ['escrow','buyer','seller'])$(k).textContent='—';}
 updateAmount();
 refreshReadable();
 syncLabControls();
}
window.onLabStateChange=syncLabState;
for(const id of ['intent','kind','amount','deadline','trap','dsl'])$(id).addEventListener('input',()=>syncLabState('input'));
$('kind').addEventListener('change',()=>syncLabState('change'));
syncLabState('init');

const template=new URLSearchParams(location.search).get('template');
if(Object.prototype.hasOwnProperty.call(readKinds,template)){
 const examples={delivery:[150000,7,'Оплата после получения товара'],service:[45000,14,'Оплата после приёмки услуги'],deposit:[20000,30,'Расчёт после возврата имущества'],milestone:[80000,21,'Оплата после приёмки этапа работ'],conditional:[30000,10,'Оплата после подтверждения внешнего условия']};
 const [amount,deadline,intent]=examples[template];$('kind').value=template;$('amount').value=amount;$('deadline').value=deadline;$('intent').value=intent;$('trap').value='';invalidate();syncLabState('template');
}
