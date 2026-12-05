'use strict';
const $=id=>document.getElementById(id), E=(tag,text,cls)=>{let e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
let landingDraft=null;
let user=null, tasks=[], selected=null, registration=false,busy=false,configured=false,refreshSeq=0,polling=false,archiveOffset=0,newConversation=false;
const kinds={delivery:'Поставка',service:'Услуги',milestone:'Этап работ',deposit:'Оплата за возврат имущества',conditional:'Внешнее условие'};
const liveExample='Хочу купить ноутбук с рук за 45 000 рублей. Оплата после подтверждения получения покупателем. Если за 7 дней товар не получен, вернуть деньги.';
const offlineExample='Поставка на 45000 рублей, возврат через 7 дней';
const roles={delivery:'Покупатель',service:'Покупатель',milestone:'Покупатель',deposit:'Покупатель',conditional:'Доверенный источник'};
const states={interviewing:'Уточняем условия',queued:'Ожидает проверки',running:'Агент проверяет сделку',ready:'Проверка завершена',needs_review:'Нужна ручная проверка',monitoring:'Ожидаем подтверждение сделки',completed:'Завершено',failed:'Остановлено',cancelled:'Отменено'};
const toolNames={compose_contract:'Создание правил оплаты',verify_contract:'Проверка правил',critic:'Независимая проверка',repair_contract:'Исправление',simulate_contract:'Проверка выплаты и возврата',search_knowledge:'Поиск источников',finish:'Итоговый допуск'};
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
async function api(path,data){let r;try{r=await fetch(path,{credentials:'same-origin',...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,...(user&&path.startsWith('/api/account/')?{owner_id:user.id}:{})})})})}catch{throw Error('Нет связи с сервером. Проверьте интернет. Перед повтором действия проверьте историю сделок.')}let d;try{d=await r.json()}catch{const e=Error(`Сервер недоступен или перегружен (HTTP ${r.status})`);e.status=r.status;throw e}if(!r.ok){let e=Error(d.error||'Ошибка запроса');e.status=r.status;throw e}return d}
function msg(t,err=false){$('status').textContent=t;$('status').classList.toggle('error',err)}
function button(text,fn,primary=false){let b=E('button',text,primary?'primary':'quiet');b.type='button';b.onclick=()=>action(fn);return b}
async function action(fn){if(busy)return;busy=true;msg('Выполняется…');try{await fn();msg('')}catch(e){msg(e.message,true)}finally{busy=false}}
let emailRequired=false,emailChallenge=null,authBusy=false;
const weakPasswords=new Set(['123456789012','123456789012345','qwerty123456','password1234','password12345','qwertyuiop123','qwertyuiopasdf','administrator','passwordpassword','1234567890qwerty','111111111111']);
function passwordHints(){
 const value=$('password').value,compact=value.trim().toLowerCase(),login=$('login').value.trim().toLowerCase(),n=Array.from(value).length,confirm=$('passwordConfirm').value;
 const rule=(id,ok,label)=>{const el=$(id);el.dataset.ok=String(ok);el.textContent=(ok?'✓ ':'○ ')+label};
 rule('pwLength',n>=12&&n<=128,'От 12 до 128 символов ('+n+' / 12 минимум)');
 rule('pwVariety',new Set(compact).size>=4,'Не менее 4 разных символов');
 rule('pwLogin',!!compact&&compact!==login,'Не совпадает с логином');
 rule('pwCommon',!!compact&&!weakPasswords.has(compact),'Не входит в список распространённых слабых паролей');
 const match=$('passwordMatch');match.dataset.ok=String(!!confirm&&value===confirm);match.textContent=!confirm?'Введите пароль повторно.':value===confirm?'✓ Пароли совпадают.':'○ Пароли пока не совпадают.';
}

