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


def test_home_has_no_voice_controls():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'site.js').read_text(encoding='utf-8')
    page=Page();page.feed(html)
    assert not {'quickMic','quickVoice','startVoice'} & set(page.ids)
    assert 'getUserMedia' not in js
    assert 'speechSynthesis' not in js
    assert '/api/account/speech' not in js
    assert 'renderProgress(host,t)' in js
