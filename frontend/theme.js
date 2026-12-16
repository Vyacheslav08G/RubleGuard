// Run before the header so the first frame uses the selected palette.
(() => {
  const key = 'rg-theme-v10';
  const body = document.body;
  const lab = body.classList.contains('studio-page');
  const root = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let dark = false;
  try {
    const saved = localStorage.getItem(key) || localStorage.getItem('rg-site24-theme');
    dark = saved === 'dark';
    if (saved && !localStorage.getItem(key)) localStorage.setItem(key, saved);
  } catch {}
  let button, fallbackTimer, transition;

  // Duration rules alone do not stop already-running CSS transitions or Web Animations.
  reduced.addEventListener('change',event=>{
    if(!event.matches)return;
    transition?.skipTransition();
    for(const animation of document.getAnimations()){
      if(animation.playState==='running'&&animation.playbackRate>0&&
         Number.isFinite(animation.effect?.getComputedTiming().endTime))animation.finish();
    }
  });

  function apply() {
    body.classList.toggle(lab ? 'light' : 'dark', lab ? !dark : dark);
    root.style.colorScheme = dark ? 'dark' : 'light';
    document.querySelector('meta[name=theme-color]').content =
      getComputedStyle(body).getPropertyValue('--rg-bg').trim();
    if (!button) return;
    button.setAttribute('aria-pressed', String(dark));
    button.setAttribute('aria-label', dark ? 'Включить светлую тему' : 'Включить тёмную тему');
    if (!lab) button.querySelector('use').setAttribute('href', dark ? '#sun' : '#moon');
    const appearance = document.getElementById('rgAppearance');
    if (appearance) appearance.value = dark ? 'dark' : 'light';
  }

  function change(next, origin) {
    if (next === dark) return;
    transition?.skipTransition();
    dark = next;
    if (reduced.matches || document.hidden) {
      apply();
    } else if (document.startViewTransition) {
      // Cross-tab changes use a plain fade. A click reveals the palette from the switch.
      if (origin) {
        const {left, top, width, height} = origin.getBoundingClientRect();
        const x = left + width / 2, y = top + height / 2;
        const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
        root.style.setProperty('--rg-origin', x + 'px ' + y + 'px');
        root.style.setProperty('--rg-radius-end', Math.ceil(radius) + 'px');
      }
      root.classList.toggle('rg-reveal', !!origin);
      const current = transition = document.startViewTransition(apply);
      // Skipping an in-flight transition rejects ready, but still applies the update.
      current.ready.catch(() => {});
      current.finished.then(() => {
        if (transition !== current) return;
        transition = null;
        root.classList.remove('rg-reveal');
      });
    } else {
      root.classList.add('rg-theme-fade');
      apply();
      clearTimeout(fallbackTimer);
      fallbackTimer = setTimeout(() => root.classList.remove('rg-theme-fade'), 400);
    }
  }

  apply();
  document.addEventListener('DOMContentLoaded', () => {
    button = document.getElementById('theme');
    apply();
    button.addEventListener('click', () => {
      change(!dark, button);
      try { localStorage.setItem(key, dark ? 'dark' : 'light'); } catch {}
    });
  });
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) change(event.newValue === 'dark');
  });
})();

