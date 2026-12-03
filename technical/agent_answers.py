"""Read-only follow-up answers based on stored, verified contract evidence."""
import re
from technical import accounts,document_exports as reports
from technical.audit import audit

def answer(uid,ident,question):
    if not isinstance(question,str) or not 1<=len(question.strip())<=500:
        raise accounts.AccountError('Введите вопрос до 500 символов.')
    state,status=reports.load(uid,ident)
    q=' '.join(question.casefold().replace('ё','е').split())
    if not reports.admitted(state,status):
        return {'answer':'Контракт ещё не допущен. Уточните спорные условия или дождитесь проверки. Я не могу подтвердить безопасность неготовой модели.','read_only':True}
    c=state['candidate']; result=audit(c);traces=result['traces']
    answers=[]
    if re.search(r'двойн|дважды|повтор|два раза',q):
        t=traces[3];b=t['steps']
        answers.append('Повторная выплата: '+('заблокирована. Баланс после первого и второго события одинаков.' if b[0]['balances']==b[1]['balances'] else 'требует ручной проверки.'))
    if re.search(r'просроч|возврат|не достав|не получ|не выполн|не прин|истеч|не подтверд',q):
        t=traces[1];b=t['steps'][-1]['balances']
        answers.append(f"Просрочка: на {c['deadline']}-й день итоговое состояние — {reports.FINAL.get(t['final'],t['final'])}. Покупателю: {reports.money({'amount':b['buyer']})}, резерв: {reports.money({'amount':b['escrow']})}.")
    if re.search(r'подмен|полномоч|продавец сам|неверн.*рол',q):
        t=traces[2];step=t['steps'][0]
        answers.append('Подмена полномочий: '+('событие продавца не привело к выплате; средства остались в резерве.' if step['from']==step['to']=='locked' else 'проверка требует внимания.'))
    if re.search(r'спор|конфликт',q):
        answers.append('Спор: итог теста — '+reports.FINAL.get(traces[5]['final'],traces[5]['final'])+'. При открытом споре проверяется блокировка выплаты и возврат по сроку.')
    if re.search(r'сумм|сколько|срок|услови|параметр',q):
        answers.append(f"Параметры модели: {reports.money(c)}, {c['deadline']} дней. Выплата: {reports.KINDS[c['kind']]}.")
    if re.search(r'ошиб|исправ|аудит|почему',q):
        original=(state.get('document') or {}).get('original')
        if original:
            from technical.engine import verify
            errors=verify(original)['errors']
            answers.append('Исходные ошибки: '+('; '.join(errors) if errors else 'формальных ошибок не найдено')+'.')
            if original!=c:answers.append('Исправлена структура правил, тип, сумма и срок сохранены.')
        else:answers.append('Исходный DSL для сравнения не предоставлен. Проверена построенная модель, не весь юридический договор.')
    if re.search(r'следи|монитор|наблюд',q):
        answers.append('Можно отдельно разрешить фоновый аудит сохранённых сделок. Виртуальная выплата не начнётся автоматически.')
    if not answers:
        answers=['Я могу ответить по проверенным параметрам, просрочке, повторной выплате, спору, полномочиям и исправлениям. Этот режим не выполняет произвольные команды и не меняет контракт.']
    return {'answer':'\n\n'.join(answers)+'\n\nОтвет основан на учебной симуляции. Контракт и платежи не изменены.','read_only':True}
