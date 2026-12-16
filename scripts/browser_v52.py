"""Playwright checks against an isolated RubleGuard server, never production."""
import json,os,re,socket,sys,tempfile,threading
from contextlib import ExitStack
from http.client import HTTPConnection
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
for key in ('DATABASE_URL','GIGACHAT_CREDENTIALS','GIGACHAT_ACCESS_TOKEN','RG_PUBLIC_ORIGIN','RG_EMAIL_REQUIRED'):
    os.environ.pop(key,None)
from technical import accounts,platform_extra
from ai_engine import agent_runtime as rt
import server
from playwright.sync_api import sync_playwright,expect


def has_visible_bg(locator):
    return locator.evaluate(
        'el => { const s = getComputedStyle(el); '
        'return (s.backgroundColor !== "rgba(0, 0, 0, 0)" && s.backgroundColor !== "transparent") '
        '|| s.backgroundImage !== "none"; }'
    )


def check_account_close(dialog):
    """The close icon must occupy a single centered slot alongside the title."""
    close=dialog.locator('.rg-access-head button.rg-close')
    expect(close).to_have_accessible_name('Закрыть')
    assert close.evaluate("""button => {
        const rect=button.getBoundingClientRect();
        const title=button.parentElement.querySelector('h2').getBoundingClientRect();
        const icon=getComputedStyle(button,'::before');
        return rect.width===rect.height && rect.width>=40 && title.right<rect.left &&
            Math.abs(title.top+title.height/2-rect.top-rect.height/2)<1 &&
            !button.textContent.trim() && icon.content!=='none' && icon.width===icon.height;
    }""")


def bridge_request(route, http, base):
    """Run the real HTTP handler over a socket pair when loopback bind is denied."""
    request = route.request
    if not request.url.startswith(base + '/'):
        route.abort()
        return
    headers = request.all_headers()
    client, peer = socket.socketpair()
    with client:
        client.settimeout(15)
        http.process_request(peer, ('127.0.0.1', 0))
        connection = HTTPConnection('127.0.0.1', http.server_port)
        connection.sock = client
        connection.request(request.method, request.url[len(base):], request.post_data_buffer, headers)
        with connection.getresponse() as response:
            route.fulfill(status=response.status, headers=dict(response.getheaders()), body=response.read())


