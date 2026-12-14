from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json,os,signal,urllib.error,logging
from http.cookies import SimpleCookie
from ai_engine import agent_runtime; from ai_engine import interview; from ai_engine import proactive
from technical import accounts, pii, speech_input; from ai_engine import agent; from ai_engine import orchestration; from technical import platform_extra; from ai_engine import knowledge; from ai_engine import labtools; from technical import reports
import subprocess, threading, socket
from technical.engine import compose,verify,critique,benchmark,simulate
from technical.audit import audit,repair
from ai_engine import ai as ai_mod
from ai_engine.consensus import IncompleteReview, QUESTIONS as CONSENSUS_QUESTIONS
from ai_engine.deal_risks import assess_risk, QUESTIONS
from technical.modelcheck import explore
from ai_engine.experiment import compare, parse
from technical.http_hardening import validate_request, read_json, LimitedHTTPServer, RateLimit, client_ip
from ai_engine.insights import compare_scenarios
ROOT=Path(__file__).resolve().parent
login_limit=RateLimit(40,60)
guest_limit=RateLimit(20,300)
api_limit=RateLimit(30,60)
event_limit=RateLimit(40,60)
agreement_limit=RateLimit(90,60)
class Handler(BaseHTTPRequestHandler):
    timeout=15
    def log_message(self,format,*args):
        # Do not log query strings (which may contain private data).
        super().log_message('%s %s',self.command,urlsplit(self.path).path)

    def setup(self):
        self.request.settimeout(15)
        super().setup()
    def end_headers(self):
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        microphone='(self)' if self.command=='GET' and urlsplit(self.path).path in ('/','/index.html','/studio','/studio/','/studio.html') else '()'
        self.send_header('Permissions-Policy','camera=(), geolocation=(), microphone='+microphone)
        if os.getenv('RG_PUBLIC_ORIGIN','').startswith('https://'):
            self.send_header('Strict-Transport-Security','max-age=31536000')
        super().end_headers()
    def send_json(self,d,status=200,cookie=None):
        raw=json.dumps(d,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers();self.wfile.write(raw)
    def token(self):
        try:
            cookies=SimpleCookie(self.headers.get('Cookie','')); return cookies['rg_session'].value if 'rg_session' in cookies else ''
        except Exception: return ''
    def user(self):
        u=accounts.who(self.token())
        if not u: raise accounts.AccountError('Войдите в аккаунт.',401)
        return u
    def api_key(self, u):
        return f"guest:{client_ip(self)}" if u.get('guest') else u['id']
    def account_cookie(self,token='',age=0):
        return f'rg_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}' + ('; Secure' if os.getenv('RG_PUBLIC_ORIGIN','').startswith('https://') else '')
    def do_GET(self):
        try:
            validate_request(self)
            self.get_route()
        except accounts.AccountError as e:self.send_json({'error':str(e)},e.status)
        except accounts.DB_ERRORS: self.send_json({'error':'База данных временно недоступна.'},503)
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception:
            logging.exception('GET failed');self.send_json({'error':'Внутренняя ошибка сервера.'},500)
    def get_route(self):
        path = urlsplit(self.path).path
        if path in ('/api/account/notifications','/api/account/admin'):
            try:
                u=self.user();return self.send_json({'notifications':platform_extra.notifications(u['id'])} if path.endswith('notifications') else platform_extra.admin(u))
            except accounts.AccountError as e:return self.send_json({'error':str(e)},e.status)
        if path=='/api/account/watch':return self.send_json(proactive.status(self.user()['id']))
        if path=='/api/account/agent-tasks/summary':
            from urllib.parse import parse_qs
            from technical import document_exports
            u=self.user()
            if not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
            state,status=document_exports.load(u['id'],parse_qs(urlsplit(self.path).query).get('id',[''])[0])
            return self.send_json({'lines':[{'text':text,'heading':heading} for text,heading in document_exports.summary(state,status)]})
        if path=='/api/account/agent-tasks/export':
            from urllib.parse import parse_qs
            from technical import document_exports
            u=self.user()
            if not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
            query=parse_qs(urlsplit(self.path).query)
            raw,mime,name=document_exports.export(u['id'],query.get('id',[''])[0],query.get('format',[''])[0])
            self.send_response(200);self.send_header('Content-Type',mime)
            self.send_header('Content-Disposition','attachment; filename="'+name+'"')
            self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(raw);return
        if path=='/api/account/agent-tasks/archive':
            from urllib.parse import parse_qs
            try: offset=int(parse_qs(urlsplit(self.path).query).get('offset',['0'])[0])
            except ValueError:raise accounts.AccountError('Некорректная страница')
            return self.send_json({'tasks':agent_runtime.listing(self.user()['id'],True,offset)})
        if path=='/api/account/agent-tasks':
            try:return self.send_json({'tasks':agent_runtime.listing(self.user()['id'])})
            except accounts.AccountError as e:return self.send_json({'error':str(e)},e.status)
        if path=='/api/account/me':
            from technical import email_registration
            return self.send_json({'user':accounts.who(self.token()),'email_required':email_registration.enabled()})
        if path=='/api/account/deals':
            try:return self.send_json({'deals':accounts.list_deals(self.user()['id'])})
            except accounts.AccountError as e:return self.send_json({'error':str(e)},e.status)
        if path=='/api/health':
            health=agent_runtime.health();return self.send_json(health,200 if health['worker']=='active' else 503)
        if path=='/api/status':return self.send_json({'version':'28.0','auth_mode':'password','database':'postgresql' if accounts.DB is None else ('demo-sqlite' if os.getenv('RG_DEMO_DB') else 'test-sqlite'),'configured':ai_mod.configured(),'speech_configured':speech_input.available(),'model':os.getenv('GIGACHAT_MODEL','GigaChat-3-Lightning'),'environment':'public' if os.getenv('RG_PUBLIC_ORIGIN') else 'local','bank_integration':False})
        files={'/theme.js':'theme.js','/tokens.css':'tokens.css','/sber-lab.css':'sber-lab.css','/voice-capture.js':'voice-capture.js','/example-contract.csv':'example-contract.csv','/experience.css':'experience.css','/site.js':'site.js','/site.css':'site.css','/autonomous.js':'autonomous.js','/autonomous.css':'autonomous.css','/lab17.js':'lab17.js','/lab17.css':'lab17.css','/agent.js':'agent.js','/agent.css':'agent.css','/account.js':'account.js','/account.css':'account.css','/i18n.js':'i18n.js','/insights.js':'insights.js','/insights.css':'insights.css','/edition.css':'edition.css','/edition.js':'edition.js','/polish.css':'polish.css','/polish.js':'polish.js','/mint.css':'mint.css','/mint.js':'mint.js','/navigation.css':'navigation.css','/navigation.js':'navigation.js','/shared.css':'shared.css','/shared.js':'shared.js','/analytics.js':'analytics.js','/':'index.html','/index.html':'index.html','/studio':'index.html','/studio/':'index.html','/studio.html':'index.html','/advanced':'studio.html','/advanced/':'studio.html','/studio.css':'studio.css','/studio-core.js':'studio-core.js','/studio.js':'studio.js','/app.js':'app.js'}
        for image in ('contract-sculpture', 'tool-interview', 'tool-contract', 'tool-simulation'):
            files[f'/{image}.webp'] = f'{image}.webp'
        for font in (
            'golos-text-cyrillic', 'golos-text-cyrillic-ext', 'golos-text-latin', 'golos-text-latin-ext',
            'jetbrains-mono-cyrillic', 'jetbrains-mono-cyrillic-ext', 'jetbrains-mono-latin', 'jetbrains-mono-latin-ext',
        ):
            files[f'/fonts/{font}.woff2'] = f'fonts/{font}.woff2'
        if path not in files:return self.send_json({'error':'Not found'},404)
        f=ROOT/'frontend'/files[path]; raw=f.read_bytes();self.send_response(200);self.send_header('Content-Type',{'html':'text/html','js':'application/javascript','css':'text/css','webmanifest':'application/manifest+json','svg':'image/svg+xml','png':'image/png','webp':'image/webp','csv':'text/csv','woff2':'font/woff2'}[f.suffix[1:]] + ('' if f.suffix in {'.png','.webp','.woff2'} else '; charset=utf-8'));self.send_header('Content-Length',str(len(raw)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','public, max-age=31536000, immutable' if (f.suffix=='.woff2' or path.startswith('/media/')) else 'no-store, max-age=0');self.send_header('Pragma','no-cache');self.end_headers();self.wfile.write(raw)
    def do_POST(self):
        try:
            validate_request(self,post=True)
            p=urlsplit(self.path).path
            d=read_json(self,maximum=2600000 if p=='/api/account/speech' else 750000 if p=='/api/account/agent-tasks/document' else 100000)
            ip=client_ip(self)
            if p in ('/api/agreement/view','/api/agreement/decision','/api/agreement/shipped'):
                from technical import agreements
                if not agreement_limit.allow(ip):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                visitor=accounts.who(self.token())
                return self.send_json(agreements.seller_access(d.get('id'),d.get('token'),p.rsplit('/',1)[1],
                                                               visitor['id'] if visitor else None,d.get('accept')))
            if p=='/api/sandbox/event':
                if not event_limit.allow(ip):raise accounts.AccountError('Слишком много событий.',429)
                key=self.headers.get('Authorization','')
                if not key.startswith('Bearer '):raise accounts.AccountError('Ключ источника обязателен.',403)
                return self.send_json(agent_runtime.enqueue_event(None,d.get('id'),d.get('event_id'),key[7:]))
            if p.startswith('/api/account/'):
                if p=='/api/account/guest':
                    if not guest_limit.allow(ip) or not login_limit.allow(ip):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                    current=accounts.who(self.token())
                    if current and current.get('guest'):
                        raise accounts.AccountError('В этом браузере уже открыта гостевая сессия. Откройте ссылку в приватном окне или выйдите из текущей сессии, чтобы не потерять доступ к своим сделкам.',409)
                    u=accounts.create_guest()
                    accounts.revoke(self.token());token=accounts.new_session(u['id'])
                    return self.send_json({'user':u,'guest':True},201,self.account_cookie(token,accounts.TTL))
                if p in ('/api/account/register','/api/account/login','/api/account/register/confirm'):
                    if not login_limit.allow(ip):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                    from technical import email_registration
                    if p=='/api/account/register' and email_registration.enabled():
                        return self.send_json(email_registration.begin(d),202)
                    current=accounts.who(self.token())
                    guest_id=current['id'] if current and current.get('guest') else None
                    if p=='/api/account/register/confirm':
                        if not email_registration.enabled():raise accounts.AccountError('Подтверждение почты отключено.',404)
                        u=email_registration.confirm(d, guest_id=guest_id)
                    else:
                        purpose=p.rsplit('/',1)[1]
                        u=accounts.authenticate(purpose,d,client_ip=ip,guest_id=guest_id if purpose=='register' else None)
                    accounts.revoke(self.token());token=accounts.new_session(u['id'])
                    return self.send_json({'user':u},200 if p.endswith('/login') else 201,self.account_cookie(token,accounts.TTL))
                if p=='/api/account/confirm':return self.send_json({'error':'Подтверждение по коду отключено.'},404)
                if p=='/api/account/logout':
                    accounts.revoke(self.token());return self.send_json({'ok':True},cookie=self.account_cookie())
                u=self.user()
                if d.get('owner_id') is not None and d.get('owner_id')!=u['id']:raise accounts.AccountError('Аккаунт изменился. Обновите страницу.',409)
                if p=='/api/account/speech':
                    from technical import speech_input
                    if not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                    return self.send_json(speech_input.transcribe(d))
                if p=='/api/account/watch/settings':return self.send_json(proactive.settings(u['id'],d.get('enabled'),d.get('mode','offline')))
                if p=='/api/account/watch/import':return self.send_json({'deal':proactive.import_draft(u['id'],d)},201)
                if p=='/api/account/agent-tasks/source-key':return self.send_json(agent_runtime.issue_source_key(u['id'],d.get('id')))
                if p=='/api/account/interview/start':return self.send_json(interview.create(u['id'],d.get('mode'),bilateral=d.get('bilateral',False)),201)
                if p=='/api/account/interview/message' and not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                if p=='/api/account/interview/message':return self.send_json(interview.update(u['id'],d['id'],d['revision'],d.get('message'),d.get('terms'),d.get('replace_conditions',False),d.get('auto_prepare',False)))
                if p=='/api/account/interview/confirm':return self.send_json(interview.confirm(u['id'],d['id'],d['revision'],d.get('trap')))
                if p=='/api/account/agent-tasks/archive':return self.send_json(agent_runtime.archive(u['id'],d.get('id')))
                if p in ('/api/account/agent-tasks/document','/api/account/agent-tasks/watch','/api/account/agent-tasks/question') and not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                if p=='/api/account/agent-tasks/question':
                    from technical import agent_answers
                    return self.send_json(agent_answers.answer(u['id'],d.get('id'),d.get('question')))
                if p=='/api/account/agent-tasks/document':
                    from ai_engine import document_input
                    return self.send_json(document_input.submit(u['id'],d),201)
                if p=='/api/account/agent-tasks/watch':
                    from ai_engine import document_input
                    return self.send_json(document_input.watch(u['id'],d.get('id')))
                if p=='/api/account/agent-tasks/create':return self.send_json(agent_runtime.create(u['id'],d),201)
                if p=='/api/account/agent-tasks/dispute':return self.send_json(agent_runtime.open_dispute(u['id'],d['id']))
                if p=='/api/account/agent-tasks/enqueue-event':return self.send_json(agent_runtime.enqueue_event(u['id'],d['id'],d['event_id']))
                if p=='/api/account/agent-tasks/invite':
                    from technical import agreements
                    if not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                    return self.send_json(agreements.invite(u['id'],d.get('id'),demo_seconds=d.get('demo_seconds')))
                if p=='/api/account/agent-tasks/delivery-code':
                    from technical import agreements
                    if not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                    return self.send_json(agreements.delivery_code(u['id'],d.get('id')))
                if p in ('/api/account/agent-tasks/arbiter-view','/api/account/agent-tasks/arbiter-refund','/api/account/agent-tasks/arbiter-release'):
                    from technical import agreements
                    if not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                    return self.send_json(agreements.arbitration(u['id'],d.get('id'),refund=p.endswith('/arbiter-refund'),release=p.endswith('/arbiter-release')))
                if p=='/api/account/agent-tasks/confirm-event':return self.send_json(agent_runtime.confirm_event(u['id'],d['id'],d.get('code')))
                if p=='/api/account/agent-tasks/cancel':return self.send_json(agent_runtime.cancel(u['id'],d['id']))
                if p=='/api/account/agent-tasks/retry-monitor':return self.send_json(agent_runtime.retry_monitor(u['id'],d['id']))
                if p=='/api/account/agent-tasks/approve':return self.send_json(agent_runtime.approve(u['id'],d['id'],d['seconds']))
                if p=='/api/account/notifications/seen':platform_extra.seen(u['id']);return self.send_json({'ok':True})
                if p=='/api/account/deals/save':
                    deal=accounts.put_deal(u['id'],d['deal'],notify=True);return self.send_json({'deal':deal})
                if p=='/api/account/deals/delete':return self.send_json({'deleted':accounts.delete_deal(u['id'],d['id'])})
                return self.send_json({'error':'Unknown route'},404)
            if os.getenv('RG_PUBLIC_ORIGIN'):
                u=self.user()
                if not api_limit.allow(self.api_key(u)):raise accounts.AccountError('Слишком много запросов. Повторите позже.',429)
                if self.headers.get('Origin') and self.headers.get('Origin')!=os.environ['RG_PUBLIC_ORIGIN']:raise accounts.AccountError('Недопустимый источник.',403)
            if p=='/api/agent':
                r=orchestration.run(d);u=accounts.who(self.token())
                if u:platform_extra.notify(u['id'],'Агент завершил проверку: '+r['status'])
            elif p=='/api/lab/graph':r=labtools.graph(d)
            elif p=='/api/lab/compare':r=labtools.multi(d)
            elif p=='/api/lab/knowledge':r=knowledge.answer(d)
            elif p=='/api/lab/critic':r=labtools.critic(d)
            elif p=='/api/lab/pdf':
                try:raw=reports.pdf(d['contract'])
                except ImportError:return self.send_json({'error':'Установите reportlab: pip install -r requirements.txt'},503)
                self.send_response(200);self.send_header('Content-Type','application/pdf');self.send_header('Content-Disposition','attachment; filename=RubleGuard-audit.pdf');self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            elif p=='/api/compose':
                intent = d.get('intent', '')
                if not isinstance(intent, str) or len(intent) > 8000:
                    raise accounts.AccountError('Введите описание до 8000 символов.')
                clean_intent, _ = pii.sanitize_text(intent)
                from ai_engine.consensus import text_guard
                from ai_engine import nl_parser
                risk = assess_risk(clean_intent) or text_guard(clean_intent)
                if risk:
                    raise accounts.AccountError(QUESTIONS[risk] if risk in QUESTIONS else 'Опасные условия сделки.', 422)
                error = nl_parser.compose_intent_error(clean_intent, d['kind'], d['amount'], d['deadline'])
                if error:
                    raise accounts.AccountError(error, 422)
                r=compose(d['kind'],d['amount'],d['deadline'],d.get('trap'))
            elif p=='/api/verify':r=critique(d['contract'])
            elif p=='/api/audit':r=audit(d['contract'])
            elif p=='/api/repair':r=repair(d['contract'])
            elif p=='/api/chat':
                clean_msg, _ = pii.sanitize_text(str(d['message'])[:8000])
                clean_hist, _ = pii.sanitize_payload(d.get('history'))
                r=ai_mod.chat(clean_msg,d.get('contract'),history=clean_hist,system=('You advise on sandbox DSL contracts. Answer in English. Never claim real payments or ask for secrets. The deterministic verifier has priority.' if d.get('language')=='en' else None))
            elif p=='/api/generate':
                if not ai_mod.configured():return self.send_json({'error':'Подключите GigaChat на сервере или используйте «Разобрать без AI».'},400)
                clean_intent, _ = pii.sanitize_text(str(d['intent'])[:8000])
                try:
                    r=ai_mod.generate(clean_intent)
                except IncompleteReview as exc:
                    q=CONSENSUS_QUESTIONS.get(exc.reason) or 'Проверка условий прервалась. Уточните условия сделки вручную.'
                    r = {'questions': [q], 'mode': 'offline', 'provider_unavailable': True, 'reason': exc.reason}
                except (urllib.error.URLError, TimeoutError, OSError, socket.timeout):
                    from ai_engine.local_interview import interpret
                    _, parsed_terms, qs = interpret(clean_intent, None)
                    r = {'proposal': parsed_terms, 'mode': 'offline', 'provider_unavailable': True} if parsed_terms else {'questions': qs, 'mode': 'offline', 'provider_unavailable': True}
            elif p=='/api/simulate':r=simulate(d['contract'],d['events'])
            elif p=='/api/modelcheck':r=explore(d['contract'])
            elif p=='/api/experiment':r=compare(d['contract'])
            elif p=='/api/benchmark':r=benchmark()
            elif p=='/api/compare-scenarios':r=compare_scenarios(d)
            else:return self.send_json({'error':'Unknown route'},404)
            self.send_json(r)
        except (BrokenPipeError,ConnectionResetError):pass
        except socket.timeout:self.send_json({'error':'Превышено время ожидания.'},408)
        except accounts.AccountError as e:self.send_json({'error':str(e)},e.status)
        except accounts.DB_ERRORS:self.send_json({'error':'База данных недоступна.'},503)
        except (urllib.error.URLError,TimeoutError,OSError,subprocess.SubprocessError):self.send_json({'error':'GigaChat сейчас недоступен. Выберите локальный разбор и проверьте условия сделки.'},502)
        except (ValueError,KeyError,TypeError,AttributeError,IndexError,RecursionError):self.send_json({'error':'Некорректные данные или формат ответа. Проверьте параметры.'},400)
        except Exception:
            logging.exception('POST failed');self.send_json({'error':'Внутренняя ошибка сервера.'},500)
if __name__=='__main__':
    import secrets
    logging.basicConfig(level=logging.INFO)
    accounts.init();platform_extra.init();agent_runtime.init();port=int(os.getenv('PORT','8250'));host=os.getenv('RG_BIND','127.0.0.1')
    if os.getenv('RG_PUBLIC_ORIGIN') and not os.environ['RG_PUBLIC_ORIGIN'].startswith('https://'):raise SystemExit('Public mode requires HTTPS origin')
    if host!='127.0.0.1' and not os.getenv('RG_PUBLIC_ORIGIN'):raise SystemExit('Set RG_PUBLIC_ORIGIN for non-loopback binding')
    demo_stop=threading.Event(); demo_worker_id=None
    if accounts.DB is not None and os.getenv('RG_DEMO_DB') and os.getenv('RG_NO_DEMO_WORKER')!='1':
        demo_worker_id='demo-'+secrets.token_hex(8)
        agent_runtime.heartbeat(demo_worker_id)
        def _demo_worker():
            last_pulse=time_mod.monotonic()
            last_scan=0.0
            while not demo_stop.is_set():
                try:
                    now=time_mod.monotonic()
                    if now-last_pulse>=4:
                        agent_runtime.heartbeat(demo_worker_id); last_pulse=now
                    if now-last_scan>=2:
                        proactive.scan_once(); last_scan=now
                    worked=agent_runtime.run_once(worker_id=demo_worker_id)
                except accounts.DB_ERRORS:
                    logging.warning('Demo worker database temporarily unavailable'); worked=False
                except Exception:
                    logging.exception('Demo worker step failed'); worked=False
                if not worked:demo_stop.wait(0.5)
        import time as time_mod
        threading.Thread(target=_demo_worker,daemon=True).start()
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    print(f'RubleGuard 28.0 | {ROOT} | http://{host}:{port}',flush=True)
    httpd=LimitedHTTPServer((host,port),Handler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        demo_stop.set()
        if demo_worker_id:
            try:
                with accounts.connection() as db:db.execute('DELETE FROM worker_heartbeat WHERE id=?',(demo_worker_id,))
            except accounts.DB_ERRORS:pass
