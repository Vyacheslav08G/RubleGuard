const $=id=>document.getElementById(id);
let contract=null,state='locked',dayLast=0,simulationEvents=[],simBusy=false,simEpoch=0,lastBalances={escrow:0,buyer:0,seller:0};
const events={
 delivery:['delivery_confirmed','buyer'],
 service:['service_accepted','buyer'],
 milestone:['milestone_accepted','buyer'],
 deposit:['asset_returned','buyer'],
 conditional:['condition_confirmed','oracle'],
 escrow_delivery:['CONFIRM_DELIVERY','buyer'],
 milestone_service:['APPROVE_TRANCHE','buyer'],
 rental_deposit:['ASSET_RETURNED_OK','buyer'],
 crowdfund_refund:['GOAL_REACHED','clock'],
 conditional_recurring:['CONFIRM_STEP','oracle']
};
const simStateNames={created:'создан',locked:'в резерве',partial:'частичная выплата',disputed:'спор открыт',paid:'выплата продавцу',refunded:'возврат покупателю',cancelled:'отменён'};

async function api(path,data={}){
 const r=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 const raw=await r.text();
 let j;
 try{j=JSON.parse(raw)}catch{throw Error('Сервер вернул некорректный ответ (HTTP '+r.status+').')}
 if(!r.ok)throw Error(j.error||'HTTP '+r.status);
 return j;
}

function syncArbiterButtons(){
 const hide=!(contract&&state==='disputed');
 if($('arbiterRelease'))$('arbiterRelease').hidden=hide;
 if($('arbiterRefund'))$('arbiterRefund').hidden=hide;
}

function setSimEmpty(){
 const el=$('simStatus');
 if(!el)return;
 el.className='notice';
 el.replaceChildren(document.createTextNode('Сначала проверьте контракт в '));
 const a=document.createElement('a');
 a.href='#workspace';
 a.textContent='конструкторе';
 el.append(a,document.createTextNode('.'));
}

function setSimStatus(text,ok=null){
 const el=$('simStatus');
 if(!el)return;
 el.textContent=text;
 el.className=ok===null?'notice':'notice '+(ok?'good':'bad');
}

function message(id,s,ok){
 $(id).textContent=s;
 $(id).className='notice '+(ok?'good':'bad');
 window.onLabStateChange?.('message',{id,text:s,ok});
}

function money(n){return (n/100).toLocaleString('ru-RU')+' ₽';}

function show(b){
 lastBalances={escrow:b.escrow||0,buyer:b.buyer||0,seller:b.seller||0};
 for(const k of ['escrow','buyer','seller'])$(k).textContent=money(lastBalances[k]);
 window.onLabStateChange?.('balances',lastBalances);
}

function log(s){$('log').textContent=s+'\n'+$('log').textContent;}

function reset(){
 if(!contract){syncArbiterButtons();setSimEmpty();return;}
 state='locked';dayLast=0;
 simulationEvents=contract.version===2?[{type:'FUND',actor:'buyer',amount_kopecks:contract.amount,days_elapsed:0}]:[];
 $('day').value=0;
 syncArbiterButtons();
 show({escrow:contract.amount,buyer:0,seller:0});
 $('log').textContent='Средства зарезервированы (виртуально).';
 setSimStatus(`Контракт допущен. В резерве ${money(contract.amount)}. Выберите событие ниже.`,true);
 window.onLabStateChange?.('reset');
}

