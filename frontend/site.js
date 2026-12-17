'use strict';
const $=id=>document.getElementById(id), E=(tag,text,cls)=>{let e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
let user=null, tasks=[], selected=null, registration=false,busy=false,configured=false,refreshSeq=0,polling=false,archiveOffset=0,newConversation=false,interviewInlineNotice=null;
let sharedInvite=null;
const RG_INVITE_KEY='rg-shared-invite-v1';
const activeDeliveryCodes=new Map(),followupHistory=new Map();
function clearRgSessionStorage(){try{for(const k of Object.keys(sessionStorage)){if(k.startsWith('rg-'))sessionStorage.removeItem(k)}}catch{}}
function loadSharedInvite(taskId){try{const raw=sessionStorage.getItem(RG_INVITE_KEY);if(!raw)return null;const item=JSON.parse(raw);if(item?.id===taskId&&(!item.ownerId||!user?.id||item.ownerId===user.id)&&Date.now()<Number(item.expiresAt||0)*1000)return item;return null}catch{return null}}
function saveSharedInvite(item){sharedInvite=item;try{if(item)sessionStorage.setItem(RG_INVITE_KEY,JSON.stringify(item));else sessionStorage.removeItem(RG_INVITE_KEY)}catch{}}
const kinds={delivery:'Поставка',service:'Услуги',milestone:'Этап работ',deposit:'Оплата за возврат имущества',conditional:'Внешнее условие'};
const liveExample='Хочу купить ноутбук с рук за 45 000 рублей. Оплата после подтверждения получения покупателем. Если за 7 дней товар не получен, вернуть деньги.';
const offlineExample='Поставка на 45000 рублей, возврат через 7 дней';
const roles={delivery:'Покупатель',service:'Покупатель',milestone:'Покупатель',deposit:'Покупатель',conditional:'Доверенный источник'};
const payoutConditions={delivery:'Покупатель подтверждает получение товара.',service:'Покупатель подтверждает приёмку услуги.',
 milestone:'Покупатель подтверждает приёмку этапа.',deposit:'Покупатель подтверждает возврат имущества.',conditional:'Доверенный источник подтверждает внешнее условие.'};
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
function msg(t,err=false,retryFn=null){
 const st=$('status'),retry=$('statusRetry'),bar=st.parentElement;
 st.textContent=t;st.classList.toggle('error',err);
 retry.hidden=!(err&&retryFn);
 retry.onclick=err&&retryFn?()=>{retry.hidden=true;retryFn()}:null;
 if(bar)bar.dataset.active=t?'true':'false';
}
function button(text,fn,primary=false){let b=E('button',text,primary?'primary':'quiet');b.type='button';b.onclick=()=>action(fn);return b}
async function action(fn){if(busy)return;busy=true;msg('Выполняется…');try{await fn();msg('')}catch(e){msg(e.message,true,e.retryFn||null)}finally{busy=false}}
let emailRequired=false,emailChallenge=null,authBusy=false;
function passwordHints(){
 window.rgPasswordHints($('password'),$('passwordRules'));
}

let segment=0;
const presets={
 laptop:()=>segment?'Поставка на 180000 рублей, возврат через 21 день':($('mode').value==='gigachat'?liveExample:offlineExample),
 service:()=>segment?'Услуга на 80000 рублей, возврат через 10 дней':($('mode').value==='gigachat'?'Заказ ремонта и настройки техники за 25 000 рублей. Оплата после приёмки услуги, если не выполнено за 14 дней — вернуть деньги.':'Услуга на 25000 рублей, возврат через 14 дней'),
 trap:()=>segment?'Оплата 180 000 рублей без возврата.':'Оплата 45 000 рублей без возврата, деньги блокируются навсегда, если продавец перестанет отвечать.'
};
let pendingGuestDraft='',guestPrevDraft=null,workPrevDraft=null;
function resetPresets(selector='[data-preset],[data-work-preset]'){
 for(const c of document.querySelectorAll(selector))c.setAttribute('aria-pressed','false');
}
function clearGuestError(){
 const inp=$('guestQuickInput'),err=$('guestQuickError');
 inp.removeAttribute('aria-invalid');
 err.hidden=true;err.textContent='';
}
function showGuestError(text){
 const inp=$('guestQuickInput'),err=$('guestQuickError');
 inp.setAttribute('aria-invalid','true');
 err.textContent=text;err.hidden=false;
 inp.focus();
}
function syncDraftNotice(){
 const box=$('authDraftNotice');
 const draft=(pendingGuestDraft||$('guestQuickInput').value.trim());
 if(!draft||user){box.hidden=true;box.textContent='';return}
 const clipped=draft.length>90?draft.slice(0,90)+'…':draft;
 box.textContent='Черновик сохранён: «'+clipped+'» — после входа он появится в форме проверки.';
 box.hidden=false;
}
function openAuth(forceRegister=false){
 registration=Boolean(forceRegister);
 const typed=$('guestQuickInput').value.trim();
 if(typed)pendingGuestDraft=typed;
 authMode();syncDraftNotice();$('loginDialog').showModal();
 $('loginDialog').scrollTop=0;
}
async function signOut(){
 stopVoice();await api('/api/account/logout',{});user=null;saveSharedInvite(null);clearRgSessionStorage();
 try{localStorage.setItem('rg-account-change',String(Date.now()))}catch{}
 clearWorkspace();await refreshUser();
}
window.addEventListener('storage',e=>{if(e.key==='rg-account-change')location.reload()});
async function ensureGuest(){
 if(user)return;
 const d=await api('/api/account/guest',{});
 user=d.user;pendingGuestDraft='';guestPrevDraft=null;$('guestUndoPreset').hidden=true;await refreshUser();
}
async function submitDealIntent(draft,existingTask=null,file=null){
 await ensureGuest();
 if(draft&&!$('quickIntent').value.trim())$('quickIntent').value=draft;
 let t=existingTask;
 try{
  if(file){
   await uploadDocument(file,draft,$('mode').value);
   $('guestQuickInput').value='';$('guestQuickInput').style.height='';$('guestFile').value='';$('quickIntent').value='';$('quickFile').value='';
   updateFileStatus();resetPresets();guestPrevDraft=workPrevDraft=null;
   $('guestUndoPreset').hidden=$('workUndoPreset').hidden=true;
   return;
  }
  if(!t)t=await startConversation();
  await api('/api/account/interview/message',{id:t.id,revision:t.revision,message:draft,auto_prepare:true});
  $('guestQuickInput').value='';$('guestQuickInput').style.height='';$('quickIntent').value='';
  resetPresets();guestPrevDraft=workPrevDraft=null;
  $('guestUndoPreset').hidden=$('workUndoPreset').hidden=true;
  await refresh(true);
 }catch(err){
  if(t){
   await refresh(true).catch(()=>{});
   const area=$('detail').querySelector('textarea');
   if(area){
    area.value=draft;
    const panel=area.closest('details');
    if(panel)panel.open=true;
   }
   else if(!$('quickIntent').value.trim())$('quickIntent').value=draft;
  }
  err.retryFn=()=>action(()=>submitDealIntent(draft,t,file));
  throw err;
 }
}
$('account').onclick=()=>{
 if(!user){openAuth(false);return}
 if(user.guest){
  const ask=window.rgConfirm
   ? ()=>window.rgConfirm(
       tasks.length
        ? 'Выйти из гостевого режима? Все проверки этой сессии будут удалены без возможности восстановления.'
        : 'Завершить текущую гостевую сессию?',
       'Сбросить сессию'
     )
   : ()=>Promise.resolve(confirm('Выйти из гостевого режима? Проверки этой сессии будут удалены.'));
  ask().then(ok=>{if(ok)action(signOut)});
  return;
 }
 action(signOut);
};
$('guestUpgrade').onclick=()=>openAuth(true);
$('guestQuickInput').oninput=()=>{clearGuestError();pendingGuestDraft='';resetPresets('[data-preset]');guestPrevDraft=null;$('guestUndoPreset').hidden=true};
$('guestQuickForm').onsubmit=e=>{
 e.preventDefault();
 const draft=$('guestQuickInput').value.trim();
 if(!draft){showGuestError('Опишите сделку или выберите «Примеры».');return}
 clearGuestError();
 action(()=>submitDealIntent(draft));
};
$('guestFile').onchange=()=>{
 const file=$('guestFile').files[0];if(!file)return;
 const draft=$('guestQuickInput').value.trim();clearGuestError();
 action(()=>submitDealIntent(draft,null,file));
};
{
 const Audio=window.AudioContext||window.webkitAudioContext,SpeechRec=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!SpeechRec&&(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||!Audio)){
  $('guestMic').disabled=true;
  $('guestMic').title=$('guestVoiceStatus').textContent='Микрофон недоступен (нужен HTTPS и разрешение браузера) — опишите сделку текстом.';
 }else{
  const startGuestBrowserSpeech=()=>{
   const rec=new SpeechRec();rec.lang='ru-RU';rec.interimResults=false;rec.maxAlternatives=1;
   const btn=$('guestMic'),st=$('guestVoiceStatus');
   btn.setAttribute('aria-pressed','true');st.textContent='Слушаю (браузерное распознавание ru-RU)…';
   rec.onresult=e=>{const parts=[];for(const res of e.results)if(res[0]?.transcript)parts.push(res[0].transcript);const text=parts.join(' ').trim();if(text){$('guestQuickInput').value=($('guestQuickInput').value.trim()+' '+text).trim().slice(0,2000);$('guestQuickInput').dispatchEvent(new Event('input'));st.textContent='Речь распознана в браузере. Проверьте текст и нажмите «Проверить сделку».'}else{st.textContent='Речь не обнаружена. Повторите попытку.'}};
   rec.onerror=e=>{st.textContent='Ошибка распознавания: '+(e.error||'микрофон недоступен')+'.'};
   rec.onend=()=>{btn.setAttribute('aria-pressed','false')};
   rec.start();
  };
  $('guestMic').onclick=()=>{
   if(SpeechRec&&serverSpeechUnavailable){startGuestBrowserSpeech();return}
   void action(async()=>{
    const draft=$('guestQuickInput').value.trim();
    await ensureGuest();
    if(draft)$('quickIntent').value=draft;
    $('guestQuickInput').value='';$('guestQuickInput').style.height='';resetPresets('[data-preset]');
    guestPrevDraft=null;$('guestUndoPreset').hidden=true;
    $('quickMic').scrollIntoView({block:'center'});
    $('quickMic').focus();
    if(!$('quickMic').disabled){
     try{$('quickMic').click()}catch{}
     if(!activeRecording)msg('Гостевой профиль создан — нажмите «Продиктовать сделку» для запуска микрофона.');
    }
   });
  };
 }
}
for(const chip of document.querySelectorAll('[data-preset]'))chip.onclick=()=>{
 const fn=presets[chip.dataset.preset];if(!fn)return;
 const text=fn(),prev=$('guestQuickInput').value;
 if(prev.trim()&&prev!==text&&guestPrevDraft===null){guestPrevDraft=prev;$('guestUndoPreset').hidden=false}
 $('guestQuickInput').value=text;clearGuestError();
 for(const other of document.querySelectorAll('[data-preset]'))other.setAttribute('aria-pressed',String(other===chip));
 $('guestDemo').focus({preventScroll:true});
};
$('guestUndoPreset').onclick=()=>{
 if(guestPrevDraft===null)return;
 $('guestQuickInput').value=guestPrevDraft;guestPrevDraft=null;
 $('guestUndoPreset').hidden=true;resetPresets('[data-preset]');clearGuestError();$('guestQuickInput').focus();
};
for(const chip of document.querySelectorAll('[data-work-preset]'))chip.onclick=()=>{
 const fn=presets[chip.dataset.workPreset];if(!fn)return;
 const text=fn(),prev=$('quickIntent').value;
 if(prev.trim()&&prev!==text){workPrevDraft=prev;$('workUndoPreset').hidden=false}
 $('quickIntent').value=text;
 chip.closest('details').open=false;
 for(const other of document.querySelectorAll('[data-work-preset]'))other.setAttribute('aria-pressed',String(other===chip));
 $('quickIntent').focus();
};
$('workUndoPreset').onclick=()=>{
 if(workPrevDraft===null)return;
 $('quickIntent').value=workPrevDraft;workPrevDraft=null;
 $('workUndoPreset').hidden=true;resetPresets('[data-work-preset]');$('quickIntent').focus();
};
$('quickIntent').oninput=()=>{resetPresets('[data-work-preset]');workPrevDraft=null;$('workUndoPreset').hidden=true};
$('closeAuth').onclick=()=>{if(!authBusy)$('loginDialog').close()};$('loginDialog').addEventListener('cancel',e=>{if(authBusy)e.preventDefault()});function authMode(){
 const p=$('password'),verify=!!emailChallenge;
 $('authTitle').textContent=verify?'Подтвердите почту':registration?'Создать аккаунт':'Вход в RubleGuard';
 $('authIntro').textContent=verify?'Введите код из письма. Аккаунт будет создан после подтверждения.':registration?'Сохраните сделки и историю проверок.':'Продолжите работу с вашими сделками.';
 $('authSubmit').textContent=verify?'Подтвердить код':registration?(emailRequired?'Получить код':'Создать аккаунт'):'Войти';
 $('authSwitch').textContent=verify?'Начать регистрацию заново':registration?'Уже есть аккаунт? Войти':'Создать аккаунт';
 p.autocomplete=registration?'new-password':'current-password';p.minLength=registration?12:10;
 $('regName').hidden=$('regConfirm').hidden=!registration||verify;
 $('regEmail').hidden=!registration||!emailRequired||verify;
 $('regCode').hidden=!verify;
 $('emailAddress').required=registration&&emailRequired&&!verify;
 $('passwordConfirm').required=registration&&!verify;
 $('emailCode').required=verify;
 for(const id of ['login','password','passwordConfirm','displayName','emailAddress'])$(id).disabled=verify;
 $('login').required=p.required=!verify;
 const dialog=$('loginDialog');
 dialog.dataset.mode=verify?'code':registration?'register':'login';
 dialog.querySelector('.rg-credentials').hidden=verify;
 $('loginHint').hidden=!registration;
 $('passwordHint').hidden=true;
 $('passwordRules').hidden=!registration||verify;
 p.placeholder=registration?'От 12 символов':'Введите пароль';
 passwordHints();$('authError').textContent='';
}
$('authSwitch').onclick=()=>{if(authBusy)return;if(emailChallenge){emailChallenge=null;registration=true}else registration=!registration;$('password').value=$('passwordConfirm').value=$('emailCode').value='';
 window.rgSwitchForm($('loginDialog'),authMode);
 $(registration?'displayName':'login').focus({preventScroll:true});
};
$('showPassword').onchange=()=>{$('password').type=$('passwordConfirm').type=$('showPassword').checked?'text':'password'};
$('login').oninput=$('passwordConfirm').oninput=$('password').oninput=passwordHints;
$('loginDialog').addEventListener('close',()=>{$('password').value=$('passwordConfirm').value=$('emailCode').value='';$('showPassword').checked=false;$('showPassword').onchange();emailChallenge=null;authMode()});
$('auth').onsubmit=async e=>{
 e.preventDefault();if(authBusy)return;
 if(!emailChallenge&&!/^[A-Za-z0-9][A-Za-z0-9_.-]{2,39}$/.test($('login').value.trim())){$('authError').textContent='Логин: 3–40 латинских букв, цифр, точек, дефисов или _. Без пробелов.';return}
 if(!emailChallenge&&registration&&$('login').value.trim().toLowerCase().startsWith('guest_')){$('authError').textContent='Логин не может начинаться с «guest_» — выберите другой логин.';return}
 if(!emailChallenge&&registration&&$('password').value!==$('passwordConfirm').value){$('authError').textContent='Пароли не совпадают.';return}
 if(emailChallenge&&!/^[0-9]{6}$/.test($('emailCode').value.trim())){$('authError').textContent='Введите 6 цифр из письма.';return}
 authBusy=true;$('authSubmit').disabled=$('authSwitch').disabled=$('closeAuth').disabled=true;$('authError').textContent='Обрабатываем запрос…';
 try{
  const path=emailChallenge?'register/confirm':registration?'register':'login';
  const data=emailChallenge?{challenge:emailChallenge,code:$('emailCode').value.trim()}:{login:$('login').value,password:$('password').value,...(registration?{name:$('displayName').value,password_confirmation:$('passwordConfirm').value,email:$('emailAddress').value}:{})};
  const d=await api('/api/account/'+path,data);
  if(d.verification_required){emailChallenge=d.challenge;$('password').value=$('passwordConfirm').value='';window.rgSwitchForm($('loginDialog'),authMode);$('emailCode').focus({preventScroll:true});return}
  const wasGuest=!!user?.guest;
  user=d.user;$('password').value='';$('loginDialog').close();await refreshUser();
  if(wasGuest&&!user?.guest)msg('Аккаунт создан, текущая сделка и история сохранены.');
  if(activeInvitation)await runInvitation(activeInvitation);
  if(pendingGuestDraft){$('quickIntent').value=pendingGuestDraft;$('guestQuickInput').value='';$('guestQuickInput').style.height='';pendingGuestDraft='';$('quickIntent').focus()}
 }catch(e){$('authError').textContent=e.message}
 finally{authBusy=false;$('authSubmit').disabled=$('authSwitch').disabled=$('closeAuth').disabled=false}
};
function updateStepper(t){
 const agreementStarted=!!(t?.agreement?.status||t?.monitor);
 $('dealStepper').hidden=!t||['cancelled','failed','needs_review','completed'].includes(t.status)||(t.status==='ready'&&!agreementStarted);
 const step=!t?1:t.status==='interviewing'?2:['queued','running','needs_review','failed','cancelled'].includes(t.status)?3:t.status==='ready'?4:5;
 for(const li of $('dealStepper').querySelectorAll('li')){
  const n=Number(li.dataset.step);
  if(n===2)li.hidden=t?.status!=='interviewing';
  if(n===4)li.hidden=!agreementStarted;
  li.dataset.state=n<step?'done':n===step?'active':'pending';
  li.setAttribute('aria-current',n===step?'step':'false');
 }
}
function clearWorkspace(keepInvite=false){stopVoice();refreshSeq++;tasks=[];selected=null;interviewInlineNotice=null;activeDeliveryCodes.clear();followupHistory.clear();if(!keepInvite){saveSharedInvite(null);clearRgSessionStorage()}else sharedInvite=null;newConversation=false;archiveOffset=0;renderedTaskId=null;renderedTaskSignature=null;renderedHistorySignature=null;summaryCache.clear();$('quickIntent').value=$('quickFile').value=$('watchDraft').value='';$('watchName').value='Контракт для аудита';$('watchEnabled').checked=false;$('watchBadge').textContent='Выключен';$('watchMode').value='offline';$('taskView').value='active';$('archiveNext').hidden=$('archivePrev').hidden=true;$('watchPanel').open=false;resetPresets();guestPrevDraft=workPrevDraft=null;$('guestUndoPreset').hidden=$('workUndoPreset').hidden=true;$('historySummary').textContent='Мои проверки (0)';updateFileStatus();$('tasks').replaceChildren();$('detail').replaceChildren();$('detail').hidden=true;$('empty').hidden=false;$('sourceToken').value='';if($('sourceDialog').open)$('sourceDialog').close();updateStepper(null)}
let syncSticky=()=>{};
async function refreshUser(){const account=await api('/api/account/me');if(user?.id!==account.user?.id)clearWorkspace(!user&&!!account.user);user=account.user;emailRequired=!!account.email_required;document.body.classList.toggle('rg-signed-in',!!user);$('agent').hidden=!user;$('account').textContent=!user?'Войти':user.guest?'Сбросить':'Выйти';
 $('account').title=!user?'':user.guest?'Сбросить гостевую сессию':'Выйти из аккаунта '+user.login;
 $('guestHistoryHint').hidden=!!user;$('userHistoryHint').hidden=!user;$('guestHistoryNote').hidden=!!user&&!user.guest;
 const badge=$('userBadge');badge.hidden=!user;if(user){badge.textContent=user.guest?'Гость':(user.name||user.login);badge.dataset.guest=String(!!user.guest);badge.title=user.guest?'Временная гостевая сессия':(user.login||'')}
 $('guest').hidden=!!user;$('work').hidden=!user;$('guestBanner').hidden=!user?.guest;const stickyLink=$('mobileStickyCta').querySelector('a');if(stickyLink)stickyLink.setAttribute('href',user?'#agent':'#guestQuickInput');syncSticky();if(user){await refresh(true);await refreshWatch(true)}else{clearWorkspace();$('watchHistory').replaceChildren();$('watchSummary').textContent='';$('sourceToken').value='';if($('sourceDialog').open)$('sourceDialog').close();$('tasks').replaceChildren();$('detail').replaceChildren();$('detail').hidden=true;$('empty').hidden=false}}
