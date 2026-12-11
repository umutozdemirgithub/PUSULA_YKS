"""Local-only bootstrap. Account creation uses the existing schema and Argon2."""
import os
import uuid
from pathlib import Path
from contextlib import closing

def configure(root):
    root=Path(root)
    root.mkdir(parents=True, exist_ok=True)
    # Set before importing server.db or server.app.
    os.environ['PUSULA_DB_PATH']=str(root/'pusula.sqlite3')
    os.environ['PUSULA_ENV']='development'
    os.environ['PUSULA_COOKIE_SECURE']='0'
    os.environ.pop('PUSULA_ALLOWED_HOSTS',None)
    # Offline build never sends remote provider events.
    for key in list(os.environ):
        if key.startswith(('PUSULA_FCM_', 'PUSULA_VAPID_', 'PUSULA_WEB_PUSH_')):
            os.environ.pop(key,None)
    return root/'pusula.sqlite3'

def needs_coach():
    from server.db import connect,init_db
    init_db()
    with connect(read=True) as db:
        return db.execute("SELECT 1 FROM users WHERE role='coach' AND active=1 LIMIT 1").fetchone() is None

def create_first_coach(email,name,password,confirm):
    from server.db import connect,now
    from argon2 import PasswordHasher
    email=email.strip().lower();name=name.strip()
    if '@' not in email or '.' not in email.split('@')[-1] or len(email)>254 or not 2<=len(name)<=128 or not 12<=len(password)<=128 or password!=confirm:
        raise ValueError('Ad, e-posta veya şifre geçersiz. En az 12 karakter ve aynı şifre gerekli.')
    with connect(write=True) as db:
        if db.execute("SELECT 1 FROM users WHERE role='coach' AND active=1 LIMIT 1").fetchone():
            raise RuntimeError('İlk koç hesabı zaten mevcut.')
        db.execute('INSERT INTO users(id,email,role,name,password_hash,active,created_at) VALUES(?,?,?,?,?,1,?)',
            (uuid.uuid4().hex,email,'coach',name,PasswordHasher(time_cost=2,memory_cost=19456,parallelism=2).hash(password),now()))

def backup(destination):
    from server.db import DB_PATH
    from manage import copy_database
    import sqlite3
    if Path(destination).resolve()==DB_PATH.resolve():
        raise ValueError('Canlı veritabanı üzerine yazılamaz.')
    with closing(sqlite3.connect(DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)) as source:
        return copy_database(source,destination)
