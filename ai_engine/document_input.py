"""Document intake for the bounded sandbox agent. No real payment authority."""
import base64,binascii,csv,hashlib,io,json,os,subprocess,sys,zipfile
from pathlib import Path
from technical import accounts, pii
from technical.engine import valid_terms,schema_ok
from ai_engine import ai,agent_runtime as rt,proactive
from ai_engine.experiment import parse
from ai_engine import document_evidence

MAX_FILE=512*1024
MAX_TEXT=8000
MAX_XML=2*1024*1024
EXTENSIONS={'.json','.txt','.md','.docx','.pdf','.csv'}
TERMS=('kind','amount','deadline')

def extract(ext,raw):
    if ext in ('.txt','.md','.json','.csv'):
        if ext!='.json' and raw.startswith((b'\xff\xfe',b'\xfe\xff')):
            return raw.decode('utf-16')
        return raw.decode('utf-8-sig')
    if ext=='.docx':
        from xml.etree import ElementTree as ET
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            items=archive.infolist()
            if len(items)>200 or sum(i.file_size for i in items)>8*1024*1024:
                raise ValueError('DOCX too large')
            if any(i.filename.startswith(('word/media/','word/embeddings/','word/footnotes','word/endnotes','word/header','word/footer','word/comments')) for i in items):
                raise ValueError('Complex DOCX')
            item=archive.getinfo('word/document.xml')
            with archive.open(item) as stream:
                xml=stream.read(MAX_XML+1)
            if len(xml)>MAX_XML:raise ValueError('XML too large')
            if b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper() or b'\x00' in xml:
                raise ValueError('Unsupported XML')
            root=ET.fromstring(xml)
            w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
            for tag in ('ins','del','drawing','pict','object','altChunk','fldSimple','instrText','vanish','webHidden','txbxContent'):
                if next(root.iter(w+tag),None) is not None:raise ValueError('Complex DOCX')
            def paragraph(p):
                return ''.join((n.text or '') if n.tag==w+'t' else ' ' if n.tag==w+'tab' else '\n' if n.tag in (w+'br',w+'cr') else '' for n in p.iter())
            return '\n'.join(paragraph(p) for p in root.iter(w+'p'))
    if ext=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(raw),strict=True)
        if reader.is_encrypted or not 1<=len(reader.pages)<=10:raise ValueError('Unsupported PDF')
        pages=[]
        for page in reader.pages:
            if page.get('/Annots'):raise ValueError('PDF annotations require manual review')
            text=page.extract_text() or ''
            if not text.strip():raise ValueError('Scanned or empty page')
            pages.append(text)
        return '\n'.join(pages)
    raise ValueError('Unsupported format')

def extract_bounded(ext,raw):
    if ext in ('.json','.txt','.md','.csv'):
        return extract(ext,raw)
    env={k:v for k,v in os.environ.items() if not k.startswith('GIGACHAT_') and k!='DATABASE_URL'}
    result=subprocess.run([sys.executable,'-m','ai_engine.document_input','--extract',ext],
                          input=raw,capture_output=True,timeout=10,check=True,env=env)
    if len(result.stdout)>MAX_TEXT*4+32:raise ValueError('Extracted text too large')
    return result.stdout.decode('utf-8')

