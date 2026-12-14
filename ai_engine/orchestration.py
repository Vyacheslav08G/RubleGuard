"""Run the bounded workflow via actual local MCP JSON-RPC transport."""
import subprocess,sys,json,time,os
from pathlib import Path

def call(name,args):
 messages=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'rubleguard-web','version':'18.0'}}},{'jsonrpc':'2.0','method':'notifications/initialized'},{'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':name,'arguments':args}}]
 p=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1] / 'mcp_server.py')],input='\n'.join(map(json.dumps,messages))+'\n',text=True,encoding="utf-8",env=dict(os.environ,PYTHONUTF8="1",PYTHONIOENCODING="utf-8"),capture_output=True,timeout=25,check=True)
 msg=None
 for line in p.stdout.splitlines():
  if not line.strip():continue
  item=json.loads(line)
  if item.get('id')==2:
   msg=item;break
 if not msg or 'error' in msg or msg.get('result',{}).get('isError'):raise ValueError('MCP tool error')
 return json.loads(msg['result']['content'][0]['text'])
def run(d):
 start=time.monotonic();r=call('run_agent',d);r['transport']='MCP stdio';r['tools_called']=['run_agent']
 if r.get('candidate'):
  r['independent_critic']=call('critic',{'contract':r['candidate'],'ai':d.get('recommend') is True});r['tools_called'].append('critic')
  if not r['independent_critic']['verdict']['ok'] or r['independent_critic']['graph']['counterexamples']:r['candidate']=None;r['status']='blocked'
 r['elapsed_seconds']=round(time.monotonic()-start,3)
 return r
