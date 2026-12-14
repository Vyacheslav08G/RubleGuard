"""Owner-scoped artifacts derived from the durable agent record."""
import csv,io,json,zipfile
from pathlib import Path
from threading import Lock
from html import escape
from technical import accounts
from technical.audit import audit
from technical.engine import verify
from ai_engine import agent_runtime as rt

FORMATS={'json','txt','md','csv','docx','pdf','zip'}
MIME={'json':'application/json','txt':'text/plain; charset=utf-8','md':'text/markdown; charset=utf-8',
      'csv':'text/csv; charset=utf-8','docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      'pdf':'application/pdf','zip':'application/zip'}
KINDS={'delivery':'Получение товара покупателем','service':'Приёмка услуги покупателем','milestone':'Приёмка этапа покупателем',
       'deposit':'Возврат имущества, подтверждённый покупателем','conditional':'Событие доверенного источника',
       'escrow_delivery':'Получение товара покупателем (DSL v2)','milestone_service':'Поэтапная услуга (DSL v2)',
       'rental_deposit':'Аренда с возвратным залогом (DSL v2)','crowdfund_refund':'Целевой сбор с возвратом (DSL v2)',
       'conditional_recurring':'Регулярная выплата с лимитом (DSL v2)'}
FINAL={'created':'Создан','locked':'В резерве','partial':'Частичное исполнение','disputed':'Открыт спор',
       'paid':'Выплата продавцу','refunded':'Возврат покупателю','cancelled':'Отменён'}
STATES={'created':'создан','locked':'в резерве','partial':'частичное исполнение','disputed':'спор открыт',
        'paid':'выплачено','refunded':'возвращено','cancelled':'отменено'}
EVENTS={'delivery_confirmed':'Получение товара подтверждено','service_accepted':'Услуга принята',
        'milestone_accepted':'Этап работ принят','asset_returned':'Имущество возвращено',
        'condition_confirmed':'Внешнее условие подтверждено','timeout':'Срок истёк',
        'dispute_opened':'Открытие спора','request_payment':'Запрос выплаты',
        'FUND':'Резервирование средств','CONTRIBUTE':'Взнос участника',
        'CONFIRM_DELIVERY':'Подтверждение доставки','APPROVE_TRANCHE':'Приёмка этапа',
        'ASSET_RETURNED_OK':'Возврат имущества без ущерба','GOAL_REACHED':'Цель сбора проверена',
        'CONFIRM_STEP':'Подтверждение шага','TIMEOUT_EXPIRED':'Срок истёк',
        'CANCEL':'Отмена сделки','OPEN_DISPUTE':'Открытие спора','DAMAGE_CLAIM':'Акт ущерба',
        'ARBITER_RELEASE':'Выплата по решению арбитра','ARBITER_REFUND':'Возврат по решению арбитра',
        'ARBITER_SPLIT':'Разделение суммы арбитром','MAX_STEPS_REFUND':'Автовозврат неиспользованного остатка'}
ACTORS={'buyer':'покупатель','seller':'продавец','clock':'таймер','oracle':'доверенный источник','arbiter':'арбитр'}
def trace_lines(traces):
    for trace in traces:
        yield (trace['name']+' — '+FINAL.get(trace['final'],trace['final']),True)
        for i,step in enumerate(trace['steps'],1):
            b=step['balances']
            actor=step.get('actor','—')
            day=step.get('day',0)
            yield (f"Шаг {i}: {EVENTS.get(step['event'],step['event'])}; инициатор: {ACTORS.get(actor,actor)}; день {day}. "
                   f"Состояние: {STATES.get(step['from'],step['from'])} → {STATES.get(step['to'],step['to'])}. "
                   f"Резерв: {money({'amount':b['escrow']})}; покупатель: {money({'amount':b['buyer']})}; продавец: {money({'amount':b['seller']})}.",False)

PROPERTIES={'schema_and_authority':'Схема и полномочия','conservation':'Сохранение средств','timeout_exit':'Возврат по сроку',
            'terminal_finality':'Защита от повторной выплаты','no_circular_wait':'Нет круговой зависимости',
            'supported_dependencies':'Поддерживаемые зависимости','consistent_outcomes':'Совместимость исходов',
            'dispute_refund_reachable':'Возврат при споре','dispute_symmetry':'Симметричность спора',
            'conditional_payout':'Выплата после исполнения','determinism':'Однозначность переходов','release_path':'Путь выплаты'}

def admitted(state,status):
    return (status in ('ready','monitoring','completed') and state.get('verified') is True
            and state.get('critic') is True and state.get('simulated') is True
            and rt.safe(state.get('candidate'),state.get('terms')) and rt.review_ok(state))

def load(uid,ident):
    with accounts.connection() as db:
        row=db.execute('SELECT status,payload FROM agent_tasks WHERE id=? AND user_id=?',(ident,uid)).fetchone()
    if not row:raise accounts.AccountError('Задача не найдена.',404)
    return json.loads(row['payload']),row['status']

def money(c):
    return f"{c['amount']//100:,}".replace(',',' ')+f",{c['amount']%100:02d} ₽"

def clean(value):
    return ''.join(ch for ch in str(value) if ch in '\n\t' or (ord(ch)>=32 and ord(ch) not in (0xfffe,0xffff) and not 0xd800<=ord(ch)<=0xdfff))

def summary(state,status):
    ok=admitted(state,status); c=state.get('candidate');doc=state.get('document') or {}
    lines=[('RubleGuard — отчёт агента',True),('Вердикт: '+('Модель проверена' if ok else 'Не допущена / проверка не завершена'),True)]
    if doc.get('name'):lines.append(('Источник: '+doc['name'],False))
    if doc.get('sha256'):lines.append(('SHA-256 исходного файла: '+doc['sha256'],False))
    if state.get('terms'):
        t=state['terms'];lines.extend([(f"Сумма: {money(t)}. Срок: {t['deadline']} дней.",False),('Условие: '+KINDS[t['kind']],False)])
    evidence=doc.get('evidence')
    if evidence:
        lines.append(('Сверка с исходным текстом',True))
        for key,label in [('amount','Сумма'),('deadline','Срок')]:
            for item in evidence.get(key,[]):
                lines.append((f"{label}: строка {item['line']} — «{item['quote']}».",False))
        lines.extend((x,False) for x in evidence.get('issues',[]))
    original=doc.get('original')
    if original is None:
        repairs=[x['observation'] for x in state.get('steps',[]) if x.get('tool')=='repair_contract' and x.get('observation',{}).get('repaired')]
        if repairs:original=repairs[0].get('previous')
    if original is not None:
        before=verify(original);lines.append(('Исходная проверка: '+('пройдена' if before['ok'] else 'отклонена'),True))
        lines.extend((x,False) for x in before['errors'])
        if ok and original!=c:
            removed=[r for r in original.get('rules',[]) if r not in c['rules']]
            added=[r for r in c['rules'] if r not in original.get('rules',[])]
            lines.append((f"Исправлено: удалено правил {len(removed)}, добавлено {len(added)}. Тип, сумма и срок сохранены.",False))
    if original is not None:
        reasons={
            'timeout_exit':'Без корректного возврата резерв может остаться заблокированным после срока.',
            'schema_and_authority':'Событие, инициатор или получатель не соответствуют разрешённому правилу платежа.',
            'terminal_finality':'Повторный переход после завершения сделки нарушает окончательность расчёта.',
            'conservation':'Не подтверждено сохранение всей суммы в резерве и у участников.',
            'no_circular_wait':'Условие и оплата могут ждать друг друга.',
            'consistent_outcomes':'Одинаковое событие приводит к конфликтующим исходам.'}
        for key,value in before['properties'].items():
            if not value and key in reasons:lines.append((reasons[key],False))
        if ok and original!=c:
            lines.append(('После исправления: выплата только при разрешённом подтверждении до срока, возврат покупателю при истечении срока. Конечные состояния не допускают повторного перехода.',False))
    elif doc.get('source_text'):
        lines.append(('Из текста или таблицы извлечены условия платежа. Это новая модель, а не доказательство отсутствия ошибок во всём исходном договоре.',False))
    if state.get('error'):lines.append((state['error'],False))
    lines.extend((str(q),False) for q in doc.get('questions',[]))
    review=state.get('llm_review')
    if review:
        lines.append(('Независимый ИИ-критик: '+{'ok':'проверка пройдена','review':'требуется ручная проверка'}.get(review['decision'],review['decision']),True))
        lines.extend((str(n),False) for n in review.get('notes',[]))
    elif not state.get('require_llm_review'):
        lines.append(('Локальный режим: без независимой языковой модели.',False))
    if ok:
        result=audit(c);lines.append(('Проверенные свойства',True))
        lines.extend((PROPERTIES.get(k,k)+': '+('выполнено' if v else 'не подтверждено'),False) for k,v in result['verdict']['properties'].items())
        lines.append(('Сценарии эмуляции',True))
        lines.extend(trace_lines(result['traces']))
        if len(result['traces']) > 3 and len(result['traces'][3]['steps']) >= 2:
            repeat=result['traces'][3]['steps']
            if repeat[0]['balances']==repeat[1]['balances']:
                lines.append(('Повторное событие не изменило баланс: повторной выплаты нет.',False))
        lines.append(('SHA-256 проверенной модели: '+rt.fingerprint(c),False))
    names={'compose_contract':'Создание DSL','verify_contract':'Верификация','critic':'Критика','repair_contract':'Исправление','simulate_contract':'Симуляция','search_knowledge':'Поиск источников','finish':'Итоговый допуск'}
    if state.get('steps'):
        lines.append(('Журнал выполненных инструментов',True))
        for i,step in enumerate(state['steps'],1):
            lines.append((f"{i}. {names.get(step['tool'],step['tool'])}: {step.get('elapsed_ms',0)} мс.",False))
    if ok:lines.append(('Следующий шаг: сверить условия с оригиналом; при желании отдельно разрешить фоновый аудит или виртуальное исполнение.',False))
    lines.append(('Ограничения',True))
    lines.append(('Учебная модель платежа. Не юридическое заключение, не отредактированный исходный договор и не реальная банковская операция. Исполнение требует отдельного согласия.',False))
    return [(clean(x),h) for x,h in lines]

def payment_text(c):
    return '\n'.join(['RubleGuard — проект условий программируемого платежа',
        'Приложение к договору (проект для согласования; не заменяет оригинал).',
        'Сумма: '+money(c),f"Срок возврата: {c['deadline']} дней.",
        '1. Средства резервируются в учебной модели.',
        '2. Выплата продавцу до истечения срока: '+KINDS[c['kind']]+'.',
        '3. При истечении срока без подтверждения средства возвращаются покупателю.',
        '4. Повторное событие не создаёт повторную выплату.',
        '5. Спор блокирует выплату; возврат доступен по сроку в пределах модели.',
        'Стороны должны сверить полномочия, доказательства исполнения и условия оригинала.',
        'SHA-256 DSL: '+rt.fingerprint(c)])

FONT_PATHS=('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
            '/System/Library/Fonts/Supplemental/Arial.ttf','C:/Windows/Fonts/arial.ttf')

_font_lock=Lock()

def pdf_report(lines):
    from reportlab.platypus import SimpleDocTemplate,Paragraph
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    font='RGUnicode'
    with _font_lock:
        if font not in pdfmetrics.getRegisteredFontNames():
            path=next((p for p in FONT_PATHS if Path(p).is_file()),None)
            if path is None:raise accounts.AccountError('Для русского PDF установите DejaVu Sans или Arial.',503)
            pdfmetrics.registerFont(TTFont(font,path))
    out=io.BytesIO()
    doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=42,rightMargin=42,topMargin=55,bottomMargin=50,title='RubleGuard — отчёт о проверке',author='RubleGuard')
    styles={False:ParagraphStyle('RGBody',fontName=font,fontSize=10.5,leading=15,textColor=HexColor('#233c2c'),spaceAfter=5),
            True:ParagraphStyle('RGHeading',fontName=font,fontSize=15,leading=21,textColor=HexColor('#08774B'),spaceBefore=10,spaceAfter=8)}
    story=[Paragraph(escape(clean(line)).replace('\n','<br/>'),styles[heading]) for line,heading in lines]
    def page(canvas,doc):
        canvas.setStrokeColor(HexColor('#08774B'));canvas.line(42,doc.pagesize[1]-35,doc.pagesize[0]-42,doc.pagesize[1]-35)
        canvas.setFont(font,9);canvas.drawString(42,29,'RubleGuard · Учебная модель');canvas.drawRightString(doc.pagesize[0]-42,29,str(doc.page))
    doc.build(story,onFirstPage=page,onLaterPages=page)
    return out.getvalue()