function openAuth(){authMode();$('loginDialog').showModal()}
$('account').onclick=()=>user?action(async()=>{stopVoice();await api('/api/account/logout',{});user=null;tasks=[];renderedHistorySignature=null;summaryCache.clear();selected=null;newConversation=false;await refreshUser()}):openAuth();$('guestLogin').onclick=openAuth;$('closeAuth').onclick=()=>{if(!authBusy)$('loginDialog').close()};$('loginDialog').addEventListener('cancel',e=>{if(authBusy)e.preventDefault()});function authMode(){
 const p=$('password'),verify=!!emailChallenge;
 $('authTitle').textContent=verify?'Подтвердите почту':registration?'Создать аккаунт':'Вход';
 $('authIntro').textContent=verify?'Введите код из письма. Аккаунт будет создан после подтверждения.':registration?'Придумайте логин и надёжный пароль.':'Войдите, чтобы продолжить работу со сделками.';
 $('authSubmit').textContent=verify?'Подтвердить код':registration?(emailRequired?'Получить код':'Создать аккаунт'):'Войти';
 $('authSwitch').textContent=verify?'Начать регистрацию заново':registration?'Уже есть аккаунт':'Создать аккаунт';
 p.autocomplete=registration?'new-password':'current-password';p.minLength=registration?12:10;
 $('regName').hidden=$('regConfirm').hidden=!registration||verify;
 $('regEmail').hidden=!registration||!emailRequired||verify;
 $('regCode').hidden=!verify;
 $('emailAddress').required=registration&&emailRequired&&!verify;
 $('passwordConfirm').required=registration&&!verify;
 $('emailCode').required=verify;
 for(const id of ['login','password','passwordConfirm','displayName','emailAddress'])$(id).disabled=verify;
 $('login').required=p.required=!verify;
 $('passwordHint').textContent=registration?'12–128 символов. Допустимы буквы, цифры и спецсимволы, в том числе кириллица. Используйте уникальный пароль, не совпадающий с логином.':'При входе используйте ваш существующий пароль.';
 $('passwordRules').hidden=!registration||verify;
 p.placeholder=registration?'Придумайте пароль от 12 символов':'Введите пароль';
 passwordHints();$('authError').textContent='';
}
$('authSwitch').onclick=()=>{if(authBusy)return;if(emailChallenge){emailChallenge=null;registration=true}else registration=!registration;$('password').value=$('passwordConfirm').value=$('emailCode').value='';authMode()};
$('showPassword').onchange=()=>{$('password').type=$('passwordConfirm').type=$('showPassword').checked?'text':'password'};
$('login').oninput=$('passwordConfirm').oninput=$('password').oninput=passwordHints;
$('loginDialog').addEventListener('close',()=>{$('password').value=$('passwordConfirm').value=$('emailCode').value='';$('showPassword').checked=false;$('showPassword').onchange();emailChallenge=null;authMode()});
$('auth').onsubmit=async e=>{
 e.preventDefault();if(authBusy)return;
 if(!emailChallenge&&!/^[A-Za-z0-9][A-Za-z0-9_.-]{2,39}$/.test($('login').value.trim())){$('authError').textContent='Логин: 3–40 латинских букв, цифр, точек, дефисов или _. Без пробелов.';return}
 if(!emailChallenge&&registration&&$('password').value!==$('passwordConfirm').value){$('authError').textContent='Пароли не совпадают.';return}
 if(emailChallenge&&!/^[0-9]{6}$/.test($('emailCode').value.trim())){$('authError').textContent='Введите 6 цифр из письма.';return}
 authBusy=true;$('authSubmit').disabled=$('authSwitch').disabled=$('closeAuth').disabled=true;$('authError').textContent='Обрабатываем запрос…';
 try{
  const path=emailChallenge?'register/confirm':registration?'register':'login';
  const data=emailChallenge?{challenge:emailChallenge,code:$('emailCode').value.trim()}:{login:$('login').value,password:$('password').value,...(registration?{name:$('displayName').value,password_confirmation:$('passwordConfirm').value,email:$('emailAddress').value}:{})};
  const d=await api('/api/account/'+path,data);
  if(d.verification_required){emailChallenge=d.challenge;$('password').value=$('passwordConfirm').value='';authMode();$('emailCode').focus();return}
  user=d.user;$('password').value='';$('loginDialog').close();await refreshUser()
 }catch(e){$('authError').textContent=e.message}
 finally{authBusy=false;$('authSubmit').disabled=$('authSwitch').disabled=$('closeAuth').disabled=false}
};
function clearWorkspace(){stopVoice();refreshSeq++;tasks=[];selected=null;newConversation=false;archiveOffset=0;renderedTaskId=null;renderedTaskSignature=null;renderedHistorySignature=null;summaryCache.clear();$('quickIntent').value=$('quickFile').value=$('watchDraft').value='';$('watchName').value='Контракт для аудита';$('watchEnabled').checked=false;$('watchBadge').textContent='Выключен';$('watchMode').value='offline';$('taskView').value='active';$('archiveNext').hidden=$('archivePrev').hidden=true;$('watchPanel').open=false;updateFileStatus();$('tasks').replaceChildren();$('detail').replaceChildren();$('detail').hidden=true;$('empty').hidden=false;$('sourceToken').value='';if($('sourceDialog').open)$('sourceDialog').close()}
async function refreshUser(){const account=await api('/api/account/me');if(user?.id!==account.user?.id)clearWorkspace();user=account.user;emailRequired=!!account.email_required;$('account').textContent=user?'Выйти · '+user.login:'Войти';$('guest').hidden=!!user;$('work').hidden=!user;if(user){await refresh(true);await refreshWatch(true);if(landingDraft){const draft=landingDraft;landingDraft=null;openLandingDeal(draft.text,draft.voice)}}else{clearWorkspace();$('watchHistory').replaceChildren();$('watchSummary').textContent='';$('sourceToken').value='';if($('sourceDialog').open)$('sourceDialog').close();$('tasks').replaceChildren();$('detail').replaceChildren();$('detail').hidden=true;$('empty').hidden=false}}
function showTerms(host,t){const box=E('section',undefined,'rg-result-section');box.append(E('h4','Условия сделки'));const g=E('div',undefined,'term-grid');for(const [label,value] of [['Тип сделки',kinds[t.kind]],['Сумма',rub(t.amount)],['Срок возврата',t.deadline+' дн.'],['Подтверждает',roles[t.kind]],['При успехе','Выплата продавцу'],['При просрочке','Возврат покупателю']]){let v=E('div');v.append(E('small',label),E('strong',value));g.append(v)}box.append(g);host.append(box);if(t.kind==='deposit')host.append(E('p','Это оплата за возврат имущества, не классический возвратный залог.','muted'))}
function hasUnsent(){return !$('empty').hidden?!!($('quickIntent').value.trim()||$('quickFile').files.length):Array.from($('detail').querySelectorAll('textarea')).some(el=>el.value.trim())}
function mayNavigate(){if(busy)return false;if(activeRecording){msg('Сначала завершите или отмените запись.',true);return false}return !hasUnsent()||confirm('Есть неотправленный текст или файл. Перейти и отказаться от него?')}
function disclosure(title){const d=E('details');d.append(E('summary',title));return d}
function jsonBox(host,title,value){let d=E('details');d.append(E('summary',title),E('pre',JSON.stringify(value,null,2)));host.append(d)}
async function refresh(force=false){if(!user||voiceBusy())return;if(!force&&busy)return;let id=user.id,seq=++refreshSeq;let result;try{result=await api($('taskView').value==='archive'?'/api/account/agent-tasks/archive?offset='+archiveOffset:'/api/account/agent-tasks')}catch(e){if(e.status===401&&user&&user.id===id){stopVoice();user=null;tasks=[];renderedHistorySignature=null;summaryCache.clear();selected=null;await refreshUser();return}throw e}if(!user||user.id!==id||seq!==refreshSeq||voiceBusy()||(!force&&busy))return;tasks=result.tasks;$('archiveNext').hidden=$('taskView').value!=='archive'||tasks.length<100;$('archivePrev').hidden=$('taskView').value!=='archive'||archiveOffset===0;if(!newConversation&&!tasks.some(t=>t.id===selected))selected=tasks[0]?.id||null;let t=tasks.find(t=>t.id===selected);const historySignature=JSON.stringify([selected,tasks.map(a=>[a.id,a.status,a.terms?.kind,a.proposal?.kind,a.origin?.kind])]);if(historySignature!==renderedHistorySignature){renderedHistorySignature=historySignature;$('tasks').replaceChildren();for(const a of tasks){let b=E('button',kinds[a.terms?.kind||a.proposal?.kind]||'Новая сделка','task-item'+(a.id===selected?' active':''));b.append(E('small',(a.origin?.kind==='proactive'?'Автоаудит · ':'')+(states[a.status]||a.status)));b.onclick=()=>{if(a.id===selected&&!newConversation)return;if(!mayNavigate())return;stopVoice();$('quickIntent').value=$('quickFile').value='';updateFileStatus();newConversation=false;selected=a.id;refresh(true).catch(e=>msg(e.message,true))};$('tasks').append(b)}}const signature=t?JSON.stringify(t):null;const editing=$('detail').contains(document.activeElement)&&document.activeElement?.matches('textarea,input,select')||Array.from($('detail').querySelectorAll('textarea')).some(el=>el.value.trim());if(!force&&editing&&renderedTaskId===t?.id)return;if(force||(t?(renderedTaskId!==t.id||renderedTaskSignature!==signature):$('empty').hidden))render(t)}
async function uploadDocument(file,message,mode){
 if(!file||file.size<1||file.size>512*1024)throw Error('Выберите файл до 512 КБ.');
 const bytes=new Uint8Array(await file.arrayBuffer());let binary='';
 for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
 const result=await api('/api/account/agent-tasks/document',{name:file.name,file:btoa(binary),message:message||'Проверь и исправь контракт, проверь выплату и возврат.',mode});
 newConversation=false;$('taskView').value='active';archiveOffset=0;selected=result.id;await refresh(true);
}
function downloadLocal(name,text,type='application/json'){const url=URL.createObjectURL(new Blob([text],{type}));const a=E('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
const VOICE_SECONDS=60;
let activeSpeech=null,activeRecording=null,voiceEpoch=0;
let renderedTaskId=null,renderedTaskSignature=null,renderedHistorySignature=null;
const summaryCache=new Map();
function voiceBusy(){return !!(activeRecording||activeSpeech)}
function stopVoice(){
 voiceEpoch++;
 if(activeRecording)activeRecording.cancel();
 const speech=activeSpeech;activeSpeech=null;
 if(speech)speech.cancel();
 if(window.speechSynthesis)window.speechSynthesis.cancel();
}
function serverVoice(host,input){
 const notice=host.querySelector('small')||E('small','Нажимая «Продиктовать сделку», вы разрешаете отправить до 60 секунд аудио на RubleGuard для локального распознавания. Не диктуйте секреты.');
 notice.setAttribute('role','status');
 const button=host.querySelector('button')||E('button','🎙 Продиктовать сделку','quiet rg-mic-button');
 const cancel=E('button','Отменить','quiet');cancel.type='button';cancel.hidden=true;
 button.disabled=false;button.type='button';button.setAttribute('aria-pressed','false');
 const Audio=window.AudioContext||window.webkitAudioContext;
 if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||!Audio){button.disabled=true;notice.textContent='Голосовой ввод недоступен: нужен HTTPS и поддержка микрофона.';}
 button.onclick=async()=>{
  if(activeRecording?.button===button){if(activeRecording.phase==='recording')activeRecording.finish();return}
  if(!user||busy)return;
  stopVoice();
  const owner=user.id,epoch=voiceEpoch;
  let context=null,stream=null,source=null,processor=null,mute=null,timer=null,permissionTimer=null,requestTimer=null,chunks=[],length=0,ended=false,requestController=null,interrupted=false,transport='legacy';
  const session={button,phase:'permission',cancel:()=>abort(),finish:()=>finish()};
  activeRecording=session;
  const current=()=>activeRecording===session&&voiceEpoch===epoch&&user?.id===owner&&input.isConnected;
  const reset=()=>{button.textContent='🎙 Продиктовать сделку';button.setAttribute('aria-pressed','false');button.disabled=false;cancel.hidden=true;cancel.onclick=null;};
  function cleanup(){
   clearTimeout(timer);clearTimeout(permissionTimer);
   if(processor){if(processor.port){processor.port.onmessage=null;try{processor.port.close()}catch{}}else processor.onaudioprocess=null;try{processor.disconnect()}catch{}}
   if(source)try{source.disconnect()}catch{}
   if(mute)try{mute.disconnect()}catch{}
   if(stream)stream.getTracks().forEach(t=>{t.onended=null;t.stop()});
   if(context&&context.state!=='closed')context.close().catch(()=>{});
  }
  function release(){if(activeRecording===session)activeRecording=null;clearTimeout(requestTimer);chunks=[];reset()}
  function abort(message='Запись отменена.'){
   if(ended&&activeRecording!==session)return;
   ended=true;if(requestController)requestController.abort();cleanup();release();notice.textContent=message;
  }
  async function finish(){
   if(ended||session.phase!=='recording')return;
   ended=true;session.phase='transcribing';const rate=context.sampleRate;
   cleanup();button.disabled=true;button.textContent='Распознаю…';button.setAttribute('aria-pressed','false');notice.textContent='Распознаю речь на сервере…';
   if(length<rate/4){release();notice.textContent='Запись слишком короткая. Говорите не менее секунды.';return}
   try{
    const samples=new Float32Array(length);let off=0;for(const chunk of chunks){samples.set(chunk,off);off+=chunk.length}
    const n=Math.min(VOICE_SECONDS*16000,Math.floor(length*16000/rate)),pcm=new Uint8Array(n*2),view=new DataView(pcm.buffer);
    for(let i=0;i<n;i++){const start=Math.floor(i*rate/16000),end=Math.max(start+1,Math.floor((i+1)*rate/16000));let sum=0,count=0;for(let j=start;j<Math.min(end,length);j++){sum+=samples[j];count++}const v=Math.max(-1,Math.min(1,count?sum/count:0));view.setInt16(i*2,Math.round(v<0?v*32768:v*32767),true)}
    let binary='';for(let i=0;i<pcm.length;i+=8192)binary+=String.fromCharCode(...pcm.subarray(i,i+8192));
    requestController=new AbortController();requestTimer=setTimeout(()=>requestController.abort(),120000);
    const response=await fetch('/api/account/speech',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({pcm:btoa(binary),owner_id:owner}),signal:requestController.signal});
    let r;try{r=await response.json()}catch{throw Error('Сервер распознавания недоступен (HTTP '+response.status+').')}
    if(!response.ok)throw Error(r.error||'Ошибка распознавания.');
    if(current()){input.value=(input.value.trim()+' '+r.text).trim().slice(0,input.maxLength>0?input.maxLength:2000);notice.textContent=(interrupted?'Микрофон отключился; сохранена записанная часть. ':'Речь распознана. ')+'Проверьте текст перед отправкой.';input.focus()}
   }catch(e){if(current())notice.textContent=e.name==='AbortError'?'Превышено время ожидания распознавания. Попробуйте короткую запись.':e.message}
   finally{if(activeRecording===session)release()}
  }
  cancel.hidden=false;cancel.onclick=()=>session.cancel();
  button.disabled=true;button.textContent='Ожидаю разрешение…';notice.textContent='Разрешите микрофон в запросе браузера.';
  try{
   permissionTimer=setTimeout(()=>abort('Разрешение микрофона не получено. Повторите попытку.'),60000);
   const permission=navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true},video:false});
   permission.then(s=>{if(ended)s.getTracks().forEach(t=>t.stop())},()=>{});
   context=new Audio();const resumed=context.resume();resumed.catch(()=>{});
   stream=await permission;
   if(!current()){stream.getTracks().forEach(t=>t.stop());cleanup();return}
   await resumed;
   if(!current()){cleanup();return}
   if(context.state!=='running')await context.resume();
   if(!current()){cleanup();return}
   if(context.state!=='running')throw Error('AudioContext suspended');
   source=context.createMediaStreamSource(stream);mute=context.createGain();mute.gain.value=0;
   const capture=data=>{
    if(ended||session.phase!=='recording'||!data?.length)return;
    const remaining=Math.max(0,Math.floor(context.sampleRate*VOICE_SECONDS)-length);
    if(remaining){const copy=new Float32Array(data.subarray(0,remaining));chunks.push(copy);length+=copy.length}
    const seconds=Math.floor(length/context.sampleRate);
    if(seconds!==session.seconds){session.seconds=seconds;notice.textContent='Слушаю… '+seconds+' / '+VOICE_SECONDS+' сек. Нажмите «Завершить запись». '}
    if(length>=context.sampleRate*VOICE_SECONDS)session.finish()
   };
   // AudioWorklet keeps capture off the busy UI thread. Older browsers retain PCM fallback.
   if(context.audioWorklet&&window.AudioWorkletNode){
    try{
     await context.audioWorklet.addModule('/voice-capture.js?v=47');
     if(!current()){cleanup();return}
     processor=new window.AudioWorkletNode(context,'rg-voice-capture',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1]});
     processor.port.onmessage=e=>capture(e.data);transport='worklet';
    }catch(e){if(!current()){cleanup();return}processor=null}
   }
   if(!processor){processor=context.createScriptProcessor(4096,1,1);processor.onaudioprocess=e=>capture(e.inputBuffer.getChannelData(0))}
   if(!current()){cleanup();return}
   clearTimeout(permissionTimer);
   stream.getTracks().forEach(t=>{t.onended=()=>{if(ended)return;if(length>=context.sampleRate/4){interrupted=true;session.finish()}else abort('Микрофон отключён до записи. Проверьте устройство и разрешения.')}});
   source.connect(processor);processor.connect(mute);mute.connect(context.destination);
   session.phase='recording';session.seconds=0;button.disabled=false;button.textContent='■ Завершить запись';button.setAttribute('aria-pressed','true');notice.textContent='Слушаю… 0 / '+VOICE_SECONDS+' сек.';
   timer=setTimeout(()=>{if(length<context.sampleRate/4)abort('Микрофон не передал звук. Проверьте выбранное устройство.');else session.finish()},VOICE_SECONDS*1000);
  }catch(e){if(activeRecording!==session)return;const errors={NotAllowedError:'Доступ к микрофону запрещён. Разрешите его в настройках сайта и операционной системы.',NotFoundError:'Микрофон не найден.',NotReadableError:'Микрофон занят другим приложением.',SecurityError:'Браузер заблокировал микрофон.'};abort(errors[e.name]||'Не удалось открыть микрофон: '+e.name)}
 };
 host.append(button,cancel,notice)
}
function speechChunks(text){
 const result=[];let rest=text.trim().slice(0,14000);
 while(rest){let end=rest.length<=220?rest.length:rest.lastIndexOf(' ',220);if(end<1)end=Math.min(rest.length,220);result.push(rest.slice(0,end));rest=rest.slice(end).trimStart()}
 return result;
}
function voiceOutput(host,getText){
 const controls=E('div',undefined,'actions'),play=E('button','🔊 Озвучить ответ','quiet'),stop=E('button','Остановить звук','quiet');
 play.type=stop.type='button';stop.disabled=true;
 const status=E('small');status.setAttribute('role','status');
 if(!window.speechSynthesis||!window.SpeechSynthesisUtterance){play.disabled=true;status.textContent='Озвучивание не поддерживается браузером.'}
 play.onclick=()=>{
  if(activeRecording){status.textContent='Сначала завершите запись.';return}const text=getText();if(!text.trim()){status.textContent='Ответ ещё не готов.';return}
  stopVoice();const chunks=speechChunks(text);let index=0,watchdog=null;
  const synth=window.speechSynthesis;
  const session={cancel:()=>{clearTimeout(watchdog);play.disabled=false;stop.disabled=true;status.textContent='Озвучивание остановлено.'}};
  activeSpeech=session;play.disabled=true;stop.disabled=false;
  const finish=message=>{if(activeSpeech!==session)return;activeSpeech=null;clearTimeout(watchdog);play.disabled=false;stop.disabled=true;status.textContent=message};
  const next=()=>{
   if(activeSpeech!==session)return;
   if(index>=chunks.length){finish('Озвучивание завершено.');return}
   const utterance=new SpeechSynthesisUtterance(chunks[index++]);session.utterance=utterance;utterance.lang='ru-RU';utterance.rate=1;
   const voices=synth.getVoices();const voice=voices.find(v=>v.lang.toLowerCase().startsWith('ru')&&v.localService)||voices.find(v=>v.lang.toLowerCase().startsWith('ru'));if(voice)utterance.voice=voice;
   utterance.onend=()=>{clearTimeout(watchdog);next()};
   utterance.onerror=e=>{finish('Не удалось озвучить ответ: '+(e.error||'ошибка синтеза')+'. Проверьте русский голос в системе.')};
   status.textContent='Воспроизведение '+index+' / '+chunks.length+'…';
   watchdog=setTimeout(()=>{if(activeSpeech===session){finish('Озвучивание не отвечает. Проверьте системный голос и попробуйте ещё раз.');synth.cancel()}},45000);
   try{synth.resume();synth.speak(utterance)}catch{finish('Не удалось запустить озвучивание.')}
  };
  next()
 };
 stop.onclick=()=>{if(activeSpeech)stopVoice()};controls.append(play,stop);host.append(controls,status)
}
serverVoice($('quickVoice'),$('quickIntent'));
window.addEventListener('pagehide',stopVoice);
// Permission prompts may temporarily hide a tab; cancellation is explicit.
function followup(host,t){
 const box=E('div',undefined,'rg-simulation-result');box.append(E('h3','Задать вопрос по результату'));
 const history=E('div'),form=E('form'),input=E('textarea');input.maxLength=500;input.placeholder='Например: что будет при просрочке или двойной выплате?';input.setAttribute('aria-label','Вопрос о проверенном контракте');
 const send=E('button','Спросить агента','primary');send.type='submit';let spoken='';
 const voice=E('div',undefined,'rg-voice');serverVoice(voice,input);
 form.append(input,voice,send);box.append(history,form);voiceOutput(box,()=>spoken);host.append(box);
 form.onsubmit=e=>{e.preventDefault();action(async()=>{if(activeRecording)throw Error('Сначала завершите распознавание или отмените запись.');stopVoice();const q=input.value.trim();if(!q||q.length>500)throw Error('Введите вопрос до 500 символов.');send.disabled=true;try{const r=await api('/api/account/agent-tasks/question',{id:t.id,question:q});history.append(E('div',q,'bubble user'),E('div',r.answer,'bubble rg-agent-reply'));spoken=r.answer;input.value=''}finally{send.disabled=false}})};
}
function detailedAnswer(host,t){
 const answer=E('div',undefined,'rg-simulation-result');answer.append(E('h3','Результат проверки — простыми словами'));
 const content=E('div');content.append(E('p','Подготавливаю объяснение…','muted'));answer.append(content);
 let spoken='';
 voiceOutput(answer,()=>spoken);host.append(answer);
 const owner=user?.id,key=String(owner)+':'+t.id+':'+JSON.stringify([t.status,t.steps,t.error,t.monitor]);
 const request=summaryCache.has(key)?Promise.resolve(summaryCache.get(key)):api('/api/account/agent-tasks/summary?id='+encodeURIComponent(t.id)).then(r=>{if(user?.id===owner){if(summaryCache.size>=24)summaryCache.delete(summaryCache.keys().next().value);summaryCache.set(key,r)}return r});
 request.then(r=>{
  if(!answer.isConnected||user?.id!==owner)return;
  content.replaceChildren();spoken=r.lines.map(l=>l.text).filter(s=>!s.includes('SHA-256')).join('. ');
  const preview=r.lines.slice(0,5),more=disclosure('Полный отчёт');
  for(const line of preview)content.append(E(line.heading?'h4':'p',line.text));
  if(r.lines.length>5){for(const line of r.lines.slice(5))more.append(E(line.heading?'h4':'p',line.text));content.append(more)}
 }).catch(e=>{if(answer.isConnected)content.replaceChildren(E('p',e.message,'error'))});
}
function documentActions(host,t){
 const ready=['ready','monitoring','completed'].includes(t.status)&&t.candidate&&t.verified&&t.critic&&t.simulated;
 if(!ready&&!['needs_review','failed'].includes(t.status))return;
 const download=E('section',undefined,'rg-result-section');download.append(E('h4','Скачать результат'),E('p','PDF удобно показать другому человеку. JSON содержит правила для технической работы. Остальные форматы — ниже.','muted'));const actions=E('div',undefined,'actions');
 const exportFile=async fmt=>{const r=await fetch('/api/account/agent-tasks/export?id='+encodeURIComponent(t.id)+'&format='+fmt,{credentials:'same-origin'});if(!r.ok){let detail;try{detail=(await r.json()).error}catch{}throw Error(detail||'Не удалось скачать результат.')}const url=URL.createObjectURL(await r.blob()),a=E('a');a.href=url;a.download='RubleGuard-'+(['json','csv'].includes(fmt)?'contract':'result')+'.'+fmt;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
 const originalFormat=t.document?.format?.slice(1);if(ready&&['json','docx','txt','md','csv'].includes(originalFormat))actions.append(button('Скачать результат в исходном формате ('+originalFormat.toUpperCase()+')',()=>exportFile(originalFormat),true));
 actions.append(button('Скачать отчёт (PDF)',()=>exportFile('pdf'),true));
 const more=disclosure('Другие форматы');const row=E('div',undefined,'actions');
 for(const fmt of ready?['docx','json','zip','txt','md','csv']:['docx','txt','md'])row.append(button(fmt.toUpperCase(),()=>exportFile(fmt)));
 more.append(row);download.append(actions,more);host.append(download);
 if(ready)followup(host,t);
 if(!ready||t.status!=='ready')return;
 const offer=E('div',undefined,'rg-simulation-result');offer.append(E('strong','Хотите, чтобы агент следил за контрактом?'),E('p','Сохранить проверенную модель и включить фоновый аудит всех сохранённых сделок этого аккаунта. Это не запускает выплату.','muted'));
 const watch=E('button','Сохранить и включить аудит','quiet');watch.type='button';watch.onclick=()=>action(async()=>{if(!confirm('Сохранить эту модель и включить аудит всех сохранённых сделок? Виртуальная выплата не запускается.'))return;await api('/api/account/agent-tasks/watch',{id:t.id});await refreshWatch(true);watch.disabled=true;watch.textContent='Аудит включён';});offer.append(watch);host.append(offer);
}
function renderTwoStages(host,t){
 const interviewing=t.status==='interviewing';
 const explicit=t.interview?.require_confirmation===true&&!interviewing;
 const audited=t.verified===true&&t.critic===true&&t.simulated===true&&(!t.require_llm_review||t.llm_review?.decision==='ok')&&['ready','monitoring','completed'].includes(t.status);
 const failed=['failed','needs_review','cancelled'].includes(t.status);
 const section=E('section',undefined,'rg-two-stage-status');
 section.setAttribute('aria-label','Этапы проверки сделки');
 const rows=[
 ['1. Проверка условий',interviewing?'Сверьте сумму, срок и правила оплаты':explicit?'Условия подтверждены пользователем':t.terms?'Параметры собраны; проверьте их перед исполнением':'Условия ещё не собраны',interviewing?'current':t.terms?'done':'pending'],
 ['2. Проверка безопасности',audited?'Проверка, критика и симуляция завершены':failed?'Допуск не подтверждён':interviewing?'Доступна после подтверждения условий':'Ожидаем результаты проверки правил',audited?'done':failed?'review':interviewing?'pending':'current']
 ];
 for(const [label,description,status] of rows){const row=E('div',undefined,'rg-stage-row');row.dataset.state=status;row.append(E('strong',label),E('small',description));section.append(row)}
 host.append(section);
}
function renderProgress(host,t){
 if(!t.terms || t.status==='interviewing')return;
 const section=E('section',undefined,'rg-check-progress');
 section.append(E('h4','Как проходит проверка'));
 const stages=[
  ['Условия сделки собраны',true,false],
  ['Правила оплаты созданы',!!t.candidate,false],
  ['Проверка правил',t.verified===true,t.verified===false],
  ['Независимая проверка',t.critic===true&&(!t.require_llm_review||t.llm_review?.decision==='ok'),t.critic===false||t.llm_review?.decision==='review'],
  ['Проверка выплаты и возврата',t.simulated===true,false]
 ];
 const list=E('ol',undefined,'rg-check-list');
 for(const [label,ok,failed] of stages){
  const row=E('li');row.dataset.state=ok?'done':failed?'review':'pending';
  row.append(E('span',ok?'✓':failed?'!':'○','rg-check-mark'),E('span',label),E('small',ok?'Готово':failed?'Нужна проверка':'Не завершено'));
  list.append(row);
 }
 section.append(list,E('p','Все платежи виртуальные. Проверка не гарантирует добросовестность продавца.','muted'));
 host.append(section);
}
function render(t){if(voiceBusy())return;renderedTaskId=t?.id||null;renderedTaskSignature=t?JSON.stringify(t):null;$('empty').hidden=!!t;$('detail').hidden=!t;if(!t)return;let host=$('detail');host.replaceChildren();let top=E('div',undefined,'row');top.append(E('h3',states[t.status]||t.status),E('span',t.mode==='gigachat'?'GigaChat':'Локальный · без LLM','pill'));host.append(top);const nextHints={interviewing:"Что делать: ответьте на вопрос ниже или заполните условия вручную.",queued:"Что делать: ничего. Сделка ожидает автоматической проверки.",running:"Что делать: дождитесь результата. Этапы проверки видны ниже.",ready:"Что делать: прочитайте результат, скачайте отчёт или запустите учебную оплату.",needs_review:"Что делать: изучите причины отказа. Не запускайте исполнение непроверенных правил.",failed:"Что делать: прочитайте причину ошибки и при необходимости создайте новую сделку.",monitoring:"Что делать: подтвердите получение в песочнице или дождитесь виртуального возврата. При необходимости откройте спор.",completed:"Что делать: посмотрите итог и сохраните отчёт, если он доступен.",cancelled:"Что делать: можно начать новую сделку."};if(nextHints[t.status])host.append(E("p",nextHints[t.status],"rg-next-hint"));if(t.total_failures||t.recoveries){const diagnostics=disclosure('Техническая информация о задаче');if(t.total_failures)diagnostics.append(E('p','Ошибок за всё время: '+t.total_failures+' · подряд: '+(t.failures||0),'muted'));if(t.recoveries)diagnostics.append(E('p','Восстановлений после сбоя: '+t.recoveries,'muted'));host.append(diagnostics)}if(t.origin?.kind==='proactive')host.append(E('p','Автоматическая задача мониторинга: '+t.origin.name+'. Исходный сохранённый контракт не изменён.','muted'));
 const send=async(path,data)=>{if(activeRecording)throw Error('Завершите или отмените запись.');stopVoice();await api('/api/account/'+path,{id:t.id,...data});await refresh(true)};
 if(t.document){const doc=t.document;host.append(E('div','Документ: '+doc.name+'\nЗадача: '+doc.request,'bubble user'));if(doc.source_text){host.append(E('p','Проверяется модель программируемого платежа, а не весь юридический договор. Оригинальный файл не изменяется.','muted'));const source=disclosure('Извлечённый текст документа');source.append(E('pre',doc.source_text));host.append(source)}if(doc.original)jsonBox(host,'Исходный DSL',doc.original);if(t.document_pending)host.append(E('div','Агент читает условия документа и проверяет, можно ли представить их в DSL.','bubble'));for(const q of doc.questions||[])host.append(E('div',q,'bubble'));}
 if(t.status==='interviewing'){
 renderTwoStages(host,t);
 for(const m of t.messages){host.append(E('div',m.user,'bubble user'));for(const q of m.questions)host.append(E('div',q,'bubble'));if(m.proposal)host.append(E('div','Параметры собраны. Проверьте предложение.','bubble'))}
 if(!t.messages.length)host.append(E('div',t.questions.join('\n'),'bubble'));
 const draft=t.purchase_draft||t.guided_draft;if(draft){const known=E('div',undefined,'rg-simulation-result');const parts=[draft.kind?kinds[draft.kind]:'Тип не уточнён',draft.amount?rub(draft.amount):'Сумма не уточнена',draft.deadline?draft.deadline+' дн.':'Срок не уточнён'];known.append(E('strong','Уже понял условия'),E('p',parts.join(' · ')));host.append(known)}
 {const input=E('textarea');input.maxLength=2000;input.placeholder=t.mode==='gigachat'?'Например: 150 000 рублей после поставки, возврат через 7 дней':'Поставка на 150 000 рублей';
 if(t.mode==='offline')host.append(E('p','Локальный разбор по шаблону. Опишите сделку словами «Поставка на 150 000 рублей», затем ответьте на вопрос о сроке. Для других условий доступна форма.','muted'));input.setAttribute('aria-label','Описание или уточнение сделки');host.append(input);const voice=E('div',undefined,'rg-voice');serverVoice(voice,input);host.append(voice);if(t.questions?.length)voiceOutput(host,()=>t.questions.join('. '));
 if(draft?.deadline&&draft?.kind&&draft?.amount&&t.questions?.some(q=>q.includes('Подтверждаете'))){host.append(button('Да, всё верно',()=>send('interview/message',{revision:t.revision,message:'Да',auto_prepare:true}),true))}let acts=E('div',undefined,'actions');const submit=button('Отправить',async()=>{if(activeRecording)throw Error('Сначала завершите распознавание или отмените запись.');stopVoice();if(!input.value.trim())throw Error('Введите описание сделки.');submit.disabled=true;submit.textContent='Агент анализирует…';try{await send('interview/message',{revision:t.revision,message:input.value,auto_prepare:true})}finally{submit.disabled=false;submit.textContent='Отправить'}},true);acts.append(submit);if(!t.messages.length){const ex=E('button','Заполнить пример','quiet');ex.type='button';ex.onclick=()=>{input.value=t.mode==='gigachat'?liveExample:offlineExample;input.focus()};acts.append(ex)}host.append(acts,E('p',t.require_confirmation?'Когда условия собраны, сверьте их и подтвердите переход к проверке безопасности.':'После сбора условий агент самостоятельно запустит проверку.','muted'))}
 let manual=E('details');manual.open=t.mode==='offline'&&!t.messages.length;manual.append(E('summary','Указать параметры вручную'));let kind=E('select');for(const [k,v] of Object.entries(kinds)){let o=E('option',v);o.value=k;kind.append(o)}let amount=E('input');amount.type='number';amount.min='0.01';amount.step='0.01';amount.value=t.proposal?t.proposal.amount/100:draft?.amount?draft.amount/100:draft?'':150000;let deadline=E('input');deadline.type='number';deadline.min=1;deadline.max=365;deadline.value=t.proposal?.deadline||draft?.deadline||(draft?'':7);if(t.proposal||draft?.kind)kind.value=(t.proposal||draft).kind;if(draft&&!draft.kind&&!t.proposal){const blank=E('option','Выберите тип сделки');blank.value='';kind.prepend(blank);kind.value=''}for(const [name,field] of [['Тип',kind],['Сумма, ₽',amount],['Срок, дни',deadline]]){let l=E('label',name);l.append(field);manual.append(l)}const replacement=E('input');replacement.type='checkbox';if(t.risk){const label=E('label','Заменить спорные условия указанными в форме');label.prepend(replacement);manual.append(label)}manual.append(button('Сохранить параметры',()=>send('interview/message',{revision:t.revision,replace_conditions:replacement.checked,terms:{kind:kind.value,amount:cents(amount.value),deadline:Number(deadline.value)}})));host.append(manual);
 if(t.proposal){showTerms(host,t.proposal);host.append(E('p','Сверьте сумму, срок, получателя и условие возврата. Если есть ошибка, измените условия до проверки.','rg-next-hint'));let lab=E('details');lab.append(E('summary','Демонстрационная ловушка (не обязательна)'));let trap=E('select');for(const [k,v] of [['','Нет'],['deadlock','Нет возврата'],['unauthorized','Подмена роли'],['double','Повторная выплата']]){let o=E('option',v);o.value=k;trap.append(o)}lab.append(trap);host.append(lab,button('Подтвердить условия и проверить безопасность',()=>send('interview/confirm',{revision:t.revision,trap:trap.value||null}),true))}
 }else{if(t.interview?.auto_prepared&&!t.document){for(const m of t.interview.messages){host.append(E('div',m.user,'bubble user'));for(const q of m.questions||[])host.append(E('div',q,'bubble'))}host.append(E('div',t.status==='ready'?'Готово. Я подготовил и проверил контракт.':t.status==='needs_review'?'Автоматический допуск невозможен. Нужна ручная проверка.':t.status==='failed'?'Не удалось завершить подготовку. Изучите причину.':t.status==='cancelled'?'Задача отменена.':t.monitor?'Контракт проверен. Виртуальное исполнение.':'Условия собраны. Агент самостоятельно запускает инструменты.','bubble rg-agent-reply'))}if(t.terms)showTerms(host,t.terms);renderTwoStages(host,t);renderProgress(host,t);if(t.error)host.append(E('p',t.error,'error'));if(t.status==='queued'||t.status==='running')host.append(E('p','Задача выполняется на сервере. Можно закрыть сайт.','muted'));if(t.steps?.length){
 const rejected=t.steps.find(step=>step.tool==='verify_contract' && step.observation?.ok===false);
 const repaired=t.steps.some(step=>step.tool==='repair_contract' && step.observation?.repaired);
 if(rejected){
  const reason=(rejected.observation.errors || []).join(' · ');
  host.append(E('p','Исходный контракт отклонён. '+reason,'bubble'));
  if(repaired)host.append(E('p','Агент исправил правила. '+(t.status==='ready'?'Исправленная версия прошла повторную проверку.':'Результат повторной проверки доступен в журнале.'),'muted'));
 }
 const journal=disclosure('Что сделал агент · технический журнал');const list=E('ol',undefined,'rg-agent-trace');for(const [i,s] of t.steps.entries()){list.append(E('li',toolNames[s.tool]||s.tool));jsonBox(journal,`${i+1}. ${toolNames[s.tool]||s.tool} · ${s.elapsed_ms??0} мс`,s.observation)}journal.append(list);host.append(journal);const sim=t.steps.filter(s=>s.tool==='simulate_contract'&&Array.isArray(s.observation)).at(-1);if(t.simulated&&sim){const proof=E('div',undefined,'rg-simulation-result');proof.append(E('strong','Тестовая симуляция пройдена'),E('p',sim.observation.length+' сценариев: выплата, возврат и защитные проверки.'));const detail=disclosure('Результаты сценариев');for(const tr of sim.observation)detail.append(E('p',String(tr.name||'Сценарий')+' → '+({paid:'Выплата',refunded:'Возврат'}[tr.final]||tr.final)));proof.append(detail);const late=sim.observation.find(tr=>tr.name==='Просрочка'),repeat=sim.observation.find(tr=>tr.name==='Повтор выплаты');if(late?.final==='refunded')proof.append(E('p','Если условие не выполнено в срок, деньги вернутся покупателю.'));if(repeat?.final==='paid'&&repeat.steps?.length===2&&repeat.steps[1].from==='paid'&&repeat.steps[1].to==='paid'&&JSON.stringify(repeat.steps[0].balances)===JSON.stringify(repeat.steps[1].balances))proof.append(E('p','Повторная выплата не меняет баланс: средства перечисляются один раз.'));host.append(proof)}}if(t.llm_review){const review=disclosure('Заключение независимого критика');review.append(E('p','Решение: '+t.llm_review.decision));for(const note of t.llm_review.notes)review.append(E('p',note));host.append(review)}if(t.candidate)jsonBox(host,'Посмотреть код правил оплаты (JSON DSL)',t.candidate);if(['ready','needs_review','failed','monitoring','completed'].includes(t.status)){detailedAnswer(host,t);documentActions(host,t)}if(t.status==='ready'){host.append(E('p',t.interview?.auto_prepared?'Контракт проверен. Сверьте предложенные условия: только ваше подтверждение запустит виртуальное исполнение.':'Контракт допущен. Для демонстрации время сделки ускорено: секунды вместо дней.'));let timer=E('select');for(const sec of [15,60,120,300]){const opt=E('option',sec+' сек.');opt.value=sec;timer.append(opt)}if(t.terms.kind==='conditional')timer.value='120';let label=E('label','Демо-таймер (секунды вместо дней)');label.append(timer);if(t.interview?.auto_prepared){if(t.terms.kind!=='conditional')timer.value='60';const timing=disclosure('Настроить время демонстрации');timing.append(label);host.append(timing,button('Подтвердить и запустить виртуальное исполнение',()=>send('agent-tasks/approve',{seconds:Number(timer.value)}),true))}else host.append(label,button('Запустить виртуальное исполнение',()=>send('agent-tasks/approve',{seconds:Number(timer.value)}),true))}if(t.monitor){let g=E('div',undefined,'term-grid');for(const [k,v] of [['Резерв',t.monitor.balances?.escrow??(t.monitor.state==='locked'?t.terms.amount:0)],['Покупателю',t.monitor.balances?.buyer??0],['Продавцу',t.monitor.balances?.seller??0]]){let item=E('div');item.append(E('small',k),E('strong',rub(v)));g.append(item)}host.append(g,E('p','Состояние: '+({locked:'В резерве',disputed:'Спор открыт',paid:'Выплачено',refunded:'Возврат'}[t.monitor.state]||t.monitor.state)));if(t.monitor.pending_event&&t.status!=='completed')host.append(E('p','Событие принято. Worker обработает его самостоятельно.','muted'));if(t.status==='monitoring'&&t.monitor.state==='locked'&&!t.monitor.pending_event)host.append(button('Открыть спор',()=>send('agent-tasks/dispute',{})),button('Подтвердить событие в песочнице',()=>send('agent-tasks/enqueue-event',{event_id:'confirm-'+t.id}),true));if(t.status==='needs_review'&&['locked','disputed'].includes(t.monitor.state)){host.append(E('p','Резерв сохранён. После устранения технического сбоя можно повторить проверку и исполнение без изменения условий.','muted'),button('Возобновить проверку резерва',()=>send('agent-tasks/retry-monitor',{}),true))}if(t.monitor.audit_count)host.append(E('p','Фоновые проверки: '+t.monitor.audit_count,'muted'));if(t.status==='monitoring'&&t.monitor.state==='locked'&&!t.monitor.pending_event&&t.terms.kind==='conditional')host.append(button('Получить ключ внешнего события',async()=>{const r=await api('/api/account/agent-tasks/source-key',{id:t.id});$('sourceToken').value=r.token;$('sourceDialog').showModal()}));if(t.monitor.trace)jsonBox(host,'Журнал исполнения',t.monitor.trace)} }
 if($('taskView').value==='active'&&['completed','failed','cancelled'].includes(t.status)&&t.monitor?.state!=='locked')host.append(button('Перенести в архив',()=>send('agent-tasks/archive',{})));
 if(!t.monitor&&['interviewing','queued','running','ready','needs_review'].includes(t.status)){let actions=E('div',undefined,'actions');actions.append(button('Отменить задачу',()=>send('agent-tasks/cancel',{})));host.append(actions)}
}
async function startConversation(){newConversation=false;const t=await api('/api/account/interview/start',{mode:$('mode').value,require_confirmation:true});$('taskView').value='active';archiveOffset=0;selected=t.id;return t}
function updateFileStatus(){const f=$('quickFile').files[0];$('fileStatus').textContent=f?f.name+' · '+Math.ceil(f.size/1024)+' КБ':'';$('clearFile').hidden=!f}
$('quickFile').onchange=updateFileStatus;$('clearFile').onclick=()=>{$('quickFile').value='';updateFileStatus()};
$('quickExample').onclick=()=>{$('quickIntent').value=$('mode').value==='gigachat'?liveExample:offlineExample;$('quickIntent').focus()};
$('quickForm').onsubmit=e=>{e.preventDefault();action(async()=>{if(activeRecording)throw Error('Сначала завершите распознавание или отмените запись.');stopVoice();const value=$('quickIntent').value.trim();const file=$('quickFile').files[0];if(!value&&!file)throw Error('Введите описание сделки или прикрепите контракт.');const btn=$('quickSend');btn.disabled=true;btn.textContent='Агент анализирует…';let t;try{if(file){await uploadDocument(file,value,$('mode').value);$('quickIntent').value='';$('quickFile').value='';updateFileStatus();return}t=await startConversation();await api('/api/account/interview/message',{id:t.id,revision:t.revision,message:value,auto_prepare:true});$('quickIntent').value='';await refresh(true)}catch(err){if(t){await refresh(true).catch(()=>{});const input=$('detail').querySelector('textarea');if(input)input.value=value}throw err}finally{btn.disabled=false;btn.textContent='Проверить сделку →'}})};
function newDeal(){if(!mayNavigate())return false;stopVoice();refreshSeq++;renderedTaskId=null;selected=null;$('empty').hidden=false;$('detail').hidden=true;$('quickIntent').value='';$('quickFile').value='';updateFileStatus();$('quickIntent').focus();newConversation=true;return true} $('start').onclick=newDeal;$('startVoice').onclick=()=>{if(!newDeal())return;$('quickMic').scrollIntoView({block:'center',behavior:'smooth'});if(!$('quickMic').disabled){$('quickMic').focus();$('quickMic').click()}};$('reload').onclick=()=>{if(mayNavigate())action(()=>refresh(true))};$('bench').onclick=()=>action(async()=>{const r=await api('/api/benchmark',{});let h=$('benchResult');h.replaceChildren(E('h3',r.correct+' / '+r.total+' верных вердиктов'),E('p',r.property_passed+' / '+r.property_checks+' проверок свойств прошли. Исходники без возврата по сроку отклонены: '+r.deadlocks_rejected+' / '+r.deadlocks+'.'),E('p',r.valid_cases+' корректных сделок и '+(r.total-r.valid_cases)+' ловушек. Ответ интервьюера: '+r.interviews_correct+' / '+r.total+'. Совпадение с эталонными свойствами: '+r.gold_matches+' / '+r.total+'.','muted'));jsonBox(h,'Результаты по сделкам',r.rows)});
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
 $('apiStatus').textContent=configured?'GigaChat настроен · не проверен':'Локальный режим · GigaChat не настроен';$('mode').value=configured?'gigachat':'offline';await refreshUser()}catch(e){msg(e.message,true)}})();setInterval(async()=>{if(busy||!user||polling||document.hidden||voiceBusy())return;polling=true;try{await refresh()}catch(e){if(!busy)msg(e.message,true)}finally{polling=false}},2500);

