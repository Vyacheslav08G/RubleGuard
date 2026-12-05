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

def test_first_visit_guidance_preserves_voice_and_agent():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'site.js').read_text(encoding='utf-8')
    assert 'rg-start-options' in html
    assert 'href="/advanced#workspace"' in html
    assert 'rg-next-hint' in js
    assert 'renderProgress(host,t)' in js
    assert 'serverVoice' in js and 'voiceOutput' in js


def test_laboratory_guides_follow_existing_routes():
    html=(ROOT/'studio.html').read_text(encoding='utf-8')
    js=(ROOT/'studio.js').read_text(encoding='utf-8')
    assert set(re.findall(r'data-guide="([^"]+)"',html)) == {'workspace','sim','auditpanel','quality','deals'}
    assert "el.hidden=el.dataset.guide!==view" in js
    page=Page();page.feed(html)
    assert not [key for key,count in Counter(page.ids).items() if count>1]
    assert {'compileVerify','check','accept','timeout','attack','reset','audit','repair','bench','rgCompare','labSearch'} <= set(page.ids)

def test_product_design_keeps_registration_and_example():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    studio=(ROOT/'studio.html').read_text(encoding='utf-8')
    assert 'rg-deal-preview' in html and 'Реальных переводов нет.' in html
    assert html.index('id="agent"') < html.index('class="rg-start-options"')
    assert 'id="loginDialog"' in html and 'id="authSwitch"' in html
    assert 'id="quickExample"' in html and 'id="quickMic"' in html
    assert 'id="compileVerify"' in studio and 'id="rgSettingsOpen"' in studio

def test_reference_design_keeps_tools_visible_and_auth_intact():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    assert 'class="rg-hero-illustration"' in html
    assert html.index('class="tools-block') < html.index('id="expertTools"')
    assert 'id="catalogSearch"' in html and 'id="catalogFind"' in html
    assert 'id="passwordConfirm"' in html and 'id="emailCode"' in html
    assert 'id="quickMic"' in html and 'id="quickFile"' in html

def test_landing_categories_and_real_entry_points():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'site.js').read_text(encoding='utf-8')
    assert 'data-rg-filter="all"' in html and 'data-rg-voice-entry' in html
    assert 'openLandingDeal' in js and 'if(!newDeal())return' in js
    assert 'data-rg-prompt' in html and 'landingIntent' in html
    assert '/advanced?tool=graph#workspace' in html
    assert '/advanced?tool=rag#workspace' not in html

def test_studio_reference_layout_and_clean_home_header():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    studio=(ROOT/'studio.html').read_text(encoding='utf-8')
    css=(ROOT/'experience.css').read_text(encoding='utf-8')
    header=html.split('</header>',1)[0]
    assert 'Проверить сделку' not in header
    assert 'Проверить сделку' in html.split('</header>',1)[1]
    assert 'rg-lab-banner' in studio and 'rg-lab-brand-mark' in studio
    assert set(re.findall(r'data-view="([^"]+)"',studio)) == {'workspace','sim','auditpanel','quality','deals'}
    assert '.studio-page>.nav' in css and '.studio-page .page-heading.rg-lab-banner' in css

def test_knowledge_search_removed_from_public_interface():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'lab17.js').read_text(encoding='utf-8')
    assert 'tool=rag' not in html
    assert 'data-rg-filter="knowledge"' not in html
    assert 'data-rg-category="knowledge"' not in html
    assert 'data-l17="rag"' not in js
    assert 'l17rag' not in js and 'l17question' not in js
    assert '/api/lab/knowledge' not in js
    for tool in ('graph','compare','events'):
        assert f'data-l17="{tool}"' in js
    assert 'l17pdf' in js and 'l17repair' in js and 'l17critic' in js

def test_admin_panel_removed_from_lab_interface():
    js=(ROOT/'lab17.js').read_text(encoding='utf-8')
    assert 'data-l17="admin"' not in js
    assert 'l17admin' not in js
    assert '/api/account/admin' not in js
    assert 'Административная панель' not in js
    assert 'data-l17="events"' in js
    assert '/api/account/notifications' in js

def test_primary_journey_and_two_stages_visible():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'site.js').read_text(encoding='utf-8')
    assert html.index('id="agent"') < html.index('class="rg-optional-tools')
    assert 'require_confirmation:true' in js
    assert '1. Проверка условий' in js and '2. Проверка безопасности' in js
    assert 'Подтвердить условия и проверить безопасность' in js

def test_studio_task_first_keeps_optional_tools():
    html=(ROOT/'studio.html').read_text(encoding='utf-8')
    page=Page();page.feed(html)
    assert 'Как пользоваться этим разделом' in html
    assert 'Заполнить из текста или примера' in html
    assert 'Технический анализ и контрпримеры' in html
    assert 'AI-эксперимент и сравнение вариантов' in html
    assert html.index('id="compileVerify"') < html.index('id="compile"')
    assert {'generate','suggest','trap','compile','compileVerify','check','rawTab','dsl','accept','timeout','reset','attack','openDispute','modelcheck','experiment','rgCompare','simAnalytics','rgLibraryCharts'} <= set(page.ids)
