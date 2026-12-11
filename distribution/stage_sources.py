"""Copy producer source only: never live databases, signing files, caches or secrets."""
from pathlib import Path
import shutil
import sys

EXCLUDED={'data','data-backups','build','.dart_tool','.pub-cache','.venv','.venv-acceptance','.venv-lock','venv','__pycache__','.pytest_cache','.gradle','.git','.idea','.vscode','local.properties','key.properties','google-services.json','GoogleService-Info.plist','secrets','dist','output','LOCAL_TEST_OUTPUT','ios','Pods','.symlinks'}
SENSITIVE={'.sqlite','.sqlite3','.db','.jks','.keystore','.p12','.pfx','.pem','.key','.apk','.ipa','.aab','.enc','.log'}

def ignored(directory,names):
    return {n for n in names if n in EXCLUDED or n.startswith('.env') or Path(n).suffix.lower() in SENSITIVE or n.endswith(('-wal','-shm'))}

def stage(source,dest):
    source=Path(source);dest=Path(dest)
    for name in ('backend','mobile'):
        shutil.copytree(source/name,dest/name,ignore=ignored)
    shutil.copytree(source/'distribution',dest/'distribution',ignore=ignored)
if __name__=='__main__':stage(*sys.argv[1:])
