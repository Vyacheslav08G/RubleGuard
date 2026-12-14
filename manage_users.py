"""Local operator only. Assign or revoke the admin role for an existing username."""
import argparse
from technical import accounts
p=argparse.ArgumentParser();p.add_argument('action',choices=['list','grant-admin','revoke-admin']);p.add_argument('login',nargs='?');a=p.parse_args()
accounts.init()
with accounts.connection() as db:
    if a.action=='list':
        for r in db.execute('SELECT id,login,name,is_admin FROM users ORDER BY id'): print(r['id'],r['login'],r['name'],'admin' if r['is_admin'] else 'user')
    else:
        if not a.login:p.error('login required')
        login_key = a.login.lower()
        if a.action == 'grant-admin':
            row = db.execute('SELECT id,login,is_guest,password_hash FROM users WHERE login=?', (login_key,)).fetchone()
            if not row: p.error('Unknown login; register first')
            if accounts.is_guest_row(row): p.error('Cannot grant admin to a guest account')
        if not db.execute('UPDATE users SET is_admin=? WHERE login=?',(int(a.action=='grant-admin'),login_key)).rowcount: p.error('Unknown login; register first')
        print('Role updated.')
