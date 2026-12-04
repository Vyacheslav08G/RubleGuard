const views={workspace:['builder','editor'],sim:['sim'],auditpanel:['auditpanel'],quality:['quality'],deals:['deals']};
function route(){let key=location.hash.slice(1)||'workspace';if(!Object.hasOwn(views,key))key='workspace';for(const ids of Object.values(views))for(const id of ids)$(id).hidden=!views[key].includes(id);document.querySelectorAll('[data-view]').forEach(a=>a.classList.toggle('active',a.dataset.view===key));document.querySelector('.steps').hidden=key!=='workspace';document.querySelector('.layout').classList.toggle('single',key!=='workspace');}
window.addEventListener('hashchange',route);route();document.querySelectorAll('[data-example]').forEach(b=>b.onclick=()=>{$('intent').value=b.dataset.example;$('suggest').click()});
const oldMessage=message;message=function(id,s,ok){oldMessage(id,s,ok);if(id==='verdict'){$('overviewCheck').textContent=ok?'Допущен':'Отклонён';$('overviewState').textContent=ok?'Верифицирован':'Черновик'}};
$('dsl').addEventListener('input',()=>{$('overviewCheck').textContent='Не начата';$('overviewState').textContent='Черновик'});$('compile').addEventListener('click',()=>{$('overviewCheck').textContent='Не начата';$('overviewState').textContent='Черновик'});
function setTheme(light){document.body.classList.toggle('light',light);$('theme').setAttribute('aria-pressed',String(light));try{localStorage.setItem('rg-theme-v10',light?'light':'dark')}catch(e){}}$('theme').onclick=()=>setTheme(!document.body.classList.contains('light'));try{setTheme(localStorage.getItem('rg-theme-v10')!=='dark')}catch(e){setTheme(true)}
$('modelcheck').onclick=async()=>{try{const snapshot=labSnapshot(),r=await api('modelcheck',{contract:parsed()});if(labCurrent(snapshot))$('modelresult').textContent=JSON.stringify(r,null,2)}catch(e){$('modelresult').textContent=e.message}};
$('experiment').onclick=async()=>{const b=$('experiment');b.disabled=true;$('experimentResult').textContent='Выполняется критика и исправление…';try{const snapshot=labSnapshot(),r=await api('experiment',{contract:parsed()});if(!labCurrent(snapshot))return;$('experimentResult').textContent=JSON.stringify(r,null,2);if(r.accepted&&confirm('Применить проверенный вариант? Сверьте условия сделки.')){$('dsl').value=JSON.stringify(r.candidate,null,2);$('dsl').dispatchEvent(new Event('input'));location.hash='workspace'}}catch(e){$('experimentResult').textContent=e.message}finally{b.disabled=false}};
let installEvent=null;window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installEvent=e});$('install').onclick=async()=>{if(installEvent){await installEvent.prompt();installEvent=null}else alert('В Chrome/Edge: меню → Установить приложение. В Safari на Mac: Файл → Добавить в Dock. Сервер должен оставаться запущенным.')};
const viewLabels={deals:['Мои сделки','Сохраняйте, находите и повторно проверяйте контракты.'],workspace:['Конструктор сделок','Задайте условия, сформируйте контракт и проверьте его.'],sim:['Симулятор платежей','Проверяйте движение виртуальных средств и исключительные события.'],auditpanel:['Центр безопасности','Анализируйте свойства контракта и контрпримеры.'],quality:['Лаборатория качества','Измеряйте точность проверок и исследуйте AI-критику.']};
function viewHeading(){const key=location.hash.slice(1);const view=Object.hasOwn(viewLabels,key)?key:'workspace';$('workspace').dataset.view=view;const v=viewLabels[view];$('viewTitle').textContent=v[0];$('viewSubtitle').textContent=v[1];document.querySelectorAll('[data-view]').forEach(a=>{if(a.classList.contains('active'))a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')})}window.addEventListener('hashchange',viewHeading);viewHeading();
const draftFields=['intent','kind','amount','deadline','trap','dsl'];const draftKey='rg-draft-v4';function draftNotice(t){$('draftStatus').textContent=t}function invalidate(){ $('dsl').dispatchEvent(new Event('input')); $('verdict').className='notice'; for(const k of ['escrow','buyer','seller'])$(k).textContent='—';$('log').textContent='Повторите проверку контракта.';lastAudit=null;$('proof').textContent='Создайте контракт для получения отчёта.';$('traces').replaceChildren();$('fingerprint').textContent='SHA-256: —';$('modelresult').textContent='Запустите исследование достижимости.';$('experimentResult').textContent='Сравнение исходного и исправленного контракта.';}
$('saveDraft').onclick=()=>{try{const data=Object.fromEntries(draftFields.map(k=>[k,$(k).value]));localStorage.setItem(draftKey,JSON.stringify(data));draftNotice('Черновик сохранён в этом браузере.')}catch(e){draftNotice('Не удалось сохранить черновик.')}};
$('loadDraft').onclick=()=>{try{const raw=localStorage.getItem(draftKey);if(!raw){draftNotice('Сохранённого черновика пока нет.');return}const data=JSON.parse(raw);for(const k of draftFields)if(typeof data[k]==='string')$(k).value=data[k];invalidate();location.hash='workspace';draftNotice('Черновик восстановлен. Требуется повторная верификация.')}catch(e){draftNotice('Не удалось открыть черновик.')}};
$('newDraft').onclick=()=>{if(!confirm('Очистить текущий черновик? Сохранённая копия останется.'))return;$('intent').value='';$('dsl').value='';$('kind').value='delivery';$('amount').value=15000;$('deadline').value=7;$('trap').value='';invalidate();location.hash='workspace';draftNotice('Новая сделка.');};
$('formatDsl').onclick=()=>{try{$('dsl').value=JSON.stringify(parsed(),null,2);invalidate();draftNotice('JSON отформатирован. Повторите проверку.')}catch(e){draftNotice('Некорректный JSON.')}};
$('downloadDsl').onclick=()=>{try{const blob=new Blob([JSON.stringify(parsed(),null,2)],{type:'application/json'});const u=URL.createObjectURL(blob);const a=document.createElement('a');a.href=u;a.download='rubleguard-contract.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}catch(e){draftNotice('Нет корректного JSON для экспорта.')}};
$('goSim').onclick=()=>{if(!contract){draftNotice('Сначала верифицируйте контракт.');return}location.hash='sim'};
function syncRail(){const rail=$('simRail');rail.dataset.state=contract?state:'draft';$('simFinal').textContent=contract&&state==='paid'?'Выплата':contract&&state==='refunded'?'Возврат':contract&&state==='disputed'?'Спор открыт':'Выплата / возврат';const steps=document.querySelector('.steps');steps.dataset.progress=contract?'verified':$('dsl').value.trim()?'drafted':'empty';if(!contract){for(const k of ['escrow','buyer','seller'])$(k).textContent='—';}}
const previousShow=show;show=function(b){previousShow(b);syncRail()};$('dsl').addEventListener('input',syncRail);$('compile').addEventListener('click',syncRail);$('check').addEventListener('click',syncRail);$('repair').addEventListener('click',()=>{setTimeout(syncRail,0)});

const railObserver=new MutationObserver(syncRail);railObserver.observe($('verdict'),{childList:true,characterData:true,subtree:true});syncRail();
function updateHeader(){const key=location.hash.slice(1)||'workspace';$('headerView').textContent=({workspace:'Конструктор',sim:'Симулятор',auditpanel:'Безопасность',quality:'Лаборатория',deals:'Мои сделки'})[key]||'Конструктор'}window.addEventListener('hashchange',updateHeader);updateHeader();
const railSync6=syncRail;syncRail=function(){railSync6();if(contract&&(state==='paid'||state==='refunded'))document.querySelector('.steps').dataset.progress='simulated'};

function polishView(){const isWorkspace=!location.hash||location.hash==='#workspace';document.querySelector('.viewtools').hidden=!isWorkspace;document.querySelector('.draft-status').hidden=!isWorkspace;document.querySelector('.overview').hidden=!isWorkspace;}
window.addEventListener('hashchange',polishView);polishView();
function updateAmount(){const n=Number($('amount').value);$('dealSummary').textContent=Number.isFinite(n)&&n>0?n.toLocaleString('ru-RU')+' ₽':'—';}
$('amount').addEventListener('input',updateAmount);for(const id of ['suggest','generate','loadDraft','newDraft','compile'])$(id).addEventListener('click',()=>{setTimeout(updateAmount,0)});const amountObserver=new MutationObserver(updateAmount);amountObserver.observe($('message'),{childList:true,subtree:true});amountObserver.observe($('draftStatus'),{childList:true,subtree:true});updateAmount();
const themeObserver=new MutationObserver(()=>{$('theme').textContent=document.body.classList.contains('light')?'Тёмная тема':'Светлая тема'});themeObserver.observe(document.body,{attributes:true,attributeFilter:['class']});$('theme').textContent=document.body.classList.contains('light')?'Тёмная тема':'Светлая тема';

function setContractTab(raw){$('readableContract').hidden=raw;$('rawRegion').hidden=!raw;$('readTab').setAttribute('aria-pressed',String(!raw));$('rawTab').setAttribute('aria-pressed',String(raw));}
$('readTab').onclick=()=>setContractTab(false);$('rawTab').onclick=()=>setContractTab(true);$('reviewSim').onclick=()=>$('goSim').click();
const readKinds={delivery:['Поставка товара','После подтверждения получения товара'],service:['Приёмка услуги','После подтверждения приёмки услуги'],milestone:['Этап работ','После приёмки этапа работ'],deposit:['Возврат имущества','После подтверждения возврата имущества'],conditional:['Внешнее условие','После подтверждения внешнего условия']};
function refreshReadable(){let c=null;const raw=$('dsl').value.trim();try{if(raw)c=parsed()}catch(e){};if(!c||typeof c!=='object'||Array.isArray(c)||!Object.hasOwn(readKinds,c.kind)||!Number.isSafeInteger(c.amount)||c.amount<=0||!Number.isInteger(c.deadline)||c.deadline<1||c.deadline>365||!Array.isArray(c.rules))c=null;const fallback=!raw;const kind=c&&c.kind||$('kind').value;const k=readKinds[kind]||['Неизвестный тип','Проверьте правила в JSON'];const n=c?c.amount/100:Number($('amount').value);const day=c?c.deadline:Number($('deadline').value);$('readAmount').textContent=Number.isFinite(n)&&n>0?n.toLocaleString('ru-RU')+' ₽':'—';$('readType').textContent=k[0];$('readStatus').textContent=fallback?'Параметры черновика':c?'Сформированный DSL':'Ошибка формата';$('readCondition').textContent=c?'Правила выплаты — во вкладке JSON DSL.':fallback?k[1]:'Исправьте JSON';$('readDeadline').textContent=c?'Срок в DSL: '+day+' дн. Проверьте наличие правила возврата.':fallback&&day>0?'Возврат через '+day+' дн.':'—';$('readCheck').textContent=$('overviewCheck').textContent==='Допущен'?'Контракт прошёл проверку. Можно открыть симулятор.':$('overviewCheck').textContent==='Отклонён'?'Контракт отклонён. Изучите результат проверки.':'Сначала сформируйте контракт, затем запустите проверку.';$('readNote').textContent=fallback?'Предварительный обзор введённых параметров, а не сформированный DSL.':c?'Обзор суммы и срока. Точные правила находятся во вкладке JSON DSL.':'Проверьте синтаксис JSON.';$('reviewSim').disabled=!contract;$('check').disabled=!raw;}
for(const id of ['intent','kind','amount','deadline','trap','dsl'])$(id).addEventListener('input',refreshReadable);$('kind').addEventListener('change',refreshReadable);for(const id of ['suggest','generate','loadDraft','newDraft','compile','check','formatDsl','repair','experiment'])$(id).addEventListener('click',()=>setTimeout(refreshReadable,0));const readObserver=new MutationObserver(refreshReadable);for(const id of ['message','verdict','overviewCheck','draftStatus'])readObserver.observe($(id),{childList:true,characterData:true,subtree:true});refreshReadable();
const template=new URLSearchParams(location.search).get('template');
if(Object.prototype.hasOwnProperty.call(readKinds,template)){
 const examples={delivery:[150000,7,'Оплата после получения товара'],service:[45000,14,'Оплата после приёмки услуги'],deposit:[20000,30,'Расчёт после возврата имущества'],milestone:[80000,21,'Оплата после приёмки этапа работ'],conditional:[30000,10,'Оплата после подтверждения внешнего условия']};
 const [amount,deadline,intent]=examples[template];$('kind').value=template;$('amount').value=amount;$('deadline').value=deadline;$('intent').value=intent;$('trap').value='';invalidate();refreshReadable();
}


/* ===== Simplified sidebar ===== */

document.addEventListener('DOMContentLoaded', () => {
    const nav = document.querySelector('.nav');

    if (!nav || nav.querySelector('.nav-tools')) return;

    // Переносим конструктор на первое место
    const workspace = nav.querySelector('[data-view="workspace"]');
    const deals = nav.querySelector('[data-view="deals"]');

    if (workspace && deals) {
        deals.before(workspace);
    }

    // Создаём раскрывающуюся группу инструментов
    const tools = document.createElement('details');
    tools.className = 'nav-tools';

    const summary = document.createElement('summary');
    summary.textContent = 'Инструменты';

    const content = document.createElement('div');
    content.className = 'nav-tools-content';

    tools.append(summary, content);

    // Переносим существующие элементы, сохраняя обработчики
    nav.querySelectorAll(
        '[data-view="quality"], .rg-agent-trigger, .l17-trigger'
    ).forEach(element => {
        content.append(element);
    });

    const home = nav.querySelector('a[href="/"]:not(.brand)');

    if (home) {
        home.before(tools);
        home.textContent = '← На главную';
    } else {
        nav.append(tools);
    }

    // Раскрываем инструменты при переходе в лабораторию
    function syncTools() {
        if (location.hash === '#quality') {
            tools.open = true;
        }
    }

    window.addEventListener('hashchange', syncTools);
    syncTools();
});
