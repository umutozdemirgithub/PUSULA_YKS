"""Shared Windows launch policy. No credentials are stored by the launcher."""
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

VERSION = '10.0.1'

def data_dir(mode):
    if mode not in {'Online', 'Offline'}:
        raise ValueError('Geçersiz çalışma modu.')
    root = os.environ.get('LOCALAPPDATA')
    if not root:
        raise RuntimeError('Windows LOCALAPPDATA bulunamadı.')
    path = Path(root) / 'PusulaYKS' / mode
    path.mkdir(parents=True, exist_ok=True)
    return path

def normalize_address(value):
    value = value.strip()
    if not value or any(c.isspace() or ord(c) < 32 for c in value) or '\\' in value:
        raise ValueError('Geçerli bir HTTPS sunucu adresi girin.')
    try:
        u = urlsplit(value)
        port = u.port
        host = u.hostname
    except ValueError as exc:
        raise ValueError('Geçersiz sunucu adresi.') from exc
    if u.scheme != 'https' or not host or u.username is not None or u.password is not None or u.path not in ('', '/') or '?' in value or '#' in value:
        raise ValueError('Sadece kök HTTPS adresi kabul edilir; kullanıcı bilgisi, sorgu ve yol yasaktır.')
    if port is not None and not 1 <= port <= 65535:
        raise ValueError('Geçersiz port.')
    try:
        host = host.encode('idna').decode('ascii').lower()
    except UnicodeError as exc:
        raise ValueError('Geçersiz alan adı.') from exc
    import ipaddress, re
    try: ipaddress.ip_address(host)
    except ValueError:
        if not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', s) for s in host.split('.')):
            raise ValueError('Geçersiz alan adı.')
    if ':' in host: host = '['+host+']'
    return urlunsplit(('https',host+(f':{port}' if port and port!=443 else ''),'','',''))

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def probe(address, opener=None):
    url = normalize_address(address)
    opener = opener or build_opener(NoRedirect())
    with opener.open(Request(url+'/api/health', headers={'Accept':'application/json'}), timeout=8) as response:
        raw = response.read(4097)
        if response.status != 200 or len(raw)>4096:
            raise ValueError('Sunucu sağlık yanıtı geçersiz.')
    body = json.loads(raw)
    if not isinstance(body, dict) or body.get('status')!='ok' or body.get('version')!=VERSION:
        raise ValueError(f'Uyumlu Pusula YKS {VERSION} sunucusu gerekli.')
    return url

def save_address(path, address):
    address = normalize_address(address)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.config-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump({'server':address},f); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return address

def load_address(path):
    try: return normalize_address(json.loads(Path(path).read_text(encoding='utf-8'))['server'])
    except (OSError, ValueError, KeyError, TypeError): return ''