const riskCopy={
 no_exit:['Есть риск потерять деньги','Укажите, как подтвердите получение и через сколько дней вернуть деньги.'],
 circular:['Сделка не начнётся','Выберите, что будет первым — оплата или передача товара.'],
 contradiction:['Условия противоречат друг другу','Оставьте одно правило для этого события.'],
 unsafe_payout:['Возможна выплата без подтверждения','Укажите, кто и как подтвердит получение.']
};
function describeReplacementDiff(replaced,terms){
 if(!replaced||!terms)return '';
 const rec=replaced.recognized||{},parts=[];
 if(terms.deadline&&!rec.deadline)parts.push('Добавлен возврат через '+terms.deadline+' дн.');
 else if(terms.deadline&&rec.deadline&&terms.deadline!==rec.deadline)parts.push('Срок возврата изменён: '+terms.deadline+' дн.');
 if(rec.amount&&terms.amount!==rec.amount)parts.push('Сумма изменена на '+rub(terms.amount)+'.');
 if(rec.kind&&terms.kind!==rec.kind)parts.push('Предмет сделки изменён на «'+(kinds[terms.kind]||terms.kind)+'».');
 return parts.join(' ');
}
function statusIcon(symbol){
 const icon=E('span',symbol,'rg-verdict-icon');
 icon.setAttribute('aria-hidden','true');
 return icon;
}
function renderRiskCard(host,t,onFix){
 if(!t.risk)return;
 const [title,why]=riskCopy[t.risk]||['Уточните условия',t.questions?.join(' ')||'Исправьте условия перед оплатой.'];
 const card=E('section',undefined,'rg-verdict-card');
 card.dataset.tone='danger';
 const body=E('div'),rec=t.recognized||{};
 body.append(E('h3',title),E('p',why));
 const btnLabel=rec.kind&&rec.amount&&!rec.deadline?'Указать срок возврата':'Исправить условия';
 const fixBtn=E('button',btnLabel,'primary');
 fixBtn.type='button';fixBtn.onclick=onFix;
 body.append(fixBtn);
 card.append(statusIcon('!'),body);
 host.append(card);
}
const dealMoney=new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',minimumFractionDigits:0});
const buyerPayout={
 delivery:'Когда вы подтвердите получение товара',
 service:'Когда вы подтвердите приёмку услуги',
 milestone:'Когда вы подтвердите приёмку этапа',
 deposit:'Когда вы подтвердите возврат имущества',
 conditional:'Когда доверенный источник подтвердит событие'
};
function dealSummary(host,terms){
 const amount=E('div',undefined,'rg-deal-amount');
 amount.append(E('strong',dealMoney.format(terms.amount/100)),E('span',kinds[terms.kind]||'Сделка'));
 const rules=E('dl',undefined,'rg-deal-rules');
 rules.append(E('dt','Выплата продавцу'),E('dd',buyerPayout[terms.kind]||'После подтверждения условия'),
  E('dt','Возврат вам'),E('dd','Через '+terms.deadline+' '+ruPlural(terms.deadline,'день','дня','дней')+' без подтверждения'));
 host.append(amount,rules);
 if(terms.kind==='deposit')host.append(E('p','Это оплата за возврат имущества, не классический возвратный залог.','muted'));
}