def submit(uid,data):
    name=data.get('name')
    mode=data.get('mode','gigachat')
    bilateral=data.get('bilateral',False)
    encoded=data.get('file')
    request=data.get('message','Проверь и исправь контракт, проверь выплату и возврат.')
    if not isinstance(name,str) or not 1<=len(name)<=120 or '/' in name or '\\' in name or any(ord(c)<32 for c in name):
        raise accounts.AccountError('Некорректное имя файла.')
    ext=Path(name).suffix.lower()
    if ext not in EXTENSIONS:raise accounts.AccountError('Поддерживаются JSON DSL, TXT, MD, DOCX, CSV и текстовый PDF.')
    if mode not in ('gigachat','offline') or type(bilateral) is not bool or not isinstance(request,str) or len(request)>2000:
        raise accounts.AccountError('Проверьте режим и описание задачи.')
    if mode=='gigachat' and not ai.configured():raise accounts.AccountError('GigaChat не настроен.',503)
    if not isinstance(encoded,str) or len(encoded)>((MAX_FILE+2)//3)*4:
        raise accounts.AccountError('Максимальный размер файла — 512 КБ.',413)
    try:
        raw=base64.b64decode(encoded,validate=True)
        if not 0<len(raw)<=MAX_FILE:raise ValueError('Invalid file size')
        text=extract_bounded(ext,raw).strip()
    except (ValueError,TypeError,UnicodeError,binascii.Error,OSError,subprocess.SubprocessError,zipfile.BadZipFile):
        raise accounts.AccountError('Не удалось прочитать файл. Используйте UTF-8, простой DOCX или текстовый PDF до 10 страниц.',422) from None
    if not text:raise accounts.AccountError('Документ не содержит текста.',422)
    if ext!='.json':
        try:text=document_evidence.normalize(text)
        except ValueError:raise accounts.AccountError('В документе нечитаемые или скрытые символы. Сохраните его как текстовый PDF или UTF-8 TXT.',422) from None
    name, name_pii = pii.sanitize_text(name)
    request_clean, req_pii = pii.sanitize_text(request.strip())
    meta={'name':name,'format':ext,'request':request_clean,'scope':'sandbox_model','sha256':hashlib.sha256(raw).hexdigest()}
    masked = sorted(set(name_pii + req_pii))
    if masked:meta['pii_masked'] = masked
    if ext=='.json':
        try:
            if len(text.encode())>24000:raise ValueError('DSL too large')
            contract=parse(text)
            if not schema_ok(contract):raise ValueError('Invalid DSL schema')
        except (ValueError,TypeError,KeyError,RecursionError):
            raise accounts.AccountError('Нужен JSON DSL v1 с корректной структурой. Ошибочные правила внутри DSL допустимы.',422) from None
        meta.update(scope='dsl_repair',original=contract)
        return rt.create(uid,{**{k:contract[k] for k in TERMS},'mode':mode,'draft':contract,'bilateral':bilateral},document=meta)
    if ext=='.csv':
        # One deal, no implicit currency conversions or silently ignored rows.
        try:
            if len(text)>MAX_TEXT:raise ValueError('CSV too long')
            delimiter=';' if ';' in text.splitlines()[0] else ','
            rows=list(csv.reader(io.StringIO(text),delimiter=delimiter,strict=True))
            if len(rows)!=2 or rows[0]!=['kind','amount_kopecks','deadline_days'] or len(rows[1])!=3:
                raise ValueError('CSV structure')
            kind,amount,deadline=rows[1]
            if not (amount.isascii() and amount.isdecimal() and len(amount)<=15 and deadline.isascii() and deadline.isdecimal() and len(deadline)<=3):
                raise ValueError('CSV terms')
            terms={'kind':kind,'amount':int(amount),'deadline':int(deadline)}
            if not valid_terms(terms):raise ValueError('CSV terms')
        except (ValueError,csv.Error):
            raise accounts.AccountError('CSV: заголовок kind,amount_kopecks,deadline_days и одна строка сделки. Сумма в целых копейках, срок в днях.',422) from None
        meta.update(scope='structured_terms',source_text=text)
        return rt.create(uid,{**terms,'mode':mode,'bilateral':bilateral},document=meta)
    if len(text)>MAX_TEXT:
        raise accounts.AccountError('Текст длиннее 8000 символов. Загрузите только раздел с условиями платежа.',422)
    text, doc_pii = pii.sanitize_text(text)
    masked = sorted(set(masked + doc_pii))
    if masked:
        meta['pii_masked'] = masked
    meta['source_text']=text
    meta['evidence']=document_evidence.inspect(text)
    state=rt.new_state(None,mode,None,None,bilateral=bilateral)
    if masked:
        state['pii_warnings'] = masked
    state.update(document=meta,document_pending=True)
    return rt.enqueue_state(uid,state)

def prepare(state):
    from ai_engine.consensus import (
        IncompleteReview,
        QUESTIONS as CONSENSUS_QUESTIONS,
        explicit_template,
        live_cycle,
        numeric_evidence,
        text_guard,
    )
    from ai_engine.deal_risks import assess_risk
    from ai_engine.local_interview import interpret
    source=state['document']['source_text']
    evidence=state['document'].get('evidence') or document_evidence.inspect(source)
    state['document']['evidence']=evidence
    risk=text_guard(source) or assess_risk(source)
    if risk or evidence['issues']:
        proposal=None
        questions=(['В исходном тексте есть спорное или небезопасное условие. Уточните его.'] if risk else [])+evidence['issues']
    elif state['mode']=='gigachat':
        try:
            result=live_cycle(source)
            state['document']['consensus']=result['consensus']
            proposal=result.get('proposal')
            questions=result.get('questions',[])
        except IncompleteReview as exc:
            state['mode']='offline';state['provider_unavailable']=True
            proposal=None
            questions=[CONSENSUS_QUESTIONS.get(exc.reason) or 'Проверка условий прервалась. Уточните условия документа вручную.']
        except OSError:
            state['mode']='offline';state['provider_unavailable']=True
            _,proposal,questions=interpret(source,None)
            if proposal is None:
                proposal=explicit_template(source,numeric_evidence(source))
                if proposal:questions=[]
    else:
        _,proposal,questions=interpret(source,None)
        if proposal is None:
            proposal=explicit_template(source,numeric_evidence(source))
            if proposal:questions=[]
    if valid_terms(proposal) and not document_evidence.matches(proposal,evidence):
        proposal=None;questions=['Извлечённые моделью сумма или срок не совпадают с однозначными значениями в исходном документе. Проверьте цитаты.']
    state.pop('document_pending',None)
    if not valid_terms(proposal) or questions:
        state['document']['questions']=questions or ['Уточните тип, сумму и срок сделки.']
        state['error']='Исходный документ требует уточнения; контракт не допущен.'
        return 'needs_review'
    terms={k:proposal[k] for k in TERMS}
    state['terms']=terms
    state['interview']={'auto_prepared':True,'messages':[{'user':source,'questions':[],'proposal':terms}],'document_scope':True}
    return 'queued'

def watch(uid,ident):
    with accounts.connection() as db:
        row=db.execute('SELECT status,payload FROM agent_tasks WHERE id=? AND user_id=?',(ident,uid)).fetchone()
    if not row:raise accounts.AccountError('Задача не найдена.',404)
    s=json.loads(row['payload'])
    if row['status']!='ready' or not s.get('simulated') or not rt.safe(s['candidate'],s['terms']) or not rt.review_ok(s):
        raise accounts.AccountError('Сначала получите проверенный контракт.',409)
    c=s['candidate'];name='Проверенный контракт '+ident[:8]
    from decimal import Decimal
    rub_str = str(Decimal(c['amount']) / Decimal(100))
    deal=accounts.put_deal(uid,{'id':'agent-'+ident,'name':name,'amount_kopecks':c['amount'],'status':'verified',
        'data':{'intent':'Снимок контракта из диалога','kind':c['kind'],'amount':rub_str,
                'deadline':str(c['deadline']),'trap':'','dsl':rt.encode(c),'dealName':name}},notify=False)
    policy=proactive.status(uid)
    if not policy['enabled']:policy=proactive.settings(uid,True,'offline')
    return {'deal_id':deal['id'],'watch':policy,'simulation_only':True}

if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1]!='--extract' or sys.argv[2] not in ('.docx','.pdf'):sys.exit(2)
    if sys.platform.startswith('linux'):
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(384*1024*1024,384*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(6,6))
    raw=sys.stdin.buffer.read(MAX_FILE+1)
    if len(raw)>MAX_FILE:sys.exit(2)
    content=extract(sys.argv[2],raw)
    if len(content)>MAX_TEXT:sys.exit(2)
    sys.stdout.buffer.write(content.encode('utf-8'))
