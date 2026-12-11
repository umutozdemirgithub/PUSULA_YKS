"""Explainable, rule-based study recommendations. No rank/score prediction.

All inputs are already scoped by compute_snapshot to authenticated students.
All calculations are read-only and deterministic; a coach must approve actions.
"""
from collections import defaultdict
from datetime import date, timedelta


def plan_for(student, insight, snapshot, today=None):
    today = today or date.today()
    sid = student['id']
    topics = {t['id']: t for t in snapshot.get('topics', [])}
    states = {x['topicId']: x for x in snapshot.get('studentTopics', []) if x['studentId'] == sid}
    tasks = [x for x in snapshot.get('tasks', []) if x['studentId'] == sid]
    sessions = [x for x in snapshot.get('studySessions', []) if x['studentId'] == sid]
    exams = sorted((x for x in snapshot.get('exams', []) if x['studentId'] == sid),
                   key=lambda x: (x['date'], x.get('recordOrder',0)))
    recent_ids = {typ: {x['id'] for x in [e for e in exams if e['type'] == typ][-5:]}
                  for typ in ('TYT', 'AYT', 'YDT')}
    # A single exam may contain errors across several topics. Only explicitly
    # tagged topic errors are evidence; no inference from total subject wrongs.
    error_counts = defaultdict(lambda: {'wrong': 0, 'blank': 0, 'exams': set()})
    for e in snapshot.get('examErrors', []):
        topic = topics.get(e['topicId'])
        if not topic or e['examId'] not in recent_ids.get(topic['examType'], set()):
            continue
        if int(e.get('wrongCount', 0)) + int(e.get('blankCount', 0)) == 0:
            continue
        record = error_counts[e['topicId']]
        record['wrong'] += int(e.get('wrongCount') or 0)
        record['blank'] += int(e.get('blankCount') or 0)
        record['exams'].add(e['examId'])
    recommendations = []
    for tid in set(states) | set(error_counts):
        topic = topics.get(tid)
        if not topic:
            continue
        state = states.get(tid, {})
        evidence = error_counts.get(tid, {'wrong': 0, 'blank': 0, 'exams': set()})
        status = state.get('status', 'missing')
        due = bool(state.get('nextReview') and state['nextReview'] <= today.isoformat() and status != 'mastered')
        if status == 'mastered' and not (evidence['wrong'] or evidence['blank']):
            continue
        linked = [t for t in tasks if t.get('topicId') == tid]
        pending = [t for t in linked if not t['done'] and (t.get('reviewStatus')=='submitted' or t['date'] >= (today - timedelta(days=3)).isoformat())]
        completed = sum(bool(t['done']) for t in linked)
        study = sum(s['minutes'] for s in sessions if s.get('topicId') == tid)
        score = (evidence['wrong'] * 2 + evidence['blank'] + (8 if due else 0)
                 + (5 if status == 'missing' else 2 if status == 'review' else 0)
                 + (2 if state.get('priority') == 'high' else 0))
        if not score and status not in ('missing', 'review'):
            continue
        reason = []
        if evidence['wrong'] or evidence['blank']:
            reason.append(f"Son en fazla 5 {topic['examType']} denemesinde işaretli {evidence['wrong']} yanlış, {evidence['blank']} boş")
        if due:
            reason.append('Tekrar tarihi geldi')
        if status == 'missing':
            reason.append('Eksik konu olarak işaretli')
        if linked and not pending:
            reason.append(f'{completed} bağlantılı görev tamamlandı; öğrenme yeniden ölçülmeli')
        recommendations.append({
            'topicId': tid, 'examType': topic['examType'], 'subject': topic['subject'],
            'unit': topic['unit'], 'title': topic['title'], 'status': status,
            'priority': state.get('priority', 'medium'), 'nextReview': state.get('nextReview'),
            'reviewDue': due, 'wrongCount': evidence['wrong'], 'blankCount': evidence['blank'],
            'evidenceExams': len(evidence['exams']), 'linkedTasks': len(linked),
            'completedTasks': completed, 'studyMinutes': study, 'hasPendingTask': bool(pending),
            'score': score, 'reasons': reason,
            'suggestedAction': 'Ölçme/tekrar görevi öner' if status in ('review', 'mastered') else 'Konu çalışması öner',
        })
    recommendations.sort(key=lambda r: (-r['score'], r['examType'], r['subject'], r['title']))
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=7)
    week_tasks = [t for t in tasks if week_start.isoformat() <= t['date'] < week_end.isoformat()]
    overdue = [t for t in tasks if not t['done'] and t.get('reviewStatus')!='submitted' and t['date'] < today.isoformat()]
    upcoming = [m for m in snapshot.get('meetings', [])
                if m['studentId'] == sid and today.isoformat() <= m['date'] <= (today + timedelta(days=7)).isoformat()]
    gaps = []
    best_improvement = None
    for typ, key in (('TYT', 'targetTytNet'), ('AYT', 'targetAytNet'), ('YDT', 'targetYdtNet')):
        history = insight.get('series', {}).get(typ, {}).get('total', [])
        target = student.get(key)
        if history:
            latest = history[-1]['net']
            gaps.append({'examType': typ, 'current': latest, 'target': target,
                         'remaining': round(max(0, target-latest), 2) if target is not None else None,
                         'aboveTarget': bool(target is not None and latest >= target),
                         'historyCount': len(history)})
        elif target is not None:
            gaps.append({'examType': typ, 'current': None, 'target': target,
                         'remaining': None, 'aboveTarget': False, 'historyCount': 0})
        series = insight.get('series', {}).get(typ, {}).get('subjects', {})
        for subject, values in series.items():
            if len(values) < 2:
                continue
            change = round(values[-1]['net']-values[-2]['net'], 2)
            if change > 0 and (best_improvement is None or change > best_improvement['delta']):
                best_improvement = {'examType': typ, 'subject': subject, 'delta': change,
                                    'basis': 'Son iki kayıtlı deneme'}
    signals = []
    if any(r['status']=='missing' and not r['hasPendingTask'] for r in recommendations):
        signals.append({'type': 'unassigned_missing_topics', 'level': 'medium',
                        'title': 'Görev bekleyen eksik konular',
                        'reason': 'Eksik olarak işaretli konular için açık çalışma görevi görülmüyor.'})
    for alert in insight.get('alerts', []):
        signals.append({'type': alert['code'], 'level': alert['level'], 'title': alert['title'],
                        'reason': alert['detail']})
    if overdue:
        signals.append({'type': 'overdue_tasks', 'level': 'high', 'title': f'{len(overdue)} geciken görev',
                        'reason': 'Planlanan tarih geçti, görev henüz tamamlanmadı.'})
    if upcoming:
        signals.append({'type': 'upcoming_meeting', 'level': 'low', 'title': f'{len(upcoming)} yaklaşan görüşme',
                        'reason': 'Önümüzdeki 7 güne ait kayıtlı görüşme.'})
    # No ranking prediction, diagnostic mental-health signal, or inferred topic
    # is produced: absence of tagged errors is disclosed explicitly.
    return {
        'studentId': sid, 'signals': signals,
        'topicRecommendations': recommendations[:12],
        'topErrorTopics': [r for r in recommendations if r['wrongCount'] or r['blankCount']][:3],
        'weeklyTopics': [r for r in recommendations if not r['hasPendingTask']][:6],
        'hasTopicEvidence': bool(error_counts),
        'goalGaps': gaps, 'bestImprovement': best_improvement,
        'weekly': {'done': sum(bool(t['done']) for t in week_tasks), 'tasks': len(week_tasks),
                   'recordedMinutes': sum(s['minutes'] for s in sessions
                                          if week_start.isoformat() <= s['date'] < week_end.isoformat()),
                   'goalMinutes': insight.get('periods', {}).get('week', {}).get('goalMinutes', 0)},
        'streak': insight.get('streak', 0), 'overdueTasks': len(overdue),
        'reviewDue': sum(r['reviewDue'] for r in recommendations),
        'meetingCount': len(upcoming),
        'basis': 'Kayıtlı deneme konu hataları, çalışma görevleri ve tekrar tarihleri; koç onayı gerekir.',
    }


