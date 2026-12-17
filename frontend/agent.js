(()=>{
 const studio=document.body.classList.contains('studio-page'), $=id=>document.getElementById(id);
 const tr=s=>window.RG?.t(s)??s, language=()=>window.RG?.language()||'ru';
 window.RG?.addStrings?.({
  "Агент проверки сделки": "Deal verification agent",
  "От намерения до проверенного контракта. Только песочница.": "Turn deal terms into a verified contract. Sandbox only.",
  "Источник условий": "Terms source",
  "Явные параметры": "Manual parameters",
  "GigaChat · описание сделки": "GigaChat · deal description",
  "Описание": "Description",
  "Например, 150 000 рублей после приёмки товара, возврат через 7 дней": "For example, pay ₽150,000 after delivery and refund after 7 days",
  "Тестовая ошибка": "Test fault",
  "Без ошибки": "No fault",
  "Запросить рекомендации GigaChat (данные сделки будут переданы в API)": "Get GigaChat recommendations (sends deal data to its API)",
  "Запустить агента →": "Run agent →",
  "Журнал работы": "Run log",
  "Выберите параметры и запустите агента. Здесь появятся этапы, контрпримеры и результаты симуляции.": "Choose the parameters and run the agent to see its steps, counterexamples and simulation results.",
  "Открыть контракт в конструкторе": "Open contract in builder",
  "Скачать отчёт JSON": "Download JSON report",
  "Локальный агент · GigaChat не подключён": "Local agent · GigaChat is not connected",
  "Ключ GigaChat задан": "GigaChat key configured",
  "Запустить AI-агента": "Run AI agent",
  "Введите положительную сумму в рублях (до копеек).": "Enter a positive amount in rubles with up to two decimal places.",
  "Сумма вне допустимого диапазона.": "The amount is outside the allowed range.",
  "Проверьте предложенные условия": "Review the proposed terms",
  "Без исправлений": "No repairs needed",
  "Правила восстановлены": "Rules repaired",
  "Проверка сценариев": "Scenario checks",
  "Независимый критик · MCP": "Independent critic · MCP",
  "Повторная проверка пройдена": "Independent check passed",
  "Контракт заблокирован": "Contract blocked",
  "Рекомендация": "Recommendation",
  "Агент выполняет проверку…": "The agent is verifying the contract…",
  "Ошибка сервера": "Server error",
  "Открыть черновик в конструкторе?": "Open this draft in the builder?",
  "Сверьте сумму, тип и срок. Несохранённые изменения будут заменены.": "Check the amount, type and deadline. Unsaved changes will be replaced.",
  "Не удалось передать контракт. Скачайте отчёт.": "Could not transfer the contract. Download the report instead.",
  "Контракт агента": "Agent contract",
  "Контракт агента загружен. Проверьте условия и нажмите «Проверить контракт».": "Agent contract loaded. Review the terms and select “Verify contract”.",
  "Фактические шаги": "Completed steps",
  "Интервьюер": "Interviewer",
  "Композер": "Composer",
  "Критик": "Critic",
  "Явные параметры пользователя.": "Parameters provided by the user.",
  "Создан DSL v1.": "DSL v1 created.",
  "Допуск только после независимой проверки.": "Approved only after independent verification.",
  "Исполнение заблокировано.": "Execution is blocked.",
  "Повторная проверка": "Independent verification",
  "Независимая смысловая проверка": "Independent semantic review",
  "Согласование параметров и проверка DSL; подтверждение пользователя обязательно.": "Parameters and DSL checked; user confirmation is still required.",
  "GigaChat недоступен; условия извлечены локальным парсером.": "GigaChat is unavailable; a local parser extracted the terms.",
  "Параметры предложены GigaChat; требуется сверка человеком.": "GigaChat proposed the parameters. A person must review them.",
  "Исправление": "Repair",
  "Восстановлены правила стандартного шаблона без изменения суммы, срока и типа.": "Standard rules restored; the amount, deadline and type are unchanged.",
  "Успешная сделка": "Successful deal",
  "Просрочка": "Overdue",
  "Повтор выплаты": "Repeated payout",
  "Граница срока": "Deadline boundary",
  "Спор покупателя": "Buyer dispute",
  "Невалидная схема DSL": "Invalid DSL schema",
  "Недопустимое событие, полномочия, срок или получатель": "Invalid event, authority, time window or recipient",
  "Не гарантировано сохранение средств": "Conservation of funds is not guaranteed",
  "Деньги могут зависнуть: нет корректного возврата после срока": "Funds may remain locked: no valid refund after the deadline",
  "Повторное списание или переход из конечного состояния": "Repeated debit or transition from a final state",
  "Круговая зависимость между исполнением и выплатой": "Circular dependency between fulfilment and payout",
  "Дополнительное условие требует уточнения сторон": "The parties must clarify an additional condition",
  "Одинаковое событие предписывает несовместимые исходы": "The same event requires incompatible outcomes",
  "После открытия спора покупателю недоступен возврат": "The buyer cannot receive a refund after opening a dispute",
  "Деньги могут уйти продавцу без встречного исполнения": "The seller may be paid without fulfilment",
  "Недетерминированные переходы": "Nondeterministic transitions",
  "Нет корректного пути исполнения": "No valid fulfilment path",
  "Нет гарантированного возврата": "Refund not guaranteed",
  "Нарушение полномочий или условий": "Authority or terms violated",
  "Подключите GigaChat или выберите ручные параметры.": "Connect GigaChat or choose manual parameters.",
  "Проверка условий прервалась. Уточните условия сделки вручную.": "The terms check was interrupted. Enter the deal terms manually.",
  "Выплачено": "Paid",
  "Возвращено": "Refunded",
  "Оспаривается": "Disputed",
  "Локальный протокол MCP stdio": "Local protocol: MCP stdio",
  "Протокол": "Protocol",
  "Время обработки": "Processing time",
  "Независимая проверка кандидата": "Independent candidate verification",
  "дн.": "days",
  "с": "s",
  "Сервер вернул некорректный ответ": "The server returned an invalid response",
  "Ошибка запроса": "Request failed",
  "Двойная выплата": "Double payout"
});
 const svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M12 3v3m0 12v3M3 12h3m12 0h3M6 6l2 2m8 8 2 2M6 18l2-2m8-8 2-2"/><rect x="8" y="8" width="8" height="8" rx="2"/></svg>';
 const button=document.createElement('button');button.className='secondary rg-agent-trigger';button.type='button';button.innerHTML=svg+'<span>AI-агент</span>';
 if(studio){document.querySelector('.mint-side-ai').before(button)}else{const hero=document.querySelector('.hero .actions');hero.append(button)}
 const d=document.createElement('dialog');d.className='rg-agent-dialog';d.setAttribute('aria-labelledby','agTitle');d.innerHTML=`<header class="ag-head"><h2 id="agTitle">Агент проверки сделки</h2><button type="button" class="rg-close secondary" id="agClose" aria-label="Закрыть"></button></header><div class="ag-dialog-body"><p class="ag-intro">От намерения до проверенного контракта. Только песочница.</p><div class="ag-layout"><form id="agForm" class="ag-form"><label>Источник условий<select id="agSource"><option value="manual">Явные параметры</option><option value="ai">GigaChat · описание сделки</option></select></label><label>Описание<textarea id="agIntent" maxlength="4000" placeholder="Например, 150 000 рублей после приёмки товара, возврат через 7 дней"></textarea></label><div id="agManual"><label>Сценарий<select id="agKind"><option value="delivery">Поставка</option><option value="service">Услуги</option><option value="milestone">Этап работ</option><option value="deposit">Залог</option><option value="conditional">Внешнее условие</option></select></label><div class="ag-fields"><label>Сумма, ₽<input id="agAmount" type="number" min="0.01" max="1000000000000" step="0.01" value="150000"></label><label>Срок, дней<input id="agDeadline" type="number" min="1" max="365" value="7"></label></div><label>Тестовая ошибка<select id="agTrap"><option value="">Без ошибки</option><option value="deadlock">Нет возврата</option><option value="unauthorized">Подмена роли</option><option value="double">Двойная выплата</option></select></label></div><label class="ag-check"><input id="agRecommend" type="checkbox"> Запросить рекомендации GigaChat (данные сделки будут переданы в API)</label><button id="agRun" type="submit">Запустить агента →</button><small id="agMode">Проверяем подключение…</small></form><section class="ag-results" aria-live="polite"><div id="agResult"><h3>Журнал работы</h3><p>Выберите параметры и запустите агента. Здесь появятся этапы, контрпримеры и результаты симуляции.</p></div><div class="ag-actions" id="agActions" hidden><button id="agApply" type="button">Открыть контракт в конструкторе</button><button class="secondary" id="agExport" type="button">Скачать отчёт JSON</button></div></section></div></div>`;document.body.append(d);
 let result=null, busy=false, connection=null;
 const kindNames={delivery:'Поставка',service:'Услуги',milestone:'Этап работ',deposit:'Залог',conditional:'Внешнее условие'},stateNames={locked:'В резерве',paid:'Выплачено',refunded:'Возвращено',disputed:'Оспаривается'};
 const toKopecks=v=>{const m=String(v??'').trim().match(/^(\d+)(?:[.,](\d{1,2}))?$/);if(!m)throw Error('Введите положительную сумму в рублях (до копеек).');const k=Number(m[1]+(m[2]||'').padEnd(2,'0'));if(!Number.isSafeInteger(k)||k<=0)throw Error('Сумма вне допустимого диапазона.');return k};
 const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
 function fields(){const isAI=$('agSource').value==='ai';$('agManual').hidden=isAI;$('agIntent').required=isAI;for(const n of $('agManual').querySelectorAll('input,select'))n.disabled=isAI}
 $('agSource').onchange=fields;fields();
 function renderConnection(){
  if(connection===null)return;
  $('agMode').textContent=connection.configured?tr('Ключ GigaChat задан')+' · '+connection.model:
   connection.unavailable?'Сервер недоступен':'Локальный агент · GigaChat не подключён';
 }
 function open(){if(studio&&!busy){$('agIntent').value=$('intent').value;$('agKind').value=$('kind').value;$('agAmount').value=$('amount').value;$('agDeadline').value=$('deadline').value;$('agTrap').value=$('trap').value}if(!d.open){d.showModal();d.querySelector('.ag-dialog-body').scrollTop=0}fetch('/api/status',{cache:'no-store'}).then(async r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json()}).then(j=>{connection=j;renderConnection();$('agSource').querySelector('[value="ai"]').disabled=!j.configured;if(!j.configured&&$('agSource').value==='ai'){$('agSource').value='manual';fields()}}).catch(()=>{connection={unavailable:true};renderConnection()})}
 button.onclick=open;$('agClose').onclick=()=>d.close();window.RGAgent={open};
 const quick=document.createElement('button');quick.type='button';quick.dataset.icon='spark';quick.textContent='Запустить AI-агента';quick.onclick=()=>{document.getElementById('rgChatClose')?.click();open()};document.querySelector('.rg-chat-quick')?.append(quick);
 const generated=txt=>{const p=el('p',txt,'ag-advice');p.dataset.rgUserContent='';return p};
 function stepDetail(text){
  if(language()!=='en')return text;
  const states=/^Состояний: (\d+); контрпримеров: (\d+)\.$/.exec(text);
  if(states)return `States: ${states[1]}; counterexamples: ${states[2]}.`;
  const count=/^Проверено (\d+) сценариев, включая просрочку и подмену роли\.$/.exec(text);
  if(count)return `Scenarios checked: ${count[1]}, including late confirmation and a wrong actor.`;
  return text.split('; ').map(tr).join('; ');
 }
 function render(r){
  const host=$('agResult');host.replaceChildren(el('h3','Журнал работы'));
  if(r.questions){for(const q of r.questions)host.append(el('p',tr(q),'ag-warning'));return}
  const steps=el('ol',undefined,'ag-steps');
  for(const s of r.steps){
   const li=el('li',undefined,'ag-step');li.dataset.status=s.status;
   li.append(el('span',s.status==='ok'?'✓':s.status==='warning'?'!':'×','ag-dot'));
   const body=el('div');body.append(el('b',s.name),el('p',stepDetail(s.detail)));li.append(body);steps.append(li);
  }
  host.append(steps);
  if(r.transport)host.append(el('p',r.transport==='MCP stdio'?tr('Локальный протокол MCP stdio'):tr('Протокол')+': '+r.transport));
  if(Number.isFinite(r.elapsed_seconds))host.append(el('p',tr('Время обработки')+': '+r.elapsed_seconds+' '+tr('с')+' · MCP: '+(r.tools_called||[]).join(', ')));
  if(r.candidate){
   const c=r.candidate,card=el('div',undefined,'ag-summary'),locale=language()==='en'?'en-GB':'ru-RU';
   card.append(el('small','Проверьте предложенные условия'),el('strong',new Intl.NumberFormat(locale,{style:'currency',currency:'RUB'}).format(c.amount/100)),
    el('p',`${tr(kindNames[c.kind]||c.kind)} · ${c.deadline} ${tr('дн.')} · ${tr(r.before.ok?'Без исправлений':'Правила восстановлены')}`));host.append(card);
  }
  for(const [name,trace] of Object.entries(r.initial_graph?.counterexamples||{})){
   const det=el('details');det.append(el('summary',tr(name)),el('pre',JSON.stringify(trace,null,2)));host.append(det);
  }
  if(r.audit){host.append(el('h3','Проверка сценариев'));for(const a of r.audit.traces){
   const row=el('div',undefined,'ag-trace');row.append(el('span',a.name),el('b',tr(stateNames[a.final]||a.final)));host.append(row);
  }}
  if(r.independent_critic){
   host.append(el('h3','Независимый критик · MCP'),el('p',r.independent_critic.verdict.ok?'Повторная проверка пройдена':'Контракт заблокирован'));
   if(r.independent_critic.criticism)host.append(generated(r.independent_critic.criticism.answer));
  }
  if(r.recommendation)host.append(el('h3',tr('Рекомендация')+' · '+r.recommendation.mode),generated(r.recommendation.answer));
  $('agActions').hidden=!r.candidate;
 }
 window.addEventListener('rg:preferences',()=>{renderConnection();if(result)render(result)});
 $('agForm').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;result=null;$('agActions').hidden=true;$('agRun').disabled=true;$('agResult').replaceChildren(el('div','Агент выполняет проверку…','ag-loading'));try{const amount=$('agSource').value==='ai'?0:toKopecks($('agAmount').value);const response=await fetch('/api/agent',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source:$('agSource').value,intent:$('agIntent').value,kind:$('agKind').value,amount,deadline:Number($('agDeadline').value),trap:$('agTrap').value||null,recommend:$('agRecommend').checked})});const raw=await response.text();let r;try{r=JSON.parse(raw)}catch{throw Error(tr('Сервер вернул некорректный ответ')+' (HTTP '+response.status+').')}if(!response.ok)throw Error(r.error||tr('Ошибка сервера'));result=r;render(r)}catch(e){$('agResult').replaceChildren(el('p',e.message,'ag-warning'))}finally{busy=false;$('agRun').disabled=false}};
 $('agExport').onclick=()=>{if(!result)return;const u=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='rubleguard-agent-report.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};
 $('agApply').onclick=async()=>{const candidate=result?.candidate;if(!candidate||!await window.rgConfirm(tr('Открыть черновик в конструкторе?'),tr('Открыть'),tr('Сверьте сумму, тип и срок. Несохранённые изменения будут заменены.'))||candidate!==result?.candidate)return;try{sessionStorage.setItem('rg-agent-transfer',JSON.stringify(result.candidate));location.assign('/advanced?agent=1#workspace')}catch(e){window.rgNotify('Не удалось передать контракт. Скачайте отчёт.')}};
 if(studio&&new URLSearchParams(location.search).get('agent')==='1'){try{const raw=sessionStorage.getItem('rg-agent-transfer');sessionStorage.removeItem('rg-agent-transfer');if(raw){const c=JSON.parse(raw);$('kind').value=c.kind;$('amount').value=c.amount/100;$('deadline').value=c.deadline;$('trap').value='';$('dsl').value=JSON.stringify(c,null,2);$('dealName').value=tr('Контракт агента');invalidate();refreshReadable();updateAmount();draftNotice('Контракт агента загружен. Проверьте условия и нажмите «Проверить контракт».')}}catch(e){console.warn('Agent transfer unavailable')}history.replaceState(null,'','/advanced#workspace')}
})();
