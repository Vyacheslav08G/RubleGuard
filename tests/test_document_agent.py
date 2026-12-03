import base64,io,json,zipfile
import pytest
from technical.engine import compose
from ai_engine import agent_runtime as rt,document_input,proactive
from test_accounts import backend,client,person

def upload(name,raw,mode='offline'):
    return {'name':name,'file':base64.b64encode(raw).decode(),'mode':mode}

def drain(uid):
    for _ in range(15):
        if not rt.run_once():break
    return rt.listing(uid)[0]

@pytest.mark.parametrize('trap',['deadlock','unauthorized','double'])
def test_uploaded_dsl_repairs_and_simulates(backend,trap):
    a=client(backend);uid=a('/api/account/register',person('docowner'))[1]['user']['id']
    original=compose('delivery',1250000,14,trap)
    code,t,_=a('/api/account/agent-tasks/document',upload('contract.json',json.dumps(original).encode()))
    assert code==201 and t['status']=='queued' and t['candidate']==original
    assert t['monitor'] is None
    r=drain(uid)
    assert r['status']=='ready' and r['candidate']==compose('delivery',1250000,14)
    assert r['document']['original']==original and r['monitor'] is None
    assert any(step['tool']=='repair_contract' for step in r['steps'])
    traces=next(step['observation'] for step in r['steps'] if step['tool']=='simulate_contract')
    assert traces[1]['final']=='refunded' and traces[3]['steps'][0]['balances']==traces[3]['steps'][1]['balances']
    b=client(backend);b('/api/account/register',person('docother'))
    assert b('/api/account/agent-tasks/watch',{'id':r['id']})[0]==404
    assert not proactive.status(uid)['enabled']
    for _ in range(2):
        assert a('/api/account/agent-tasks/watch',{'id':r['id']})[0]==200
    assert len(a('/api/account/deals')[1]['deals'])==1 and proactive.status(uid)['enabled']
    assert rt.listing(uid)[0]['monitor'] is None

def test_contradictory_dsl_is_not_silently_repaired(backend):
    a=client(backend);uid=a('/api/account/register',person('docconflict'))[1]['user']['id']
    c=compose('delivery',10000,7,'contradiction')
    t=a('/api/account/agent-tasks/document',upload('conflict.json',json.dumps(c).encode()))[1]
    r=drain(uid)
    assert r['status']=='needs_review' and r['monitor'] is None
    assert a('/api/account/agent-tasks/watch',{'id':t['id']})[0]==409
    assert a('/api/account/agent-tasks/approve',{'id':t['id'],'seconds':60})[0]==409

def test_text_upload_then_automatic_preparation(backend):
    a=client(backend);uid=a('/api/account/register',person('doctext'))[1]['user']['id']
    code,t,_=a('/api/account/agent-tasks/document',upload('contract.txt','Поставка на 12500 рублей, возврат через 14 дней'.encode()))
    assert code==201 and t['document_pending'] and t['terms'] is None
    r=drain(uid)
    assert r['status']=='ready' and r['candidate']==compose('delivery',1250000,14)
    assert r['document']['scope']=='sandbox_model' and r['monitor'] is None

def test_document_validation(backend):
    a=client(backend)
    assert a('/api/account/agent-tasks/document',upload('bad.exe',b'bad'))[0]==401
    a('/api/account/register',person('docbad'))
    for name,data in [('bad.exe',b'bad'),('bad.json',b'{}'),('bad.json',b'{"amount":1,"amount":2}'),('bad.txt',b'\xff'),('bad.docx',b'not zip')]:
        assert a('/api/account/agent-tasks/document',upload(name,data))[0] in (400,422)
    assert a('/api/account/agent-tasks')[1]['tasks']==[]

def test_docx_extract():
    raw=io.BytesIO()
    with zipfile.ZipFile(raw,'w') as z:
        z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Поставка на 12500 рублей</w:t></w:r></w:p></w:body></w:document>')
    assert document_input.extract_bounded('.docx',raw.getvalue())=='Поставка на 12500 рублей'

def test_pdf_extract():
    from reportlab.pdfgen import canvas
    raw=io.BytesIO();c=canvas.Canvas(raw);c.drawString(40,700,'Contract amount 12500 RUB');c.save()
    assert 'Contract amount 12500 RUB' in document_input.extract_bounded('.pdf',raw.getvalue())


def test_export_formats_and_owner(backend):
    from technical import document_exports
    from technical.accounts import AccountError
    from docx import Document
    from pypdf import PdfReader
    from pathlib import Path
    a=client(backend);uid=a('/api/account/register',person('exportowner'))[1]['user']['id']
    b=client(backend);b('/api/account/register',person('exportother'))
    original=compose('delivery',1250000,14,'deadlock')
    t=a('/api/account/agent-tasks/document',upload('contract.json',json.dumps(original).encode()))[1]
    with pytest.raises(AccountError):document_exports.export(uid,t['id'],'json')
    r=drain(uid);assert r['status']=='ready'
    assert b('/api/account/agent-tasks/export?id='+r['id']+'&format=json')[0]==404
    raw,_,_=document_exports.export(uid,r['id'],'json')
    assert json.loads(raw)==compose('delivery',1250000,14)
    raw,_,_=document_exports.export(uid,r['id'],'docx')
    content='\n'.join(p.text for p in Document(io.BytesIO(raw)).paragraphs)
    assert 'Исходная проверка: отклонена' in content and 'Повторное событие' in content
    raw,_,_=document_exports.export(uid,r['id'],'csv')
    assert raw.decode('utf-8-sig').splitlines()[1]=='delivery,1250000,14'
    if any(Path(p).is_file() for p in document_exports.FONT_PATHS):
        raw,_,_=document_exports.export(uid,r['id'],'zip')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert len(z.namelist())==7
            pdf=PdfReader(io.BytesIO(z.read('RubleGuard-report.pdf')))
            assert 'RubleGuard' in ''.join(page.extract_text() for page in pdf.pages)


