"""Actual browser navigation against an isolated loopback server, never production."""
import os,sys,tempfile,threading
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
for key in ('DATABASE_URL','GIGACHAT_CREDENTIALS','GIGACHAT_ACCESS_TOKEN','RG_PUBLIC_ORIGIN','RG_EMAIL_REQUIRED'):
    os.environ.pop(key,None)
from technical import accounts,platform_extra
from ai_engine import agent_runtime as rt
import server
from playwright.sync_api import sync_playwright,expect

with tempfile.TemporaryDirectory() as td:
    accounts.DB=Path(td)/'browser.sqlite'
    accounts.init();platform_extra.init();rt.init();rt.heartbeat('browser-v52')
    http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    base=f'http://127.0.0.1:{http.server_port}'
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True)
            page=b.new_page(viewport={'width':1360,'height':920})
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(base+'/')
            expect(page.locator('#guestLogin')).to_be_visible()
            page.locator('#guestLogin').click()
            page.locator('#authSwitch').click()
            page.locator('#login').fill('browser52')
            page.locator('#password').fill('test-password-123')
            page.locator('#passwordConfirm').fill('test-password-456')
            page.locator('#authSubmit').click()
            expect(page.locator('#authError')).to_have_text('Пароли не совпадают.')
            page.locator('#passwordConfirm').fill('test-password-123')
            page.locator('#authSubmit').click()
            expect(page.locator('#start')).to_be_visible()
            page.locator('#start').click()
            page.locator('#quickIntent').fill('Незавершённое описание')
            page.once('dialog',lambda dialog:dialog.dismiss())
            page.locator('#start').click()
            expect(page.locator('#quickIntent')).to_have_value('Незавершённое описание')
            page.locator('#quickIntent').fill('Поставка на 12500 рублей, возврат через 14 дней')
            page.locator('#quickSend').click()
            expect(page.get_by_text('1. Проверка условий',exact=True)).to_be_visible()
            expect(page.get_by_text('2. Проверка безопасности',exact=True)).to_be_visible()
            page.get_by_text('Подтвердить условия и проверить безопасность',exact=True).click()
            expect(page.get_by_text('Задача выполняется на сервере.',exact=False)).to_be_visible()
            for _ in range(12):
                if not rt.run_once():break
            expect(page.get_by_text('Подтвердить и запустить виртуальное исполнение',exact=True)).to_be_visible(timeout=15000)
            page.locator('#account').click()
            expect(page.locator('#guestLogin')).to_be_visible()
            expect(page.locator('#quickIntent')).to_have_value('')
            page.goto(base+'/advanced#workspace')
            expect(page.locator('#compileVerify')).to_be_visible()
            page.locator('#compileVerify').click()
            expect(page.locator('#readStatus')).not_to_contain_text('Черновик')
            page.goto(base+'/advanced#workspace')
            page.locator('#compileVerify').click()
            expect(page.locator('#overviewCheck')).to_have_text('Допущен')
            page.locator('[data-view="sim"]').click()
            page.locator('#timeout').click()
            expect(page.locator('#simFinal')).to_have_text('Возврат')
            page.locator('[data-view="workspace"]').click()
            page.locator('#amount').fill('16000')
            expect(page.locator('#overviewCheck')).to_have_text('Не начата')
            page.locator('#rawTab').click()
            page.locator('#dsl').fill('[]')
            expect(page.locator('#readStatus')).to_have_text('Ошибка формата')
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'mobile overflow'
            assert not errors,errors
            b.close()
    finally:
        http.shutdown();http.server_close()