function verdictCard(host,t){
 if(t.status==='interviewing')return;
 const card=E('section',undefined,'rg-verdict-card');
 let tone='info',icon='',title='Проверяем условия',why='';
 const rejected=t.steps?.find(step=>step.tool==='verify_contract'&&step.observation?.ok===false);
 const repaired=t.steps?.some(step=>step.tool==='repair_contract'&&step.observation?.repaired);
 const body=E('div');
 if(checkPassed(t)){
  const terms=t.candidate;
  tone='ok';icon='✓';
  body.append(E('h3','Возврат предусмотрен'));
  dealSummary(body,terms);
  body.append(E('p','Деньги виртуальные. Продавца не проверяем.','muted'));
  const diff=describeReplacementDiff(t.interview?.replaced_terms,terms);
  if(diff)body.append(E('p',diff));
  else if(repaired)body.append(E('p','Добавили выплату по подтверждению и возврат по сроку.'));
 }else{
  if(['queued','running'].includes(t.status)){
   if(workerActive===false){
    tone='warn';icon='!';title='Проверка приостановлена';
    why='Сервис проверки недоступен. Попробуйте позже.';
   }else if(t.status==='queued'){
    why='Задача выполняется на сервере.';
   }else if(t.verified&&reviewPassed(t))title='Проверяем выплату и возврат';
   else if(t.verified)title='Перепроверяем правила';
   else if(!t.candidate)title='Составляем правила оплаты';
  }else if(['ready','monitoring','completed'].includes(t.status)){
   tone='warn';icon='!';title='Проверка не завершена';
   why='Не все условия подтверждены.';
  }else if(t.status==='failed'){
   tone='danger';icon='✕';title='Проверка не завершилась';
   why=t.error||(rejected?.observation?.errors||[]).join(' · ')||'Не удалось подтвердить безопасность условий оплаты.';
  }else if(t.status==='needs_review'){
   tone='warn';icon='!';title='Найдены риски';
   why=t.error||(rejected?.observation?.errors||[]).join(' · ')||'Проверьте спорные условия вручную.';
  }else if(t.status==='cancelled'){
   tone='warn';icon='!';title='Проверка отменена';why='';
  }
  body.append(E('h3',title));
  if(why)body.append(E('p',why));
 }
 card.dataset.tone=tone;
 card.setAttribute('role','status');
 card.append(statusIcon(icon),body);
 host.append(card);
}
function showTerms(host,t,recipient='buyer',demoSeconds=0){
 const box=E('section',undefined,'rg-result-section');
 const buyer=recipient==='buyer',amount=rub(t.amount);
 box.append(E(buyer?'h4':'h2','Что произойдёт с деньгами'));
 const meta=E('div',undefined,'rg-outcomes-meta');
 const deadline='Срок '+t.deadline+' дн.'+(demoSeconds?' · В демо '+demoSeconds+' сек.':'');
 for(const item of [kinds[t.kind]||'Сделка',amount,deadline])meta.append(E('span',item));
 if(buyer)meta.append(E('span','Подтверждает: '+(roles[t.kind]||'Покупатель')));
 const list=E('ol',undefined,'rg-timeline');
 const rows=buyer?[
  ['1','Резерв '+amount,'Средства удерживаются в песочнице до выполнения условия сделки.'],
  ['✓','При подтверждении до срока → продавцу '+amount,payoutConditions[t.kind]],
  ['↺','Если срок истёк → возврат '+amount+' вам','Возврат срабатывает автоматически, если подтверждение не поступило.']
 ]:[
  ['1','Вся сумма поступит в резерв','В песочнице она удерживается до выполнения условия сделки.'],
  ['✓','При подтверждении в срок — продавцу',payoutConditions[t.kind]],
  ['↺','Без подтверждения в срок — покупателю','Средства вернутся автоматически.']
 ];
 for(const [dot,heading,desc] of rows){
  const li=E('li'),info=E('div');
  info.append(E('strong',heading),E('small',desc));
  li.append(E('span',dot,'tl-dot'),info);
  list.append(li);
 }
 box.append(meta,list);
 host.append(box);
 if(t.kind==='deposit')host.append(E('p','Это оплата за возврат имущества, не классический возвратный залог.','muted'));
}

let activeInvitation=null,invitationBusy=false;

function shipmentLabel(kind,done){
 return kind==='delivery'?(done?'Продавец отметил отправку товара.':'Отметить отправку товара'):(done?'Продавец отметил исполнение.':'Отметить исполнение');
}

function sellerAction(label,fn,primary=false){
 const element=E('button',label,primary?'primary':'quiet');
 element.type='button';
 element.onclick=fn;
 return element;
}

async function switchToSellerGuest(invite){
 const st=$('agreementStatus');
 st.textContent='Создаём гостевой профиль продавца…';
 try{
  const d=await api('/api/account/guest',{});
  user=d.user;await refreshUser();
  await runInvitation(invite);
 }catch(err){st.textContent=err.message}
}

function addSellerAuthButtons(actions,invite,allowGuest=true){
 if(allowGuest)actions.append(sellerAction('Войти как продавец (гость в 1 клик)',()=>void switchToSellerGuest(invite),true));
 actions.append(sellerAction('Войти в аккаунт продавца',()=>{registration=false;openAuth(false)}));
}

function showAgreementFingerprint(value=''){
 const details=$('agreementFingerprint'),hash=$('agreementHash');
 if(hash.textContent!==value)details.open=false;
 hash.textContent=value;
 details.hidden=!value;
}

function showSellerAgreement(invite,{contract,agreement,monitor,same_session,authenticated,is_bound_seller}){
 const content=$('agreementContent'),actions=$('agreementActions');
 content.replaceChildren();
 actions.replaceChildren();
 showTerms(content,contract,'seller',agreement.agreed_seconds);
 showAgreementFingerprint(agreement.sha256);
 let status;
 if(monitor?.state==='paid')status='Виртуальные средства выплачены продавцу.';
 else if(monitor?.state==='refunded')status='Виртуальные средства возвращены покупателю.';
 else if(monitor?.state==='disputed')status='Покупатель открыл спор. Резерв сохраняется до решения или срока возврата.';
 else if(agreement.status==='declined')status='Вы отклонили условия. Для продолжения покупатель должен подготовить новые условия.';
 else if(same_session){
  status='Сейчас в этом браузере открыта сессия покупателя. Чтобы не потерять доступ к резерву и спору, скопируйте ссылку и откройте её в приватном окне (инкогнито) или на другом устройстве.';
  const copyHere=sellerAction('Скопировать ссылку',async()=>{
   try{await navigator.clipboard.writeText(invite.url||location.href);copyHere.textContent='Ссылка скопирована'}
   catch{copyHere.textContent='Скопируйте адрес из строки браузера'}
  },true);
  actions.append(copyHere,sellerAction('Вернуться к сделке',()=>{history.replaceState(null,'',location.pathname+location.search);openInvitation()}));
 }else if(!authenticated&&agreement.status==='invited'){
  status='Для подтверждения условий войдите как продавец в 1 клик или под своим аккаунтом.';
  addSellerAuthButtons(actions,invite);
 }else if(agreement.status==='invited'){
  status='Сверьте условия. При споре арбитр решит: вернуть резерв покупателю или выплатить продавцу.';
  actions.append(
   sellerAction('Принять условия',()=>runInvitation(invite,'decision',{accept:true}),true),
   sellerAction('Отклонить',()=>runInvitation(invite,'decision',{accept:false}))
  );
 }else if(agreement.status==='accepted'){
  status=agreement.shipped_at?shipmentLabel(contract.kind,true):'Обе стороны согласились. Покупатель может запустить резерв.';
  if(monitor?.state==='locked'&&!agreement.shipped_at){
   const leftSec=Math.max(0,Math.round(monitor.due-Date.now()/1000));
   status='Виртуальные средства в резерве. По учебному таймеру осталось '+leftSec+' сек. (до '+new Date(monitor.due*1000).toLocaleTimeString()+').';
   if(is_bound_seller){
    actions.append(sellerAction(shipmentLabel(contract.kind,false),()=>runInvitation(invite,'shipped'),true));
   }else{
    status+=' Откройте ссылку в профиле продавца, который принял условия. Для гостя нужен тот же браузер и сеанс.';
    if(!authenticated)addSellerAuthButtons(actions,invite,false);
   }
  }
 }
 $('agreementStatus').textContent=status||'Приглашение больше не действует.';
 actions.append(sellerAction('Обновить статус',()=>runInvitation(invite)));
}

function showArbitration(invite,{contract,state,due,shipped_at}){
 const content=$('agreementContent'),actions=$('agreementActions');
 content.replaceChildren();actions.replaceChildren();
 showTerms(content,contract,'arbiter');
 if(shipped_at!==undefined){
  content.append(E('p',shipped_at?'Продавец отметил отправку/исполнение до спора.':'Продавец пока не отмечал отправку/исполнение.','muted'));
 }
 if(state==='refunded'){
  $('agreementStatus').textContent='Спор разрешён. Виртуальные средства возвращены покупателю.';
 }else if(state==='paid'){
  $('agreementStatus').textContent='Спор разрешён. Виртуальные средства выплачены продавцу.';
 }else{
  const leftSec=Math.max(0,Math.round(due-Date.now()/1000));
  $('agreementStatus').textContent='Спор открыт. Учебный срок рассмотрения: осталось '+leftSec+' сек. (до '+new Date(due*1000).toLocaleTimeString()+').';
  const showChoices=()=>{
   actions.replaceChildren(
    sellerAction('Выплатить продавцу',()=>askConfirm('release','продавцу')),
    sellerAction('Вернуть резерв покупателю',()=>askConfirm('refund','покупателю'))
   );
  };
  const askConfirm=(op,recipientLabel)=>{
   actions.replaceChildren(
    E('p','Подтвердите решение: перевести '+rub(contract.amount)+' '+recipientLabel+'?'),
    sellerAction('Подтвердить решение',()=>runInvitation(invite,op),true),
    sellerAction('Отмена',showChoices)
   );
  };
  showChoices();
 }
}

async function runInvitation(invite,operation='view',fields={}){
 if(invite!==activeInvitation||invitationBusy)return;
 invitationBusy=true;
 const status=$('agreementStatus'),actions=$('agreementActions');
 for(const element of actions.querySelectorAll('button'))element.disabled=true;
 status.textContent='Загружаем условия…';
 try{
  if(invite.role==='arbiter'){
   const result=await api('/api/account/agent-tasks/arbiter-'+operation,{id:invite.id});
   if(invite===activeInvitation)showArbitration(invite,result);
  }else{
   const credentials={id:invite.id,token:invite.token};
   if(operation!=='view')await api('/api/agreement/'+operation,{...credentials,...fields});
   const result=await api('/api/agreement/view',credentials);
   if(invite===activeInvitation)showSellerAgreement(invite,result);
  }
 }catch(error){
  if(invite!==activeInvitation)return;
  status.textContent=error.message;
  actions.replaceChildren(sellerAction('Обновить статус',()=>runInvitation(invite)));
  if(invite.role==='arbiter'&&[401,403].includes(error.status)){
   actions.prepend(button('Войти как арбитр',async()=>{
    if(user)await signOut();
    registration=false;openAuth(false);
   },true));
  }else if(invite.role!=='arbiter'&&[401,403].includes(error.status)){
   if(!user)addSellerAuthButtons(actions,invite,operation==='decision');
   else actions.prepend(sellerAction('Вернуться к сделке',()=>{history.replaceState(null,'',location.pathname+location.search);openInvitation()}));
  }
 }finally{
  if(invite===activeInvitation)invitationBusy=false;
 }
}

function openInvitation(){
 const fragment=new URLSearchParams(location.hash.slice(1));
 const invitation=fragment.get('invite'),dispute=fragment.get('arbiter');
 const isArbitration=invitation===null&&dispute!==null;
 const show=invitation!==null||isArbitration;
 document.body.classList.toggle('rg-agreement-open',show);
 $('agreementPage').hidden=!show;
 activeInvitation=null;
 invitationBusy=false;
 $('agreementContent').replaceChildren();
 $('agreementActions').replaceChildren();
 showAgreementFingerprint();
 if(!show)return;
 $('agreementTitle').textContent=isArbitration?'Разбор спора':'Согласие продавца';
 $('agreementTitle').focus();
 if(isArbitration){
  if(!/^[a-f0-9]{32}$/.test(dispute)){$('agreementStatus').textContent='Ссылка на спор повреждена.';return}
  activeInvitation={role:'arbiter',id:dispute};
  void runInvitation(activeInvitation);
  return;
 }
 const parts=/^([a-f0-9]{32})\.([A-Za-z0-9_-]{43})$/.exec(invitation);
 if(!parts){$('agreementStatus').textContent='Ссылка повреждена. Попросите покупателя прислать её ещё раз.';return}
 activeInvitation={id:parts[1],token:parts[2],url:location.href};
 history.replaceState(null,'',location.pathname+location.search);
 void runInvitation(activeInvitation);
}

