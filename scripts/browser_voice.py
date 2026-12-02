"""Browser regressions with controlled Web Speech events. No physical microphone required."""
from playwright.sync_api import expect


def install_recognizer(page):
    page.evaluate("""() => {
        window.SpeechRecognition = class {
            start() { window.testSpeech = this; this.onstart(); }
            stop() { this.onend(); }
            abort() { this.onend(); }
        };
    }""")


def result(page, options):
    page.evaluate("""({words, final}) => {
        const results = words.map(text => Object.assign([{transcript: text}], {isFinal: final}));
        window.testSpeech.onresult({resultIndex: 0, results});
    }""", options)


def dictate_deal(page, field):
    install_recognizer(page)
    field.fill('Поставка')
    page.get_by_role('button', name='Диктовать', exact=True).click()
    result(page, {'words': ['на сто пятьдесят'], 'final': False})
    expect(field).to_have_value('Поставка')
    result(page, {'words': ['на сто пятьдесят тысяч рублей'], 'final': True})
    # Browsers can send the final prefix again, followed by another final result.
    result(page, {'words': ['на сто пятьдесят тысяч рублей'], 'final': True})
    expect(field).to_have_value('Поставка на сто пятьдесят тысяч рублей')
    page.get_by_role('button', name='Остановить', exact=True).click()
    expect(page.get_by_role('button', name='Диктовать', exact=True)).to_be_enabled()


def check_lab_voice(page, url, temp_directory):
    page.goto(url + '/advanced/')
    source = page.locator('#intent')
    controls = page.locator('#intent + .voice-controls')
    install_recognizer(page)
    source.fill('Через дней')
    source.evaluate('(field) => field.setSelectionRange(6, 6)')
    record = controls.get_by_role('button', name='Диктовать')
    record.click()
    result(page, {'words': ['семь'], 'final': True})
    expect(source).to_have_value('Через семь дней')
    page.evaluate("window.testSpeech.onerror({error: 'network'})")
    expect(controls.get_by_role('status')).to_contain_text('Нет связи')
    expect(source).to_have_value('Через семь дней')
    for code, message in [('audio-capture', 'не получил звук'), ('not-allowed', 'Разрешите микрофон'),
                          ('no-speech', 'Речь не слышна')]:
        record.click()
        page.evaluate('code => window.testSpeech.onerror({error: code})', code)
        expect(controls.get_by_role('status')).to_contain_text(message)
    page.evaluate('window.SpeechRecognition = window.webkitSpeechRecognition = undefined')
    record.click()
    expect(controls.get_by_role('status')).to_contain_text('нет встроенного распознавания')
    controls.get_by_role('button', name='Системная диктовка').click()
    expect(source).to_be_focused()

    with page.expect_download() as downloading:
        controls.get_by_role('link', name='Скачать голосовой блокнот').click()
    standalone = temp_directory / 'RubleGuard-voice.html'
    downloading.value.save_as(standalone)
    assert '<script src=' not in standalone.read_text()
    page.goto(standalone.as_uri())
    expect(page.get_by_role('heading', name='Голосовой блокнот')).to_be_visible()
    dictate_deal(page, page.locator('#draft'))