def exercise_bilateral_deal(new_page, base, outsider):
    buyer = new_page(390, 844)
    seller = new_page(360, 800)
    try:
        rt.heartbeat('browser-v52')
        buyer.goto(base)
        buyer.locator('#guestQuickInput').fill('Поставка на 45000 рублей, возврат через 7 дней')
        buyer.locator('#guestDemo').click()
        expect(buyer.get_by_text('Задача выполняется на сервере.', exact=False)).to_be_visible()
        for _ in range(rt.MAX_STEPS):
            if not rt.run_once():
                break
        invite = buyer.get_by_role('button',name='Согласен с условиями. Создать ссылку')
        expect(invite).to_be_visible(timeout=10000)
        buyer.get_by_text('Настроить время демонстрации', exact=True).click()
        buyer.get_by_label('Учебный демо-таймер').select_option('60')
        invite.click()
        url = buyer.get_by_label('Ссылка для продавца')
        expect(url).to_be_visible()
        expect(buyer.get_by_role('button',name='Запустить виртуальный резерв')).to_have_count(0)
        invite_url = url.input_value()
        same_ctx = buyer.context.new_page()
        try:
            same_ctx.goto(invite_url)
            expect(same_ctx.locator('#agreementStatus')).to_contain_text('сессия покупателя')
            expect(same_ctx.get_by_role('button', name='Скопировать ссылку')).to_be_visible()
            expect(same_ctx.get_by_role('button', name='Войти как продавец (гость в 1 клик)')).to_have_count(0)
        finally:
            same_ctx.close()
        seller.goto(invite_url)
        expect(seller.locator('#agreementPage')).to_be_visible()
        expect(seller.locator('#agent')).to_be_hidden()
        expect(seller.get_by_text('Поставка', exact=True)).to_be_visible()
        assert seller.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'seller page overflow'
        seller.get_by_role('button',name='Войти как продавец (гость в 1 клик)').click()
        seller.get_by_role('button',name='Принять условия').click()
        expect(seller.locator('#agreementStatus')).to_contain_text('Обе стороны согласились')
        expect(buyer.get_by_label('Демо-таймер песочницы')).to_have_value('60', timeout=10000)
        with buyer.expect_request('**/api/account/agent-tasks/approve') as approval:
            buyer.get_by_role('button',name='Запустить виртуальный резерв').click()
        assert approval.value.post_data_json['seconds'] == 60
        expect(buyer.get_by_text('Ждём, когда продавец отметит отправку товара.')).to_be_visible()
        outsider.goto(invite_url)
        outsider.get_by_role('button', name='Войти в аккаунт продавца').click()
        outsider.locator('#login').fill('browser52')
        outsider.locator('#password').fill('test-password-123')
        outsider.locator('#authSubmit').click()
        expect(outsider.get_by_role('button', name='Войти в аккаунт продавца')).to_have_count(0)
        expect(outsider.locator('#agreementStatus')).to_contain_text('в профиле продавца')
        expect(outsider.get_by_role('button', name='Отметить отправку товара')).to_have_count(0)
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
    local_browsers=Path(sys.prefix)/'ms-playwright'
    if local_browsers.is_dir():
        os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', str(local_browsers))
    try:
        http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
    except PermissionError:
        http=server.ThreadingHTTPServer(('127.0.0.1',8765),server.Handler,bind_and_activate=False)
        http.server_port=8765
        bridge=True
    else:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        bridge=False
    base=f'http://127.0.0.1:{http.server_port}'
    try:
        with sync_playwright() as p, ExitStack() as stack:
            errors=[]
            # macOS also denies Chromium's interprocess Mach ports in restricted sessions.
            single=sys.platform=='darwin' and (bridge or os.getenv('RG_CHROMIUM_SINGLE_PROCESS')=='1')

            def check_console(message):
                if message.type=='error':
                    # The commission rejection below deliberately produces one HTTP 422.
                    if (message.location['url']==base+'/api/compose'
                            and message.text.startswith('Failed to load resource: the server responded with a status of 422')):
                        return
                    errors.append(message.text)

            def new_page(width, height):
                browser=p.chromium.launch(headless=True,args=['--single-process','--disable-gpu'] if single else [])
                stack.callback(browser.close)
                context=browser.new_context(viewport={'width':width,'height':height},service_workers='block')
                if bridge:
                    context.route('**/*',lambda route:bridge_request(route,http,base))
                context.on('console',check_console)
                context.on('page',lambda page:page.on('pageerror',lambda e:errors.append(str(e))))
                return context.new_page()

            page=new_page(1360,920)
            print('Chromium', page.context.browser.version, 'socketpair' if bridge else 'loopback', flush=True)
            with page.expect_response('**/api/status') as status:
                home=page.goto(base+'/')
            assert home.status==200
            assert status.value.status==200 and status.value.json()['configured'] is False
            expect(page.locator('#account')).to_be_visible()
            page.emulate_media(reduced_motion='reduce')
            for width,height in ((320,568),(390,844),(628,874),(768,1024),(820,900)):
                page.set_viewport_size({'width':width,'height':height})
                page.evaluate('window.scrollTo(0,document.body.scrollHeight)')
                page.locator('#mobileStickyCta a').click()
                expect(page.locator('#guestQuickInput')).to_be_focused()
                expect(page.locator('#mobileStickyCta')).to_be_hidden()
                expect(page.locator('#guestQuickForm')).to_be_in_viewport(ratio=0.99)
                # A fragment link must scroll the document, never the hero's decorative layers.
                assert page.locator('#guest').evaluate('e => e.scrollTop === 0'),width
                if height>=844:
                    expect(page.locator('#hero-title')).to_be_in_viewport(ratio=0.99)
            page.set_viewport_size({'width':1360,'height':920})
            for motion in ('no-preference','reduce'):
                page.emulate_media(reduced_motion=motion)
                # Let Chromium dispatch the media-query change before the next interaction.
                page.evaluate('() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))')
                # Rapid changes must leave one exact balance.
                page.evaluate("""() => {
                    for(const event of ['paid','refund','dispute','release'])
                        document.querySelector('[data-event='+event+']').click();
                }""")
                expect(page.locator('#flow')).to_have_attribute('data-side','2')
                expect(page.locator('#flow .party.current strong')).to_have_text('45 000 ₽')
                if motion=='reduce':
                    assert page.locator('#flow').evaluate('e => !e.getAnimations({subtree:true}).length')
                page.locator('#restart').evaluate('b => b.click()')
                expect(page.locator('#flow')).to_have_attribute('data-side','1')
            page.emulate_media(reduced_motion='no-preference')
            page.locator('#account').click()
            page.locator('#authSwitch').click()
            expect(page.locator('#displayName')).to_be_focused()
            for width in (320,390,768,1360):
                page.set_viewport_size({'width':width,'height':800})
                assert page.locator('#loginDialog').evaluate('d => d.scrollWidth <= d.clientWidth'),width
                expect(page.locator('#authSubmit')).to_be_visible()
                check_account_close(page.locator('#loginDialog'))
            page.locator('#displayName').fill('Покупатель с длинным именем')
            page.locator('#login').fill('browser52')
            page.locator('#password').fill('test-password-123')
            page.locator('#passwordConfirm').fill('test-password-456')
            page.locator('#authSubmit').click()
            expect(page.locator('#authError')).to_have_text('Пароли не совпадают.')
            page.locator('#passwordConfirm').fill('test-password-123')
            page.locator('#authSubmit').click()
            expect(page.locator('#start')).to_be_visible()
            for width in (320,375,390,768):
                page.set_viewport_size({'width':width,'height':800})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),width
                expect(page.locator('#catalogOpen')).to_be_in_viewport(ratio=0.99)
                if width <= 390:
                    assert page.evaluate("""() => {
                        const rect = id => document.getElementById(id).getBoundingClientRect();
                        return rect('business').right < rect('userBadge').left &&
                               rect('userBadge').right < rect('theme').left;
                    }"""),width
            page.set_viewport_size({'width':1360,'height':920})
            page.locator('#start').click()
            assert page.locator('#quickIntent').evaluate(
                'el => { const s = getComputedStyle(el); '
                'return s.borderTopStyle !== "none" && s.borderTopColor !== "rgba(0, 0, 0, 0)"; }'
            ), '#quickIntent border invisible on workspace'
            page.locator('#quickIntent').fill('Незавершённое описание')
            page.locator('#start').click()
            expect(page.locator('.rg-prompt[open] button.secondary')).to_be_focused()
            page.keyboard.press('Escape')
            expect(page.locator('.rg-prompt')).to_have_count(0)
            expect(page.locator('#quickIntent')).to_have_value('Незавершённое описание')
            page.locator('#account').click()
            expect(page.locator('#guestQuickInput')).to_be_visible()
            expect(page.locator('#account')).to_have_text('Войти')
            expect(page.locator('#quickIntent')).to_have_value('')
            palette = """() => ['--rg-bg','--rg-ink','--rg-accent','--rg-hero'].map(
                name => getComputedStyle(document.body).getPropertyValue(name).trim())"""
            home_colors = page.evaluate(palette)
            workspace=page.goto(base+'/advanced#workspace')
            assert workspace.status==200
            assert page.evaluate(palette)==home_colors
            for width,height in ((320,568),(740,390)):
                page.set_viewport_size({'width':width,'height':height})
                page.locator('[data-rg-open]').first.click()
                expect(page.locator('#rgChatInput')).to_be_focused()
                expect(page.locator('#rgChatClose')).to_be_in_viewport(ratio=0.99)
                page.locator('#rgQuickToggle').click()
                expect(page.locator('#rgQuickActions')).to_be_visible()
                expect(page.locator('#rgChatClose')).to_be_in_viewport(ratio=0.99)
                page.locator('#rgChatClose').click()
                expect(page.locator('#rgChatPanel')).to_be_hidden()
            page.set_viewport_size({'width':320,'height':800})
            for view in ('quality','auditpanel','sim','deals','workspace'):
                page.evaluate('view => { location.hash=view; }',view)
                tab=page.locator(f'aside.nav a[data-view="{view}"]')
                expect(tab).to_have_attribute('aria-current','page')
                expect(tab).to_be_in_viewport(ratio=0.99)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),view
                assert page.locator('.page-heading').evaluate('el => el.offsetHeight < 320'),view
                if view=='auditpanel':
                    assert page.locator('#graph > div').evaluate_all(
                        'nodes => new Set(nodes.map(n => n.offsetTop)).size === 1'
                    ),'Audit outcomes wrap onto different lines'
            page.locator('aside.nav').get_by_text('Автономные задачи', exact=True).click()
            expect(page.locator('.rg-account-dialog')).to_be_visible()
            expect(page.locator('#rgLoginTab')).to_have_attribute('aria-pressed','true')
            expect(page.locator('#rgLoginTab')).to_be_hidden()
            page.locator('#rgRegisterTab').click()
            expect(page.locator('#rgAccountName')).to_be_focused()
            expect(page.locator('#rgRegisterTab')).to_be_hidden()
            check_account_close(page.locator('.rg-account-dialog'))
            assert page.locator('.rg-account-dialog').evaluate('d => d.scrollWidth <= d.clientWidth')
            page.locator('#rgLoginTab').click()
            expect(page.locator('#rgPasswordRules')).to_be_hidden()
            page.keyboard.press('Escape')
            page.set_viewport_size({'width':1360,'height':920})
            expect(page.locator('#compileVerify')).to_be_visible()
            page.locator('#compileVerify').click()
            expect(page.locator('#readStatus')).not_to_contain_text('Черновик')
            page.goto(base+'/advanced#workspace')
            page.locator('#compileVerify').click()
            expect(page.locator('#overviewCheck')).to_have_text('Допущен')
            for width in (768,820,980,1360):
                page.set_viewport_size({'width':width,'height':850})
                assert page.locator('#overviewState').evaluate(
                    'el => el.scrollWidth <= el.clientWidth'
                ),f'Contract status overflows at {width}px'
            page.set_viewport_size({'width':1360,'height':920})
            assert has_visible_bg(page.locator('#check')), '#check button background is transparent'
            page.locator('[data-view="sim"]').click()
            page.locator('#timeout').click()
            expect(page.locator('#simFinal')).to_have_text('Возврат')
            page.locator('#reset').click()
            assert has_visible_bg(page.locator('#accept')), '#accept button background is transparent'
            page.locator('#openDispute').click()
            expect(page.locator('#arbiterRelease')).to_be_visible()
            expect(page.locator('#arbiterRefund')).to_be_visible()
            page.locator('#arbiterRefund').click()
            expect(page.locator('#simFinal')).to_have_text('Возврат')
            page.locator('[data-view="auditpanel"]').click()
            assert has_visible_bg(page.locator('#audit')), '#audit button background is transparent'
            assert has_visible_bg(page.locator('#modelcheck')), '#modelcheck button background is transparent'
            page.locator('[data-view="quality"]').click()
            expect(page.locator('#rgAdvancedCharts')).to_contain_text('Матрица ошибок')
            assert has_visible_bg(page.locator('#bench')), '#bench button background is transparent'
            bench_calls = []
            def count_bench(req):
                if req.method == 'POST' and req.url.endswith('/api/benchmark'):
                    bench_calls.append(req.url)
            page.on('request', count_bench)
            page.locator('#bench').click()
            expect(page.locator('#score')).to_contain_text('50 / 50')
            page.remove_listener('request', count_bench)
            assert len(bench_calls) == 1, f'Expected 1 /api/benchmark POST on #bench click, got {len(bench_calls)}'
            page.locator('[data-view="workspace"]').click()
            page.locator('#amount').fill('16000')
            expect(page.locator('#overviewCheck')).to_have_text('Не начата')
            # Check actual examples, including Cyrillic type detection and the payout recipient.
            for index, kind in enumerate(('delivery', 'service', 'deposit')):
                page.locator('[data-example]').nth(index).click()
                expect(page.locator('#kind')).to_have_value(kind)
                page.locator('#compileVerify').click()
                expect(page.locator('#overviewCheck')).to_have_text('Допущен')
                assert json.loads(page.locator('#dsl').input_value())['kind'] == kind
            page.locator('#intent').fill('Ремонт за 1 234,56 руб., срок 7 дней')
            page.locator('#suggest').click()
            page.locator('#compileVerify').click()
            expect(page.locator('#overviewCheck')).to_have_text('Допущен')
            assert json.loads(page.locator('#dsl').input_value())['amount'] == 123456
            page.locator('#intent').fill('Ремонт за 1 234,56 руб., срок 7 дней. Удержать комиссию.')
            with page.expect_response('**/api/compose') as rejected:
                page.locator('#compileVerify').click()
            assert rejected.value.status==422
            expect(page.locator('#message')).to_contain_text('полную выплату')
            expect(page.locator('#dsl')).to_have_value('')
            expect(page.locator('#overviewCheck')).not_to_have_text('Допущен')
            page.locator('#rawTab').click()
            page.locator('#dsl').fill('[]')
            expect(page.locator('#readStatus')).to_have_text('Ошибка формата')
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'mobile overflow'
            guest_page = new_page(1280, 800)
            try:
                guest_page.goto(base + '/')
                guest_page.evaluate(
                    "() => fetch('/api/account/guest', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'})"
                )
                guest_page.goto(base + '/advanced#workspace')
                guest_page.locator('#rgAccountOpen').click()
                expect(guest_page.locator('#rgRegisterTab')).to_have_attribute('aria-pressed', 'true')
                expect(guest_page.locator('#rgAccountProfile dl')).to_be_hidden()
                guest_page.locator('#rgLogout').click()
                expect(guest_page.locator('.rg-prompt[open]')).to_be_visible()
                guest_page.keyboard.press('Escape')
                expect(guest_page.locator('#rgLogout')).to_be_focused()
                guest_page.locator('#rgLoginTab').click()
                expect(guest_page.locator('#rgLoginTab')).to_have_attribute('aria-pressed', 'true')
            finally:
                guest_page.close()
            exercise_bilateral_deal(new_page, base, page)
            assert not errors,errors
            print('Chromium PASS: account, workspace, simulation, mobile deal, 60s timer, seller roles, payout')
    finally:
        if not bridge:http.shutdown()
        http.server_close()
