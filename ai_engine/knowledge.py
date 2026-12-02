"""Small curated retrieval corpus, paraphrased from public Bank of Russia pages."""
import re, math
DOCS=[
 {'id':'cbr-faq','title':'Банк России — вопросы о цифровом рубле','url':'https://www.cbr.ru/faq/dr','text':'Цифровой рубль предназначен для платежей и переводов. Это форма национальной валюты, эмитируемая Банком России, а не инструмент накопления или кредитования.'},
 {'id':'cbr-results','title':'Банк России — итоги работы за 2025 год','url':'https://www.cbr.ru/about_br/publ/results_work/2025/razvitie-sistemy-platezhey-i-raschetov','text':'При использовании смарт-контрактов заранее определяются этапы и условия сделки. Алгоритмы контролируют исполнение и расчёты. Для платежей цифровыми рублями предусмотрен единый универсальный QR-код.'},
 {'id':'cbr-concept','title':'Банк России — концепция коммерческих смарт-контрактов','url':'https://www.cbr.ru/press/event/?id=32630','text':'В 2026 году Банк России представил концепцию платформы коммерческих смарт-контрактов для обсуждения. Концепция не означает, что все описанные возможности уже доступны.'},
 {'id':'cbr-plans','title':'Банк России — планы развития операций','url':'https://www.cbr.ru/press/event/?id=32996','text':'Банк России сообщил о планах на 2027 год по новым смарт-контрактам, где расчёты зависят от заранее определённых условий. Это планы, а не подтверждение текущей доступности.'},
]
def tokens(s):return set(re.findall(r'[а-яёa-z0-9]{3,}',s.lower()))
def retrieve(query):
 q=tokens(str(query)[:2000]); ranked=[]
 for d in DOCS:
  words=tokens(d['title']+' '+d['text']); score=sum(1 for w in q if any(w[:5]==x[:5] for x in words))
  if score:ranked.append((score,d))
 return [dict(d,score=s) for s,d in sorted(ranked,key=lambda a:-a[0])[:3]]
def answer(d):
 from ai_engine import ai; import json
 q=str(d['question'])[:2000]; hits=retrieve(q)
 result={'sources':hits,'mode':'retrieval','answer':'\n\n'.join('['+h['id']+'] '+h['text'] for h in hits) or 'В локальной базе нет подходящего материала. Уточните вопрос.'}
 if hits and d.get('ai') is True and ai.configured():
  try:
   r=ai.chat(json.dumps({'question':q,'sources':hits},ensure_ascii=False),system='Ответь только на основе предоставленных выдержек, укажи ID источников. Если сведений недостаточно, скажи об этом. Не утверждай, что планы уже реализованы.');result.update(r)
  except (OSError,ValueError,KeyError,TypeError):result['mode']='retrieval_fallback'
 return result
