"""Bounded HTTP transport and strict request validation."""
import ipaddress, json, os, threading, time, math
from collections import OrderedDict, deque
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
from technical import accounts

def _is_trusted_proxy_peer(peer):
    try:
        addr = ipaddress.ip_address(peer)
        return addr.is_loopback or addr.is_private
    except ValueError:
        return False


def client_ip(handler):
    peer = handler.client_address[0] if getattr(handler, 'client_address', None) else ''
    raw_trust = os.getenv('RG_TRUST_PROXY')
    if raw_trust is not None and raw_trust.strip() != '':
        trust = raw_trust.strip().lower() in ('1', 'true', 'yes', 'on')
    else:
        trust = bool(os.getenv('RG_PUBLIC_ORIGIN'))
    if trust and _is_trusted_proxy_peer(peer):
        real_ip = (handler.headers.get('X-Real-IP') or '').strip()
        if real_ip:
            try:
                return str(ipaddress.ip_address(real_ip))
            except ValueError:
                pass
        xff = handler.headers.get('X-Forwarded-For') or ''
        for part in reversed(xff.split(',')):
            candidate = part.strip()
            if not candidate:
                continue
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                continue
    return peer


class RateLimit:
    def __init__(self, maximum, seconds, capacity=4096):
        self.maximum=maximum;self.seconds=seconds;self.capacity=capacity
        self.entries=OrderedDict();self.lock=threading.Lock()
    def allow(self,key):
        now=time.monotonic()
        with self.lock:
            q=self.entries.get(key)
            if q is None:
                if len(self.entries)>=self.capacity:self.entries.popitem(last=False)
                q=deque();self.entries[key]=q
            self.entries.move_to_end(key)
            while q and q[0]<=now-self.seconds:q.popleft()
            if len(q)>=self.maximum:return False
            q.append(now);return True

class LimitedHTTPServer(ThreadingHTTPServer):
    def __init__(self,*args,**kwargs):
        self.slots=threading.BoundedSemaphore(32)
        super().__init__(*args,**kwargs)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            try:
                request.settimeout(1)
                request.sendall(b'HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\nRetry-After: 2\r\n\r\n')
            except OSError:pass
            finally:self.shutdown_request(request)
            return
        try:super().process_request(request,address)
        except BaseException:self.slots.release();raise
    def process_request_thread(self,*args):
        try:super().process_request_thread(*args)
        finally:self.slots.release()

def validate_request(handler,post=False):
    h=handler.headers
    hosts=h.get_all('Host') or []
    if len(hosts)!=1:raise accounts.AccountError('Некорректный Host.',400)
    public=os.getenv('RG_PUBLIC_ORIGIN','')
    allowed={urlsplit(public).netloc.lower()} if public else {f'127.0.0.1:{handler.server.server_port}',f'localhost:{handler.server.server_port}'}
    if hosts[0].lower() not in allowed:raise accounts.AccountError('Недопустимый Host.',403)
    if post:
        origins=h.get_all('Origin') or []
        if len(origins)>1 or (origins and origins[0]!=(public or 'http://'+hosts[0])) or h.get('Sec-Fetch-Site')=='cross-site':
            raise accounts.AccountError('Недопустимый источник.',403)
        if h.get('Transfer-Encoding') or len(h.get_all('Content-Length') or [])!=1:raise accounts.AccountError('Некорректная длина запроса.',400)
        if h.get_content_type()!='application/json':raise accounts.AccountError('Ожидается JSON.',415)

def read_json(handler,maximum=100000):
    n=int(handler.headers['Content-Length'])
    if not 0<n<=maximum:raise accounts.AccountError('Некорректный размер запроса.',413 if n>maximum else 400)
    raw=handler.rfile.read(n)
    if len(raw)!=n:raise accounts.AccountError('Неполный запрос.',400)
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError('Duplicate key')
            d[k]=v
        return d
    def constant(_):raise ValueError('Non-finite number')
    data=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_constant=constant)
    if not isinstance(data,dict):raise ValueError('Expected object')
    stack=[(data,0)]
    while stack:
        value,depth=stack.pop()
        if depth>40 or (isinstance(value,float) and not math.isfinite(value)):raise ValueError('Invalid JSON')
        if isinstance(value,dict):stack.extend((v,depth+1) for v in value.values())
        elif isinstance(value,list):stack.extend((v,depth+1) for v in value)
    return data
