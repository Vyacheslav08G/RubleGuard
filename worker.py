"""Independent heartbeat + fenced durable task processing, no browser needed."""
import argparse,time,logging,secrets,signal,threading
from technical import accounts; from technical import platform_extra; from ai_engine import agent_runtime; from ai_engine import proactive


def main():
    logging.basicConfig(level=logging.INFO)
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    p=argparse.ArgumentParser();p.add_argument('--once',action='store_true');args=p.parse_args()
    accounts.init();platform_extra.init();agent_runtime.init()
    worker_id=secrets.token_hex(16); stop=threading.Event()
    agent_runtime.heartbeat(worker_id)
    def pulse():
        while not stop.wait(4):
            try:agent_runtime.heartbeat(worker_id)
            except accounts.DB_ERRORS:logging.warning('Heartbeat database temporarily unavailable')
    heartbeat=threading.Thread(target=pulse,daemon=True);heartbeat.start()
    print('RubleGuard worker: waiting for tasks',flush=True)
    last_scan=0
    try:
        while True:
            try:
                if time.monotonic()-last_scan>=1 or last_scan==0:
                    proactive.scan_once();last_scan=time.monotonic()
                worked=agent_runtime.run_once(worker_id=worker_id)
            except accounts.DB_ERRORS:
                logging.error('Database temporarily unavailable');worked=False
                if args.once:raise
            except Exception:
                logging.exception('Worker iteration failed');worked=False
                if args.once:raise
            if args.once:return
            if not worked:time.sleep(1)
    finally:
        stop.set();heartbeat.join(timeout=2)
        try:
            with accounts.connection() as db:db.execute('DELETE FROM worker_heartbeat WHERE id=?',(worker_id,))
        except accounts.DB_ERRORS:pass

if __name__=='__main__':main()