async function workerHealth(){try{const r=await fetch('/api/health',{cache:'no-store'});const d=await r.json();$('workerStatus').textContent=d.worker==='active'?'Worker: '+d.active_workers+' активных':'Worker: нет свежего сигнала';}catch{$('workerStatus').textContent='Worker: недоступен'}}
workerHealth();setInterval(workerHealth,15000);

let watchSeq=0;
async function refreshWatch(force=false){if(!user)return;const uid=user.id,seq=++watchSeq;const d=await api('/api/account/watch');if(!user||user.id!==uid||seq!==watchSeq)return;if(force){$('watchEnabled').checked=d.enabled;$('watchMode').value=d.mode}$('watchBadge').textContent=d.enabled?'Включён':'Выключен';$('watchSummary').textContent='Проверено записей (включая повторные обходы): '+d.scanned+(d.last_scan?' · последний обход '+new Date(d.last_scan*1000).toLocaleTimeString():'');let h=$('watchHistory');h.replaceChildren();if(d.history.length)h.append(E('h3','История мониторинга'));for(const r of d.history){let row=E('div',undefined,'row');row.append(E('small',({safe:'Допустим',invalid:'Требуется ручная проверка',queued:'Создан автоаудит',queued_ai:'Создан AI-аудит'}[r.outcome]||r.outcome)+' · '+r.deal_id));if(r.task_id)row.append(button('Открыть задачу',async()=>{$('taskView').value='active';archiveOffset=0;selected=r.task_id;await refresh(true)}));h.append(row)}}
$('watchSave').onclick=()=>action(async()=>{await api('/api/account/watch/settings',{enabled:$('watchEnabled').checked,mode:$('watchMode').value});await refreshWatch(true)});
$('watchExample').onclick=()=>{$('watchDraft').value=JSON.stringify({version:1,kind:'delivery',amount:15000000,deadline:7,initial:'locked',rules:[{source:'locked',event:'delivery_confirmed',actor:'buyer',window:'before',target:'paid',recipient:'seller'}]},null,2);$('watchName').value='Учебная поставка без возврата'};
$('watchImport').onclick=()=>action(async()=>{let c;try{c=JSON.parse($('watchDraft').value)}catch{throw Error('Некорректный JSON')};await api('/api/account/watch/import',{name:$('watchName').value,contract:c});$('watchDraft').value='';await refreshWatch(true)});
$('closeSource').onclick=()=>$('sourceDialog').close();$('sourceDialog').addEventListener('close',()=>$('sourceToken').value='');
setInterval(()=>{if(user&&!busy&&!document.hidden)refreshWatch().catch(()=>{})},8000);

