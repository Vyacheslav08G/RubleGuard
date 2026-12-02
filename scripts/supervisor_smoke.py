"""Run the actual supervisor with isolated SQLite wrappers; kill website and worker.
No external API or production DB. POSIX test (macOS/Linux).
"""
import json,os,signal,socket,subprocess,sys,tempfile,time,shutil,re
from pathlib import Path
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from technical import accounts; from technical import platform_extra; from ai_engine import agent_runtime as rt


def main():
    with tempfile.TemporaryDirectory() as td:
        temp=Path(td);db=temp/'supervisor.sqlite3';accounts.DB=db;accounts.init();platform_extra.init();rt.init()
        uid=accounts.register(dict(login='supervisortest',password='test-password-only'))['id']
        shutil.copyfile(ROOT/'run_local.py',temp/'run_local.py')
        for name in ('server','worker'):
            (temp/(name+'.py')).write_text(f'import sys,runpy; from pathlib import Path; sys.path.insert(0,{str(ROOT)!r}); from technical import accounts; accounts.DB=Path({str(db)!r}); runpy.run_path({str(ROOT/(name+".py"))!r},run_name="__main__")')
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        env=dict(os.environ,PORT=str(port),RG_BIND='127.0.0.1');env.pop('RG_PUBLIC_ORIGIN',None)
        log=temp/'supervisor.log'
        def pids(label):return [int(x) for x in re.findall(re.escape(label)+r' started \(pid (\d+)\)',log.read_text(errors='replace'))]
        def wait(predicate,seconds=25):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                try:
                    if predicate():return
                except (OSError,ValueError,KeyError):pass
                time.sleep(.15)
            raise AssertionError(log.read_text(errors='replace'))
        def healthy():
            with urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1) as r:return json.load(r)['active_workers']>=1
        with log.open('w') as stream:
            supervisor=subprocess.Popen([sys.executable,str(temp/'run_local.py'),'--workers','2'],cwd=temp,env=env,stdout=stream,stderr=stream,start_new_session=True)
            try:
                wait(lambda:len(pids('Website'))==1 and len(pids('Worker 1'))==1 and len(pids('Worker 2'))==1 and healthy())
                web=pids('Website')[0];first=pids('Worker 1')[0];second=pids('Worker 2')[0]
                os.kill(web,signal.SIGKILL);os.kill(first,signal.SIGKILL)
                ident=rt.create(uid,dict(kind='delivery',amount=10000,deadline=7,mode='offline'))['id']
                wait(lambda:len(pids('Website'))>=2 and len(pids('Worker 1'))>=2 and healthy())
                wait(lambda:rt.listing(uid)[0]['status']=='ready',40)
                assert rt.listing(uid)[0]['id']==ident and pids('Worker 2')==[second]
                result={'database':'test-sqlite','website_restarted':True,'worker_restarted':True,'other_worker_unchanged':True,'task_ready':True,'actual_os_processes':True}
                (ROOT/'artifacts').mkdir(exist_ok=True);(ROOT/'artifacts/supervisor-smoke.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
            finally:
                if supervisor.poll() is None:os.kill(supervisor.pid,signal.SIGINT)
                try:supervisor.wait(timeout=15)
                except subprocess.TimeoutExpired:os.killpg(supervisor.pid,signal.SIGKILL);supervisor.wait()

if __name__=='__main__':main()
