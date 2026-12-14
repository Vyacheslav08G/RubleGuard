"""Supervise the website and independent workers with per-process backoff.
A crashing web process does not stop the task queue; a crashing worker does not stop the site.
"""
import argparse,signal,subprocess,sys,time
from pathlib import Path


def main():
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    p=argparse.ArgumentParser();p.add_argument('--workers',type=int,choices=range(1,5),default=1);args=p.parse_args()
    root=Path(__file__).resolve().parent
    slots=[dict(name='server.py',label='Website',child=None,failures=0,restart_at=0,started=0)]
    slots.extend(dict(name='worker.py',label=f'Worker {i+1}',child=None,failures=0,restart_at=0,started=0) for i in range(args.workers))
    try:
        while True:
            now=time.monotonic()
            for slot in slots:
                child=slot['child']
                if child is not None and child.poll() is not None:
                    if now-slot['started']>=60:slot['failures']=0
                    slot['failures']+=1
                    delay=min(60,2**min(slot['failures']-1,6))
                    slot['restart_at']=now+delay;slot['child']=None
                    print(f"{slot['label']} exited ({child.returncode}); restarting in {delay}s",file=sys.stderr,flush=True)
                if slot['child'] is None and now>=slot['restart_at']:
                    try:
                        child=subprocess.Popen([sys.executable,str(root/slot['name'])],cwd=root)
                        slot['child']=child;slot['started']=now
                        print(f"{slot['label']} started (pid {child.pid})",flush=True)
                    except OSError:
                        slot['failures']+=1;slot['restart_at']=now+min(60,2**min(slot['failures']-1,6))
                        print(f"{slot['label']} could not start; check environment",file=sys.stderr,flush=True)
            time.sleep(.5)
    except KeyboardInterrupt:return 0
    finally:
        children=[s['child'] for s in slots if s['child'] is not None]
        for child in children:
            if child.poll() is None:child.terminate()
        for child in children:
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait()

if __name__=='__main__':raise SystemExit(main())