window.addEventListener('hashchange',openInvitation);
openInvitation();
function hasUnsent(){return !$('empty').hidden?!!($('quickIntent').value.trim()||$('quickFile').files.length):Array.from($('detail').querySelectorAll('textarea')).some(el=>el.value.trim())}
async function mayNavigate(){
 if(busy)return false;
 if(activeRecording){msg('Сначала завершите или отмените запись.',true);return false}
 if(!hasUnsent())return true;
 const ok=await window.rgConfirm('Перейти без сохранения?','Перейти','Вы потеряете неотправленный текст или файл.');
 return ok&&!busy&&!activeRecording;
}
function disclosure(title){const d=E('details');d.append(E('summary',title));return d}
function jsonBox(host,title,value){let d=E('details');d.append(E('summary',title),E('pre',JSON.stringify(value,null,2)));host.append(d)}
async function refresh(force=false){if(!user||voiceBusy())return;if(!force&&busy)return;let id=user.id,seq=++refreshSeq;let result;try{result=await api($('taskView').value==='archive'?'/api/account/agent-tasks/archive?offset='+archiveOffset:'/api/account/agent-tasks')}catch(e){if(e.status===401&&user&&user.id===id){stopVoice();user=null;tasks=[];renderedHistorySignature=null;summaryCache.clear();selected=null;await refreshUser();return}throw e}if(!user||user.id!==id||seq!==refreshSeq||voiceBusy()||(!force&&busy))return;tasks=result.tasks;$('historySummary').textContent='Мои проверки ('+tasks.length+')';$('archiveNext').hidden=$('taskView').value!=='archive'||tasks.length<100;$('archivePrev').hidden=$('taskView').value!=='archive'||archiveOffset===0;if(!newConversation&&!tasks.some(t=>t.id===selected))selected=tasks[0]?.id||null;let t=tasks.find(t=>t.id===selected);const historySignature=JSON.stringify([selected,tasks.map(a=>[a.id,a.status,a.terms?.kind,a.proposal?.kind,a.origin?.kind])]);if(historySignature!==renderedHistorySignature){renderedHistorySignature=historySignature;$('tasks').replaceChildren();for(const a of tasks){let b=E('button',kinds[a.terms?.kind||a.proposal?.kind]||'Новая сделка','task-item'+(a.id===selected?' active':''));b.append(E('small',(a.origin?.kind==='proactive'?'Автоаудит · ':'')+(states[a.status]||a.status)));b.onclick=async()=>{if(a.id===selected&&!newConversation){focusDeal();return}if(!await mayNavigate())return;stopVoice();$('quickIntent').value=$('quickFile').value='';resetPresets('[data-work-preset]');workPrevDraft=null;$('workUndoPreset').hidden=true;updateFileStatus();newConversation=false;selected=a.id;refresh(true).then(focusDeal).catch(e=>msg(e.message,true))};$('tasks').append(b)}}const signature=t?JSON.stringify(t):null;const editing=$('detail').contains(document.activeElement)&&document.activeElement?.matches('textarea:not([readonly]),input:not([readonly]),select')||Array.from($('detail').querySelectorAll('textarea')).some(el=>el.value.trim());if(!force&&editing&&renderedTaskId===t?.id)return;if(force||(t?(renderedTaskId!==t.id||renderedTaskSignature!==signature):$('empty').hidden))render(t)}
async function uploadDocument(file,message,mode){
 if(!file||file.size<1||file.size>512*1024)throw Error('Выберите файл до 512 КБ.');
 const bytes=new Uint8Array(await file.arrayBuffer());let binary='';
 for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
 const result=await api('/api/account/agent-tasks/document',{name:file.name,file:btoa(binary),message:message||'Проверь и исправь контракт, проверь выплату и возврат.',mode,bilateral:true});
 newConversation=false;$('taskView').value='active';archiveOffset=0;selected=result.id;await refresh(true);
}
function downloadLocal(name,text,type='application/json'){const url=URL.createObjectURL(new Blob([text],{type}));const a=E('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
const VOICE_SECONDS=60;
let activeSpeech=null,activeRecording=null,voiceEpoch=0,serverSpeechUnavailable=false;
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
 const notice=host.querySelector('small')||E('small','Нажимая «Продиктовать сделку», вы разрешаете отправить до 60 секунд аудио на RubleGuard или распознать речь средствами браузера. Не диктуйте секреты.');
 notice.setAttribute('role','status');
 const button=host.querySelector('button')||E('button','Продиктовать сделку','quiet rg-mic-button');
 const cancel=E('button','Отменить','quiet');cancel.type='button';cancel.hidden=true;
 button.disabled=false;button.type='button';button.setAttribute('aria-pressed','false');
 const Audio=window.AudioContext||window.webkitAudioContext;
 const SpeechRec=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!SpeechRec&&(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||!Audio)){button.disabled=true;notice.textContent='Голосовой ввод недоступен: нужен HTTPS и поддержка микрофона.';}
 function startBrowserSpeech(){
  if(!SpeechRec||!user||busy)return;
  stopVoice();
  const owner=user.id,epoch=voiceEpoch;
  let rec=null,timer=null,ended=false,transcript='';
  const session={button,phase:'recording',cancel:()=>abort(),finish:()=>finish()};
  activeRecording=session;
  const current=()=>activeRecording===session&&voiceEpoch===epoch&&user?.id===owner&&input.isConnected;
  const reset=()=>{button.textContent='Продиктовать сделку';button.setAttribute('aria-pressed','false');button.disabled=false;cancel.hidden=true;cancel.onclick=null;};
  function cleanup(){clearTimeout(timer);if(rec){rec.onresult=null;rec.onerror=null;rec.onend=null}}
  function release(){if(activeRecording===session)activeRecording=null;cleanup();reset()}
  function abort(message='Запись отменена.'){if(ended&&activeRecording!==session)return;ended=true;try{rec?.abort?.()}catch{}release();notice.textContent=message}
  function finish(){if(ended)return;ended=true;try{rec?.stop?.()}catch{}if(transcript&&current()){input.value=(input.value.trim()+' '+transcript).trim().slice(0,input.maxLength>0?input.maxLength:2000);notice.textContent='Речь распознана в браузере (Web Speech API). Проверьте текст перед отправкой.';input.focus()}else if(current()){notice.textContent='Речь не обнаружена. Повторите попытку.'}release()}
  try{
   rec=new SpeechRec();rec.lang='ru-RU';rec.interimResults=false;rec.maxAlternatives=1;
   cancel.hidden=false;cancel.onclick=()=>session.cancel();
   button.disabled=false;button.textContent='■ Завершить запись';button.setAttribute('aria-pressed','true');
   notice.textContent='Слушаю (браузерное распознавание ru-RU)…';
   rec.onresult=e=>{const parts=[];for(const res of e.results)if(res[0]?.transcript)parts.push(res[0].transcript);transcript=parts.join(' ').trim();finish()};
   rec.onerror=e=>{if(!ended){ended=true;release();notice.textContent='Ошибка браузерного распознавания: '+(e.error||'микрофон недоступен')+'.'}};
   rec.onend=()=>{if(!ended)finish()};
   timer=setTimeout(()=>session.finish(),VOICE_SECONDS*1000);
   rec.start();
  }catch{release();notice.textContent='Серверная модель Vosk отключена — нажмите кнопку микрофона ещё раз для распознавания в браузере.'}
 }
 button.onclick=async()=>{
  if(activeRecording?.button===button){if(activeRecording.phase==='recording')activeRecording.finish();return}
  if(!user||busy)return;
  if((serverSpeechUnavailable||!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||!Audio)&&SpeechRec){startBrowserSpeech();return}
  stopVoice();
  const owner=user.id,epoch=voiceEpoch;
  let context=null,stream=null,source=null,processor=null,mute=null,timer=null,permissionTimer=null,requestTimer=null,chunks=[],length=0,ended=false,requestController=null,interrupted=false,transport='legacy';
  const session={button,phase:'permission',cancel:()=>abort(),finish:()=>finish()};
  activeRecording=session;
  const current=()=>activeRecording===session&&voiceEpoch===epoch&&user?.id===owner&&input.isConnected;
  const reset=()=>{button.textContent='Продиктовать сделку';button.setAttribute('aria-pressed','false');button.disabled=false;cancel.hidden=true;cancel.onclick=null;};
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
    if(response.status===503&&SpeechRec){serverSpeechUnavailable=true;release();notice.textContent='Серверное распознавание недоступно — переключено на браузерное распознавание, повторите фразу.';return}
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
 const controls=E('div',undefined,'actions'),play=E('button','Озвучить ответ','quiet'),stop=E('button','Остановить звук','quiet');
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
if($('quickMic').disabled){
 $('guestMic').disabled=true;
 $('guestMic').title=$('guestVoiceStatus').textContent='Для голосового ввода нужны HTTPS и доступ к микрофону.';
}
window.addEventListener('pagehide',stopVoice);
// Permission prompts may temporarily hide a tab; cancellation is explicit.
function followup(host,t){
 const box=disclosure('Задать вопрос по сделке');
 const history=E('div'),form=E('form'),input=E('textarea');input.maxLength=500;input.placeholder='Например: что будет при просрочке или двойной выплате?';input.setAttribute('aria-label','Вопрос о проверенном контракте');
 const send=E('button','Спросить агента','primary');send.type='submit';let spoken='';
 const saved=followupHistory.get(t.id)||[];
 for(const pair of saved){history.append(E('div',pair.q,'bubble user'),E('div',pair.a,'bubble rg-agent-reply'));spoken=pair.a}
 const voice=E('div',undefined,'rg-voice');serverVoice(voice,input);
 form.append(input,voice,send);box.append(history,form);voiceOutput(box,()=>spoken);host.append(box);
 form.onsubmit=e=>{e.preventDefault();action(async()=>{if(activeRecording)throw Error('Сначала завершите распознавание или отмените запись.');stopVoice();const q=input.value.trim();if(!q||q.length>500)throw Error('Введите вопрос до 500 символов.');send.disabled=true;try{const r=await api('/api/account/agent-tasks/question',{id:t.id,question:q});const items=followupHistory.get(t.id)||[];items.push({q,a:r.answer});followupHistory.set(t.id,items);history.append(E('div',q,'bubble user'),E('div',r.answer,'bubble rg-agent-reply'));spoken=r.answer;input.value=''}finally{send.disabled=false}})};
}
function detailedAnswer(host,t){
 const answer=disclosure('Полный отчёт');
 const content=E('div');content.append(E('p','Подготавливаю объяснение…','muted'));answer.append(content);
 let spoken='';
 voiceOutput(answer,()=>spoken);host.append(answer);
 const owner=user?.id,key=String(owner)+':'+t.id+':'+JSON.stringify([t.status,t.steps,t.error,t.monitor]);
 const request=summaryCache.has(key)?Promise.resolve(summaryCache.get(key)):api('/api/account/agent-tasks/summary?id='+encodeURIComponent(t.id)).then(r=>{if(user?.id===owner){if(summaryCache.size>=24)summaryCache.delete(summaryCache.keys().next().value);summaryCache.set(key,r)}return r});
 request.then(r=>{
  if(!answer.isConnected||user?.id!==owner)return;
  content.replaceChildren();spoken=r.lines.map(l=>l.text).filter(s=>!s.includes('SHA-256')).join('. ');
  for(const line of r.lines)content.append(E(line.heading?'h4':'p',line.text));
 }).catch(e=>{if(answer.isConnected)content.replaceChildren(E('p',e.message,'error'))});
}
function documentActions(host,t){
 const ready=checkPassed(t);
 if(!ready&&!['needs_review','failed'].includes(t.status))return;
 const download=disclosure('Скачать результат'),actions=E('div',undefined,'actions');
 const exportFile=async fmt=>{const r=await fetch('/api/account/agent-tasks/export?id='+encodeURIComponent(t.id)+'&format='+fmt,{credentials:'same-origin'});if(!r.ok){let detail;try{detail=(await r.json()).error}catch{}throw Error(detail||'Не удалось скачать результат.')}const url=URL.createObjectURL(await r.blob()),a=E('a');a.href=url;a.download='RubleGuard-'+(['json','csv'].includes(fmt)?'contract':'result')+'.'+fmt;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
 const originalFormat=t.document?.format?.slice(1);if(ready&&['json','docx','txt','md','csv'].includes(originalFormat))actions.append(button('Скачать результат в исходном формате ('+originalFormat.toUpperCase()+')',()=>exportFile(originalFormat),true));
 actions.append(button('Скачать отчёт (PDF)',()=>exportFile('pdf'),true));
 const more=disclosure('Другие форматы');const row=E('div',undefined,'actions');
 for(const fmt of ready?['docx','json','zip','txt','md','csv']:['docx','txt','md'])row.append(button(fmt.toUpperCase(),()=>exportFile(fmt)));
 more.append(row);download.append(actions,more);host.append(download);
 if(ready)followup(host,t);
 if(!ready||t.status!=='ready')return;
 const offer=disclosure('Включить автоконтроль');offer.append(E('p','Сохраним эту сделку и будем перепроверять все сохранённые сделки аккаунта. Выплаты не запустятся.','muted'));
 const watch=E('button','Сохранить и включить аудит','quiet');watch.type='button';watch.onclick=()=>action(async()=>{if(!await window.rgConfirm('Включить аудит всех сделок?','Включить','Модель сохранится. Виртуальная выплата не запускается.'))return;await api('/api/account/agent-tasks/watch',{id:t.id});await refreshWatch(true);watch.disabled=true;watch.textContent='Аудит включён';});offer.append(watch);host.append(offer);
}
function renderProgress(host,t){
 if(!t.terms || t.status==='interviewing')return;
 const complete=checkPassed(t);
 const section=E('details',undefined,'rg-check-progress');
 section.append(E('summary',complete?'Что проверили':'Этапы проверки'));
 section.append(checkList(t));
 host.append(section);
}

function reviewPassed(t){
 return t.critic===true&&(!t.require_llm_review||t.llm_review?.decision==='ok');
}

function checkPassed(t){
 return ['ready','monitoring','completed'].includes(t.status)&&t.candidate&&t.verified===true&&reviewPassed(t)&&t.simulated===true;
}

function checkList(t){
 const reviewed=reviewPassed(t);
 const stages=[
  ['Условия сделки',true,false],
  ['Правила оплаты',!!t.candidate,false],
  ['Проверка правил',t.verified===true,t.verified===false],
  ['Независимая проверка',reviewed,t.critic===false||t.llm_review?.decision==='review'],
  ['Проверка выплаты и возврата',t.simulated===true,false]
 ];
 const list=E('ol',undefined,'rg-check-list');
 for(const [label,ok,failed] of stages){
  const row=E('li');row.dataset.state=ok?'done':failed?'review':'pending';
  row.append(E('span',ok?'✓':failed?'!':'○','rg-check-mark'),E('span',label),
   E('small',ok?'Готово':failed?'Нужна проверка':'Не завершено',failed?'':'sr-only'));
  list.append(row);
 }
 return list;
}

const usageRoles={interviewer:'Интервьюер',critic:'Проверка условий',revision:'Повторная сверка',
 planner:'Планировщик',contract_critic:'Критик контракта',assistant:'Помощник'};

function usageDetails(t){
 const usage=t.usage||t.consensus?.usage||t.interview?.consensus?.usage||t.document?.consensus?.usage;
 if(!usage)return null;
 const panel=disclosure('Расход GigaChat');
 if(usage.calls===0){panel.append(E('p','Вызовов GigaChat: 0.'));return panel}
 const number=new Intl.NumberFormat('ru-RU');
 const price=new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:6});
 const describe=row=>`${number.format(row.prompt_tokens)} токенов на входе · ${number.format(row.completion_tokens)} на выходе`;
 panel.append(E('p',usage.measured_calls?describe(usage):'Провайдер не передал данные о токенах.'));
 panel.append(E('p',`Получен расход для ${usage.measured_calls} из ${usage.calls} вызовов.`));
 panel.append(E('p',usage.cost_rub===null?'Стоимость недоступна. Нужны тариф и данные по всем вызовам.':'Стоимость по заданному тарифу '+price.format(Number(usage.cost_rub))+'.'));
 const roles=E('ul');
 for(const [role,row] of Object.entries(usage.by_role||{})){
  roles.append(E('li',`${usageRoles[role]||role} · ${row.measured_calls?describe(row):'данных о токенах нет'}`));
 }
 if(roles.children.length)panel.append(roles);
 return panel;
}

function renderBuyerAgreement(stage,t,send){
 const agreement=t.agreement;
 const expired=agreement?.expires_at&&Date.now()>=agreement.expires_at*1000;
 if(!sharedInvite||sharedInvite.id!==t.id)sharedInvite=loadSharedInvite(t.id);
 if(agreement?.status==='declined'){
  saveSharedInvite(null);
  stage.append(E('p','Продавец отклонил условия. Для правок создайте новую сделку.'));
  return;
 }
 if(agreement?.status==='accepted'&&!expired){
  if(sharedInvite?.id===t.id)saveSharedInvite(null);
  stage.append(E('p','Обе стороны согласились.'));
  const agreedMin=Number(agreement.agreed_seconds||60);
  const label=E('label','Демо-таймер песочницы (секунды вместо дней)'),timer=E('select');
  for(const sec of [agreedMin,...[60,120,300].filter(n=>n>agreedMin)]){
   const opt=E('option',sec+' сек.');opt.value=sec;timer.append(opt);
  }
  timer.value=String(agreement.agreed_seconds??300);label.append(timer);
  const timing=disclosure('Настроить время демонстрации');timing.append(label);
  stage.append(timing,button('Запустить виртуальный резерв',()=>send('agent-tasks/approve',{seconds:Number(timer.value)}),true));
  return;
 }
 const waiting=agreement?.status==='invited';
 if(!waiting&&!expired)stage.classList.add('rg-first-invite');
 if(expired&&sharedInvite?.id===t.id)saveSharedInvite(null);
 if(expired||waiting)stage.append(E('p',expired?'Ссылка истекла. Отправьте продавцу новую.':'Ждём решения продавца.'));
 if(waiting&&sharedInvite?.id===t.id&&sharedInvite.expiresAt===agreement.expires_at&&Date.now()<agreement.expires_at*1000){
  const label=E('label','Ссылка для продавца'),link=E('input');
  link.value=sharedInvite.url;link.readOnly=true;
  label.append(link);
  const actions=E('div',undefined,'actions');
  const copy=button('Скопировать ссылку',async()=>{
   try{await navigator.clipboard.writeText(link.value);copy.textContent='Ссылка скопирована'}
   catch{link.focus();link.select();copy.textContent='Скопируйте выделенный адрес'}
  },true);
  actions.append(copy);
  stage.append(label,actions,E('p','Для теста откройте ссылку в приватном окне.','muted'));
 }
 const demoLabel=E('label','Учебный демо-таймер (секунды вместо дней)'),demoSel=E('select');
 for(const sec of [60,120,300]){const opt=E('option',sec+' сек.');opt.value=sec;demoSel.append(opt)}
 demoSel.value='300';demoLabel.append(demoSel);
 const timing=disclosure('Настроить время демонстрации');timing.append(demoLabel);
 stage.append(timing);
 stage.append(button(waiting||expired?'Создать новую ссылку':'Согласен с условиями. Создать ссылку для продавца',async()=>{
  const result=await api('/api/account/agent-tasks/invite',{id:t.id,demo_seconds:Number(demoSel.value)});
  const url=new URL('/',location.origin);
  url.hash='invite='+result.id+'.'+result.token;
  saveSharedInvite({id:t.id,ownerId:user?.id||null,expiresAt:result.agreement.expires_at,url:url.href});
  await refresh(true);
  $('detail').querySelector('.rg-invite-link input')?.focus();
 },!waiting));
 stage.classList.add('rg-invite-link');
}

function renderBuyerConfirmation(host,t,send){
 if(!t.agreement?.shipped_at){
  activeDeliveryCodes.delete(t.id);
  host.append(E('p',t.terms.kind==='delivery'?'Ждём, когда продавец отметит отправку товара.':'Ждём, когда продавец отметит исполнение.'));
  return;
 }
 host.append(E('p',shipmentLabel(t.terms.kind,true)));
 if(t.terms.kind==='conditional')return;
 const savedCode=activeDeliveryCodes.get(t.id);
 const hasSaved=Boolean(savedCode&&Date.now()<savedCode.expiresAt*1000);
 if(savedCode&&!hasSaved)activeDeliveryCodes.delete(t.id);
 const form=E('form'),label=E('label','Одноразовый код'),input=E('input');
 input.autocomplete='one-time-code';input.autocapitalize='none';input.spellcheck=false;
 input.pattern='[0-9a-fA-F]{8}';input.maxLength=8;input.required=true;
 label.append(input);
 const code=E('p',hasSaved?'Учебный код '+savedCode.code:'');code.setAttribute('role','status');
 const issue=button('Получить учебный код',async()=>{
  const result=await api('/api/account/agent-tasks/delivery-code',{id:t.id});
  activeDeliveryCodes.set(t.id,{code:result.code,expiresAt:result.expires_at});
  code.textContent='Учебный код '+result.code;
  form.hidden=false;
  input.value='';input.focus();
 });
 const submit=E('button','Подтвердить исполнение','primary');submit.type='submit';
 form.hidden=!hasSaved;form.append(label,submit);
 form.onsubmit=event=>{event.preventDefault();void action(async()=>{await send('agent-tasks/confirm-event',{code:input.value.trim().toLowerCase()});activeDeliveryCodes.delete(t.id)})};
 host.append(issue,E('p','Код подтверждает получение и запускает виртуальную выплату продавцу.','muted'),code,form);
}

function render(t){
 if(voiceBusy())return;
 const checking=['queued','running'].includes(t?.status);
 const keepProgress=checking&&renderedTaskId===t.id&&$('detail').querySelector('.rg-deal-more')?.open;
 renderedTaskId=t?.id||null;
 renderedTaskSignature=t?JSON.stringify(t):null;
 updateStepper(t);
 $('empty').hidden=!!t;
 const host=$('detail');
 host.hidden=!t;
 if(!t)return;
 host.replaceChildren();
 const hasReport=['ready','needs_review','failed','monitoring','completed'].includes(t.status);
 const more=disclosure(checking?'Ход проверки':hasReport?'Отчёт и действия':'Подробнее');
 more.open=!!keepProgress;
 more.className='rg-deal-more';
 more.append(E('small',t.mode==='gigachat'?'GigaChat · AI':'Локальный режим'));
 if(t.origin?.kind==='proactive')host.append(E('p','Автопроверка «'+t.origin.name+'». Исходная сделка не изменена.','muted'));
 const send=async(path,data)=>{if(activeRecording)throw Error('Завершите или отмените запись.');stopVoice();await api('/api/account/'+path,{id:t.id,...data});await refresh(true)};
 if(t.provider_unavailable||t.interview?.provider_unavailable)host.append(E('p','GigaChat недоступен. Включён локальный разбор.','muted'));
 const piiList=t.pii_warnings||t.document?.pii_masked||[];
 if(piiList.length){
  const piiCard=E('section',undefined,'rg-verdict-card');
  piiCard.dataset.tone='warn';
  const piiBody=E('div');
  piiBody.append(E('h3','Личные реквизиты скрыты'));
  piiCard.append(statusIcon('!'),piiBody);
  host.append(piiCard);
 }
 if(t.document){
  const doc=t.document;
  host.append(E('small',doc.name));
  if(doc.request)more.append(E('p',doc.request));
  if(t.document_pending)host.append(E('p','Читаем документ…'));
  for(const q of doc.questions||[])host.append(E('p',q));
 }
 if(t.status==='interviewing'){
 let manual,kind,amount,deadline;
 renderRiskCard(host,t,()=>{
  manual.hidden=false;
  manual.open=true;
  manual.scrollIntoView({block:'nearest'});
  if(!kind.value)kind.focus();
  else if(!amount.value)amount.focus();
  else deadline.focus();
 });
 const draft=t.purchase_draft||t.guided_draft;
 const questions=t.questions??t.messages.at(-1)?.questions??[];
 const confirmDraft=draft?.deadline&&draft.kind&&draft.amount&&questions.length===1&&questions[0].includes('Подтверждаете');
 const askDeadline=t.purchase_draft&&!draft.deadline&&questions.length===1&&questions[0].includes('На сколько дней зарезервировать');
 if(t.messages.length){
  const history=disclosure('Переписка');
  for(const m of t.messages){
   history.append(E('div',m.user,'bubble user'));
   for(const q of m.questions||[])history.append(E('div',q,'bubble'));
  }
  more.append(history);
 }
 if(!t.proposal&&!t.risk){
  if(confirmDraft){
   dealSummary(host,draft);
   if(t.guided_draft)host.append(E('p','Проверим только эти условия.','muted'));
   host.append(button('Да, всё верно',()=>send('interview/message',{revision:t.revision,message:'Да',auto_prepare:true}),true));
  }else if(askDeadline){
   host.append(E('small',kinds[draft.kind]+' · '+dealMoney.format(draft.amount/100)),E('p','Через сколько дней вернуть деньги, если товар не придёт?','rg-question'));
  }else if(questions.length){
   for(const q of questions)host.append(E('p',q,'rg-question'));
  }else host.append(E('h3','Опишите сделку'));
 }
 const reply=t.proposal||t.risk||confirmDraft?disclosure('Изменить описание'):host;
 const input=E('textarea');
 input.maxLength=2000;
 input.placeholder=askDeadline?'Например, 7 дней':t.messages.length?'Ваш ответ':'Ноутбук за 45 000 ₽, возврат через 7 дней';
 input.setAttribute('aria-label','Описание или уточнение сделки');
 const inlineErr=E('p','','rg-interview-error');
 inlineErr.setAttribute('role','alert');
 inlineErr.hidden=true;
 if(interviewInlineNotice&&interviewInlineNotice.taskId===t.id){
  inlineErr.textContent=interviewInlineNotice.text;
  inlineErr.hidden=false;
  input.setAttribute('aria-invalid','true');
 }
 input.addEventListener('input',()=>{
  inlineErr.hidden=true;
  inlineErr.textContent='';
  input.removeAttribute('aria-invalid');
  if(interviewInlineNotice?.taskId===t.id)interviewInlineNotice=null;
 });
 const acts=E('div',undefined,'actions');
 const submit=button('Отправить',async()=>{
  if(activeRecording)throw Error('Сначала завершите распознавание или отмените запись.');
  stopVoice();
  const rawVal=input.value.trim();
  if(!rawVal){
   const msgText='Введите ответ или уточнение (например, «7 дней» или описание сделки).';
   interviewInlineNotice={taskId:t.id,text:msgText};
   inlineErr.textContent=msgText;
   inlineErr.hidden=false;
   input.setAttribute('aria-invalid','true');
   input.focus();
   return;
  }
  const prevQuestions=JSON.stringify(questions);
  const prevMsgCount=t.messages.length;
  interviewInlineNotice=null;
  submit.disabled=true;submit.textContent='Проверяем…';
  try{
   await send('interview/message',{revision:t.revision,message:rawVal,auto_prepare:true});
   const updated=tasks.find(x=>x.id===t.id);
   if(updated&&updated.status==='interviewing'&&!updated.proposal&&!updated.risk){
    const nextQList=updated.questions??updated.messages?.at(-1)?.questions??[];
    const nextQuestions=JSON.stringify(nextQList);
    if(nextQuestions===prevQuestions||((updated.messages?.length||0)>prevMsgCount&&nextQList.some(q=>q.includes('Напишите, например')))){
     const clip=rawVal.length>48?rawVal.slice(0,48)+'…':rawVal;
     const warn='Не удалось распознать параметры из ответа «'+clip+'». Ответьте короче (например, «7 дней») или откройте «Заполнить вручную» ниже.';
     interviewInlineNotice={taskId:t.id,text:warn};
     const box=$('detail').querySelector('.rg-interview-error'),ta=$('detail').querySelector('textarea');
     if(box){box.textContent=warn;box.hidden=false}
     if(ta){ta.setAttribute('aria-invalid','true');ta.focus()}
    }
   }
  }finally{submit.disabled=false;submit.textContent='Отправить'}
 },true);
 acts.append(submit);
 if(!t.messages.length){
  const ex=E('button','Заполнить пример','quiet');ex.type='button';
  ex.onclick=()=>{input.value=t.mode==='gigachat'?liveExample:offlineExample;input.focus()};
  acts.append(ex);
 }
 const audio=disclosure('Голосовой ввод и озвучивание');
 const voice=E('div',undefined,'rg-voice');serverVoice(voice,input);audio.append(voice);
 if(questions.length)voiceOutput(audio,()=>questions.join('. '));
 reply.append(input,inlineErr,acts,audio);
 manual=disclosure('Заполнить вручную');
 manual.hidden=!!t.risk;
 kind=E('select');
 for(const [k,v] of Object.entries(kinds)){let o=E('option',v);o.value=k;kind.append(o)}
 amount=E('input');amount.type='number';amount.min='0.01';amount.step='0.01';amount.placeholder='Например, 45000';
 deadline=E('input');deadline.type='number';deadline.min=1;deadline.max=365;deadline.placeholder='Например, 7';
 const lf=t.local_fields||{};
 const knownKind=t.proposal?.kind||draft?.kind||t.recognized?.kind||lf.kind||'';
 const knownAmount=t.proposal?.amount||draft?.amount||t.recognized?.amount||lf.amount||null;
 const knownDeadline=t.proposal?.deadline||draft?.deadline||t.recognized?.deadline||lf.deadline||'';
 amount.value=knownAmount?knownAmount/100:'';
 deadline.value=knownDeadline||'';
 if(!knownKind){const blank=E('option','Выберите тип сделки');blank.value='';kind.prepend(blank)}
 kind.value=knownKind;
 const fields=E('div',undefined,'rg-deal-fields');
 for(const [name,field] of [['Тип сделки',kind],['Сумма, ₽',amount],['Срок возврата, дни',deadline]]){
  const label=E('label',name);
  label.append(field);
  fields.append(label);
 }
 const replacement=E('input');replacement.type='checkbox';
 if(t.risk){
  const consent=E('label',undefined,'rg-checkbox-label');
  consent.append(replacement,E('span','Заменить спорные условия указанными в форме'));
  fields.append(consent);
 }
 fields.append(button('Сохранить параметры',()=>{
  if(!kind.value){kind.focus();throw Error('Выберите предмет сделки.');}
  const kopecks=cents(amount.value),days=Number(deadline.value);
  if(!Number.isInteger(days)||days<1||days>365){deadline.focus();throw Error('Укажите срок возврата от 1 до 365 дней.');}
  if(t.risk&&!replacement.checked){replacement.focus();throw Error('Отметьте согласие на замену спорных условий.');}
  return send('interview/message',{revision:t.revision,replace_conditions:replacement.checked,terms:{kind:kind.value,amount:kopecks,deadline:days}});
 }));
 manual.append(fields);
 if(t.proposal){
  const diffText=describeReplacementDiff(t.replaced_terms,t.proposal);
  if(diffText){const diffBox=E('div',undefined,'rg-simulation-result');diffBox.append(E('strong','Условия обновлены'),E('p',diffText));host.append(diffBox)}
  dealSummary(host,t.proposal);
  const lab=disclosure('Тестовая ловушка (для экспертов)'),trap=E('select');
  for(const [k,v] of [['','Нет'],['deadlock','Нет возврата'],['unauthorized','Подмена роли'],['double','Повторная выплата']]){let o=E('option',v);o.value=k;trap.append(o)}
  lab.append(trap);more.append(lab);
  host.append(button('Подтвердить и проверить',()=>send('interview/confirm',{revision:t.revision,trap:trap.value||null}),true))
 }
 host.append(manual);
 if(reply!==host)host.append(reply);
 const usage=usageDetails(t);if(usage)more.append(usage);
 }else{
  const monitoring=t.monitor&&checkPassed(t);
  verdictCard(monitoring?more:host,t);
  if(checking&&t.terms)more.append(checkList(t));
  else renderProgress(more,t);
  if(t.steps?.length){
   const sim=t.steps.filter(s=>s.tool==='simulate_contract'&&Array.isArray(s.observation)).at(-1);
   if(t.simulated&&sim){
    const proof=E('div',undefined,'rg-simulation-result');
    proof.append(E('strong','Тестовая симуляция пройдена'),E('p',sim.observation.length+' сценариев проверено: выплата, возврат по сроку и защита от повторного списания.'));
    const late=sim.observation.find(tr=>tr.name==='Просрочка'),repeat=sim.observation.find(tr=>tr.name==='Повтор выплаты');
    if(late?.final==='refunded')proof.append(E('small','✓ При просрочке средства возвращаются покупателю.'));
    if(repeat?.final==='paid'&&repeat.steps?.length===2&&repeat.steps[1].from==='paid'&&repeat.steps[1].to==='paid'&&JSON.stringify(repeat.steps[0].balances)===JSON.stringify(repeat.steps[1].balances))proof.append(E('small','✓ Повторное событие не вызывает двойную выплату.'));
    (more.querySelector('.rg-check-progress')||more).append(proof);
   }
  }
  const ready=t.status==='ready'&&checkPassed(t);
  if(ready&&t.bilateral){
   const stage=E('section',undefined,'rg-result-section');
   renderBuyerAgreement(stage,t,send);
   host.append(stage);
  }else if(ready){
   const stage=E('section',undefined,'rg-result-section');
   stage.append(E('h4','Виртуальный резерв'),E('p',t.interview?.auto_prepared?'Сверьте условия перед запуском резерва.':'Контракт допущен. Для демо время ускорено: секунды вместо дней.'));
   let timer=E('select');for(const sec of [15,60,120,300]){const opt=E('option',sec+' сек.');opt.value=sec;timer.append(opt)}
   if(t.terms.kind==='conditional')timer.value='120';
   let label=E('label','Демо-таймер (секунды вместо дней)');label.append(timer);
   if(t.interview?.auto_prepared){if(t.terms.kind!=='conditional')timer.value='60';const timing=disclosure('Настроить время демонстрации');timing.append(label);stage.append(timing,button('Подтвердить и запустить виртуальное исполнение',()=>send('agent-tasks/approve',{seconds:Number(timer.value)}),true))}
   else stage.append(label,button('Запустить виртуальное исполнение',()=>send('agent-tasks/approve',{seconds:Number(timer.value)}),true));
   host.append(stage);
  }
  if(t.monitor){
   const mon=E('section',undefined,'rg-result-section');
   mon.append(E('h4','Виртуальный баланс'));
   let g=E('div',undefined,'term-grid');for(const [k,v] of [['В резерве',t.monitor.balances?.escrow??(t.monitor.state==='locked'?t.terms.amount:0)],['Покупателю',t.monitor.balances?.buyer??0],['Продавцу',t.monitor.balances?.seller??0]]){let item=E('div');item.append(E('small',k),E('strong',dealMoney.format(v/100)));g.append(item)}
   mon.append(g,E('p','Состояние: '+({locked:'В резерве',disputed:'Спор открыт',paid:'Выплачено',refunded:'Возврат'}[t.monitor.state]||t.monitor.state)));
   if(t.monitor.pending_event&&t.status!=='completed')mon.append(E('p','Подтверждение принято. Обрабатываем выплату.','muted'));
   const monActs=E('div',undefined,'actions');
   if(t.bilateral&&t.monitor.state==='disputed'){
    const url=new URL('/',location.origin);url.hash='arbiter='+t.id;
    const label=E('label','Ссылка для арбитра'),link=E('input');
    link.value=url.href;link.readOnly=true;label.append(link);
    const copyArbiter=button('Скопировать',async()=>{
     try{await navigator.clipboard.writeText(link.value);copyArbiter.textContent='Ссылка скопирована'}
     catch{link.focus();link.select();copyArbiter.textContent='Скопируйте выделенный адрес'}
    });
    mon.append(E('p','Передайте ссылку арбитру. Для решения спора ему потребуется отдельный аккаунт с правами арбитра.'),label,copyArbiter);
   }
   if(t.status==='monitoring'&&t.monitor.state==='locked'&&!t.monitor.pending_event){
    if(t.bilateral){
     mon.append(E('p','Срок по договору — '+t.terms.deadline+' дн. В демо — до '+new Date(t.monitor.due*1000).toLocaleTimeString('ru-RU')+'.','muted'));
     renderBuyerConfirmation(mon,t,send);
    }else monActs.append(button('Подтвердить событие в песочнице',()=>send('agent-tasks/enqueue-event',{event_id:'confirm-'+t.id}),true));
    monActs.append(button('Открыть спор',()=>send('agent-tasks/dispute',{})));
   }
   if(t.status==='needs_review'&&['locked','disputed'].includes(t.monitor.state)){mon.append(E('p','Резерв сохранён. После устранения сбоя можно повторить проверку без изменения условий.','muted'));monActs.append(button('Возобновить проверку резерва',()=>send('agent-tasks/retry-monitor',{}),true))}
   if(t.status==='monitoring'&&t.monitor.state==='locked'&&!t.monitor.pending_event&&t.terms.kind==='conditional'&&(!t.bilateral||t.agreement?.shipped_at))monActs.append(button('Ключ внешнего события',async()=>{const r=await api('/api/account/agent-tasks/source-key',{id:t.id});$('sourceToken').value=r.token;$('sourceDialog').showModal()}));
   if(monActs.children.length)mon.append(monActs);
   host.append(mon);
  }
  if(hasReport){detailedAnswer(more,t);documentActions(more,t)}
  const tech=E('details',undefined,'rg-tech-details');
  tech.append(E('summary','Технические детали'));
  let hasTech=false;
  if(t.interview?.auto_prepared&&!t.document&&t.interview.messages?.length){
   hasTech=true;
   const dlg=disclosure('Диалог уточнения');
   for(const m of t.interview.messages){dlg.append(E('div',m.user,'bubble user'));for(const q of m.questions||[])dlg.append(E('div',q,'bubble'))}
   tech.append(dlg);
  }
  if(t.document?.source_text){hasTech=true;const src=disclosure('Извлечённый текст документа');src.append(E('pre',t.document.source_text));tech.append(src)}
  if(t.document?.original){hasTech=true;jsonBox(tech,'Исходный DSL документа',t.document.original)}
  if(t.candidate){hasTech=true;jsonBox(tech,'Правила контракта (JSON DSL)',t.candidate)}
  if(t.agreement?.sha256){hasTech=true;jsonBox(tech,'Отпечаток проверенных условий',t.agreement.sha256)}
  if(t.steps?.length){
   hasTech=true;
   const journal=disclosure('Журнал шагов агента ('+t.steps.length+')');
   const list=E('ol',undefined,'rg-agent-trace');
   for(const [i,s] of t.steps.entries()){list.append(E('li',(toolNames[s.tool]||s.tool)+' · '+(s.elapsed_ms??0)+' мс'));jsonBox(journal,`${i+1}. ${toolNames[s.tool]||s.tool} · ${s.elapsed_ms??0} мс`,s.observation)}
   journal.append(list);tech.append(journal);
  }
  if(t.llm_review){hasTech=true;const review=disclosure('Заключение независимого критика');review.append(E('p','Решение: '+t.llm_review.decision));for(const note of t.llm_review.notes)review.append(E('p',note));tech.append(review)}
  const usage=usageDetails(t);if(usage){hasTech=true;tech.append(usage)}
  if(t.monitor?.trace){hasTech=true;jsonBox(tech,'Журнал исполнения',t.monitor.trace)}
  if(t.monitor?.audit_count){hasTech=true;tech.append(E('p','Фоновые проверки: '+t.monitor.audit_count,'muted'))}
  if(t.total_failures||t.recoveries){hasTech=true;if(t.total_failures)tech.append(E('p','Ошибок за всё время: '+t.total_failures+' · подряд: '+(t.failures||0),'muted'));if(t.recoveries)tech.append(E('p','Восстановлений после сбоя: '+t.recoveries,'muted'))}
  if(hasTech)more.append(tech);
 }
 if($('taskView').value==='active'&&['completed','failed','cancelled'].includes(t.status)&&t.monitor?.state!=='locked')more.append(button('Перенести в архив',()=>send('agent-tasks/archive',{})));
 if(!t.monitor&&['interviewing','queued','running','ready','needs_review'].includes(t.status)){let actions=E('div',undefined,'actions');actions.append(button('Отменить задачу',()=>send('agent-tasks/cancel',{})));more.append(actions)}
 host.append(more);
}
async function startConversation(){newConversation=false;const t=await api('/api/account/interview/start',{mode:$('mode').value,bilateral:true});$('taskView').value='active';archiveOffset=0;selected=t.id;return t}
function updateFileStatus(){const f=$('quickFile').files[0];$('fileStatus').textContent=f?f.name+' · '+Math.ceil(f.size/1024)+' КБ':'';$('clearFile').hidden=!f}
$('quickFile').onchange=updateFileStatus;$('clearFile').onclick=()=>{$('quickFile').value='';updateFileStatus()};
$('quickForm').onsubmit=e=>{
 e.preventDefault();
 action(async()=>{
  if(activeRecording)throw Error('Сначала завершите распознавание или отмените запись.');
  stopVoice();
  const value=$('quickIntent').value.trim(),file=$('quickFile').files[0];
  if(!value&&!file)throw Error('Введите описание сделки или прикрепите контракт.');
  const btn=$('quickSend');btn.disabled=true;btn.textContent='Проверяем…';
  try{await submitDealIntent(value,null,file||null)}
  finally{btn.disabled=false;btn.textContent='Проверить сделку'}
 });
};
function focusDeal(){
 $('historyDrawer').open=false;
 $('detail').focus({preventScroll:true});
 $('agent').scrollIntoView({block:'start'});
}
async function newDeal(){if(!await mayNavigate())return false;$('historyDrawer').open=false;stopVoice();refreshSeq++;renderedTaskId=null;selected=null;updateStepper(null);$('empty').hidden=false;$('detail').hidden=true;$('quickIntent').value='';$('quickFile').value='';resetPresets('[data-work-preset]');workPrevDraft=null;$('workUndoPreset').hidden=true;updateFileStatus();$('quickIntent').focus();newConversation=true;return true} $('start').onclick=newDeal;$('startVoice').onclick=async()=>{if(!await newDeal())return;$('quickMic').scrollIntoView({block:'center'});if(!$('quickMic').disabled){$('quickMic').focus();$('quickMic').click()}};$('reload').onclick=async()=>{if(await mayNavigate())action(()=>refresh(true))};$('bench').onclick=()=>action(async()=>{const r=await api('/api/benchmark',{});let h=$('benchResult');h.replaceChildren(E('h3',r.correct+' / '+r.total+' верных вердиктов'),E('p',r.property_passed+' / '+r.property_checks+' проверок свойств прошли. Исходники без возврата по сроку отклонены: '+r.deadlocks_rejected+' / '+r.deadlocks+'.'),E('p',r.valid_cases+' корректных сделок и '+(r.total-r.valid_cases)+' ловушек. Ответ интервьюера: '+r.interviews_correct+' / '+r.total+'. Совпадение с эталонными свойствами: '+r.gold_matches+' / '+r.total+'.','muted'));jsonBox(h,'Результаты по сделкам',r.rows)});
function ruPlural(n,one,few,many){const m10=n%10,m100=n%100;return m10===1&&m100!==11?one:m10>=2&&m10<=4&&(m100<12||m100>14)?few:many}

(async()=>{try{let status=await api('/api/status');configured=status.configured;
 if(status.speech_configured===false)serverSpeechUnavailable=true;
 if(status.database==='demo-sqlite')$('demoNotice').hidden=false;
 for(const select of [$('mode'),$('watchMode')])select.querySelector('[value="gigachat"]').disabled=!configured;
 $('apiStatus').textContent=configured?'ИИ-помощник: GigaChat подключён':'Локальная проверка · без внешнего ИИ';$('mode').value=configured?'gigachat':'offline';await refreshUser()}catch(e){msg(e.message,true)}})();
// Only the selected, newly queued check needs a faster first response.
let pendingId=null,fastUntil=0,lastPoll=0;
setInterval(async()=>{
 if(busy||!user||polling||document.hidden||voiceBusy())return;
 const task=tasks.find(t=>t.id===selected);
 const waiting=['queued','running'].includes(task?.status);
 const now=Date.now();
 if(!waiting)pendingId=null;
 else if(pendingId!==task.id){
  pendingId=task.id;
  fastUntil=now+3000;
 }
 if(!(waiting&&now<fastUntil)&&now-lastPoll<2500)return;
 lastPoll=now;
 polling=true;
 try{await refresh()}
 catch(e){fastUntil=0;if(!busy)msg(e.message,true)}
 finally{polling=false}
},500);

let workerActive=null;
async function workerHealth(){try{const r=await fetch('/api/health',{cache:'no-store'});const d=await r.json();const n=Number(d.active_workers||0);workerActive=d.worker==='active';$('workerStatus').textContent=workerActive?'Фоновая проверка: активна ('+n+' '+ruPlural(n,'процесс','процесса','процессов')+')':'Фоновая проверка: воркер не запущен';}catch{workerActive=false;$('workerStatus').textContent='Фоновая проверка: недоступна'}}
workerHealth();setInterval(workerHealth,15000);

let watchSeq=0;
async function refreshWatch(force=false){if(!user)return;const uid=user.id,seq=++watchSeq;const d=await api('/api/account/watch');if(!user||user.id!==uid||seq!==watchSeq)return;if(force){$('watchEnabled').checked=d.enabled;$('watchMode').value=d.mode}$('watchBadge').textContent=d.enabled?'Включён':'Выключен';$('watchSummary').textContent='Проверено записей (включая повторные обходы): '+d.scanned+(d.last_scan?' · последний обход '+new Date(d.last_scan*1000).toLocaleTimeString():'');let h=$('watchHistory');h.replaceChildren();if(d.history.length)h.append(E('h3','История мониторинга'));for(const r of d.history){let row=E('div',undefined,'row');row.append(E('small',({safe:'Допустим',invalid:'Требуется ручная проверка',queued:'Создан автоаудит',queued_ai:'Создан AI-аудит'}[r.outcome]||r.outcome)+' · '+r.deal_id));if(r.task_id)row.append(button('Открыть задачу',async()=>{$('taskView').value='active';archiveOffset=0;selected=r.task_id;await refresh(true)}));h.append(row)}}
$('watchSave').onclick=()=>action(async()=>{await api('/api/account/watch/settings',{enabled:$('watchEnabled').checked,mode:$('watchMode').value});await refreshWatch(true)});
$('watchExample').onclick=()=>{$('watchDraft').value=JSON.stringify({version:1,kind:'delivery',amount:15000000,deadline:7,initial:'locked',rules:[{source:'locked',event:'delivery_confirmed',actor:'buyer',window:'before',target:'paid',recipient:'seller'}]},null,2);$('watchName').value='Учебная поставка без возврата'};
$('watchImport').onclick=()=>action(async()=>{let c;try{c=JSON.parse($('watchDraft').value)}catch{throw Error('Некорректный JSON')};await api('/api/account/watch/import',{name:$('watchName').value,contract:c});$('watchDraft').value='';await refreshWatch(true)});
$('closeSource').onclick=()=>$('sourceDialog').close();$('sourceDialog').addEventListener('close',()=>$('sourceToken').value='');
setInterval(()=>{if(user&&!busy&&!document.hidden)refreshWatch().catch(()=>{})},8000);

let lastTaskView='active';$('taskView').onfocus=()=>{lastTaskView=$('taskView').value};$('taskView').onchange=async()=>{if(!await mayNavigate()){$('taskView').value=lastTaskView;return}lastTaskView=$('taskView').value;stopVoice();$('quickIntent').value=$('quickFile').value='';resetPresets('[data-work-preset]');workPrevDraft=null;$('workUndoPreset').hidden=true;updateFileStatus();newConversation=false;archiveOffset=0;selected=null;refresh(true).catch(e=>msg(e.message,true))};
$('archiveNext').onclick=async()=>{if(!await mayNavigate())return;stopVoice();archiveOffset+=100;selected=null;refresh(true).catch(e=>msg(e.message,true))};
$('archivePrev').onclick=async()=>{if(!await mayNavigate())return;stopVoice();archiveOffset=Math.max(0,archiveOffset-100);selected=null;refresh(true).catch(e=>msg(e.message,true))};

// Native modal catalog with synonym matching, column-header hiding, Esc close & shortcuts (/ and Cmd/Ctrl+K).
const catalog=$('catalog');
let catalogOpener=null;
function openCatalog(focusSearch=false,opener=null){
 catalogOpener=opener||document.activeElement;
 $('catalogSearch').value='';filterCatalog();
 catalog.showModal();
 if(focusSearch)$('catalogSearch').focus();
}
function filterCatalog(){
 const q=$('catalogSearch').value.trim().toLocaleLowerCase('ru');
 let count=0;
 for(const sec of catalog.querySelectorAll('.rg-menu-grid section')){
  let visibleInSection=0;
  for(const link of sec.querySelectorAll('a')){
   const haystack=(link.textContent+' '+(link.dataset.keywords||'')).toLocaleLowerCase('ru');
   const match=!q||haystack.includes(q);
   link.hidden=!match;
   if(match){count++;visibleInSection++}
  }
  sec.hidden=visibleInSection===0;
 }
 $('catalogEmpty').hidden=count>0;
 $('catalogStatus').textContent=q?(count?'Найдено разделов: '+count:'Ничего не найдено'):'';
}
$('catalogOpen').onclick=()=>openCatalog(false,$('catalogOpen'));
$('catalogFind').onclick=()=>openCatalog(true,$('catalogFind'));
$('catalogClose').onclick=()=>catalog.close();
$('catalogSearch').oninput=filterCatalog;
$('catalogSearch').addEventListener('keydown',e=>{
 if(e.key==='Escape'){e.preventDefault();catalog.close()}
});
catalog.addEventListener('close',()=>{if(catalogOpener&&typeof catalogOpener.focus==='function'&&catalogOpener.offsetParent!==null)catalogOpener.focus()});
catalog.addEventListener('click',e=>{
 const link=e.target.closest('a');
 if(link){
  catalogOpener=null;
  catalog.close();
  if(!user&&link.hash==='#agent')$('guestQuickInput').focus();
 }
});
document.addEventListener('keydown',e=>{
 if(document.querySelector('dialog[open]'))return;
 const tag=document.activeElement?.tagName;
 const editable=tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT'||document.activeElement?.isContentEditable;
 if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();openCatalog(true,$('catalogFind'))}
 else if(e.key==='/'&&!e.metaKey&&!e.ctrlKey&&!e.altKey&&!editable){e.preventDefault();openCatalog(true,$('catalogFind'))}
});

