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