def test_csv_roundtrip_and_detailed_summary(backend):
    from technical import document_exports
    a=client(backend);uid=a('/api/account/register',person('csvvoice'))[1]['user']['id']
    code,t,_=a('/api/account/agent-tasks/document',upload('service.csv',b'kind,amount_kopecks,deadline_days\nservice,6725000,9'))
    assert code==201 and t['terms']=={'kind':'service','amount':6725000,'deadline':9}
    assert t['document']['sha256']
    r=drain(uid);assert r['status']=='ready' and r['monitor'] is None
    raw,_,_=document_exports.export(uid,r['id'],'csv')
    assert raw.decode('utf-8-sig').splitlines()[1]=='service,6725000,9'
    code,result,_=a('/api/account/agent-tasks/summary?id='+r['id'])
    assert code==200
    text='\n'.join(x['text'] for x in result['lines'])
    assert '67 250,00' in text and 'Просрочка' in text and 'Повтор выплаты' in text and 'Резерв:' in text
    b=client(backend);b('/api/account/register',person('csvother'))
    assert b('/api/account/agent-tasks/summary?id='+r['id'])[0]==404
    for bad in (b'kind,amount_kopecks,deadline_days\nservice,12.5,9',b'kind,amount_kopecks,deadline_days\nservice,100,9\nservice,100,9',b'kind,amount_kopecks,deadline_days\nservice,100,0'):
        assert a('/api/account/agent-tasks/document',upload('bad.csv',bad))[0]==422

def test_microphone_permissions(backend):
    from urllib.request import urlopen
    with urlopen(backend+'/') as r:
        assert 'microphone=(self)' in r.headers['Permissions-Policy']
    with urlopen(backend+'/advanced') as r:
        assert 'microphone=()' in r.headers['Permissions-Policy']


@pytest.mark.parametrize('text,expected',[
    ('Поставка оборудования за 38 500 рублей. Если за 21 день товар не получен, вернуть деньги.',(3850000,21)),
    ('Услуга на 15 480,75 рублей, возврат через 2 недели',(1548075,14)),
    ('Поставка на 12\u202f500 рублей, возврат через 14 дней',(1250000,14)),
])
def test_numeric_source_evidence(text,expected):
    from ai_engine import document_evidence as e
    result=e.inspect(e.normalize(text))
    assert not result['issues']
    assert e.matches({'kind':'delivery','amount':expected[0],'deadline':expected[1]},result)
    assert not e.matches({'kind':'delivery','amount':expected[0]+1,'deadline':expected[1]},result)

@pytest.mark.parametrize('text',[
    'Поставка на 100 рублей или 200 рублей, возврат через 7 дней',
    'Поставка на 1 00 рублей, возврат через 7 дней',
    'Поставка на 100 рублей, возврат через 7 или 14 дней',
    'Поставка на 100 рублей, аванс 10 рублей, возврат через 7 дней',
    'Поставка на 100 евро, возврат через 7 дней',
    'Поставка на 100 рублей, возврат через 7 рабочих дней',
])
def test_ambiguous_evidence_is_blocked(text):
    from ai_engine import document_evidence as e
    assert e.inspect(e.normalize(text))['issues']

def test_model_numeric_mismatch_is_not_admitted(monkeypatch):
    from ai_engine import consensus,document_evidence
    source='Поставка на 12500 рублей, возврат через 14 дней'
    state=rt.new_state(None,'gigachat',None,None)
    state.update(document={'source_text':source,'evidence':document_evidence.inspect(source)},document_pending=True)
    monkeypatch.setattr(consensus,'live_cycle',lambda _: {'proposal':compose('delivery',125000,14),'consensus':{}})
    assert document_input.prepare(state)=='needs_review'
    assert state['candidate'] is None and state['monitor'] is None
    assert 'не совпадают' in state['document']['questions'][0]

def test_utf16_document_and_read_only_questions(backend):
    a=client(backend);uid=a('/api/account/register',person('followupowner'))[1]['user']['id']
    source='Поставка на 12500 рублей, возврат через 14 дней'
    code,t,_=a('/api/account/agent-tasks/document',upload('payment.txt',source.encode('utf-16')))
    assert code==201
    r=drain(uid);assert r['status']=='ready'
    before=rt.listing(uid)[0]
    code,result,_=a('/api/account/agent-tasks/question',{'id':r['id'],'question':'Что будет при просрочке и двойной выплате?'})
    assert code==200 and result['read_only'] and 'заблокирована' in result['answer'] and '12 500,00' in result['answer']
    assert rt.listing(uid)[0]==before
    b=client(backend);b('/api/account/register',person('followupother'))
    assert b('/api/account/agent-tasks/question',{'id':r['id'],'question':'Сумма?'})[0]==404