if('IntersectionObserver' in window){
 const sticky=$('mobileStickyCta');
 const heroEl=document.querySelector('.hero');
 const agentEl=$('agent');
 let heroVisible=true,agentVisible=false;
 const updateSticky=()=>{sticky.hidden=!!user||heroVisible||agentVisible};
 syncSticky=updateSticky;
 const stickyObs=new IntersectionObserver(entries=>{
  for(const entry of entries){
   if(entry.target===heroEl){
    heroVisible=entry.isIntersecting;
   }
   if(entry.target===agentEl)agentVisible=entry.isIntersecting;
  }
  updateSticky();
 },{threshold:0.08});
 if(heroEl)stickyObs.observe(heroEl);
 if(agentEl)stickyObs.observe(agentEl);
}

// Direct links to #expertTools scroll and expand cleanly.
function revealExpert(){
 if(location.hash==='#expertTools'){$('expertTools').open=true;requestAnimationFrame(()=>$('expertTools').scrollIntoView())}
}
window.addEventListener('hashchange',revealExpert);revealExpert();
for(const link of document.querySelectorAll('a[href="#expertTools"]'))link.onclick=()=>{$('expertTools').open=true};
for(const link of document.querySelectorAll('a[href="#agent"]'))link.onclick=e=>{if(!user){e.preventDefault();$('guestQuickInput').scrollIntoView({block:'center'});$('guestQuickInput').focus()}};