def docx_report(lines):
    from docx import Document
    from docx.shared import RGBColor
    doc=Document()
    for line,heading in lines:
        if heading:
            p=doc.add_heading(clean(line),level=1)
            for run in p.runs:run.font.color.rgb=RGBColor.from_string('08774B')
        else:doc.add_paragraph(clean(line))
    out=io.BytesIO();doc.save(out);return out.getvalue()

def generate(state,status,fmt):
    if fmt not in FORMATS:raise accounts.AccountError('Неизвестный формат.')
    ok=admitted(state,status)
    if not ok and fmt not in ('pdf','txt','md','docx'):raise accounts.AccountError('Проверенная модель пока недоступна.',409)
    lines=summary(state,status);c=state.get('candidate')
    if ok:lines += [(x,i==0) for i,x in enumerate(payment_text(c).splitlines())]
    if fmt=='pdf':return pdf_report(lines)
    if fmt=='docx':return docx_report(lines)
    if fmt in ('txt','md'):
        return ('\n\n'.join(('# ' if fmt=='md' and h else '')+str(x) for x,h in lines)+'\n').encode('utf-8')
    if fmt=='json':return (json.dumps(c,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    if fmt=='csv':
        f=io.StringIO();w=csv.writer(f);w.writerow(['kind','amount_kopecks','deadline_days'])
        w.writerow([c['kind'],c['amount'],c['deadline']]);return f.getvalue().encode('utf-8-sig')
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for ext in ('json','txt','md','csv','docx','pdf'):
            z.writestr('RubleGuard-'+('contract' if ext in ('json','csv') else 'report')+'.'+ext,generate(state,status,ext))
        z.writestr('RubleGuard-payment-terms.txt',payment_text(c).encode('utf-8'))
    return out.getvalue()

def export(uid,ident,fmt):
    state,status=load(uid,ident)
    if status in ('queued','running','interviewing'):
        raise accounts.AccountError('Агент ещё работает.',409)
    raw=generate(state,status,fmt)
    name='RubleGuard-'+('contract' if fmt in ('json','csv') else 'result')+'.'+fmt
    return raw,MIME[fmt],name
