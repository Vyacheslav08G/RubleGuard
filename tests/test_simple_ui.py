from pathlib import Path
from html.parser import HTMLParser
from collections import Counter
import re

ROOT=Path(__file__).resolve().parents[1]/'frontend'

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=[]
    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if 'id' in values:self.ids.append(values['id'])

def test_simple_home_keeps_all_script_targets():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'site.js').read_text(encoding='utf-8')
    page=Page();page.feed(html)
    assert not [key for key,count in Counter(page.ids).items() if count>1]
    assert set(re.findall(r"\$\('([^']+)'\)",js)) <= set(page.ids)
    for field in ('login','password','passwordConfirm','passwordRules','emailAddress','emailCode','quickFile','quickSend','watchPanel','expertTools','bench','mode'):
        assert field in page.ids
    assert '<details id="expertTools"' in html
    assert re.search(r'/site\.js\?v=\d+', html)


def test_home_keeps_voice_and_audit_progress():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'site.js').read_text(encoding='utf-8')
    page=Page();page.feed(html)
    assert {'quickMic','quickVoice','startVoice'} <= set(page.ids)
    assert 'getUserMedia' in js
    assert 'speechSynthesis' in js
    assert '/api/account/speech' in js
    assert 'renderProgress(host,t)' in js


def test_simplified_design_and_guest_mode():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    studio=(ROOT/'studio.html').read_text(encoding='utf-8')
    js=(ROOT/'site.js').read_text(encoding='utf-8')
    page=Page();page.feed(html)
    ids=set(page.ids)
    assert {'guestDemo','guestBanner','guestUpgrade','guestQuickForm','guestQuickInput','dealStepper'} <= ids
    assert html.count('data-preset=') == 3
    assert '/api/account/guest' in js
    assert 'verdictCard(' in js and 'updateStepper(' in js
    assert 'rg-tech-details' in js
    assert '/tokens.css?v=' in html and '/tokens.css?v=' in studio
    assert '.webp' not in html and '.webp' not in studio
    assert html.count('data-step=') == 5
    assert 'ChatGPT' not in html
    assert (ROOT/'tokens.css').exists()
    assert not (ROOT/'landing.css').exists() and not (ROOT/'pro.css').exists()


def test_mint_landing_sections_and_simulator():
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    page = Page()
    page.feed(html)
    sections = ['guestQuickForm', 'benefits', 'how', 'simulator', 'faq', 'expertTools']
    assert [key for key in page.ids if key in sections] == sections
    assert set(re.findall(r'href="#([^"]+)"', html)) <= set(page.ids)
    assert set(re.findall(r'aria-controls="([^"]+)"', html)) <= set(page.ids)
    assert html.count('aria-controls="feature"') == 3
    assert html.count('aria-controls="scene"') == 4
    assert set(re.findall(r'data-event="([^"]+)"', html)) == {
        'paid', 'refund', 'dispute', 'release', 'return', 'expiry',
    }
    assert {'guestFile', 'guestMic', 'guestUndoPreset', 'guestSamples', 'restart'} <= set(page.ids)