// The educational simulator never sends events to a live task.
(()=>{
const sampleRub=cents=>new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',minimumFractionDigits:0}).format(cents/100);
const draft=$('guestQuickInput');
const picker=$('guestSamples');
const sampleButtons=[...picker.querySelectorAll('[data-preset]')];
const workExamples=[...document.querySelectorAll('[data-work-preset]')];
const originalLead=$('lead').textContent,originalHint=draft.placeholder;
const motion=matchMedia('(prefers-reduced-motion: reduce)');
// Keep details native when motion is reduced or the browser lacks Web Animations.
for(const answer of $('faq').querySelectorAll('details > .faq-answer')){
 if(!answer.animate)continue;
 const details=answer.parentElement,summary=details.querySelector('summary');
 let current;
 summary.addEventListener('click',event=>{
  if(motion.matches||event.defaultPrevented)return;
  event.preventDefault();
  const start=details.open?answer.getBoundingClientRect().height:0;
  const opening=!details.open||details.dataset.faqMotion==='closing';
  current?.cancel();
  details.open=true;
  const end=opening?answer.getBoundingClientRect().height:0;
  details.dataset.faqMotion=opening?'opening':'closing';
  if(!opening&&answer.contains(document.activeElement))summary.focus({preventScroll:true});
  // Closing waits for the slide; changing direction uses the currently visible height.
  const animation=current=answer.animate([{height:start+'px'},{height:end+'px'}],{
   duration:Math.abs(start-end)<1?0:opening?260:180,
   easing:'cubic-bezier(.16,1,.3,1)',
   fill:'both'
  });
  animation.onfinish=()=>{
   if(current!==animation)return;
   details.open=opening;
   delete details.dataset.faqMotion;
   current=null;
   animation.cancel();
  };
 });
 answer.addEventListener('focusin',()=>current?.finish());
}
const playing=new WeakMap();
function feedback(el,frames,duration=240,delay=0,easing='cubic-bezier(.2,.8,.2,1)'){
 playing.get(el)?.cancel();
 if(motion.matches||!el.animate)return;
 const animation=el.animate(frames,{duration,delay,easing});
 playing.set(el,animation);
}
const appear=[{opacity:.35,transform:'translateY(6px)'},{opacity:1,transform:'none'}];
function audience(n){
 const changed=segment!==n;
 if(!changed&&$('scene').hasChildNodes())return;
 segment=n;
 $('personal').setAttribute('aria-pressed',String(!n));
 $('business').setAttribute('aria-pressed',String(!!n));
 $('lead').textContent=n?'Проверьте условия оплаты поставки или работ и узнайте, когда деньги вернутся компании.':originalLead;
 draft.placeholder=n?'Мебель за 180 000 ₽. Оплата после приёмки, возврат через 21 день.':originalHint;
 sampleButtons[0].textContent=n?'Поставка':'Ноутбук';
 sampleButtons[1].textContent=n?'Работы':'Ремонт';
 workExamples[0].textContent=n?'Поставка · 180 000 ₽':'Ноутбук · 45 000 ₽';
 workExamples[1].textContent=n?'Работы · 80 000 ₽':'Услуга · 25 000 ₽';
 for(const b of [...sampleButtons,...workExamples])b.setAttribute('aria-pressed','false');
 if(changed)feedback($('lead'),appear);
 showStep(0);
 simulate('locked');
}
$('personal').onclick=()=>audience(0);
$('business').onclick=()=>audience(1);
$('guestLogin').onclick=()=>{
 if(!user){openAuth(false);return}
 const history=$('tasks').closest('details');
 if(history)history.open=true;
 const list=$('tasks').closest('aside');
 list.tabIndex=-1;list.focus({preventScroll:true});list.scrollIntoView({block:'center'});
 const target=history||list;
 target.classList.remove('rg-pulse-highlight');
 void target.offsetWidth;
 target.classList.add('rg-pulse-highlight');
 setTimeout(()=>target.classList.remove('rg-pulse-highlight'),1400);
 window.rgNotify?.('Показан список сделок ('+tasks.length+')');
};
$('faqHistoryLink').onclick=e=>{if(user){e.preventDefault();$('guestLogin').click()}};
$('attach').onclick=()=>$('guestFile').click();
function toggleExamples(show){
 picker.hidden=!show;
 if(show)feedback(picker,appear,180);
 $('sample').setAttribute('aria-expanded',String(show));
}
$('sample').onclick=()=>toggleExamples(picker.hidden);
for(const button of sampleButtons)button.addEventListener('click',()=>toggleExamples(false));
$('guestQuickForm').addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!picker.hidden){
  toggleExamples(false);
  $('sample').focus({preventScroll:true});
 }
});
function resizeDraft(){
 draft.style.height='';
 if(draft.scrollHeight>draft.clientHeight)draft.style.height=Math.min(180,draft.scrollHeight)+'px';
}
draft.addEventListener('input',resizeDraft);
picker.addEventListener('click',resizeDraft);
$('guestUndoPreset').addEventListener('click',resizeDraft);
const feature=$('feature');
$('featureClose').onclick=()=>feature.close();
for(const [i,card] of [...document.querySelectorAll('#benefits .case')].entries()){
 card.onclick=()=>{
  const [detail,label]=[
   ['Без срока возврата деньги могут остаться в резерве. Проверьте пример и посмотрите, какое условие стоит добавить.','Вставить пример без возврата'],
   [configured?'Опишите, за что и когда нужно платить. Помощник уточнит недостающие условия и подготовит их к проверке.':'Укажите услугу, сумму и срок возврата. Проверим, достаточно ли этих условий для выплаты.','Вставить пример услуги'],
   ['Сравните выплату, возврат и спор на одной виртуальной сделке. Симулятор не меняет ваши проверки.','Открыть симулятор']
  ][i];
  $('featureTitle').textContent=card.querySelector('strong').textContent;
  $('featureBody').textContent=detail;
  $('featureAction').textContent=label;
  $('featureAction').onclick=async()=>{
   feature.close();
   if(i===2){openSimulator();return}
   if(user){
    if(!await newDeal())return;
    const input=$('quickIntent');
    input.value=presets[i===0?'trap':'service']();
    input.dispatchEvent(new Event('input'));
    input.focus();input.scrollIntoView({block:'center'});
   }else{
    sampleButtons[i===0?2:1].click();
    draft.focus();draft.scrollIntoView({block:'center'});
   }
  };
  feature.dataset.art=String(i);
  feature.showModal();
 };
}
const steps=[...$('how').querySelectorAll('.steps button')];
const parties=[...$('flow').querySelectorAll('.party')];
const eventButtons=[...$('simulator').querySelectorAll('[data-event]')];
const flow=$('flow');
const result=$('resultTitle').closest('.result');
const decisions=$('simulator').querySelector('.decisions');
let currentStep=0;
function sampleDeal(){
 return segment
  ? {title:'Поставка мебели',amount:18000000,days:21,description:'Заказываем мебель за 180 000 ₽. Поставщику платим после приёмки.'}
  : {title:'Ноутбук с рук',amount:4500000,days:7,description:'Покупаю ноутбук за 45 000 ₽. Продавец получит оплату, когда я подтвержу получение.'};
}
function showStep(index){
 currentStep=index;
 const {title,amount,days,description}=sampleDeal();
 const sum=sampleRub(amount),deadline=days+' '+ruPlural(days,'день','дня','дней');
 const scenes=[
  ['sheet',title,'<p class="quote">'+description+'</p><p>Напишите, сколько платите, когда продавец получит оплату и в каком случае деньги вернутся.</p>','Проверить условия'],
  ['info','Не указан срок возврата','<p>Если товар не придёт, непонятно, когда вернуть деньги покупателю.</p><p><strong>В нашем примере:</strong> вернуть '+sum+', если за '+deadline+' покупатель не подтвердил получение.</p>','Добавить срок возврата'],
  ['checkIcon','Что согласуют стороны','<dl><div><dt>Сумма</dt><dd>'+sum+'</dd></div><div><dt>Оплата</dt><dd>После подтверждения получения</dd></div><div><dt>Возврат</dt><dd>Через '+deadline+' без подтверждения</dd></div></dl><p>Покупатель и продавец согласуют эти условия.</p>','Посмотреть, где деньги'],
  ['lock','Деньги пока отложены','<p>До подтверждения получения '+sum+' остаются в резерве. В этом примере сумма виртуальная, настоящие деньги никто не переводит.</p><p>Посмотрите, что было бы при доставке, возврате или споре.</p>','Попробовать на примере']
 ];
 const [icon,heading,body,action]=scenes[index];
 const first=!$('scene').hasChildNodes();
 steps.forEach((b,i)=>{
  b.setAttribute('aria-pressed',String(i===index));
  b.classList.toggle('passed',i<index);
 });
 $('scene').innerHTML='<h3 class="stage-top'+(index===1?' warn':'')+'"><svg><use href="#'+icon+'"/></svg>'+heading+'</h3>'+body;
 $('advance').querySelector('span').textContent=action;
 if(!first)feedback($('scene'),appear);
}
steps.forEach((button,index)=>button.onclick=()=>{if(currentStep!==index)showStep(index)});
function openSimulator(){
 simulate('locked');
 $('simulator').scrollIntoView({block:'start'});
 eventButtons[0].focus({preventScroll:true});
}
$('advance').onclick=()=>currentStep===3?openSimulator():showStep(currentStep+1);

