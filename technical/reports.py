"""Russian PDF audit derived only from server verification."""
from technical.audit import audit
from technical.document_exports import pdf_report, money, KINDS, PROPERTIES, trace_lines

def pdf(contract):
    result=audit(contract)
    verdict=result['verdict']
    lines=[('RubleGuard — отчёт о проверке контракта',True),
           ('Вердикт: '+('Проверка пройдена' if verdict['ok'] else 'Контракт отклонён'),True)]
    if verdict['ok']:
        lines.extend([('Условия сделки',True),
            ('Сумма: '+money(contract),False),
            ('Срок возврата: '+str(contract['deadline'])+' дней.',False),
            ('Условие выплаты: '+KINDS.get(contract['kind'],contract['kind']),False)])
    else:
        lines.append(('Контракт не допущен к исполнению. Исправьте условия и повторите проверку.',False))
        lines.extend((error,False) for error in verdict['errors'])
    lines.append(('Проверенные свойства',True))
    lines.extend((PROPERTIES.get(key,key)+': '+('выполнено' if ok else 'не подтверждено'),False)
                 for key,ok in verdict['properties'].items())
    if verdict['ok']:
        lines.append(('Сценарии виртуального исполнения',True))
        lines.extend(trace_lines(result['traces']))
        lines.append(('SHA-256 проверенной модели: '+result['fingerprint'],False))
    lines.extend([('Ограничения отчёта',True),
        ('Учебная модель. Все суммы виртуальные. Нет подключения к Банку России, юридического заключения или подтверждения соответствия нормативным требованиям.',False)])
    return pdf_report(lines)
