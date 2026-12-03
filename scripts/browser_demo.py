"""Run the two defense scenarios in Chromium against the real HTTP server and worker."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def wait_for_worker(url, processes):
    for _ in range(150):
        if any(p.poll() is not None for p in processes):
            raise RuntimeError('Website or worker exited during startup')
        try:
            with urlopen(url + '/api/health', timeout=2) as response:
                if json.load(response)['worker'] == 'active':
                    return
        except (URLError, TimeoutError):
            pass
        time.sleep(.2)
    raise RuntimeError('Worker did not become ready')


def exercise(page, url, output):
    page.goto(url)
    expect(page.locator('#demoNotice')).to_be_visible()
    page.locator('#guestLogin').click()
    page.locator('#authSwitch').click()
    page.locator('#login').fill('jury_demo')
    page.locator('#password').fill('only-for-local-demo')
    page.locator('#authSubmit').click()
    for outcome in ('Выплачено', 'Возврат'):
        page.locator('#start').click()
        message = page.get_by_role('textbox', name='Описание или уточнение сделки')
        message.fill('Поставка на 150 000 рублей')
        page.get_by_role('button', name='Отправить', exact=True).click()
        expect(page.get_by_text('Через сколько дней', exact=False)).to_be_visible()
        message.fill('7 дней')
        page.get_by_role('button', name='Отправить', exact=True).click()
        if outcome == 'Выплачено':
            trap = page.locator('details').filter(has=page.get_by_text('Демонстрационная ловушка', exact=False)).last
            trap.locator('summary').click()
            trap.locator('select').select_option('deadlock')
        page.get_by_role('button', name='Подтвердить условия и запустить агента').click()
        start = page.get_by_role('button', name='Запустить виртуальное исполнение')
        expect(start).to_be_visible(timeout=90000)
        if outcome == 'Выплачено':
            expect(page.get_by_text('Исходный контракт отклонён.', exact=False)).to_be_visible()
            if output:
                output.mkdir(parents=True, exist_ok=True)
                page.locator('#detail').screenshot(path=str(output / 'contract-review.png'))
            page.get_by_label('Демо-таймер').select_option('60')
        start.click()
        if outcome == 'Выплачено':
            page.get_by_role('button', name='Подтвердить событие в песочнице').click()
        else:
            page.get_by_role('button', name='Открыть спор', exact=True).click()
            expect(page.get_by_text('Состояние: Спор открыт', exact=True)).to_be_visible()
        page.reload()
        expect(page.get_by_text('Состояние: ' + outcome, exact=True)).to_be_visible(timeout=45000)
        recipient = 'Продавцу' if outcome == 'Выплачено' else 'Покупателю'
        balance = page.locator('#detail .term-grid div').filter(has=page.get_by_text(recipient, exact=True))
        expect(balance.locator('strong')).to_have_text('150 000,00 ₽')
        reserve = page.locator('#detail .term-grid div').filter(has=page.get_by_text('Резерв', exact=True))
        expect(reserve.locator('strong')).to_have_text('0,00 ₽')
        if output:
            output.mkdir(parents=True, exist_ok=True)
            balance.locator('..').screenshot(path=str(output / ('payout.png' if outcome == 'Выплачено' else 'refund.png')))
    page.locator('#bench').click()
    expect(page.locator('#benchResult')).to_contain_text('50 / 50')
    expect(page.locator('#benchResult')).to_contain_text('300 / 300')
    if output:
        page.locator('#benchResult').screenshot(path=str(output/'benchmark.png'))
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile page overflows'
    page.goto(url + '/advanced/')
    expect(page).to_have_title('RubleGuard — техническая лаборатория')
    page.locator('#intent').fill('Отгрузка только после оплаты. Оплата после получения товара.')
    page.locator('#compileVerify').click()
    expect(page.locator('#message')).to_contain_text('Что стороны готовы сделать первым')
    expect(page.locator('#dsl')).to_have_value('')
    page.locator('#intent').fill('Поставка на 15000 рублей, возврат через 7 дней.')
    page.locator('#compileVerify').click()
    expect(page.locator('#verdict')).to_contain_text('Допущен')
    original = page.locator('#dsl').input_value()
    page.locator('#intent').fill('Даже при просрочке возврат запрещён.')
    page.locator('#rawTab').click()
    page.locator('#dsl').fill(original)
    page.locator('#check').click()
    expect(page.locator('#verdict')).to_contain_text('Чем подтверждается встречное исполнение')
    for view, button, output_id in [('auditpanel','repair','traces'), ('quality','experiment','experimentResult')]:
        page.goto(url + '/advanced/#' + view)
        page.locator('#' + button).click()
        expect(page.locator('#' + output_id)).to_contain_text('Чем подтверждается встречное исполнение')
    page.goto(url + '/advanced/#workspace')
    expect(page.locator('#dsl')).to_have_value(original)
    page.locator('#intent').fill('Поставка на 15000 рублей, возврат через 7 дней.')
    page.locator('#compileVerify').click()
    expect(page.locator('#verdict')).to_contain_text('Допущен')
    page.locator('#readTab').click()
    page.locator('#reviewSim').click()
    page.locator('#openDispute').click()
    expect(page.locator('#log')).to_contain_text('locked → disputed')
    page.locator('#accept').click()
    expect(page.locator('#log')).to_contain_text('disputed → disputed')
    page.locator('#day').fill('7')
    page.locator('#timeout').click()
    expect(page.locator('#log')).to_contain_text('disputed → refunded')
    expect(page.locator('#buyer')).to_contain_text('15')



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium', help='Optional path to an installed Chromium executable')
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, socket.socket() as endpoint:
        endpoint.bind(('127.0.0.1', 0))
        port = endpoint.getsockname()[1]
        endpoint.close()
        url = f'http://127.0.0.1:{port}'
        env = dict(os.environ, RG_DEMO_DB=str(Path(directory)/'demo.sqlite'), RG_BIND='127.0.0.1', PORT=str(port))
        for key in ('DATABASE_URL', 'RG_PUBLIC_ORIGIN', 'GIGACHAT_ACCESS_TOKEN', 'GIGACHAT_CREDENTIALS'):
            env.pop(key, None)
        processes = []
        try:
            for script in ('server.py', 'worker.py'):
                processes.append(subprocess.Popen([sys.executable, script], cwd=ROOT, env=env))
            wait_for_worker(url, processes)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=args.chromium, args=['--no-proxy-server', '--no-sandbox', '--disable-dev-shm-usage'])
                page = browser.new_page(viewport={'width': 1280, 'height': 900}, locale='ru-RU')
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                exercise(page, url, args.screenshots)
                assert not errors, errors
                browser.close()
        finally:
            for proc in reversed(processes):
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    print('PASS: Chromium HTTP, registration, offline interview, repaired contract, payout, refund, balances, mobile width and laboratory')


if __name__ == '__main__':
    main()
