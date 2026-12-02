"""Explicit smoke tests. Never print keys, passwords or tokens."""
import argparse,sys,urllib.error
from ai_engine import ai; from technical import accounts
p=argparse.ArgumentParser();p.add_argument('--gigachat',action='store_true');p.add_argument('--database',action='store_true');p.add_argument('--agent',action='store_true');a=p.parse_args()
if not (a.gigachat or a.database or a.agent):p.error('choose --gigachat, --database or --agent')
try:
 if a.database:
  accounts.init()
  with accounts.connection() as db: assert db.execute('SELECT 1 AS ok').fetchone()['ok']==1
  print('PostgreSQL: OK')
 if a.gigachat:
  if not ai.configured():raise RuntimeError('GigaChat credentials not configured')
  r=ai.chat('Ответь коротко: RubleGuard API готов.');assert r['mode']=='gigachat' and r['answer'];print('GigaChat API: OK /',r['model'])
 if a.agent:
  from ai_engine import planner
  state=dict(terms=dict(kind='delivery',amount=150000,deadline=7),candidate=None,verified=None,critic=None,simulated=False,steps=[],mode='gigachat')
  action=planner.choose(state);print('GigaChat function calling: OK /',action)
except urllib.error.HTTPError as e:
 print('FAIL: HTTP',e.code,file=sys.stderr);sys.exit(1)
except Exception as e:
 print('FAIL:',type(e).__name__,file=sys.stderr);sys.exit(1)
