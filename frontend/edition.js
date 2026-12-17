/* RubleGuard 12 — common navigation, scenario filtering and local deal register. */
(()=>{
  const el=id=>document.getElementById(id);
  if(!el('deals'))return;
  const key='rg-deals-v12';
  const labels={draft:'Черновик',verified:'Проверен',rejected:'Отклонён',paid:'Выплата (демо)',refunded:'Возврат (демо)'};
  const fields=['intent','kind','amount','deadline','trap','dsl','dealName'];
  let activeId=null, pending=false;
  function kopecksOf(x){
   if(Number.isSafeInteger(x?.amount_kopecks)&&x.amount_kopecks>=0)return x.amount_kopecks;
   const a=Number(x?.amount);
   return Number.isFinite(a)&&a>=0?Math.round(a*100):0;
  }
  function normalizeTask(t){
   const k=t.terms?.kind||t.candidate?.kind||'delivery';
   const amountKopecks=t.terms?.amount||t.candidate?.amount||0;
   const deadline=t.terms?.deadline||t.candidate?.deadline||7;
   const st=t.monitor?.state==='paid'?'paid':t.monitor?.state==='refunded'?'refunded':['ready','monitoring','completed'].includes(t.status)&&t.verified&&t.critic&&t.simulated?'verified':['failed','needs_review'].includes(t.status)?'rejected':'draft';
   const intentText=(t.interview?.messages||[]).map(m=>m.user).filter(Boolean).join(' ')||t.document?.name||'Проверка с главной страницы';
   return {id:'task-'+t.id,fromAgent:true,name:(t.document?.name||titleFor(k))+' · '+t.id.slice(0,6),amount_kopecks:amountKopecks,status:st,updated:new Date((t.updated_at||Math.floor(Date.now()/1000))*1000).toISOString(),data:{intent:intentText,kind:k,amount:String(amountKopecks/100),deadline:String(deadline),trap:t.trap||'',dsl:t.candidate?JSON.stringify(t.candidate,null,2):'',dealName:titleFor(k)}};
  }
  function read(){if(!window.RGAccount?.ready())return [];if(window.RGAccount.user()){const saved=window.RGAccount.entries();const savedIds=new Set(saved.map(x=>x.id));const extra=(window.RGAccount.tasks?.()||[]).filter(t=>!savedIds.has('agent-'+t.id)).map(normalizeTask);return [...saved,...extra]}try{const v=JSON.parse(localStorage.getItem(key)||'[]');return Array.isArray(v)?v.filter(x=>x&&typeof x.id==='string'&&x.data&&typeof x.data==='object'&&typeof x.name==='string'&&typeof x.updated==='string'&&(Number.isSafeInteger(x.amount_kopecks)||Number.isFinite(x.amount))&&Object.hasOwn(labels,x.status)):[]}catch{return []}}
  function persist(items){if(!window.RGAccount.ready()||window.RGAccount.user())return false;try{localStorage.setItem(key,JSON.stringify(items));return true}catch{draftNotice('Не удалось сохранить: хранилище браузера недоступно или заполнено.');return false}}
  const moneyKopecks=k=>(k/100).toLocaleString('ru-RU',{maximumFractionDigits:2})+' ₽';
  const titleFor=kind=>readKinds[kind]?.[0]||'Сделка';
  function element(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
  function button(text,fn){const b=element('button',text,'secondary');b.type='button';b.onclick=fn;return b}
  const v2BuilderMap={escrow_delivery:'delivery',milestone_service:'milestone',rental_deposit:'deposit',crowdfund_refund:'conditional',conditional_recurring:'conditional'};
  function toKopecks(v){const m=String(v??'').trim().match(/^(\d+)(?:[.,](\d{1,2}))?$/);if(!m)return 0;const k=Number(m[1]+(m[2]||'').padEnd(2,'0'));return Number.isSafeInteger(k)?k:0}
  function currentStatus(){if(contract&&state==='paid')return 'paid';if(contract&&(state==='refunded'||state==='cancelled'))return 'refunded';if(contract)return 'verified';return el('overviewCheck').dataset.verdict==='bad'?'rejected':'draft'}
  function snapshot(){const data=Object.fromEntries(fields.map(k=>[k,el(k).value]));let amountKopecks=toKopecks(data.amount);try{if(data.dsl.trim()){const c=JSON.parse(data.dsl);if(Number.isSafeInteger(c.amount)&&c.amount>0){amountKopecks=c.amount;}}}catch{};return {id:activeId||globalThis.crypto?.randomUUID?.()||String(Date.now())+'-'+Math.random().toString(36).slice(2),name:data.dealName.trim()||titleFor(data.kind),amount_kopecks:amountKopecks,data,status:currentStatus(),updated:new Date().toISOString(),log:contract?el('log').textContent:''}}
  async function save(){if(pending)return false;pending=true;try{await window.RGAccount.start;if(!window.RGAccount.ready())throw Error('Хранилище недоступно.');const entry=snapshot();if(window.RGAccount.user()){await window.RGAccount.put(entry)}else{const items=read(),index=items.findIndex(x=>x.id===entry.id);if(index<0)items.unshift(entry);else items[index]=entry;if(!persist(items))return false}activeId=entry.id;draftNotice('Сделка сохранена: '+entry.name);render();return true}catch(e){draftNotice(e.message);return false}finally{pending=false}}
  async function load(entry){if(pending)return;if(!await window.rgConfirm('Открыть «'+entry.name+'»?','Открыть','Несохранённые изменения текущей сделки будут заменены.'))return;for(const k of fields)if(typeof entry.data[k]==='string')el(k).value=entry.data[k];activeId=entry.fromAgent?null:entry.id;invalidate();refreshReadable();updateAmount();location.hash='workspace';draftNotice('Открыта сделка «'+entry.name+'». Повторите верификацию.');}
  function download(name,data){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
  function stat(label,value){const d=element('div',undefined,'library-stat');d.append(element('small',label),element('strong',value));return d}
  function renderRow(entry){
   const row=element('div',undefined,'library-row'),label=element('div',undefined,'deal-label'),icon=element('span',undefined,'library-icon');
   icon.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3h10l4 4v14H5z M15 3v5h4 M8 12h8 M8 16h6"/></svg>';
   const desc=element('div');desc.append(element('strong',entry.name),element('small',titleFor(entry.data.kind)+(entry.fromAgent?' · Проверка на главной':'')+' · '+new Date(entry.updated).toLocaleDateString('ru-RU')));
   label.append(icon,desc);
   const status=element('span',labels[entry.status],'library-pill');status.dataset.status=entry.status;
   const actions=element('div',undefined,'library-row-actions');
   actions.append(button('Открыть',()=>load(entry)),button('JSON',()=>download('rubleguard-deal.json',entry)));
   if(entry.fromAgent){const link=element('a','На главной →','secondary');link.href='/#agent';actions.append(link)}
   else{actions.append(button('Удалить',async()=>{if(pending||!await window.rgConfirm('Удалить сохранённую сделку?', 'Удалить'))return;pending=true;try{if(window.RGAccount.user())await window.RGAccount.remove(entry.id);else if(!persist(read().filter(x=>x.id!==entry.id)))return;if(activeId===entry.id)activeId=null;render()}catch(e){window.rgNotify(e.message)}finally{pending=false}}))}
   row.append(label,element('strong',moneyKopecks(kopecksOf(entry)),'library-row-amount'),status,actions);
   return row;
  }
  let accountSettled=false;
  function render(){
   const all=read(),hasDeals=all.length>0,host=el('dealRows');
   el('savedCount').textContent=String(all.length);
   for(const id of ['libraryStats','rgLibraryCharts','libraryToolbar','createFromLibrary','libraryNote'])el(id).hidden=!hasDeals;
   host.dataset.empty=String(!hasDeals);
   host.replaceChildren();
   if(!window.RGAccount.ready()){
    host.append(element('p',accountSettled?'Не удалось загрузить сделки. Обновите страницу.':'Загружаем сделки…','library-empty'));
    return;
   }
   if(!hasDeals){
    const d=element('div',undefined,'library-empty'),link=element('a','Перейти к конструктору','library-empty-cta');
    link.href='#workspace';
    d.append(element('b','Здесь будут ваши сделки'),element('p','Создайте контракт или сохраните текущий черновик.'),link);
    host.append(d);
    return;
   }
   el('libraryStats').replaceChildren(stat('Сохранено сделок',String(all.length)),stat('Общая сумма в моделях',moneyKopecks(all.reduce((n,x)=>n+kopecksOf(x),0))),stat('Проверено успешно',String(all.filter(x=>['verified','paid','refunded'].includes(x.status)).length)));
   const q=el('dealSearch').value.toLocaleLowerCase('ru').trim(),f=el('dealFilter').value;
   const rows=all.filter(x=>(f==='all'||x.status===f)&&[x.name,titleFor(x.data.kind),String(kopecksOf(x)/100)].join(' ').toLocaleLowerCase('ru').includes(q)).sort((a,b)=>b.updated.localeCompare(a.updated));
   if(!rows.length){
    const d=element('div',undefined,'library-empty');
    d.append(element('b','Ничего не найдено'),element('p','Измените поиск или статус.'));
    host.append(d);
    return;
   }
   const checked=rows.filter(x=>['verified','paid','refunded'].includes(x.status));
   const drafts=rows.filter(x=>!['verified','paid','refunded'].includes(x.status));
   if(f==='all'&&checked.length&&drafts.length){
    host.append(element('h3','Проверенные версии ('+checked.length+')','library-group-title'));
    for(const entry of checked)host.append(renderRow(entry));
    host.append(element('h3','Черновики и отклонённые ('+drafts.length+')','library-group-title'));
    for(const entry of drafts)host.append(renderRow(entry));
   }else{
    for(const entry of rows)host.append(renderRow(entry));
   }
  }
  const oldSave=el('saveDraft').onclick;el('saveDraft').onclick=async()=>{if(await save()) {if(!window.RGAccount.user())oldSave();draftNotice('Сделка сохранена в разделе «Мои сделки».')}};
  const oldLoad=el('loadDraft').onclick;el('loadDraft').onclick=async()=>{await window.RGAccount.start;if(!window.RGAccount.ready())return;const recent=read().sort((a,b)=>b.updated.localeCompare(a.updated))[0];if(recent){load(recent);return}if(window.RGAccount.user()){draftNotice('В аккаунте пока нет сделок.');return}if(!await window.rgConfirm('Восстановить последний черновик?', 'Восстановить', 'Текущие изменения будут заменены.'))return;activeId=null;el('dealName').value='';oldLoad();refreshReadable();updateAmount()};
  el('dealSearch').oninput=render;el('dealFilter').onchange=render;el('exportDeals').onclick=()=>download('rubleguard-deals.json',{version:1,mode:'sandbox',deals:read()});
  el('newDraft').onclick=async()=>{if(!await window.rgConfirm('Создать новую сделку?', 'Создать', 'Несохранённые изменения будут потеряны.'))return;activeId=null;el('dealName').value='';el('intent').value='';el('dsl').value='';el('kind').value='delivery';el('amount').value=15000;el('deadline').value=7;el('trap').value='';invalidate();refreshReadable();updateAmount();location.hash='workspace';draftNotice('Новая сделка.');};
  el('createFromLibrary').onclick=()=>el('newDraft').click();
  el('saveSimulation').onclick=async()=>{if(!contract){log('Сначала верифицируйте контракт.');return}if(await save())log('Результат сохранён в разделе «Мои сделки».');};
  el('downloadSession').onclick=()=>{if(!contract){log('Сначала верифицируйте контракт.');return}download('rubleguard-simulation.json',{mode:'sandbox',contract,state,day:dayLast,log:el('log').textContent})};
  // Changing monetary terms invalidates the generated contract, rather than silently executing old terms.
  function clearStale(){if(!el('dsl').value.trim())return;el('dsl').value='';invalidate();refreshReadable();draftNotice('Параметры изменились. Сформируйте новый контракт.');}
  for(const id of ['kind','amount','deadline','trap']){el(id).addEventListener('input',clearStale);el(id).addEventListener('change',clearStale)}
  el('intent').addEventListener('input',()=>{if(el('dsl').value.trim())draftNotice('Описание изменено. Нажмите «Разобрать без AI» или «Собрать и проверить», чтобы обновить контракт.')});
  const oldSuggest=el('suggest').onclick;el('suggest').onclick=()=>{const before=['kind','amount','deadline'].map(k=>el(k).value).join('|');oldSuggest();if(before!==['kind','amount','deadline'].map(k=>el(k).value).join('|'))clearStale();};
  const oldGen=el('generate').onclick;el('generate').onclick=async()=>{const before=['kind','amount','deadline','trap'].map(k=>el(k).value).join('|');await oldGen();if(before!==['kind','amount','deadline','trap'].map(k=>el(k).value).join('|'))clearStale();};
  // Guard against concurrent operations or a double submission.
  const compile=el('compile').onclick,check=el('check').onclick;
  async function run(tasks){if(pending)return;pending=true;const controls=['compile','compileVerify','check','generate','suggest','intent','kind','amount','deadline','trap','dsl','newDraft','loadDraft','saveDraft','importDsl'];const initial=controls.map(k=>el(k).disabled);controls.forEach(k=>el(k).disabled=true);try{for(const task of tasks){await task();if(task===compile&&!el('dsl').value.trim())break}}finally{pending=false;controls.forEach((k,i)=>el(k).disabled=initial[i]);refreshReadable()}}
  // A failed compose must never leave a previous DSL eligible for the combined action.
  async function freshCompose(){el('dsl').value='';invalidate();await compile()}
  el('compile').onclick=()=>run([freshCompose]);el('check').onclick=()=>run([check]);el('compileVerify').onclick=()=>run([freshCompose,async()=>{if(el('dsl').value.trim()){await check();if(contract)message('message','Контракт создан и проверен. Можно перейти к симуляции.',true)}}]);
  el('importDsl').onclick=()=>el('dslFile').click();el('dslFile').onchange=async()=>{const file=el('dslFile').files[0];if(!file)return;try{if(file.size>100000)throw Error('Файл больше 100 КБ.');const c=JSON.parse(await file.text());if(!c||typeof c!=='object'||Array.isArray(c)||![1,2].includes(c.version)||!Object.hasOwn(readKinds,c.kind)||!Number.isSafeInteger(c.amount)||c.amount<=0||!Number.isInteger(c.deadline)||c.deadline<1||c.deadline>365||!Array.isArray(c.rules))throw Error('Ожидается JSON контракта DSL v1 или v2.');if(!await window.rgConfirm('Заменить текущий контракт импортированным JSON?', 'Заменить'))return;activeId=null;el('kind').value=v2BuilderMap[c.kind]||c.kind;el('amount').value=c.amount/100;el('deadline').value=c.deadline;el('trap').value='';el('dsl').value=JSON.stringify(c,null,2);invalidate();refreshReadable();updateAmount();draftNotice('JSON импортирован. Обязательно повторите проверку.');}catch(e){draftNotice('Импорт: '+e.message)}finally{el('dslFile').value=''}};
  for(const id of ['accept','openDispute','arbiterRelease','arbiterRefund','timeout','attack','reset']){if(!el(id))continue;const original=el(id).onclick;el(id).onclick=async()=>{if(pending)return;pending=true;const ids=['accept','openDispute','arbiterRelease','arbiterRefund','timeout','attack','reset','day'];ids.forEach(k=>{if(el(k))el(k).disabled=true});try{await original()}finally{pending=false;if(window.syncLabControls)window.syncLabControls();else ids.forEach(k=>{if(el(k))el(k).disabled=!contract})}}}
  window.RGAccount.start.then(()=>{
   accountSettled=true;
   if(!window.RGAccount.ready())render();
  });
  window.addEventListener('rg:account-ready',render);window.addEventListener('hashchange',()=>{render();requestAnimationFrame(()=>window.scrollTo({top:0,behavior:'instant'}))});render();
})();
