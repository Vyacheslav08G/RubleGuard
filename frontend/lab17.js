(()=>{
 const $=id=>document.getElementById(id), studio=document.body.classList.contains('studio-page');
 const el=(tag,text,cls)=>{let n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
 const tr=s=>window.RG?.t(s)??s, language=()=>window.RG?.language()||'ru';
 window.RG?.addStrings?.({
  "Редактор переходов": "Transition editor",
  "Меняйте правила DSL, проверяйте граф и передавайте контракт в конструктор. Исполнение возможно только после верификации.": "Edit the DSL rules, verify the graph, then open the contract in the builder. Execution requires verification.",
  "Создать шаблон": "Create template",
  "Из текущего DSL": "Load current DSL",
  "+ Переход": "Add transition",
  "Проверить граф": "Verify graph",
  "AI-критик": "AI critic",
  "PDF-отчёт": "PDF report",
  "В конструктор": "Open in builder",
  "Создайте шаблон или загрузите текущий контракт.": "Create a template or load the current contract.",
  "Сравнение до пяти вариантов": "Compare up to five variants",
  "Сравните сроки, роли подтверждения и реальные вердикты модели.": "Compare deadlines, who confirms a deal, and each variant’s verification result.",
  "Общая сумма, ₽": "Total amount, ₽",
  "+ Вариант": "Add variant",
  "Рекомендации GigaChat (передача параметров в API)": "Get GigaChat recommendations (sends parameters to its API)",
  "Журнал уведомлений": "Notification history",
  "События сохранения сделок для вашего аккаунта.": "Updates about the deals saved to your account.",
  "Прочитать все": "Mark all as read",
  "Войти в аккаунт": "Sign in",
  "Из состояния": "From state",
  "По событию": "Event",
  "Кто подтверждает": "Confirmed by",
  "Когда": "When",
  "Новое состояние": "To state",
  "Переход": "Transition",
  "Вариант": "Variant",
  "Выплачено": "Paid",
  "Возвращено": "Refunded",
  "Поставка принята": "Delivery confirmed",
  "Приёмка услуги": "Service accepted",
  "Приёмка этапа": "Milestone accepted",
  "Условие выполнено": "Condition confirmed",
  "Таймер": "Clock",
  "До срока": "Before deadline",
  "Начиная со срока": "At or after deadline",
  "Без ошибок": "No fault",
  "Граф переходов контракта": "Contract transition graph",
  "Изменения не проверены.": "Changes have not been verified.",
  "В контракте сохранены зависимости requires. Для их редактирования используйте JSON DSL.": "The contract retains its requires dependencies. Edit them in the JSON DSL.",
  "Введите положительную сумму с точностью до копеек.": "Enter a positive amount with at most two decimal places.",
  "Проверьте срок: 1–365 дней.": "Enter a deadline between 1 and 365 days.",
  "Некорректный DSL: проверьте схему исходного контракта.": "Invalid DSL. Check the original contract schema.",
  "Контракт допущен": "Contract approved",
  "Контракт отклонён": "Contract rejected",
  "Состояний": "States",
  "Переходов": "Transitions",
  "Передать текущий DSL в GigaChat, если подключён?": "Send the current DSL to GigaChat if connected?",
  "Передать": "Send",
  "Открыть проверенный контракт как новый черновик?": "Open the verified contract as a new draft?",
  "Не удалось передать контракт. Скачайте отчёт или используйте JSON.": "Could not transfer the contract. Download the report or use the JSON instead.",
  "Сравнение вариантов": "Variant comparison",
  "Наименьший срок среди допущенных: вариант": "Shortest approved deadline: variant",
  "Короткий срок не всегда лучше: учитывайте фактические сроки исполнения и полномочия подтверждающей стороны.": "A shorter deadline is not always better. Consider the actual delivery time and who is authorised to confirm it.",
  "Войдите в аккаунт, чтобы видеть журнал уведомлений.": "Sign in to see notifications about your deals.",
  "Уведомлений пока нет. Они появятся после сохранения сделки или запуска агента.": "No notifications yet. Save a deal or run the agent to see updates here.",
  "Загружаем уведомления…": "Loading notifications…",
  "Не удалось проверить аккаунт. Обновите страницу и попробуйте ещё раз.": "Could not check the account. Reload this page and try again.",
  "Тестовая ошибка": "Test fault",
  "Не удалось создать PDF": "Could not create the PDF",
  "Сервер не вернул PDF.": "The server did not return a PDF.",
  "Сервер вернул некорректный ответ": "The server returned an invalid response",
  "Ошибка запроса": "Request failed",
  "Набор правил": "Transition rules",
  "Сохранённое значение": "Stored value",
  "Этап": "Milestone",
  "Продавец": "Seller",
  "Тип сделки": "Deal type",
  "Двойная выплата": "Double payout",
  "Исправить": "Repair",
  "дн.": "days",
  "Обновить": "Refresh",
  "Сравнить": "Compare"
});
 const kinds={delivery:['Поставка','delivery_confirmed'],service:['Услуги','service_accepted'],milestone:['Этап','milestone_accepted'],deposit:['Возврат имущества','asset_returned'],conditional:['Внешнее условие','condition_confirmed']};
  const request=async(path,data)=>{const r=await fetch(path,data===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const raw=await r.text();let j;try{j=JSON.parse(raw)}catch{throw Error(tr('Сервер вернул некорректный ответ')+' (HTTP '+r.status+').')}if(!r.ok){const err=Error(j.error||tr('Ошибка запроса'));err.status=r.status;throw err}return j};
 const dlg=el('dialog',undefined,'lab17');dlg.setAttribute('aria-labelledby','l17title');dlg.innerHTML=`<header class="l17-head"><h2 id="l17title">Инструменты и отчёты</h2><button type="button" class="rg-close secondary" id="l17close" aria-label="Закрыть"></button></header><div class="l17-body">
<nav class="l17-tabs" aria-label="Инструменты"><button type="button" data-l17="graph">Граф контракта</button><button type="button" data-l17="compare">Сравнение</button><button type="button" data-l17="events">Уведомления</button></nav>
<section id="l17graph" class="l17-section"><div class="l17-intro"><h3>Редактор переходов</h3><p>Меняйте правила DSL, проверяйте граф и передавайте контракт в конструктор. Исполнение возможно только после верификации.</p></div><div class="l17-fields"><label>Тип сделки<select id="l17kind"></select></label><label>Сумма, ₽<input type="number" id="l17amount" min="0.01" step="0.01" max="1000000000000" value="150000"></label><label>Срок, дней<input type="number" id="l17days" min="1" max="365" value="7"></label></div><div class="l17-actions"><button type="button" id="l17load">Создать шаблон</button><button type="button" class="secondary" id="l17current">Из текущего DSL</button><button type="button" class="secondary" id="l17add">+ Переход</button></div>
<div id="l17diagram" class="l17-diagram"></div><div id="l17rules" class="l17-rules"></div><div class="l17-actions"><button type="button" id="l17verify">Проверить граф</button><button type="button" class="secondary" id="l17repair">Исправить</button><button type="button" class="secondary" id="l17critic">AI-критик</button><button type="button" class="secondary" id="l17pdf">PDF-отчёт</button><button type="button" class="secondary" id="l17apply" disabled>В конструктор</button></div><div id="l17verdict" class="l17-result" aria-live="polite">Создайте шаблон или загрузите текущий контракт.</div></section>
<section id="l17compare" class="l17-section" hidden><h3>Сравнение до пяти вариантов</h3><p>Сравните сроки, роли подтверждения и реальные вердикты модели.</p><label>Общая сумма, ₽<input id="l17cmpamount" type="number" min="0.01" step="0.01" value="150000"></label><div id="l17variants"></div><div class="l17-actions"><button type="button" class="secondary" id="l17variantadd">+ Вариант</button><button type="button" id="l17comparego">Сравнить</button></div><label class="l17-check"><input type="checkbox" id="l17cmpai"> Рекомендации GigaChat (передача параметров в API)</label><div id="l17cmpresult" class="l17-result" aria-live="polite" hidden></div></section>
<section id="l17events" class="l17-section" hidden><h3>Журнал уведомлений</h3><p>События сохранения сделок для вашего аккаунта.</p><div class="l17-actions" id="l17eventactions" hidden><button type="button" id="l17refresh">Обновить</button><button type="button" class="secondary" id="l17seen">Прочитать все</button></div><div id="l17eventresult" class="l17-result" role="status"></div><button type="button" id="l17signin" hidden>Войти в аккаунт</button></section></div>`;document.body.append(dlg);
 function option(select,val,label){let o=el('option',label);o.value=val;select.append(o)}
 function kindsSelect(s){for(let [k,v] of Object.entries(kinds))option(s,k,v[0]);return s}
 kindsSelect($('l17kind'));let rules=[],verified=false,verifiedSnapshot=null,lastGraph=null,lastComparison=null;
 const states={locked:'В резерве',paid:'Выплачено',refunded:'Возвращено'};
 const roles={buyer:'Покупатель',seller:'Продавец',oracle:'Доверенный источник',clock:'Таймер'};
 const eventsById={delivery_confirmed:'Поставка принята',service_accepted:'Приёмка услуги',milestone_accepted:'Приёмка этапа',asset_returned:'Возврат имущества',condition_confirmed:'Условие выполнено',timeout:'Срок истёк'};
 const fields={
  source:['Из состояния',states],event:['По событию',eventsById],actor:['Кто подтверждает',roles],
  window:['Когда',{before:'До срока',after:'Начиная со срока'}],target:['Новое состояние',states],recipient:['Получатель',{buyer:roles.buyer,seller:roles.seller}]
 };
 const ns='http://www.w3.org/2000/svg';
 function svg(tag,attrs={},text){const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text)n.textContent=text;return n}
 let graphWidth;
 function draw(){
  const host=$('l17diagram'),style=getComputedStyle(host);
  const w=Math.round(host.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight));
  if(!w)return;graphWidth=w;
  const compact=w<445,h=compact?176:184,boxW=Math.min(compact?104:138,Math.floor(w*.45)),boxH=38;
  const xy=compact?{locked:[w*.5,46],paid:[w*.245,139],refunded:[w*.755,139]}:{locked:[w*.19,92],paid:[w*.81,46],refunded:[w*.81,143]};
  const picture=svg('svg',{viewBox:`0 0 ${w} ${h}`,width:w,height:h,role:'img','aria-label':tr('Граф переходов контракта')});
  const defs=svg('defs'),marker=svg('marker',{id:'l17arrow',viewBox:'0 0 8 8',markerWidth:6,markerHeight:6,refX:7,refY:4,orient:'auto'});
  marker.append(svg('path',{d:'M0 0L8 4L0 8Z',class:'l17-arrow'}));defs.append(marker);picture.append(defs);
  const pairs=new Set();
  for(const {source,target} of rules){
   if(!Object.hasOwn(xy,source)||!Object.hasOwn(xy,target)||pairs.has(source+':'+target))continue;
   pairs.add(source+':'+target);
   const [ax,ay]=xy[source],[bx,by]=xy[target];let path;
   if(source===target){
    const y=ay-boxH/2-2;path=`M ${ax-12} ${y} C ${ax-44} ${y-32} ${ax+44} ${y-32} ${ax+12} ${y}`;
   }else if((compact&&ay!==by)||ax===bx){
    const dir=Math.sign(by-ay),a=ay+dir*boxH/2,b=by-dir*(boxH/2+3),mid=(a+b)/2,offset=dir*5;
    path=`M ${ax+offset} ${a} C ${ax+offset} ${mid} ${bx+offset} ${mid} ${bx+offset} ${b}`;
   }else{
    const dir=Math.sign(bx-ax),a=ax+dir*boxW/2,b=bx-dir*(boxW/2+3),mid=(a+b)/2,offset=dir*4;
    path=`M ${a} ${ay+offset} C ${mid} ${ay+offset} ${mid} ${by+offset} ${b} ${by+offset}`;
   }
   picture.append(svg('path',{d:path,class:'l17-edge','marker-end':'url(#l17arrow)'}));
  }
  for(const [key,[x,y]] of Object.entries(xy)){
   picture.append(svg('rect',{x:x-boxW/2,y:y-boxH/2,width:boxW,height:boxH,rx:10,class:'l17-node'}),
    svg('text',{x,y:y+5,'text-anchor':'middle',class:'l17-node-label'},tr({locked:'Резерв',paid:'Выплата',refunded:'Возврат'}[key])));
  }
  host.replaceChildren(picture);
 }
 new ResizeObserver(entries=>{if(Math.round(entries[0].contentRect.width)!==graphWidth)draw()}).observe($('l17diagram'));
 function invalidateGraph(){lastGraph=null;verified=false;verifiedSnapshot=null;$('l17apply').disabled=true;
  const msg=$('l17verdict');msg.replaceChildren(el('span','Изменения не проверены.'));
  if(dependencies!==null)msg.append(' ',el('span','В контракте сохранены зависимости requires. Для их редактирования используйте JSON DSL.'));draw()}
 function field(text,control){const label=el('label');label.append(el('span',text),control);return label}
 function group(title,removeTitle,onRemove){
  const box=el('fieldset',undefined,'l17-rule'),name=el('legend',title),grid=el('div',undefined,'l17-rule-fields'),remove=el('button',removeTitle,'secondary l17-remove');
  remove.type='button';remove.onclick=onRemove;box.append(name,grid,remove);return {box,grid,remove};
 }
 function renderRules(){
  const body=$('l17rules');body.replaceChildren();
  rules.forEach((rule,i)=>{
   const {box,grid}=group(tr('Переход')+' '+(i+1),'Удалить переход',()=>{rules.splice(i,1);renderRules();invalidateGraph()});
   for(const [key,[label,choices]] of Object.entries(fields)){
    const select=el('select');select.dataset.key=key;
    for(const [value,title] of Object.entries(choices))option(select,value,title);
    const wrap=field(label,select);
    if(!Object.hasOwn(choices,rule[key])){
     const raw=el('small',rule[key]);raw.dataset.rgUserContent='';option(select,rule[key],rule[key]);wrap.append(raw);
    }
    select.value=rule[key];select.onchange=()=>{rule[key]=select.value;wrap.querySelector('small')?.remove();invalidateGraph()};grid.append(wrap);
   }
   body.append(box);
  });$('l17add').disabled=rules.length>=30;draw();
 }
 function cents(value){const m=String(value??'').trim().match(/^(\d+)(?:[.,](\d{1,2}))?$/);if(!m)throw Error('Введите положительную сумму с точностью до копеек.');const n=Number(m[1]+(m[2]||'').padEnd(2,'0'));if(!Number.isSafeInteger(n)||n<=0)throw Error('Введите положительную сумму с точностью до копеек.');return n}
 let dependencies=null;
 function contract(){let n=cents($('l17amount').value),days=Number($('l17days').value);if(!Number.isInteger(days)||days<1||days>365)throw Error('Проверьте срок: 1–365 дней.');return {version:1,initial:'locked',kind:$('l17kind').value,amount:n,deadline:days,rules:JSON.parse(JSON.stringify(rules)),...(dependencies===null?{}:{requires:JSON.parse(JSON.stringify(dependencies))})}}
 function load(c){if(!c||typeof c!=='object'||c.version!==1||c.initial!=='locked'||!Object.hasOwn(kinds,c.kind)||!Number.isSafeInteger(c.amount)||c.amount<=0||!Number.isInteger(c.deadline)||c.deadline<1||c.deadline>365||!Array.isArray(c.rules)||c.rules.length>30||c.rules.some(r=>!r||typeof r!=='object'||Array.isArray(r)||['source','event','actor','window','target','recipient'].some(k=>typeof r[k]!=='string'))||Object.keys(c).some(k=>!['version','initial','kind','amount','deadline','rules','requires'].includes(k)))throw Error('Некорректный DSL: проверьте схему исходного контракта.');dependencies=Object.hasOwn(c,'requires')?JSON.parse(JSON.stringify(c.requires)):null;$('l17kind').value=c.kind;$('l17amount').value=c.amount/100;$('l17days').value=c.deadline;rules=JSON.parse(JSON.stringify(c.rules));renderRules();invalidateGraph()}
 function showGraph(r){if(r.contract && JSON.stringify(r.contract)!==JSON.stringify(contract())){invalidateGraph();return}verified=r.verdict.ok&&!Object.keys(r.graph.counterexamples).length;verifiedSnapshot=verified?JSON.stringify(contract()):null;$('l17apply').disabled=!verified;lastGraph=r;let host=$('l17verdict');host.replaceChildren(el('strong',verified?'Контракт допущен':'Контракт отклонён',verified?'l17-good':'l17-bad'),el('p',`${tr('Состояний')}: ${r.graph.states} · ${tr('Переходов')}: ${r.graph.edges}`));for(let e of r.verdict.errors)host.append(el('p',e,'l17-bad'));for(let [k,v] of Object.entries(r.graph.counterexamples)){let dt=el('details');dt.append(el('summary',k),el('pre',JSON.stringify(v,null,2)));host.append(dt)}if(r.criticism){const p=el('p',r.criticism.answer);p.dataset.rgUserContent='';host.append(p)}}
 function bind(id,output,fn){$(id).onclick=async()=>{const b=$(id);b.disabled=true;try{await fn()}catch(e){$(output).hidden=false;$(output).textContent=e.message}finally{b.disabled=false}}}
 bind('l17load','l17verdict',async()=>{const snapshot=contract(),next=await request('/api/compose',{kind:snapshot.kind,amount:snapshot.amount,deadline:snapshot.deadline});if(JSON.stringify(snapshot)!==JSON.stringify(contract())){invalidateGraph();return}load(next)});
 $('l17current').hidden=!studio;bind('l17current','l17verdict',async()=>load(JSON.parse($('dsl').value)));$('l17add').onclick=()=>{if(rules.length>=30)return;rules.push({source:'locked',event:'timeout',actor:'clock',window:'after',target:'refunded',recipient:'buyer'});renderRules();invalidateGraph()};for(let id of ['l17kind','l17amount','l17days'])$(id).oninput=invalidateGraph;
 bind('l17verify','l17verdict',async()=>{const snapshot=contract();showGraph({...await request('/api/lab/graph',{contract:snapshot}),contract:snapshot})});bind('l17repair','l17verdict',async()=>{const snapshot=contract(),r=await request('/api/repair',{contract:snapshot});if(JSON.stringify(snapshot)!==JSON.stringify(contract())){invalidateGraph();return}load(r.contract);const repaired=contract();showGraph({...await request('/api/lab/graph',{contract:repaired}),contract:repaired})});bind('l17critic','l17verdict',async()=>{if(!await window.rgConfirm(tr('Передать текущий DSL в GigaChat, если подключён?'),tr('Передать')))return;const snapshot=contract();showGraph({...await request('/api/lab/critic',{contract:snapshot,ai:true}),contract:snapshot})});bind('l17pdf','l17verdict',async()=>{let r=await fetch('/api/lab/pdf',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({contract:contract()})});if(!r.ok){let detail;try{detail=(await r.json()).error}catch{}throw Error(detail||tr('Не удалось создать PDF')+' (HTTP '+r.status+').')}if(!r.headers.get('Content-Type')?.includes('application/pdf'))throw Error('Сервер не вернул PDF.');let u=URL.createObjectURL(await r.blob()),a=el('a');a.href=u;a.download='RubleGuard-audit.pdf';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)});$('l17apply').onclick=async()=>{if(!verified||verifiedSnapshot!==JSON.stringify(contract())){invalidateGraph();return}if(!await window.rgConfirm(tr('Открыть проверенный контракт как новый черновик?'),tr('Открыть'))||!verified||verifiedSnapshot!==JSON.stringify(contract()))return;try{sessionStorage.setItem('rg-agent-transfer',JSON.stringify(contract()));location.assign('/advanced?agent=1#workspace')}catch{ $('l17verdict').textContent='Не удалось передать контракт. Скачайте отчёт или используйте JSON.'}};
 function updateVariants(){
  const rows=[...$('l17variants').children];rows.forEach((row,i)=>{
   row.querySelector('legend').textContent=tr('Вариант')+' '+(i+1);
   row.querySelector('.l17-remove').disabled=rows.length<=2;
  });$('l17variantadd').disabled=rows.length>=5;
 }
 function variant(k='delivery',days=7){
  const host=$('l17variants');if(host.children.length>=5)return;
  const {box,grid}=group('', 'Удалить вариант',()=>{if(host.children.length>2){box.remove();updateVariants()}});
  const kind=kindsSelect(el('select'));kind.value=k;kind.dataset.variant='kind';
  const d=el('input');Object.assign(d,{type:'number',min:1,max:365,value:days});d.dataset.variant='deadline';
  const trap=el('select');trap.dataset.variant='trap';
  for(const [k,text] of [['','Без ошибок'],['deadlock','Нет возврата'],['unauthorized','Подмена роли'],['double','Двойная выплата']])option(trap,k,text);
  grid.append(field('Тип сделки',kind),field('Срок, дней',d),field('Тестовая ошибка',trap));host.append(box);updateVariants();
 }
 variant();variant('conditional',14);variant('service',10);$('l17variantadd').onclick=()=>variant();
 function comparisonResult(r){
  const h=$('l17cmpresult');h.hidden=false;h.replaceChildren(el('h3','Сравнение вариантов'));
  for(const v of r.variants){
   const row=el('div',undefined,'l17-bar-row'),bar=el('div',undefined,'l17-bar'),fill=el('i');
   fill.style.width=v.deadline/Math.max(...r.variants.map(x=>x.deadline))*100+'%';bar.append(fill);bar.setAttribute('aria-hidden','true');
   row.append(el('b',v.index+'. '+tr(kinds[v.kind][0])),bar,el('span',v.deadline+' '+tr('дн.')+' · '+tr(v.verified?'Допущен':'Отклонён')));h.append(row);
   for(const e of v.errors)h.append(el('p',e,'l17-bad'));
  }
  h.append(el('p',r.note));if(r.shortest_verified)h.append(el('p',tr('Наименьший срок среди допущенных: вариант')+' '+r.shortest_verified));
  if(r.ai){const p=el('p',r.ai.answer);p.dataset.rgUserContent='';h.append(p)}
 }
 bind('l17comparego','l17cmpresult',async()=>{
  const variants=[...$('l17variants').children].map(row=>{const val=k=>row.querySelector('[data-variant='+k+']').value;return {kind:val('kind'),deadline:Number(val('deadline')),trap:val('trap')||null}});
  lastComparison=await request('/api/lab/compare',{amount:cents($('l17cmpamount').value),variants,ai:$('l17cmpai').checked});comparisonResult(lastComparison);
 });
 let eventEpoch=0;
 function guestEvents(){
  $('l17eventactions').hidden=true;$('l17signin').hidden=false;
  $('l17eventresult').textContent='Войдите в аккаунт, чтобы видеть журнал уведомлений.';
 }
 async function events(mark=false){
  const epoch=++eventEpoch,actions=$('l17eventactions'),login=$('l17signin'),out=$('l17eventresult');
  const current=()=>eventEpoch===epoch;
  actions.hidden=true;login.hidden=true;out.textContent='Загружаем уведомления…';
  try{
   const account=window.RGAccount;await account?.start;if(!current())return;
   if(!account?.ready()){out.textContent='Не удалось проверить аккаунт. Обновите страницу и попробуйте ещё раз.';return}
   if(!account.user()){guestEvents();return}
   if(mark)await request('/api/account/notifications/seen',{});
   const r=await request('/api/account/notifications');if(!current())return;
   out.replaceChildren();
   for(const x of r.notifications){const p=el('p',(x.seen?'':'● ')+x.title+' · '+new Date(x.created_at).toLocaleString(language()==='en'?'en-GB':'ru-RU'));p.dataset.rgUserContent='';out.append(p)}
   if(!r.notifications.length)out.textContent='Уведомлений пока нет. Они появятся после сохранения сделки или запуска агента.';
   actions.hidden=false;$('l17seen').disabled=!r.notifications.some(x=>!x.seen);
  }catch(e){if(!current())return;if(e.status===401){guestEvents();return}out.textContent=e.message;actions.hidden=false;$('l17seen').disabled=true}
 }
 $('l17refresh').onclick=()=>events();$('l17seen').onclick=()=>events(true);$('l17signin').onclick=()=>window.RGAccount?.open();
 function open(tab='graph'){
  for(const button of dlg.querySelectorAll('[data-l17]')){const active=button.dataset.l17===tab;button.setAttribute('aria-pressed',String(active));$('l17'+button.dataset.l17).hidden=!active}
  if(!dlg.open)dlg.showModal();dlg.querySelector('.l17-body').scrollTop=0;
  if(tab==='events')events();else{eventEpoch++;if(tab==='graph')draw()}
 }
 for(const button of dlg.querySelectorAll('[data-l17]'))button.onclick=()=>open(button.dataset.l17);
 $('l17close').onclick=()=>dlg.close();dlg.addEventListener('close',()=>eventEpoch++);
 window.addEventListener('rg:preferences',()=>{
  [...$('l17rules').querySelectorAll('legend')].forEach((legend,i)=>{legend.textContent=tr('Переход')+' '+(i+1)});
  updateVariants();draw();if(lastGraph)showGraph(lastGraph);if(lastComparison)comparisonResult(lastComparison);
 });
 let btn=el('button','Инструменты и отчёты','secondary l17-trigger');btn.type='button';btn.onclick=()=>open();(studio?document.querySelector('.nav'):document.querySelector('#analytics')).append(btn);
 window.syncLabControls?.();
 draw();
})();
