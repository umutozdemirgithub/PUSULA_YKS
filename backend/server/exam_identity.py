"""Business identity checks. All callers hold BEGIN IMMEDIATE transactions."""
import json
import unicodedata


def normalized_name(value):
    return ' '.join(unicodedata.normalize('NFKC', value or '').casefold().replace('i\u0307','i').split())


def same_exam(a, b):
    if a['date'] != b['date'] or a['type'] != b['type']:
        return False
    an, bn = normalized_name(a.get('examName')), normalized_name(b.get('examName'))
    if an and bn:
        return an == bn
    # An unnamed legacy result has no reliable event identity. Match identical
    # section counts conservatively, not every exam on the same date.
    return [{k:x[k] for k in ('name','correct','wrong')} for x in a['subjects']] == [{k:x[k] for k in ('name','correct','wrong')} for x in b['subjects']]


def existing_exam(db, sid, payload):
    for r in db.execute('SELECT id,date,type,exam_name,sections_json FROM exams WHERE student_id=? AND date=? AND type=?',(sid,payload['date'],payload['type'])):
        if same_exam(payload, {'date':r['date'],'type':r['type'],'examName':r['exam_name'],'subjects':json.loads(r['sections_json'])}):
            return r['id']
    return None


def matching_submissions(db, sid, payload, exclude=None):
    return [r for r in db.execute('SELECT * FROM exam_submissions WHERE student_id=? ORDER BY rowid DESC',(sid,)) if r['id']!=exclude and same_exam(payload,json.loads(r['payload_json']))]
