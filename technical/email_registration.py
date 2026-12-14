"""Optional verified email registration. Never store plaintext passwords or OTPs."""
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from technical import accounts, pii

TTL = 600
ATTEMPTS = 5
COOLDOWN = 60

def enabled():
    return os.getenv('RG_EMAIL_REQUIRED','0').strip().lower() not in ('0','false','no','off','')

def address(value):
    if not isinstance(value,str):
        raise accounts.AccountError('Укажите адрес электронной почты.')
    value=value.strip().lower()
    if len(value)>254 or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}",value):
        raise accounts.AccountError('Проверьте адрес электронной почты.')
    local,domain=value.rsplit('@',1)
    if len(local)>64 or local.startswith('.') or local.endswith('.') or '..' in value or any(not part or part.startswith('-') or part.endswith('-') or len(part)>63 for part in domain.split('.')):
        raise accounts.AccountError('Проверьте адрес электронной почты.')
    return value

def settings():
    secret=os.getenv('RG_EMAIL_CODE_SECRET','')
    host=os.getenv('RG_SMTP_HOST','').strip()
    user=os.getenv('RG_SMTP_USER','').strip()
    password=os.getenv('RG_SMTP_PASSWORD','')
    sender=os.getenv('RG_SMTP_FROM','').strip()
    mode=os.getenv('RG_SMTP_MODE','ssl')
    try:
        port=int(os.getenv('RG_SMTP_PORT','465'))
        sender=address(sender)
        if not host or not user or not password or len(secret)<32 or mode not in ('ssl','starttls') or not 1<=port<=65535:
            raise ValueError()
    except (ValueError,accounts.AccountError):
        raise accounts.AccountError('Подтверждение почты временно недоступно. Обратитесь к администратору.',503) from None
    return secret,host,port,mode,user,password,sender

def code_hash(secret, ident, code):
    return hmac.new(secret.encode(),(ident+':'+code).encode(),hashlib.sha256).hexdigest()

def send_code(config, recipient, code):
    _,host,port,mode,user,password,sender=config
    msg=EmailMessage()
    msg['From']=sender
    msg['To']=recipient
    msg['Subject']='RubleGuard — подтверждение регистрации'
    msg.set_content(f'Ваш код регистрации RubleGuard: {code}\nКод действует 10 минут. Никому его не сообщайте.\nЕсли вы не регистрировались, проигнорируйте письмо.')
    context=ssl.create_default_context()
    if mode=='ssl':
        with smtplib.SMTP_SSL(host,port,timeout=10,context=context) as smtp:
            smtp.login(user,password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host,port,timeout=10) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(user,password)
            smtp.send_message(msg)

def begin(data):
    config=settings()
    login,password=accounts.credentials(data)
    accounts.validate_new_login(login)
    if not isinstance(data.get('password_confirmation'),str):
        raise accounts.AccountError('Повторите пароль.')
    accounts.validate_new_password(login,password,data['password_confirmation'])
    email=address(data.get('email'))
    name=data.get('name') or login
    if not isinstance(name,str) or not 1<=len(name.strip())<=80:
        raise accounts.AccountError('Введите имя до 80 символов.')
    name, _ = pii.sanitize_text(str(name).strip())
    salt=secrets.token_hex(16)
    with accounts.hash_slot():
        hashed=accounts.password_digest(password,salt)
    ident=secrets.token_urlsafe(32)
    code=f'{secrets.randbelow(1000000):06d}'
    now=int(time.time())
    with accounts.connection() as db:
        accounts.lock(db,'registration_challenges')
        db.execute('DELETE FROM registration_challenges WHERE expires<=?',(now,))
        if db.execute('SELECT 1 FROM users WHERE login=?',(login,)).fetchone() or db.execute('SELECT 1 FROM verified_emails WHERE email=?',(email,)).fetchone():
            raise accounts.AccountError('Не удалось зарегистрировать эти данные. Попробуйте войти или изменить их.',409)
        rows=list(db.execute('SELECT created FROM registration_challenges WHERE email=? OR login=?',(email,login)))
        if len(rows)>=3 or any(row['created']>now-COOLDOWN for row in rows):
            raise accounts.AccountError('Повторите запрос позже. Код можно запросить не чаще раза в минуту.',429)
        if db.execute('SELECT count(*) AS n FROM registration_challenges').fetchone()['n']>=500:
            raise accounts.AccountError('Регистрация временно перегружена.',429)
        db.execute('INSERT INTO registration_challenges VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,login,email,name.strip(),salt,hashed,code_hash(config[0],ident,code),now,now+TTL,0))
    try:
        send_code(config,email,code)
    except (smtplib.SMTPException,OSError,ValueError):
        with accounts.connection() as db:
            db.execute('UPDATE registration_challenges SET attempts=? WHERE id=?',(ATTEMPTS,ident))
        raise accounts.AccountError('Не удалось отправить письмо. Повторите позже.',503) from None
    return {'verification_required':True,'challenge':ident,'expires_in':TTL}

def confirm(data, guest_id=None):
    secret=settings()[0]
    ident,code=data.get('challenge'),data.get('code')
    if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',ident) or not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):
        raise accounts.AccountError('Введите шестизначный код.')
    now=int(time.time())
    failure=None
    try:
        with accounts.connection() as db:
            accounts.lock(db,'registration_challenges')
            row=db.execute('SELECT * FROM registration_challenges WHERE id=?',(ident,)).fetchone()
            if not row or row['expires']<=now or row['attempts']>=ATTEMPTS:
                failure='Код истёк или исчерпаны попытки. Начните регистрацию заново.'
            elif not hmac.compare_digest(code_hash(secret,ident,code),row['code_hash']):
                db.execute('UPDATE registration_challenges SET attempts=attempts+1 WHERE id=?',(ident,))
                failure='Неверный код. Проверьте письмо.'
            else:
                user=None
                if guest_id is not None:
                    guest=db.execute('SELECT id,login,is_guest,password_hash FROM users WHERE id=?',(guest_id,)).fetchone()
                    if guest and accounts.is_guest_row(guest):
                        user=db.execute(
                            'UPDATE users SET name=?,login=?,is_guest=0,salt=?,password_hash=? WHERE id=? AND is_guest=1 RETURNING *',
                            (row['name'],row['login'],row['salt'],row['password_hash'],guest_id),
                        ).fetchone()
                if not user:
                    user=db.execute('INSERT INTO users(name,login,salt,password_hash,created_at) VALUES(?,?,?,?,?) RETURNING *',(row['name'],row['login'],row['salt'],row['password_hash'],accounts.now())).fetchone()
                db.execute('INSERT INTO verified_emails(user_id,email,verified_at) VALUES(?,?,?)',(user['id'],row['email'],accounts.now()))
                db.execute('DELETE FROM registration_challenges WHERE login=? OR email=?',(row['login'],row['email']))
                return accounts.public(user)
    except accounts.INTEGRITY_ERRORS:
        raise accounts.AccountError('Не удалось завершить регистрацию. Попробуйте войти.',409) from None
    raise accounts.AccountError(failure,400)
