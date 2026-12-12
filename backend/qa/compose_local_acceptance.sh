#!/usr/bin/env bash
# Local, synthetic production-mode test. Uses a dedicated Compose project.
set -euo pipefail
backend=$(cd "$(dirname "$0")/.." && pwd)
candidate_mode=${PUSULA_QA_JOSE_CANDIDATE:-0}
case "$candidate_mode" in 0|1) ;; *) echo 'Invalid candidate mode' >&2; exit 1 ;; esac
candidate_image=pusula-caddy:rc21-locked-runtime
candidate_sha=a480f722a09eede7c5d1800b783318f6ba3185f1f87ef79e2583c72b0ba4d15c
candidate_override=''
if [ "$candidate_mode" = 1 ]; then
  candidate_id=$(docker image inspect "$candidate_image" --format '{{.Id}}')
  test -n "$candidate_id"
  candidate_override=$(printf '    image: %s\n    build: !reset null\n    pull_policy: never' "$candidate_image")
fi
scratch=$(mktemp -d "${TMPDIR:-/tmp}/pusula-compose-qa.XXXXXX")
project="pusula-qa-$(basename "$scratch" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9')"
export PUSULA_DOMAIN=pusula.qa.test
export PUSULA_BACKUP_KEY_PATH="$scratch/qa.key"
if command -v docker-compose >/dev/null 2>&1; then compose=(docker-compose); else compose=(docker compose); fi
compose+=(--project-name "$project" --project-directory "$backend"
  -f "$backend/compose.tls.yaml" -f "$backend/compose.backup.yaml" -f "$scratch/override.yaml")

cleanup() {
  if [ "$?" -ne 0 ]; then "${compose[@]}" logs --tail 25 >&2 || true; fi
  "${compose[@]}" down --volumes --remove-orphans >/dev/null 2>&1 || true
  rm -f "$scratch/qa.key" "$scratch/Caddyfile" "$scratch/override.yaml" "$scratch/root.crt"
  rmdir "$scratch" 2>/dev/null || true
}
trap cleanup EXIT

python_cmd=python3
command -v "$python_cmd" >/dev/null 2>&1 || python_cmd=python
(umask 077; "$python_cmd" -c 'import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())' > "$PUSULA_BACKUP_KEY_PATH")
if [ "$(id -u)" -eq 0 ]; then
  chown 10001:10001 "$PUSULA_BACKUP_KEY_PATH"
else
  # This file has a short-lived test key and is inside the private QA directory.
  chmod 0444 "$PUSULA_BACKUP_KEY_PATH"
fi
sed '/encode zstd gzip/i\    tls internal' "$backend/Caddyfile" > "$scratch/Caddyfile"
cat > "$scratch/override.yaml" <<EOF
services:
  proxy:
$candidate_override
    ports: !reset []
    volumes:
      - $scratch/Caddyfile:/etc/caddy/Caddyfile:ro
    networks:
      private:
        aliases: [pusula.qa.test]
EOF

"${compose[@]}" config --quiet
if [ "$candidate_mode" = 1 ]; then
  "${compose[@]}" config --format json | "$python_cmd" -c 'import json,sys; p=json.load(sys.stdin)["services"]["proxy"]; assert p["image"]=="pusula-caddy:rc21-locked-runtime" and not p.get("build") and p["pull_policy"]=="never",p'
fi
"${compose[@]}" up -d --build --wait --wait-timeout 120
proxy=$("${compose[@]}" ps -q proxy)
if [ "$candidate_mode" = 1 ]; then
  test "$(docker inspect "$proxy" --format '{{.Image}}')" = "$candidate_id"
  test "$(docker exec "$proxy" sha256sum /usr/bin/caddy | awk '{print $1}')" = "$candidate_sha"
  printf 'PASS candidate running image: %s; binary: %s\n' "$candidate_id" "$candidate_sha"
else
  production_image=pusula-caddy:2.11.9-alpine-go1.27.5-jose-locked-rc23
  production_id=$(docker image inspect "$production_image" --format '{{.Id}}')
  test -n "$production_id"
  test "$(docker inspect "$proxy" --format '{{.Image}}')" = "$production_id"
  test "$(docker exec "$proxy" sha256sum /usr/bin/caddy | awk '{print $1}')" = "$candidate_sha"
  printf 'PASS production running image: %s; binary: %s\n' "$production_id" "$candidate_sha"
fi
for attempt in {1..20}; do
  if docker cp "$proxy:/data/caddy/pki/authorities/local/root.crt" "$scratch/root.crt" 2>/dev/null; then break; fi
  sleep 1
done
test -s "$scratch/root.crt"
certificate=$(base64 -w0 "$scratch/root.crt")
"${compose[@]}" exec -T -e QA_CA="$certificate" app python - <<'PY'
import base64
import http.cookiejar
import json
import os
import ssl
from urllib.request import HTTPCookieProcessor, HTTPSHandler, Request, build_opener
from server.app import hasher
from server import db

email='qa-coach@example.test'
passwd='Pusula-Compose-Synthetic-Only!'
with db.connect(write=True) as conn:
    conn.execute('''INSERT INTO users(id,email,name,role,password_hash,active,created_at)
      VALUES(?,?,?,?,?,1,?)''',('qa-coach',email,'Örnek Koç','coach',hasher.hash(passwd),db.now()))
ca=base64.b64decode(os.environ['QA_CA']).decode()
base='https://pusula.qa.test'
client=build_opener(HTTPSHandler(context=ssl.create_default_context(cadata=ca)),
                    HTTPCookieProcessor(http.cookiejar.CookieJar()))

def request(path, data=None):
    if data is None:
        return client.open(base+path,timeout=6)
    return client.open(Request(base+path,data=json.dumps(data).encode(),method='POST',
        headers={'Content-Type':'application/json','X-Pusula-Request':'1','Origin':base}),timeout=6)

with request('/api/ready') as result:
    assert json.load(result)=={'status':'ready','version':'10.0.1'}
    assert result.headers['Strict-Transport-Security']
with request('/api/auth/login',{'email':email,'password':passwd}) as result:
    assert 'Secure' in result.headers['Set-Cookie'] and 'HttpOnly' in result.headers['Set-Cookie']
with request('/api/coach/students',{'name':'İlke Çağdaş Şen'}) as result:
    student=json.load(result)['id']
with request(f'/api/v1/students/{student}/report.pdf') as result:
    assert result.headers.get_content_type()=='application/pdf'
    assert result.read().startswith(b'%PDF-')
with request('/api/auth/logout',{}) as result:
    assert result.status==200
print('PASS local Caddy TLS, verified certificate, readiness, secure cookies, login, Turkish PDF and logout')
PY
"${compose[@]}" exec -T backup python ops_cycle.py backup --directory /app/data-backups
"${compose[@]}" exec -T backup python ops_cycle.py check --directory /app/data-backups --max-hours 1
"${compose[@]}" exec -T backup python - <<'PY'
import json
import sqlite3
from pathlib import Path
from manage import check_copy
from server.secure_backup import restore

directory=Path('/app/data-backups')
archive=json.loads((directory/'latest_verified.json').read_text())['backup']
destination=Path('/tmp/pusula-qa-restore.sqlite3')
restore(directory/archive,destination,check_copy)
with sqlite3.connect(destination) as conn:
    assert conn.execute("SELECT count(*) FROM students WHERE name='İlke Çağdaş Şen'").fetchone()[0]==1
print('PASS non-root backup service and separate encrypted restoration')
PY
