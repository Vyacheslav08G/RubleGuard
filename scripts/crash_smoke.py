"""Kill a real worker after a committed lease; recover with a second worker.
Temporary SQLite by default; no GigaChat required. No fabricated time.
"""
import json,sys,tempfile,time,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from technical import accounts; from technical import platform_extra; from ai_engine import agent_runtime as rt


def main():
    with tempfile.TemporaryDirectory() as td:
        db=Path(td)/'crash.sqlite3'; marker=Path(td)/'claimed'
        accounts.DB=db;accounts.init();platform_extra.init();rt.init()
        uid=accounts.register(dict(login='crashsmoke',password='test-password-only'))['id']
        ident=rt.create(uid,dict(kind='delivery',amount=150000,deadline=7,mode='offline',trap='deadlock'))['id']
        # Save a real completed tool step, then crash mid-next step.
        assert rt.run_once();assert len(rt.listing(uid)[0]['steps'])==1
        boot=f'from technical import accounts; from pathlib import Path; accounts.DB=Path({str(db)!r}); import worker; from ai_engine import agent_runtime as rt; '
        stalled=boot+f'\nimport time\ndef stall(*args):\n Path({str(marker)!r}).write_text("claimed")\n time.sleep(120)\n raise RuntimeError("never")\nrt.step=stall\nworker.main()'
        procs=[]
        try:
            victim=subprocess.Popen([sys.executable,'-c',stalled],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);procs.append(victim)
            end=time.monotonic()+10
            while not marker.exists() and time.monotonic()<end:time.sleep(.05)
            assert marker.exists() and rt.listing(uid)[0]['status']=='running'
            victim.kill();victim.wait();start=time.monotonic()
            replacement=subprocess.Popen([sys.executable,'-c',boot+'worker.main()'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);procs.append(replacement)
            end=start+rt.HEARTBEAT_TTL+35
            while time.monotonic()<end:
                task=rt.listing(uid)[0]
                if task['status']=='ready':break
                if task['status'] in ('failed','needs_review'):raise AssertionError(task)
                time.sleep(.2)
            else:raise AssertionError('Recovery timed out')
            elapsed=round(time.monotonic()-start,2)
            assert sum(s['tool']=='compose_contract' for s in task['steps'])==1
            assert rt.safe(task['candidate'],task['terms'])
            rt.approve(uid,ident,5);end=time.monotonic()+15
            while time.monotonic()<end:
                task=rt.listing(uid)[0]
                if task['status']=='completed':break
                time.sleep(.2)
            else:raise AssertionError('Timeout not processed')
            assert task['monitor']['balances']=={'escrow':0,'buyer':150000,'seller':0}
            assert sum('срок истёк' in n['title'] for n in platform_extra.notifications(uid))==1
            result={'database':'test-sqlite','crash':'SIGKILL during tool step','checkpoint_preserved':True,'compose_count':1,'recovered_to_ready_seconds':elapsed,'lease_max_seconds':rt.LEASE,'heartbeat_stale_seconds':rt.HEARTBEAT_TTL,'final_state':'refunded','unique_timeout_notifications':1}
            (ROOT/'artifacts').mkdir(exist_ok=True);(ROOT/'artifacts/crash-smoke.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
        finally:
            for p in procs:
                if p.poll() is None:p.terminate()
            for p in procs:
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()

if __name__=='__main__':main()
