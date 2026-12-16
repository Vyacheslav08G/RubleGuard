(()=>{
 const $=id=>document.getElementById(id), lang=()=>document.documentElement.lang==='en', tr=(ru,en)=>lang()?en:ru;
 let user=null, ready=false, entries=[], tasks=[], failure='', busy=false;
 const request=async(path, data)=>{let r;try{r=await fetch('/api/account/'+path,{cache:'no-store',...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})})}catch{throw Error(tr('Нет связи с сервером. Проверьте интернет.','Cannot reach server. Check your connection.'))}let j;try{j=await r.json()}catch{throw Error(tr('Сервер временно недоступен.','Server temporarily unavailable.')+' (HTTP '+r.status+')')}if(!r.ok)throw Error(j.error||'HTTP '+r.status);return j};
 const button=document.createElement('button');button.type='button';button.className='secondary rg-account-trigger';button.id='rgAccountOpen';button.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M5 21v-3a7 7 0 0 1 14 0v3"/></svg><span></span>';$('rgSettingsOpen').after(button);
 const d=document.createElement('dialog');d.className='rg-account-dialog rg-access';d.setAttribute('aria-labelledby','rgAccountTitle');d.innerHTML=`<div class="rg-access-head">
  <button type="button" class="rg-close secondary" id="rgAccountClose" aria-label="Закрыть"></button>
  <h2 id="rgAccountTitle"></h2><p id="rgAccountDescription"></p>
 </div>
 <div id="rgAccountGuest">
 <form id="rgAccountForm"><div class="rg-credentials"><label id="rgNameLabel"><span></span><input id="rgAccountName" maxlength="80" autocomplete="name"></label><label><span id="rgEmailLabel">Логин</span><input autofocus aria-describedby="rgLoginHint" id="rgAccountEmail" type="text" minlength="3" maxlength="40" pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{2,39}" autocomplete="username" autocapitalize="none" required></label><small id="rgLoginHint"></small><label id="rgMailLabel" hidden><span>Email</span><input id="rgMailAddress" type="email" autocomplete="email" maxlength="254"></label><label><span id="rgPasswordLabel"></span><input id="rgAccountPassword" type="password" minlength="10" maxlength="128" aria-describedby="rgPasswordRules" required></label><div id="rgPasswordRules" class="rg-password-rules" hidden><strong id="rgRulesTitle"></strong><small id="rgPwLength"></small><small id="rgPwVariety"></small><small id="rgPwLogin"></small><small id="rgPwCommon"></small></div><label id="rgConfirmLabel" hidden><span>Повторите пароль</span><input id="rgConfirmPassword" type="password" maxlength="128" autocomplete="new-password" aria-describedby="rgPwMatch"><small id="rgPwMatch" role="status"></small></label><label id="rgShowLabel" class="rg-checkbox-label"><input id="rgShowPassword" type="checkbox"> <span></span></label></div>
 <label id="rgCodeLabel" hidden><span id="rgCodeText"></span><input id="rgCode" inputmode="numeric" autocomplete="one-time-code" placeholder="000000" maxlength="6" aria-describedby="rgCodeHint"><small id="rgCodeHint"></small></label><p class="rg-safety-note" id="rgAccountHint"></p>
 <p id="rgAccountError" role="alert"></p><button type="submit" id="rgAccountSubmit"></button></form>
 <div class="rg-account-tabs"><button type="button" id="rgLoginTab" class="secondary"></button><button type="button" id="rgRegisterTab" class="secondary"></button></div></div><div id="rgAccountProfile" hidden><dl><dt id="rgProfileNameLabel"></dt><dd id="rgProfileName"></dd><dt id="rgProfileLoginLabel">Логин</dt><dd id="rgProfileEmail"></dd><dt id="rgProfileDateLabel"></dt><dd id="rgProfileDate"></dd></dl><a class="button primary" id="rgProfileDeals" href="/advanced#deals"></a><button type="button" class="secondary" id="rgLogout"></button></div>`;document.body.append(d);
 let mode='login',emailRequired=false,challenge=null;
 function passwordHints(){
  $('rgRulesTitle').textContent=tr('Требования к паролю','Password requirements');
  window.rgPasswordHints($('rgAccountPassword'),$('rgPasswordRules'));
 }
 $('rgAccountEmail').oninput=$('rgAccountPassword').oninput=$('rgConfirmPassword').oninput=passwordHints;
 $('rgShowPassword').onchange=()=>{$('rgAccountPassword').type=$('rgConfirmPassword').type=$('rgShowPassword').checked?'text':'password'};

 function draw(){
  d.dataset.mode=challenge?'code':user&&!user.guest?'profile':mode;
  d.querySelector('.rg-credentials').hidden=!!challenge;
  if(user&&!user.guest)d.append($('rgAccountError'));
  $('rgLoginHint').hidden=mode!=='register';
  $('rgCodeHint').textContent=tr('Код действует 10 минут.','The code is valid for 10 minutes.');
  $('rgCodeText').textContent=tr('Код из письма','Email code');
  $('rgAccountClose').ariaLabel=tr('Закрыть','Close');
  $('rgAccountName').placeholder=tr('Как к вам обращаться','Your name');
  $('rgAccountEmail').placeholder=tr('Например, alex2026','E.g. alex2026');
  $('rgAccountPassword').placeholder=mode==='register'?tr('От 12 символов','At least 12 characters'):tr('Введите пароль','Enter password');
  $('rgConfirmPassword').placeholder=tr('Введите тот же пароль','Repeat your password');
  button.querySelector('span').textContent=user?(user.guest?tr('Гость','Guest'):user.name):tr('Войти','Sign in');button.title=user?user.login:tr('Личный кабинет','Account');
  $('rgAccountTitle').textContent=challenge?tr('Подтвердите почту','Verify email'):user&&!user.guest?tr('Ваш аккаунт','Your account'):mode==='register'?tr('Создать аккаунт','Create account'):tr('Вход в RubleGuard','Sign in to RubleGuard');
  $('rgAccountDescription').textContent=challenge?tr('Введите код из письма. Аккаунт будет создан после подтверждения.','Enter the code we emailed you to create your account.'):user?(user.guest?tr('Создайте аккаунт, чтобы сохранить гостевые сделки.','Create an account to keep your guest deals.'):tr('Все ваши сделки доступны в одном аккаунте.','All your deals in one account.')):tr('Сохраните сделки и историю проверок.','Save deals and review your checks.');
  $('rgAccountGuest').hidden=!!user&&!user.guest;
  $('rgAccountProfile').hidden=!user||!!challenge;
  $('rgAccountProfile').classList.toggle('rg-guest-actions',!!user?.guest);
  $('rgAccountProfile').querySelector('dl').hidden=!!user?.guest;
  $('rgLoginTab').textContent=challenge?tr('Начать регистрацию заново','Restart registration'):tr('Уже есть аккаунт? Войти','Already registered? Sign in');
  $('rgRegisterTab').textContent=tr('Создать аккаунт','Create account');
  for(const [id,m] of [['rgLoginTab','login'],['rgRegisterTab','register']])$(id).setAttribute('aria-pressed',String(mode===m));
  $('rgNameLabel').hidden=mode!=='register';
  $('rgNameLabel').querySelector('span').textContent=tr('Имя (необязательно)','Name (optional)');
  $('rgAccountName').required=false;
  $('rgEmailLabel').textContent=tr('Логин','Username');
  $('rgProfileLoginLabel').textContent=tr('Логин','Username');
  $('rgPasswordLabel').textContent=tr('Пароль','Password');
  $('rgMailLabel').hidden=mode!=='register'||!emailRequired||!!challenge;
  $('rgMailAddress').required=mode==='register'&&emailRequired&&!challenge;
  $('rgCodeLabel').hidden=!challenge;
  $('rgCode').required=!!challenge;
  for(const id of ['rgAccountEmail','rgAccountPassword','rgConfirmPassword','rgAccountName','rgMailAddress'])$(id).disabled=!!challenge;
  $('rgAccountPassword').autocomplete=mode==='register'?'new-password':'current-password';
  $('rgAccountPassword').minLength=mode==='register'?12:10;
  $('rgLoginHint').textContent=tr('3–40 знаков. Латинские буквы, цифры, точка, дефис или _.','3–40 Latin letters, digits, dots, hyphens, underscores. No spaces.');
  $('rgPasswordRules').hidden=mode!=='register'||!!challenge;
  $('rgShowLabel').hidden=!!challenge;
  $('rgShowLabel').querySelector('span').textContent=tr('Показать пароль','Show password');
  $('rgConfirmLabel').hidden=mode!=='register'||!!challenge;passwordHints();
  $('rgConfirmLabel').querySelector('span').textContent=tr('Повторите пароль','Confirm password');
  $('rgConfirmPassword').required=mode==='register'&&!challenge;
  $('rgAccountSubmit').textContent=challenge?tr('Подтвердить код','Verify code'):mode==='register'?tr(emailRequired?'Получить код':'Создать аккаунт',emailRequired?'Get code':'Create account'):tr('Войти','Sign in');
  $('rgAccountHint').textContent=tr('Учебный прототип. Не используйте пароль от банка и не вводите реальные реквизиты.','Demo only. Do not enter your bank password or payment details.');
  $('rgProfileNameLabel').textContent=tr('Имя','Name');
  $('rgProfileDateLabel').textContent=tr('Дата регистрации','Registered');
  $('rgProfileDeals').textContent=tr('Мои сделки →','My deals →');
  $('rgLogout').textContent=user?.guest?tr('Завершить сессию','End session'):tr('Выйти','Sign out');
  if(user){$('rgProfileName').textContent=user.name;
  $('rgProfileEmail').textContent=user.login;
  $('rgProfileDate').textContent=new Date(user.created_at).toLocaleDateString(lang()?'en-GB':'ru-RU')}
  const note=$('rgAccountStorageNote');if(note)note.textContent=failure?tr('Хранилище недоступно. Обновите страницу.','Storage unavailable. Reload the page.'):!ready?tr('Проверяем аккаунт…','Checking account…'):user?.guest?tr('Гостевая сессия','Guest session'):user?tr('Сделки сохранены в аккаунте · '+user.name,'Saved to account · '+user.name):tr('Гостевой режим · данные только в этом браузере','Guest mode · data in this browser only')}
 function open(){challenge=null;mode=user?.guest?'register':'login';draw();$('rgAccountError').textContent=failure;d.showModal();d.scrollTop=0;if(mode==='register')$('rgAccountName').focus({preventScroll:true})}
 button.onclick=()=>(ready||failure)?open():start.then(open);
 $('rgAccountClose').onclick=()=>{if(!busy)d.close()};d.addEventListener('cancel',e=>{if(busy)e.preventDefault()});d.addEventListener('close',()=>{$('rgCode').value=$('rgAccountPassword').value=$('rgConfirmPassword').value='';$('rgShowPassword').checked=false;$('rgShowPassword').onchange();passwordHints()});
 function switchMode(next){
  if(busy)return;
  challenge=null;
  mode=next;
  $('rgAccountPassword').value=$('rgConfirmPassword').value=$('rgCode').value='';
  $('rgAccountError').textContent='';
  window.rgSwitchForm(d,draw);
  $(mode==='register'?'rgAccountName':'rgAccountEmail').focus({preventScroll:true});
 }
 $('rgLoginTab').onclick=()=>switchMode(challenge?'register':'login');
 $('rgRegisterTab').onclick=()=>switchMode('register');
 function reload(){try{for(const k of Object.keys(sessionStorage))if(k.startsWith('rg-'))sessionStorage.removeItem(k);localStorage.setItem('rg-account-change',String(Date.now()))}catch{}location.reload()}
 async function submit(path,data){if(busy)return;busy=true;$('rgAccountSubmit').disabled=$('rgLogout').disabled=$('rgLoginTab').disabled=$('rgRegisterTab').disabled=$('rgAccountClose').disabled=true;$('rgAccountError').textContent='';try{const result=await request(path,data);$('rgAccountPassword').value=$('rgConfirmPassword').value='';if(result.verification_required){challenge=result.challenge;window.rgSwitchForm(d,draw);$('rgCode').focus({preventScroll:true});return}reload()}catch(e){$('rgAccountError').textContent=e.message}finally{busy=false;$('rgAccountSubmit').disabled=$('rgLogout').disabled=$('rgLoginTab').disabled=$('rgRegisterTab').disabled=$('rgAccountClose').disabled=false}}
 $('rgAccountForm').onsubmit=e=>{e.preventDefault();if(busy)return;if(!challenge&&mode==='register'&&$('rgAccountEmail').value.trim().toLowerCase().startsWith('guest_')){$('rgAccountError').textContent=tr('Логин не может начинаться с «guest_» — этот префикс зарезервирован для гостевых сессий.','Username cannot start with "guest_".');return}if(!challenge&&mode==='register'&&$('rgAccountPassword').value!==$('rgConfirmPassword').value){$('rgAccountError').textContent=tr('Пароли не совпадают.','Passwords do not match.');return}if(challenge&&!/^[0-9]{6}$/.test($('rgCode').value.trim())){$('rgAccountError').textContent=tr('Введите 6 цифр из письма.','Enter the six-digit email code.');return}submit(challenge?'register/confirm':mode,challenge?{challenge,code:$('rgCode').value.trim()}:{name:$('rgAccountName').value,login:$('rgAccountEmail').value,password:$('rgAccountPassword').value,...(mode==='register'?{password_confirmation:$('rgConfirmPassword').value,email:$('rgMailAddress').value}:{})})};
 $('rgLogout').onclick=async()=>{
  const question=user?.guest
   ? [tr('Завершить гостевую сессию?','End guest session?'),tr('Завершить','End session'),tr('Проверки этой сессии будут удалены.','Checks from this session will be deleted.')]
   : [tr('Выйти из аккаунта?','Sign out?'),tr('Выйти','Sign out'),tr('Несохранённые изменения будут потеряны.','Unsaved changes will be lost.')];
  if(await window.rgConfirm(...question))submit('logout',{});
 };
 const start=(async()=>{try{const account=await request('me');user=account.user;emailRequired=!!account.email_required;if(user&&$('deals')){const [dealsRes,tasksRes]=await Promise.all([request('deals'),request('agent-tasks').catch(()=>({tasks:[]}))]);entries=dealsRes.deals;tasks=tasksRes.tasks||[]}ready=true}catch(e){failure=e.message}draw();window.dispatchEvent(new Event('rg:account-ready'))})();
 window.RGAccount={start,open,user:()=>user,ready:()=>ready,entries:()=>entries.slice(),tasks:()=>tasks.slice(),async put(entry){await start;if(!ready||!user)throw Error(tr('Аккаунт недоступен.','Account unavailable.'));const saved=(await request('deals/save',{deal:entry,owner_id:user.id})).deal;entries=[saved,...entries.filter(x=>x.id!==saved.id)];return saved},async remove(id){await start;if(!ready||!user)throw Error(tr('Аккаунт недоступен.','Account unavailable.'));await request('deals/delete',{id,owner_id:user.id});entries=entries.filter(x=>x.id!==id)},async refresh(){await start;if(!ready||!user||!$('deals'))return;const current=(await request('me')).user;if(current?.id!==user.id){reload();return}const [dealsRes,tasksRes]=await Promise.all([request('deals'),request('agent-tasks').catch(()=>({tasks:[]}))]);entries=dealsRes.deals;tasks=tasksRes.tasks||[];window.dispatchEvent(new Event('rg:account-ready'))}};
 if($('deals')){const n=document.createElement('p');n.id='rgAccountStorageNote';n.className='rg-account-storage-note';$('deals').querySelector('.library-intro').after(n)}
 window.addEventListener('rg:preferences',draw);window.addEventListener('storage',e=>{if(e.key==='rg-account-change')location.reload()});window.addEventListener('focus',()=>window.RGAccount.refresh().catch(()=>{}));draw();
})();
