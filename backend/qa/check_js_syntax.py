"""Cross-platform, fail-closed syntax checks for all static JavaScript."""
from pathlib import Path
import subprocess

files=sorted((Path(__file__).resolve().parents[1]/'static').rglob('*.js'))
if not files:raise SystemExit('No JavaScript files found')
for path in files:
    subprocess.run(['node','--check',str(path)],check=True)
print(f'PASS JavaScript syntax: {len(files)} files')