$('suggest').onclick=()=>{
 const t=$('intent').value.toLowerCase().replace(/ё/g,'е');
 const kindRules=[
  ['delivery',/(?:^|[^\p{L}])(?:поставк\p{L}*|доставк\p{L}*|товар\p{L}*|ноутбук\p{L}*|мебел\p{L}*|велосипед\p{L}*|смартфон\p{L}*|телефон\p{L}*|курьер\p{L}*|покупк\p{L}*)/u],
  ['service',/(?:^|[^\p{L}])(?:услуг\p{L}*|ремонт\p{L}*|дизайн\p{L}*|разработ\p{L}*|настройк\p{L}*|лендинг\p{L}*|монтаж\p{L}*|консультац\p{L}*)/u],
  ['milestone',/(?:^|[^\p{L}])(?:этап\p{L}*|транш\p{L}*|спринт\p{L}*)/u],
  ['deposit',/(?:^|[^\p{L}])(?:залог\p{L}*|возврат\p{L}*\s+имуществ\p{L}*|аренд\p{L}*|прокат\p{L}*)/u],
  ['conditional',/(?:^|[^\p{L}])(?:внешн\p{L}+\s+услови\p{L}*|оракул\p{L}*|доверенн\p{L}+\s+источник\p{L}*)/u]
 ];
 const matched=kindRules.filter(([,re])=>re.test(t)).map(([k])=>k);
 if(matched.length===1)$('kind').value=matched[0];
 const m=t.match(/(?:^|[^\d.,+-])(\d[\d\s]*)(?:[.,](\d{1,2}))?\s*(тыс\.?|тысяч[аи]?)?\s*(?:₽|руб)/);
 if(m){
  const raw=Number(m[1].replace(/\s/g,'')+'.'+(m[2]||'0'));
  if(Number.isFinite(raw)&&raw>0)$('amount').value=String(m[3]?Math.round(raw*1000):raw);
 }
 const d=t.match(/(\d+)\s*(?:дн|день)/);
 if(d)$('deadline').value=d[1];
 if(matched.length>1){
  message('message','В описании есть признаки нескольких типов — выберите тип вручную.',false);
 }else{
  message('message','Параметры предложены эвристикой. Подтвердите их вручную.',true);
 }
};

$('compile').onclick=async()=>{
 try{
  contract=null;
  const parts=$('amount').value.match(/^(\d+)(?:\.(\d{1,2}))?$/);
  if(!parts)throw Error('Укажите сумму с точностью до копейки.');
  const amount=Number(parts[1]+(parts[2]||'').padEnd(2,'0'));
  const c=await api('compose',{intent:$('intent').value,kind:$('kind').value,amount,deadline:Number($('deadline').value),trap:$('trap').value||null});
  $('dsl').value=JSON.stringify(c,null,2);
  message('message','Контракт сформирован. Запустите проверку.',true);
  $('verdict').textContent='Ожидает проверки';
  $('verdict').className='notice';
  setSimEmpty();
  window.onLabStateChange?.('compile');
 }catch(e){
  message('message',e.message,false);
  if(/тип сделки/i.test(e.message))$('kind').focus();
 }
};

$('dsl').oninput=()=>{
 contract=null;state='locked';dayLast=0;simulationEvents=[];simEpoch++;lastBalances={escrow:0,buyer:0,seller:0};$('day').value=0;
 syncArbiterButtons();
 $('log').textContent='Повторите проверку контракта.';
 $('verdict').textContent='Изменено — повторите проверку';
 $('verdict').className='notice';
 setSimEmpty();
 window.onLabStateChange?.('dsl');
};

$('check').onclick=async()=>{
 contract=null;
 try{
  const raw=$('dsl').value,c=JSON.parse(raw),r=await api('verify',{contract:c});
  if($('dsl').value!==raw)return;
  if(r.verdict.ok){contract=c;reset();}
  else setSimEmpty();
  message('verdict',(r.verdict.ok?'Допущен. ':'Отклонён. ')+r.attacks.join(' • '),r.verdict.ok);
 }catch(e){
  setSimEmpty();
  message('verdict',e.message,false);
 }
};