let lastTaskView='active';$('taskView').onfocus=()=>{lastTaskView=$('taskView').value};$('taskView').onchange=()=>{if(!mayNavigate()){$('taskView').value=lastTaskView;return}lastTaskView=$('taskView').value;stopVoice();$('quickIntent').value=$('quickFile').value='';updateFileStatus();newConversation=false;archiveOffset=0;selected=null;refresh(true).catch(e=>msg(e.message,true))};
$('archiveNext').onclick=()=>{if(!mayNavigate())return;stopVoice();archiveOffset+=100;selected=null;refresh(true).catch(e=>msg(e.message,true))};
$('archivePrev').onclick=()=>{if(!mayNavigate())return;stopVoice();archiveOffset=Math.max(0,archiveOffset-100);selected=null;refresh(true).catch(e=>msg(e.message,true))};

// Native modal catalog; local search never transmits the query.
const catalog=$('catalog');
function openCatalog(focusSearch=false){$('catalogSearch').value='';filterCatalog();catalog.showModal();if(focusSearch)$('catalogSearch').focus();}
function filterCatalog(){const q=$('catalogSearch').value.trim().toLocaleLowerCase('ru');let count=0;for(const link of catalog.querySelectorAll('.rg-menu-grid a')){link.hidden=!link.textContent.toLocaleLowerCase('ru').includes(q);if(!link.hidden)count++;}$('catalogEmpty').hidden=count>0;}
$('catalogOpen').onclick=()=>openCatalog();$('catalogFind').onclick=()=>openCatalog(true);$('catalogClose').onclick=()=>catalog.close();$('catalogSearch').oninput=filterCatalog;catalog.addEventListener('click',e=>{if(e.target.closest('a'))catalog.close()});

