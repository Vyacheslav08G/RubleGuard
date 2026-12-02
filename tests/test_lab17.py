import json, os, subprocess, sys
import pytest
from technical import accounts; from technical import platform_extra; from ai_engine import orchestration; from ai_engine import knowledge; from ai_engine import labtools; from technical import reports
from technical.engine import compose

@pytest.mark.parametrize('trap',['deadlock','unauthorized','double'])
def test_mcp_agent(trap):
 r=orchestration.run({'source':'manual','kind':'delivery','amount':15000000,'deadline':7,'trap':trap})
 assert r['status']=='ready' and not r['before']['ok'] and r['after']['ok']
 assert r['transport']=='MCP stdio' and r['independent_critic']['verdict']['ok']
 assert r['candidate']['amount']==15000000 and r['candidate']['deadline']==7

def test_mcp_list():
 p=subprocess.run([sys.executable,'mcp_server.py'],input=json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/list'})+'\n',text=True,capture_output=True,check=True)
 assert {t['name'] for t in json.loads(p.stdout)['result']['tools']}=={'compose_contract','verify_contract','repair_contract','run_agent','critic','search_knowledge','compare_variants','simulate_contract'}

def test_search():
 assert knowledge.answer({'question':'смарт-контракты цифрового рубля'})['sources']
 assert not knowledge.retrieve('zzzzzzzz')

def test_five():
 r=labtools.multi({'amount':1000,'variants':[{'kind':'delivery','deadline':n,'trap':'deadlock' if n==1 else None} for n in range(1,6)]})
 assert len(r['variants'])==5 and r['shortest_verified']==2

def test_graph():
 c=compose('delivery',10000,7);c['rules'].pop();r=labtools.graph({'contract':c});assert not r['verdict']['ok'] and r['graph']['counterexamples']

def test_report():
 assert reports.pdf(compose('delivery',10000,7)).startswith(b'%PDF')
 assert reports.pdf(compose('delivery',10000,7,'deadlock')).startswith(b'%PDF')

def test_isolation(tmp_path,monkeypatch):
 monkeypatch.setattr(accounts,'DB',tmp_path/'x.sqlite');accounts.init();platform_extra.init()
 a=accounts.register({'name':'A','login':'aaa','password':'password-123'})
 b=accounts.register({'name':'B','login':'bbb','password':'password-123'})
 platform_extra.notify(a['id'],'Saved');assert len(platform_extra.notifications(a['id']))==1;assert not platform_extra.notifications(b['id'])
 platform_extra.seen(b['id']);assert platform_extra.notifications(a['id'])[0]['seen']==0
 platform_extra.seen(a['id']);assert platform_extra.notifications(a['id'])[0]['seen']==1
 with accounts.connection() as db: db.execute('UPDATE users SET is_admin=1 WHERE id=?',(a['id'],))
 assert platform_extra.admin(a)['totals']['users']==2
 with pytest.raises(accounts.AccountError):platform_extra.admin(b)