def today_workspace(snapshot):
    """No external student data: scope is already enforced by authenticated snapshot."""
    students = {s['id']: s for s in snapshot.get('students', [])}
    items = []
    for plan in snapshot.get('actionPlans', []):
        s = students.get(plan['studentId'])
        if s is None:
            continue
        important = [x for x in plan['signals'] if x['level'] in ('high', 'medium')]
        count = len(important) + plan['overdueTasks'] * 0  # already represented by signal
        if not important and not plan['reviewDue'] and not plan['meetingCount']:
            continue
        items.append({'studentId': s['id'], 'studentName': s['name'],
                      'severity': 'high' if any(x['level'] == 'high' for x in important) else 'medium',
                      'signals': important[:4], 'reviewDue': plan['reviewDue'],
                      'overdueTasks': plan['overdueTasks'], 'meetingCount': plan['meetingCount'],
                      'suggestedTopic': plan['weeklyTopics'][0] if plan['weeklyTopics'] else None,
                      'canEdit': snapshot.get('studentPermissions', {}).get(s['id'], False)})
    items.sort(key=lambda x: (x['severity'] != 'high', -x['overdueTasks'], -x['reviewDue'], x['studentName']))
    return {'items': items, 'count': len(items), 'evaluatedStudents': len(students),
            'basis': 'Kayıtlı görev, tekrar, deneme ve görüşme verileri'}