// Both surfaces load this script before their page-specific controls.
(()=>{
 const get=id=>document.getElementById(id);
 const tr=(ru,en)=>document.documentElement.lang==='en'?en:ru;
 const weak=new Set(['123456789012','123456789012345','qwerty123456','password1234','password12345','qwertyuiop123','qwertyuiopasdf','administrator','passwordpassword','1234567890qwerty','111111111111']);
 window.rgPasswordHints=(password,rules)=>{
  const lab=password.id==='rgAccountPassword';
  const value=password.value, normalized=value.trim().toLowerCase(), count=Array.from(value).length;
  const login=get(lab?'rgAccountEmail':'login').value.trim().toLowerCase();
  const confirm=get(lab?'rgConfirmPassword':'passwordConfirm').value;
  const rule=(name,ok,copy)=>{
   const node=rules.querySelector('#'+(lab?'rgPw':'pw')+name);
   node.dataset.ok=String(ok);
   let status=node.querySelector('.sr-only');
   if(!status){
    status=document.createElement('span');
    status.className='sr-only';
    node.replaceChildren(status,document.createTextNode(copy));
   }
   status.textContent=ok?tr('Выполнено. ','Met. '):tr('Не выполнено. ','Not met. ');
   if(node.lastChild.textContent!==copy)node.lastChild.textContent=copy;
  };
  rule('Length',count>=12&&count<=128,tr('12–128 символов','12–128 characters'));
  rule('Variety',new Set(normalized).size>=4,tr('4 разных символа или больше','4 or more distinct characters'));
  rule('Login',!!normalized&&normalized!==login,tr('Отличается от логина','Different from username'));
  rule('Common',!!normalized&&!weak.has(normalized),tr('Не входит в список слабых паролей','Not a common password'));
  const match=get(lab?'rgPwMatch':'passwordMatch');
  match.dataset.ok=String(!!confirm&&value===confirm);
  match.textContent=!confirm?'':value===confirm?tr('✓ Пароли совпадают','✓ Passwords match'):tr('Пароли не совпадают.','Passwords do not match.');
 };
 window.rgSafeDraft=text=>!/(?:\d[\s().–—-]*){10}|@|паспорт|снилс|инн|телефон|адрес|реквизит|номер карт|парол|секрет|токен|cvv|cvc|password|token|secret|https?:\/\//iu.test(String(text).normalize('NFKC'));
 window.rgClearDrafts=()=>{
  try{
   sessionStorage.removeItem('rg-home-draft');
   for(const k of Object.keys(localStorage))if(k.startsWith('rg-lab-auto-'))localStorage.removeItem(k);
  }catch{}
  window.dispatchEvent(new Event('rg:lab-reset'));
 };
 // Ease the change in height without scaling the text or resetting focus.
 const resizing=new WeakMap();
 window.rgSwitchForm=(dialog,render)=>{
  const before=dialog.offsetHeight;
  resizing.get(dialog)?.cancel();
  render();
  dialog.scrollTop=0;
  const after=dialog.offsetHeight;
  if(before===after||!dialog.animate||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
  const animation=dialog.animate(
   [{height:before+'px',overflow:'clip'},{height:after+'px',overflow:'clip'}],
   {duration:210,easing:'cubic-bezier(.2,.8,.2,1)'}
  );
  resizing.set(dialog,animation);
 };
 const wired=new WeakSet();
 window.rgDialog=dialog=>{
  if(!dialog||wired.has(dialog))return;
  wired.add(dialog);
  dialog.addEventListener('close',()=>resizing.get(dialog)?.cancel());
  dialog.addEventListener('click',e=>{
   if(e.target!==dialog||dialog.dataset.busy==='true'||dialog.querySelector('[type=submit]:disabled'))return;
   const box=dialog.getBoundingClientRect();
   if(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom)dialog.requestClose?dialog.requestClose():dialog.close();
  });
 };
 document.addEventListener('DOMContentLoaded',()=>document.querySelectorAll('dialog').forEach(window.rgDialog));
 window.rgConfirm=(message,accept=tr('Продолжить','Continue'),detail='')=>new Promise(resolve=>{
  if(document.querySelector('.rg-prompt[open]'))return resolve(false);
  const box=document.createElement('dialog');
  box.className='rg-prompt';
  box.setAttribute('aria-labelledby','rgConfirmQuestion');
  const label=document.createElement('h2'),cancel=document.createElement('button'),yes=document.createElement('button');
  label.id='rgConfirmQuestion';label.textContent=message;
  cancel.className='secondary';cancel.type=yes.type='button';cancel.textContent=tr('Отмена','Cancel');yes.textContent=accept;
  cancel.onclick=()=>box.close();yes.onclick=()=>box.close('ok');
  box.addEventListener('close',()=>{
   box.inert=true;
   label.removeAttribute('id');
   Promise.allSettled(box.getAnimations().map(a=>a.finished)).then(()=>box.remove());
   resolve(box.returnValue==='ok');
  },{once:true});
  box.append(label);
  if(detail){
   const text=document.createElement('p');
   text.textContent=detail;
   box.append(text);
  }
  box.append(cancel,yes);
  document.body.append(box);
  window.rgDialog(box);
  box.showModal();
 });
 let timer;
 window.rgNotify=message=>{
  let notice=get('rgNotice');
  if(!notice){notice=document.createElement('div');notice.id='rgNotice';notice.setAttribute('role','status')}
  (document.querySelector('dialog[open]')||document.body).append(notice);
  notice.textContent=message;notice.hidden=false;
  clearTimeout(timer);timer=setTimeout(()=>{notice.hidden=true},3800);
 };
})();
