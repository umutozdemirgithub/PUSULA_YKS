"""Turkey calendar regression independent of host timezone and clock."""
import os, shutil, subprocess
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
SOURCE=(ROOT/'static/app.js').read_text(encoding='utf-8')
HELPERS=SOURCE[SOURCE.index('const academicDateFormat='):SOURCE.index('const esc=')]
@pytest.mark.skipif(not shutil.which('node'),reason='Node required for frontend calendar test')
@pytest.mark.parametrize('tz',['UTC','Europe/Istanbul','America/Los_Angeles','Pacific/Auckland'])
@pytest.mark.parametrize('instant,day,week',[
    ('2026-12-11T20:59:59Z','2026-12-11','2026-12-07'),
    ('2026-12-11T21:00:00Z','2026-12-12','2026-12-07'),
    ('2026-12-13T21:00:00Z','2026-12-14','2026-12-14'),
    ('2026-12-31T21:00:00Z','2027-01-01','2026-12-28'),
])
def test_actual_frontend_academic_calendar(tz,instant,day,week):
    code=HELPERS+f"\nconst assert=require('node:assert/strict');const d=today(new Date({instant!r}));assert.equal(d,{day!r});assert.equal(weekOf(d),{week!r});"
    r=subprocess.run(['node','-e',code],env=dict(os.environ,TZ=tz),capture_output=True,text=True)
    assert r.returncode==0,r.stderr

def test_versioned_shell_revision_matches_index():
    import re
    html=(ROOT/'static/index.html').read_text(); sw=(ROOT/'static/sw.js').read_text()
    assert set(re.findall(r'\?v=([\w-]+)',html))=={'10001-rc22'}
    assert "const SHELL='pusula-shell-v10001-rc22'" in sw and "'?v=10001-rc22'" in sw
