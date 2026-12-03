"""MCP 2025-11-25 stdio subset (initialize, ping, tools/list, tools/call)."""
import json,sys,contextlib
from ai_engine.labtools import TOOLS
from technical.engine import ClarificationRequired

def handle(req):
 m=req['method'];p=req.get('params',{}); ident=req.get('id')
 if 'id' not in req:return None
 if m=='initialize':
  ver=p.get('protocolVersion');r={'protocolVersion':ver if ver in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25') else '2025-11-25','capabilities':{'tools':{}},'serverInfo':{'name':'rubleguard','version':'18.0'}}
 elif m=='ping':r={}
 elif m=='tools/list':r={'tools':[{'name':name,'description':name.replace('_',' ')+' (sandbox only)','inputSchema':{'type':'object','properties':props,'required':required}} for name,(_,props,required) in TOOLS.items()]}
 elif m=='tools/call':
  try:
   with contextlib.redirect_stdout(sys.stderr):value=TOOLS[p['name']][0](p.get('arguments',{}))
   r={'content':[{'type':'text','text':json.dumps(value,ensure_ascii=False)}]}
  except ClarificationRequired as exc:r={'isError':True,'content':[{'type':'text','text':str(exc)}]}
  except Exception:r={'isError':True,'content':[{'type':'text','text':'Invalid tool parameters or unavailable service'}]}
 else:return {'jsonrpc':'2.0','id':ident,'error':{'code':-32601,'message':'Method not found'}}
 return {'jsonrpc':'2.0','id':ident,'result':r}
if __name__=='__main__':
 sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8')
 for line in sys.stdin:
  try:r=handle(json.loads(line));
  except Exception:r={'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid request'}}
  if r is not None:print(json.dumps(r,ensure_ascii=False),flush=True)
