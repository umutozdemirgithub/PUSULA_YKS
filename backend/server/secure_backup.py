"""Authenticated encrypted SQLite backup; key must be stored separately."""
import os
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from cryptography.fernet import Fernet, InvalidToken

MAX_BYTES = 128 * 1024 * 1024

def cipher():
    key = os.environ.get('PUSULA_BACKUP_KEY')
    key_file=os.environ.get('PUSULA_BACKUP_KEY_FILE')
    if key and key_file: raise RuntimeError('Yalnızca bir yedek anahtarı kaynağı belirtin.')
    if key_file: key=Path(key_file).read_text(encoding='ascii').strip()
    if not key:
        raise RuntimeError('PUSULA_BACKUP_KEY veya PUSULA_BACKUP_KEY_FILE gerekli.')
    return Fernet(key.encode('ascii'))

def exclusive_write(path, data):
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path

def backup(source, destination, validate):
    crypt = cipher()
    target = sqlite3.connect(':memory:')
    try:
        if source.execute('PRAGMA page_count').fetchone()[0] * source.execute('PRAGMA page_size').fetchone()[0] > MAX_BYTES:
            raise RuntimeError('128 MiB yedek sınırı aşıldı; operatör yedekleme planı gerekli.')
        source.backup(target)
        validate(target)
        payload = bytearray(target.serialize())
        # SQLite WAL header is not portable in a serialized in-memory image.
        payload[18:20] = b'\x01\x01'
        if len(payload) > MAX_BYTES: raise RuntimeError('Yedek boyut sınırı aşıldı.')
        return exclusive_write(destination, crypt.encrypt(bytes(payload)))
    finally: target.close()

def restore(source, destination, validate):
    crypt = cipher(); source = Path(source)
    if source.stat().st_size > MAX_BYTES * 2: raise RuntimeError('Yedek boyut sınırı aşıldı.')
    try: payload = crypt.decrypt(source.read_bytes())
    except InvalidToken as exc: raise RuntimeError('Yedek anahtarı yanlış veya dosya değiştirilmiş.') from exc
    if len(payload) > MAX_BYTES: raise RuntimeError('Yedek boyut sınırı aşıldı.')
    conn = sqlite3.connect(':memory:')
    try:
        conn.deserialize(payload)
        validate(conn)
    finally: conn.close()
    return exclusive_write(destination, payload)

def scheduled(source, directory, validate):
    name = 'pusula_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.sqlite3.fernet'
    return backup(source, Path(directory) / name, validate)
