"""Chromium UI + real local API via explicit fetch bridge.
Does not test direct navigation, cookies or CSP in the browser. Requires Playwright and Chromium.
Run from any directory: python scripts/browser_release28.py.
Uses temporary SQLite and test credentials only; never reads production DATABASE_URL.
"""
import sys,threading,tempfile,json,re,base64,os,shutil
from pathlib import Path
from urllib.request import build_opener,HTTPCookieProcessor,Request
from urllib.error import HTTPError
from http.cookiejar import CookieJar
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
os.environ.pop('GIGACHAT_CREDENTIALS',None);os.environ.pop('GIGACHAT_ACCESS_TOKEN',None);os.environ.pop('RG_PUBLIC_ORIGIN',None)
from technical import accounts,platform_extra
from ai_engine import agent_runtime as rt
import server
from playwright.sync_api import sync_playwright,expect
out=root/'artifacts';out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as td:
 accounts.DB=Path(td)/'browser.sqlite';accounts.init();platform_extra.init();rt.init();rt.heartbeat('browser-smoke')
 http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);threading.Thread(target=http.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{http.server_port}';op=build_opener(HTTPCookieProcessor(CookieJar()))
 def fetch(path,data,method):
  assert path.startswith('/api/')
  req=Request(base+path,data=None if data is None else data.encode(),headers={'Content-Type':'application/json'},method=method)
  try:r=op.open(req,timeout=10)
  except HTTPError as e:r=e
  with r:return {'status':r.status,'contentType':r.headers.get('Content-Type'),'body':base64.b64encode(r.read()).decode('ascii')}
 def inline(name):
  html=(root/'frontend'/name).read_text()
  def style(m):
   u=re.search(r'href=["\'](/[^"\'?]+)',m.group(0));return '<style>'+ (root/'frontend'/u.group(1).lstrip('/')).read_text()+'</style>' if u and u.group(1).endswith('.css') else ''
  def script(m):
   path=m.group(1).split('?')[0].lstrip('/');return '<script>'+ (root/'frontend'/path).read_text().replace('</script','<\\/script')+'</script>'
  html=re.sub(r'<link\b[^>]*>',style,html,flags=re.I);html=re.sub(r'<script\s+src="([^"]+)"[^>]*>\s*</script>',script,html,flags=re.I)
  bootstrap='''<script>const storage=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)}});window.fetch=async (path,options={})=>{let r=await rgFetch(path,options.body??null,options.method||'GET');return new Response(Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)),{status:r.status,headers:{'Content-Type':r.contentType}})};</script>'''
  return html.replace('</head>',bootstrap+'</head>')
 with sync_playwright() as p:
  b=p.chromium.launch(headless=True,executable_path=shutil.which('chromium'),args=['--no-sandbox']);page=b.new_page(viewport={'width':1360,'height':920});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('rgFetch',fetch)
  page.set_content(inline('index.html'));page.locator('#expertTools > summary').click();expect(page.locator('#apiStatus')).to_contain_text('Локальный режим');page.locator('#catalogOpen').click();page.locator('#catalogSearch').fill('симулятор');expect(page.locator('#catalog .rg-menu-grid a:visible')).to_have_count(1);page.locator('#catalogClose').click();page.locator('#guestLogin').click();page.locator('#authSwitch').click();page.locator('#login').fill('browser28');page.locator('#password').fill('test-password-123');page.locator('#passwordConfirm').fill('test-password-123');page.locator('#authSubmit').click();expect(page.locator('#start')).to_be_visible();expect(page.locator('#startVoice')).to_be_hidden();page.locator('.rg-task-options summary').click();expect(page.locator('#startVoice')).to_be_visible();page.locator('.rg-task-options summary').click();page.locator('#start').click();expect(page.locator('#quickMic')).to_be_visible();expect(page.locator('#quickMic')).to_contain_text('Продиктовать');page.locator('#quickExample').click();expect(page.locator('#quickIntent')).to_have_value('Поставка на 12500 рублей, возврат через 14 дней');page.locator('#quickSend').click();page.get_by_text('Подтвердить условия и проверить безопасность',exact=True).click();expect(page.get_by_text('Задача выполняется на сервере.',exact=False)).to_be_visible()
  for i in range(12):
   if not rt.run_once():break
  page.get_by_text('Подтвердить и запустить виртуальное исполнение',exact=True).wait_for(timeout=10000);expect(page.get_by_text('Тестовая симуляция пройдена',exact=True)).to_be_visible();page.screenshot(path=str(out/'browser28-agent.png'),full_page=True);page.get_by_text('Подтвердить и запустить виртуальное исполнение',exact=True).click();page.get_by_text('Подтвердить событие в песочнице',exact=True).click();expect(page.get_by_text('Событие принято. Worker обработает его самостоятельно.',exact=True)).to_be_visible();assert rt.run_once();expect(page.get_by_text('Состояние: Выплачено',exact=True)).to_be_visible(timeout=10000);page.locator('#bench').click();expect(page.locator('#benchResult')).to_contain_text('50 / 50');page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');page.screenshot(path=str(out/'browser28-mobile.png'),full_page=True);assert not errors,errors;page.close()
  lab=b.new_page(viewport={'width':1360,'height':920});lab_errors=[];lab.on('pageerror',lambda e:lab_errors.append(str(e)));lab.expose_function('rgFetch',fetch);lab.set_content(inline('studio.html'));lab.locator('#compileVerify').click();expect(lab.locator('#readStatus')).not_to_contain_text('Черновик');lab.locator('.l17-trigger').click();lab.locator('#l17load').click();lab.locator('#l17verify').click();expect(lab.locator('#l17apply')).to_be_enabled();lab.locator('#l17amount').fill('1500.01');expect(lab.locator('#l17apply')).to_be_disabled();lab.locator('#l17verify').click();expect(lab.locator('#l17apply')).to_be_enabled();lab.screenshot(path=str(out/'browser28-lab.png'),full_page=True);assert not lab_errors,lab_errors;b.close();print('PASS: browser registration, catalog/search, agent, payout, benchmark, mobile, lab graph invalidation.')
 http.shutdown()
