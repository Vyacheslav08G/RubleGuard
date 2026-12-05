import sys,threading,tempfile,json
from pathlib import Path
from urllib.request import build_opener,HTTPCookieProcessor,Request
from urllib.error import HTTPError
from http.cookiejar import CookieJar
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from technical import accounts; from technical import platform_extra; from ai_engine import agent_runtime; import server
from playwright.sync_api import sync_playwright
output=root/'artifacts';output.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as td:
 accounts.DB=Path(td)/'test.sqlite'; accounts.init();platform_extra.init();agent_runtime.init()
 http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);threading.Thread(target=http.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{http.server_port}';op=build_opener(HTTPCookieProcessor(CookieJar()))
 def fetch(path,data):
  req=Request(base+path,data=None if data is None else data.encode(),headers={'Content-Type':'application/json'})
  try:r=op.open(req,timeout=10)
  except HTTPError as e:r=e
  with r:return {'ok':r.status<400,'status':r.status,'body':json.loads(r.read())}
 with sync_playwright() as p:
  b=p.chromium.launch(headless=True,executable_path=__import__('shutil').which('chromium'),args=['--no-sandbox']);page=b.new_page(viewport={'width':1360,'height':920}); errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('rgFetch',fetch)
  html=(root/'frontend'/'index.html').read_text().replace('<link rel="stylesheet" href="/site.css?v=25">','<style>'+(root/'frontend'/'site.css').read_text()+'</style>').replace('<script src="/site.js?v=25"></script>', '<script>Object.defineProperty(window,"localStorage",{value:{getItem:()=>null,setItem:()=>{}}});window.fetch=async (path,options)=>{let r=await rgFetch(path,options?.body??null);return {ok:r.ok,status:r.status,json:async()=>r.body}};</script><script>'+(root/'frontend'/'site.js').read_text()+'</script>')
  page.set_content(html);page.get_by_text('Локальный режим · GigaChat не настроен',exact=True).wait_for();page.screenshot(path=str(output/'site.png'),full_page=True)
  page.locator('#guestLogin').click();page.locator('#authSwitch').click();page.locator('#login').fill('webtest');page.locator('#password').fill('demo-password-123');page.locator('#authSubmit').click();page.locator('#start').wait_for();page.locator('#start').click();page.get_by_text('Сохранить параметры',exact=True).click();page.get_by_text('Подтвердить условия и проверить безопасность',exact=True).click();page.get_by_text('Задача выполняется на сервере.',exact=False).wait_for();
  for i in range(12):
   if not agent_runtime.run_once():break
  page.get_by_text('Запустить виртуальное исполнение',exact=True).wait_for(timeout=10000);page.screenshot(path=str(output/'agent.png'),full_page=True);page.locator('#watchPanel > summary').click();page.locator('#watchEnabled').check();page.locator('#watchSave').click();page.get_by_text('Включён',exact=True).wait_for();page.locator('#watchPanel details summary').click();page.locator('#watchExample').click();page.locator('#watchImport').click();page.wait_for_timeout(500);from ai_engine import proactive;assert proactive.scan_once();
  for i in range(12):
   if not agent_runtime.run_once():break
  page.locator('#reload').click();page.get_by_text('Автоаудит · Готов к подтверждению',exact=True).wait_for(timeout=10000);page.screenshot(path=str(output/'proactive.png'),full_page=True);page.locator('#taskView').select_option('active');page.locator('#tasks button').first.click();page.get_by_text('Отменить задачу',exact=True).click();page.get_by_text('Перенести в архив',exact=True).click();page.locator('#taskView').select_option('archive');page.get_by_text('Отменено',exact=True).first.wait_for();page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200);assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert not errors,errors;print('BROWSER PASS');b.close()
 http.shutdown()