function simulate(event){
 const {title,amount,days}=sampleDeal();
 const sum=sampleRub(amount),deadline=days+' '+ruPlural(days,'день','дня','дней');
 const states={
  locked:[1,'Деньги временно отложены','Это резерв: продавец ещё ничего не получил. Выберите событие, чтобы посмотреть, куда уйдёт виртуальная сумма.'],
  paid:[2,'Продавец получил '+sum,'Покупатель подтвердил получение товара. Сумма перешла из резерва продавцу.'],
  refund:[0,'Покупателю вернулись '+sum,'За '+deadline+' покупатель не подтвердил получение. По условиям примера деньги вернулись автоматически.'],
  dispute:[1,'Деньги пока не переводятся','При споре сумма остаётся в резерве. В примере арбитр решает, кому её перечислить. Выберите, чем закончился спор.'],
  release:[2,'Продавцу перечислены '+sum,'Арбитр решил, что продавец выполнил условия сделки.'],
  return:[0,'Покупателю вернулись '+sum,'Арбитр решил спор в пользу покупателя.'],
  expiry:[0,'Срок рассмотрения истёк','Арбитр не принял решение вовремя. По условиям примера '+sum+' вернулись покупателю.']
 };
 const [side,heading,why]=states[event];
 $('scenario').innerHTML=title+' за '+sum+'<i> · </i><span>Срок возврата — '+deadline+'</span>';
 const fromDispute=['release','return','expiry'].includes(event);
 for(const button of eventButtons){
  if(button.parentElement.classList.contains('events')){
   button.setAttribute('aria-pressed',String(button.dataset.event===(fromDispute?'dispute':event)));
  }
 }
 const previous=flow.dataset.side;
 const moved=previous!==undefined&&previous!==String(side);
 flow.dataset.side=String(side);
 flow.classList.toggle('paused',event==='dispute');
 // Keep the balances exact. Only animate the arrival, never intermediate amounts.
 if(previous!==undefined){
  const destination=parties[side];
  for(const party of parties)playing.get(party.querySelector('span'))?.cancel();
  if(moved){
   feedback(flow.querySelector('.transfer span'),[
    {translate:'0 0'}, {translate:'0 -8px',offset:.5}, {translate:'0 0'}
   ],460,0,'ease-in-out');
  }
  if(moved||event==='dispute'){
   feedback(destination.querySelector('span'),[
    {scale:1},{scale:1.07,offset:.42},{scale:1}
   ],260,moved?340:0);
  }
  feedback(result,appear);
 }
 parties.forEach((party,i)=>{
  party.classList.toggle('current',i===side);
  party.querySelector('strong').textContent=sampleRub(i===side?amount:0);
 });
 $('resultTitle').textContent=heading;
 $('resultText').textContent=why;
 decisions.hidden=event!=='dispute';
 if(event==='dispute')feedback(decisions,appear,200);
 if(fromDispute)$('simulator').querySelector('[data-event="dispute"]').focus({preventScroll:true});
}
eventButtons.forEach(button=>button.onclick=()=>{
 if(button.getAttribute('aria-pressed')==='true'&&button.dataset.event!=='dispute')return;
 simulate(button.dataset.event);
});
$('restart').onclick=()=>simulate('locked');
audience(0);
})();