async function step(mode){
 if(simBusy)return;
 if(!contract){
  log('Сначала проверьте контракт');
  setSimEmpty();
  return;
 }
 simBusy=true;const epoch=simEpoch;
 try{
  const day=mode==='timeout'?Math.max(contract.deadline,dayLast,Number($('day').value)):Number($('day').value);
  if(!Number.isSafeInteger(day)||day<0)throw Error('Введите целый неотрицательный день сделки.');
  if(day<dayLast)throw Error('Нельзя перематывать время назад');
  const pair=events[contract.kind];
  if(!pair)throw Error('Неподдерживаемый тип контракта: '+contract.kind);
  const isV2=contract.version===2;
  let [event,actor]=pair;
  if(mode==='timeout'){event=isV2?'TIMEOUT_EXPIRED':'timeout';actor='clock';}
  if(mode==='attack')actor='seller';
  if(mode==='dispute'){event=isV2?'OPEN_DISPUTE':'dispute_opened';actor='buyer';}
  if(mode==='arbiter_release'){event=isV2?'ARBITER_RELEASE':'dispute_release';actor='arbiter';}
  if(mode==='arbiter_refund'){event=isV2?'ARBITER_REFUND':'dispute_refund';actor='arbiter';}
  const snapshot=contract;
  const evPayload=isV2?{event,actor,days_elapsed:day}:{event,actor,day};
  const next=[...simulationEvents,evPayload];
  const r=await api('simulate',{contract:snapshot,events:next});
  if(contract!==snapshot||epoch!==simEpoch)return;
  simulationEvents=next;
  const prevState=state;
  log(`День ${day}: ${event} / ${actor}: ${state} → ${r.state}`);
  state=r.state;dayLast=day;$('day').value=day;syncArbiterButtons();show(r.balances);
  const reasonMap={
   accept:'Условие исполнено',
   timeout:'Истёк срок возврата',
   dispute:'Открыт спор',
   arbiter_release:'Решение арбитра: выплата продавцу',
   arbiter_refund:'Решение арбитра: возврат покупателю',
   attack:r.state===prevState?'Отклонено: продавец не может подтвердить выполнение':'Выполнено'
  };
  setSimStatus(
   `День ${day}: ${reasonMap[mode]||event} (${simStateNames[r.state]||r.state}). В резерве ${money(r.balances.escrow)}, покупателю ${money(r.balances.buyer)}, продавцу ${money(r.balances.seller)}.`,
   mode!=='attack'||r.state===prevState
  );
 }catch(e){
  log(e.message);
  setSimStatus(e.message,false);
 }finally{
  simBusy=false;
 }
}

$('accept').onclick=()=>step('accept');
$('timeout').onclick=()=>step('timeout');
$('attack').onclick=()=>step('attack');
$('openDispute').onclick=()=>step('dispute');
if($('arbiterRelease'))$('arbiterRelease').onclick=()=>step('arbiter_release');
if($('arbiterRefund'))$('arbiterRefund').onclick=()=>step('arbiter_refund');
$('reset').onclick=()=>{simEpoch++;reset();};

$('bench').onclick=async()=>{
 const button=$('bench'),results=$('benchmarkResults'),rows=$('rows');
 if(button.disabled)return;
 button.disabled=true;
 results.hidden=true;
 rows.replaceChildren();
 $('score').className='notice';
 $('score').textContent='Запускаем тестовый набор…';
 window.dispatchEvent(new Event('rg:benchmark-start'));
 try{
  const r=await api('benchmark'),table=document.createDocumentFragment();
  for(const x of r.rows){
   const tr=document.createElement('tr');
   for(const s of [x.kind,({circular:'Круговая блокировка',contradiction:'Противоречие',no_exit:'Без выхода'}[x.trap]||x.trap||'Норма'),x.correct?'✓ Верно':'Ошибка']){
    const td=document.createElement('td');td.textContent=s;tr.append(td);
   }
   table.append(tr);
  }
  rows.append(table);
  window.__rgLastBenchmark=r;
  window.dispatchEvent(new CustomEvent('rg:benchmark',{detail:r}));
  results.hidden=false;
  message('score',`${r.correct} / ${r.total} верных вердиктов. Свойства: ${r.property_passed}/${r.property_checks}. Интервью: ${r.interviews_correct}/${r.total}.`,r.correct===r.total);
 }catch(e){
  message('score',e.message,false);
 }finally{
  button.disabled=false;
 }
};
