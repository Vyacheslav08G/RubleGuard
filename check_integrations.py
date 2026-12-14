"""Explicit smoke tests. Never print keys, passwords or tokens."""
import argparse,sys,urllib.error,os
from ai_engine import ai; from technical import accounts
p=argparse.ArgumentParser();p.add_argument('--gigachat',action='store_true');p.add_argument('--database',action='store_true');p.add_argument('--agent',action='store_true');a=p.parse_args()
if not (a.gigachat or a.database or a.agent):p.error('choose --gigachat, --database or --agent')
try:
 if a.database:
  os.environ['RG_DB_POOL']='0'  # Diagnose direct connection failures, not pool timeouts.
  accounts.init()
  with accounts.connection() as db: assert db.execute('SELECT 1 AS ok').fetchone()['ok']==1
  print('SQLite (demo): OK' if accounts.DB is not None else 'PostgreSQL: OK')
 if a.gigachat:
  if not ai.configured():raise RuntimeError('GigaChat credentials not configured')
  r=ai.chat('Ответь коротко: RubleGuard API готов.');assert r['mode']=='gigachat' and r['answer'];print('GigaChat API: OK /',r['model'])
 if a.agent:
  from ai_engine import planner
  from technical.engine import compose
  terms=dict(kind='delivery',amount=150000,deadline=7)
  state=dict(terms=terms,candidate=compose(**terms),verified=None,critic=None,simulated=False,steps=[],mode='gigachat')
  action=planner.choose(state);print('GigaChat function calling: OK /',action)
except urllib.error.HTTPError as e:
 print('FAIL: HTTP',e.code,file=sys.stderr);sys.exit(1)
except Exception as e:
 print('FAIL:',type(e).__name__,file=sys.stderr)
 if a.database and isinstance(e,accounts.DB_ERRORS):
  code=getattr(e,'sqlstate',None)
  if code=='28P01':print('PostgreSQL: неверный пароль существующей базы. Не удаляйте том.',file=sys.stderr)
  elif code=='3D000':print('PostgreSQL: база не существует.',file=sys.stderr)
  else:print('PostgreSQL: проверьте адрес, порт, пароль и доступность Docker. Секреты скрыты.',file=sys.stderr)
 sys.exit(1)
