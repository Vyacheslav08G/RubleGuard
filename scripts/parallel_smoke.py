"""Local concurrency smoke: three actual OS workers, six independent tasks, no browser.
Uses temporary SQLite only; PostgreSQL variants are exercised by Quality CI.
"""
import sys, time, subprocess, tempfile, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from technical import accounts; from technical import platform_extra; from ai_engine import agent_runtime as rt
from technical.engine import compose

def wait_for(uid,n,status,timeout=60):
    start=time.monotonic()
    while time.monotonic()-start<timeout:
        tasks=rt.listing(uid)
        if len(tasks)==n and all(t['status']==status for t in tasks):return tasks
        if any(t['status'] in ('failed','needs_review','cancelled') for t in tasks):raise AssertionError(tasks)
        time.sleep(.2)
    raise AssertionError('Timed out: '+str([(t['id'],t['status']) for t in rt.listing(uid)]))

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--tasks",type=int,choices=range(6,25),default=6);n=p.parse_args().tasks
    with tempfile.TemporaryDirectory() as td:
        db=Path(td)/'parallel.sqlite3';accounts.DB=db;accounts.init();platform_extra.init();rt.init()
        uid=accounts.register({'login':'paralleltest','password':'only-test-password','name':'Parallel test'})['id']
        for i,trap in enumerate(([None,'deadlock','unauthorized','double']*((n+3)//4))[:n]):
            rt.create(uid,{'kind':'delivery','amount':100000*(i+1),'deadline':7,'mode':'offline','trap':trap})
        cmd=[sys.executable,'-c',f'from technical import accounts; from pathlib import Path; accounts.DB=Path({str(db)!r}); import worker; worker.main()']
        procs=[];start=time.monotonic()
        try:
            procs=[subprocess.Popen(cmd,cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE) for _ in range(3)]
            ready=wait_for(uid,n,'ready',120)
            for t in ready:
                assert t['candidate']==compose(**t['terms']);assert t['verified'] and t['critic'] and t['simulated']
                rt.approve(uid,t['id'],5)
            done=wait_for(uid,n,'completed',60)
            assert all(t['monitor']['balances']=={'escrow':0,'buyer':t['terms']['amount'],'seller':0} for t in done)
            notices=platform_extra.notifications(uid);assert sum('срок истёк' in n['title'] for n in notices)==n
            result={'database':'test-sqlite','workers':3,'tasks_ready':n,'tasks_completed':n,'unique_timeout_notices':n,'elapsed_seconds':round(time.monotonic()-start,2)}
            (ROOT/'artifacts').mkdir(exist_ok=True)
            (ROOT/'artifacts/parallel-smoke.json').write_text(json.dumps(result,indent=2))
            print(json.dumps(result,indent=2))
        finally:
            for p in procs:
                if p.poll() is None:p.terminate()
            for p in procs:
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()

if __name__=='__main__':main()
