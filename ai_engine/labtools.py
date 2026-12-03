"""Shared bounded tools for MCP and the web laboratory."""
import json; from ai_engine import ai; from ai_engine import agent; from ai_engine import knowledge
from technical.engine import compose,verify,CLASSES,TRAPS
from ai_engine.deal_risks import require_compatible_intent
from technical.modelcheck import explore
from technical.audit import audit,repair
from ai_engine.insights import compare_scenarios

def multi(d):
 specs=d['variants']; amount=d['amount'];
 if not isinstance(specs,list) or not 2<=len(specs)<=5:raise ValueError('2–5 variants required')
 out=[]
 for i,s in enumerate(specs):
  r=compare_scenarios({'amount':amount,'a':s,'b':s})['variants'][0];out.append(dict(r,index=i+1))
 valid=[r for r in out if r['verified']]; best=min(valid,key=lambda r:r['deadline']) if valid else None
 result={'variants':out,'shortest_verified':best['index'] if best else None,'note':'Короткий срок не всегда лучше: учитывайте фактические сроки исполнения и полномочия подтверждающей стороны.'}
 if d.get('ai') is True and ai.configured():
  try:result['ai']=ai.chat(json.dumps(result,ensure_ascii=False),system='Сравни только проверенные данные. Не рекомендуй отклонённые варианты. Объясни компромиссы, не придумывай экономию или вероятность.')
  except (OSError,ValueError,KeyError,TypeError):result['ai']={'mode':'error','answer':'GigaChat недоступен'}
 return result

def critic(d):
 c=d['contract'];v=verify(c);g=explore(c);r={'verdict':v,'graph':g,'mode':'deterministic'}
 if d.get('ai') is True and ai.configured():
  try:r['criticism']=ai.chat(json.dumps(r,ensure_ascii=False),c,system='Ты независимый критик DSL, не композер. Ищи недостающие условия и возможные контрпримеры. Не разрешай платежи и не меняй условия. Отделяй гипотезы от доказанных ошибок.')
  except (OSError,ValueError,KeyError,TypeError):r['criticism']={'mode':'error','answer':'GigaChat недоступен'}
 return r

def graph(d):
 c=d['contract'];return {'contract':c,'verdict':verify(c),'graph':explore(c)}

def compose_tool(d):
    require_compatible_intent(d.get('intent', ''))
    return compose(d['kind'],d['amount'],d['deadline'],d.get('trap'))

def repair_tool(d):
    require_compatible_intent(d.get('intent', ''))
    return repair(d['contract'])

TOOLS={'compose_contract':(compose_tool,{'intent':{'type':'string','maxLength':8000},'trap':{'enum':[None,'',*TRAPS]},'kind':{'type':'string'},'amount':{'type':'integer'},'deadline':{'type':'integer'}},['kind','amount','deadline']), 'verify_contract':(graph,{'contract':{'type':'object'}},['contract']), 'repair_contract':(repair_tool,{'contract':{'type':'object'},'intent':{'type':'string','maxLength':8000}},['contract']), 'run_agent':(agent.run,{'source':{'type':'string'},'kind':{'type':'string'},'amount':{'type':'integer'},'deadline':{'type':'integer'},'trap':{'type':['string','null']},'intent':{'type':'string'},'recommend':{'type':'boolean'}},['source']), 'critic':(critic,{'contract':{'type':'object'},'ai':{'type':'boolean'}},['contract']), 'search_knowledge':(lambda d:knowledge.retrieve(d['query']),{'query':{'type':'string'}},['query']), 'compare_variants':(multi,{'amount':{'type':'integer'},'variants':{'type':'array'},'ai':{'type':'boolean'}},['amount','variants'])}

TOOLS["simulate_contract"]=(lambda d:audit(d["contract"]),{"contract":{"type":"object"}},["contract"])
