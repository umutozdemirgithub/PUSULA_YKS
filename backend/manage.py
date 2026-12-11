"""Local operator CLI: accounts, checked backups, separate-target restore and audit."""
import argparse
import getpass
import json
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from datetime import datetime
from argon2 import PasswordHasher
from server import db as database
from server.db import connect, init_db, now, SCHEMA_VERSION


def check_copy(conn):
    if conn.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
        raise RuntimeError('SQLite bütünlük kontrolü başarısız.')
    if conn.execute('PRAGMA foreign_key_check').fetchall():
        raise RuntimeError('SQLite ilişki bütünlüğü başarısız.')
    if not 10000 <= conn.execute('PRAGMA user_version').fetchone()[0] <= SCHEMA_VERSION:
        raise RuntimeError('Desteklenmeyen veritabanı şeması.')
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='students'").fetchone():
        raise RuntimeError('Pusula veritabanı değil.')


def copy_database(source, dest):
    dest=Path(dest).resolve()
    dest.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation prevents accidental overwrite of a live DB or another backup.
    fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    try:
        target=sqlite3.connect(dest)
        try:
            source.backup(target)
            check_copy(target)
        finally:target.close()
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return dest


def main():
    parser=argparse.ArgumentParser(description='Pusula yönetimi')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('create-coach',help='İlk/ilave koç hesabını oluştur')
    sub.add_parser('has-coach',help='Koç hesabı mevcutsa çıkış kodu 0')
    backup=sub.add_parser('backup',help='Tutarlı ve doğrulanmış SQLite yedeği (şifrelenmemiş)')
    backup.add_argument('--output',default=None)
    restore=sub.add_parser('restore-check',help='Yedeği kontrol ederek yalnızca yeni bir dosyaya geri yükle')
    restore.add_argument('--input',required=True)
    restore.add_argument('--output',required=True)
    log=sub.add_parser('audit-export',help='Yerel operatöre JSONL denetim dökümü')
    log.add_argument('--output',required=True)
    sub.add_parser('maintenance',help='Süresi dolmuş oturum/davet/giriş sınırlama kayıtlarını temizle')
    encrypted=sub.add_parser('backup-encrypted',help='Kimlik doğrulamalı şifreli yedek')
    encrypted.add_argument('--directory',required=True)
    enc_restore=sub.add_parser('restore-encrypted',help='Şifreli yedeği doğrula ve yeni dosyaya çıkar')
    enc_restore.add_argument('--input',required=True)
    enc_restore.add_argument('--output',required=True)
    args=parser.parse_args()
    if args.command=='restore-encrypted':
        from server.secure_backup import restore
        if Path(args.output).resolve()==database.DB_PATH.resolve():raise SystemExit('Canlı veritabanı üzerine geri yükleme yasaktır.')
        print('Doğrulanmış geri yükleme:',restore(args.input,args.output,check_copy));return

    if args.command=='restore-check':
        src=Path(args.input).resolve()
        if not src.is_file():raise SystemExit('Yedek bulunamadı.')
        if Path(args.output).resolve()==database.DB_PATH.resolve():raise SystemExit('Canlı veritabanı üzerine geri yükleme yasaktır.')
        source=sqlite3.connect(src.as_uri()+'?mode=ro',uri=True)
        try:
            check_copy(source)
            print('Doğrulanmış geri yükleme:',copy_database(source,args.output))
        finally:source.close()
        return
    if args.command in {'backup','backup-encrypted'}:
        source=database.DB_PATH.resolve()
        if not source.is_file():
            raise SystemExit('Kaynak veritabanı bulunamadı.')
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as conn:
            if args.command=='backup-encrypted':
                from server.secure_backup import scheduled
                print('Şifreli yedek:',scheduled(conn,args.directory,check_copy))
            else:
                filename=args.output or ('pusula_yedek_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.sqlite3')
                print('Yedek:',copy_database(conn,filename))
        return
    init_db()
    if args.command=='has-coach':
        with connect() as conn:exists=conn.execute("SELECT 1 FROM users WHERE role='coach' AND active=1 LIMIT 1").fetchone()
        raise SystemExit(0 if exists else 1)
    if args.command=='create-coach':
        email=input('Koç e-posta: ').strip().lower();name=input('Koç adı ve soyadı: ').strip()
        p=getpass.getpass('Şifre (en az 12 karakter): ');q=getpass.getpass('Şifre tekrar: ')
        if '@' not in email or '.' not in email.split('@')[-1] or len(name)<2 or not 12<=len(p)<=128 or p!=q:
            raise SystemExit('E-posta, ad veya şifre geçersiz.')
        try:
            with connect(write=True) as conn:
                conn.execute('INSERT INTO users(id,email,role,name,password_hash,active,created_at) VALUES(?,?,?,?,?,1,?)',
                  (uuid.uuid4().hex,email,'coach',name,PasswordHasher(time_cost=2,memory_cost=19456,parallelism=2).hash(p),now()))
            print('Koç hesabı oluşturuldu.')
        except sqlite3.IntegrityError:raise SystemExit('E-posta zaten kayıtlı.')
    if args.command=='maintenance':
        import time
        with connect(write=True) as conn:
            counts=[conn.execute('DELETE FROM sessions WHERE expires_at<=?',(now(),)).rowcount,
                    conn.execute('DELETE FROM invitations WHERE expires_at<=?',(now(),)).rowcount,
                    conn.execute('DELETE FROM login_limits WHERE expires_at<=?',(time.time(),)).rowcount]
        print('Temizlenen oturum/davet/sınır kayıtları:',counts)
    if args.command=='audit-export':
        dest=Path(args.output).resolve();dest.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as out,connect(read=True) as conn:
            for row in conn.execute('SELECT * FROM audit ORDER BY id'):
                out.write(json.dumps(dict(row),ensure_ascii=False)+'\n')
        print('Denetim dökümü:',dest)

if __name__=='__main__':main()
