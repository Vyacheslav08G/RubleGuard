import io
import pytest
from pypdf import PdfReader
from technical.engine import compose
from technical.reports import pdf
from technical.document_exports import pdf_report, trace_lines
from technical.audit import audit

def read(raw):
    return '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(raw)).pages)

@pytest.mark.parametrize('kind',['delivery','service','milestone','deposit','conditional'])
def test_russian_pdf_contains_all_scenarios(kind):
    c=compose(kind,1250000,7)
    text=read(pdf(c))
    for label in ('отчёт о проверке контракта','Проверка пройдена','Успешная сделка','Просрочка','Подмена роли','Повтор выплаты','Граница срока','Спор покупателя','Срок истёк','Учебная модель'):
        assert label in text
    for token in ('Successful delivery','Deadline expiry','delivery_confirmed','service_accepted','refunded','locked','PASS'):
        assert token not in text
    assert '12 500,00' in text

def test_rejected_pdf_is_russian():
    text=read(pdf(compose('delivery',10000,7,'deadlock')))
    assert 'Контракт отклонён' in text
    assert 'не подтверждено' in text
    assert 'Сценарии виртуального исполнения' not in text

def test_agent_trace_pdf_uses_russian_names():
    text=read(pdf_report(list(trace_lines(audit(compose('conditional',10000,7))['traces']))))
    assert 'Внешнее условие подтверждено' in text
    assert 'доверенный источник' in text
    assert 'condition_confirmed' not in text
    assert 'oracle' not in text