// Direct links to metrics must open the expert disclosure before scrolling.
function revealExpert(){if(location.hash==='#quality'){$('expertTools').open=true;requestAnimationFrame(()=>$('quality').scrollIntoView())}}
window.addEventListener('hashchange',revealExpert);revealExpert();

/* Landing navigation delegates to the existing composer and authentication. */
function openLandingDeal(text='',voice=false){
 if(!user){landingDraft={text,voice};document.getElementById('agent').scrollIntoView({block:'start'});openAuth();return;}
 if(!newDeal())return;
 document.getElementById('quickIntent').value=text;
 document.getElementById('agent').scrollIntoView({block:'start'});
 if(voice){document.getElementById('quickMic').scrollIntoView({block:'center'});document.getElementById('quickMic').focus()}else document.getElementById('quickIntent').focus();
}
const landingForm=document.querySelector('.rg-landing-form');
if(landingForm)landingForm.addEventListener('submit',e=>{e.preventDefault();openLandingDeal(document.getElementById('landingIntent').value.trim())});
document.querySelectorAll('[data-rg-prompt]').forEach(b=>b.addEventListener('click',()=>openLandingDeal(b.dataset.rgPrompt)));
document.querySelectorAll('[data-rg-voice-entry]').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();openLandingDeal('',true)}));
document.querySelectorAll('[data-rg-filter]').forEach(b=>b.addEventListener('click',()=>{
 const category=b.dataset.rgFilter;
 document.querySelectorAll('[data-rg-filter]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
 document.querySelectorAll('[data-rg-category]').forEach((x,i)=>x.hidden=category==='all'?i>=4:x.dataset.rgCategory!==category);
}));
document.getElementById('loginDialog').addEventListener('close',()=>{if(!user)landingDraft=null});
