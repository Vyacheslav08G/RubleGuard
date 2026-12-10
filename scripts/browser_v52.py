"""Actual browser navigation against an isolated loopback server, never production."""
import os,re,sys,tempfile,threading
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
for key in ('DATABASE_URL','GIGACHAT_CREDENTIALS','GIGACHAT_ACCESS_TOKEN','RG_PUBLIC_ORIGIN','RG_EMAIL_REQUIRED'):
    os.environ.pop(key,None)
from technical import accounts,platform_extra
from ai_engine import agent_runtime as rt
import server
from playwright.sync_api import sync_playwright,expect


def exercise_bilateral_deal(browser, base, errors):
    buyer = browser.new_page(viewport={'width':390,'height':844})
    seller = browser.new_page(viewport={'width':360,'height':800})
    for page in (buyer, seller):
        page.on('pageerror', lambda error: errors.append(str(error)))
    try:
        buyer.goto(base)
        buyer.locator('#guestQuickInput').fill('Поставка на 45000 рублей, возврат через 7 дней')
        buyer.locator('#guestDemo').click()
        expect(buyer.get_by_text('Задача выполняется на сервере.', exact=False)).to_be_visible()
        for _ in range(rt.MAX_STEPS):
            if not rt.run_once():
                break
        invite = buyer.get_by_role('button',name='Согласен с условиями. Создать ссылку')
        expect(invite).to_be_visible(timeout=10000)
        invite.click()
        url = buyer.get_by_label('Ссылка для продавца')
        expect(url).to_be_visible()
        expect(buyer.get_by_role('button',name='Запустить виртуальный резерв')).to_have_count(0)
        seller.goto(url.input_value())
        expect(seller.locator('#agreementPage')).to_be_visible()
        expect(seller.locator('#agent')).to_be_hidden()
        expect(seller.get_by_text('Поставка', exact=True)).to_be_visible()
        assert seller.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'seller page overflow'
        seller.get_by_role('button',name='Принять условия').click()
        expect(seller.locator('#agreementStatus')).to_contain_text('Обе стороны согласились')
        buyer.get_by_role('button',name='Запустить виртуальный резерв').click(timeout=10000)
        expect(buyer.get_by_text('Ждём, когда продавец отметит отправку товара.')).to_be_visible()
        seller.get_by_role('button',name='Обновить статус').click()
        seller.get_by_role('button',name='Отметить отправку товара').click()
        expect(seller.locator('#agreementStatus')).to_contain_text('Продавец отметил отправку товара.')
        buyer.get_by_role('button',name='Получить учебный код').click(timeout=10000)
        code = buyer.get_by_text(re.compile(r'^Учебный код [0-9a-f]{8}$'))
        expect(code).to_be_visible()
        buyer.get_by_label('Одноразовый код').fill(code.inner_text().split()[-1])
        buyer.get_by_role('button',name='Подтвердить исполнение').click()
        expect(buyer.get_by_text('Подтверждение принято. Обрабатываем выплату.')).to_be_visible()
        assert rt.run_once()
        expect(buyer.get_by_text('Состояние: Выплачено', exact=True)).to_be_visible(timeout=10000)
        assert buyer.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'buyer page overflow'
    finally:
        seller.close()
        buyer.close()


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
            exercise_bilateral_deal(b, base, errors)
            assert not errors,errors
            b.close()
    finally:
        http.shutdown();http.server_close()
