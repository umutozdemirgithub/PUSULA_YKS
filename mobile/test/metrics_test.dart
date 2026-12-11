import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/metrics.dart';

void main() {
  test('four wrongs subtract one net', () {
    expect(netOf({'correct': 30, 'wrong': 4}), 29);
    expect(netOf({'correct': 12, 'wrong': 3}), 11.25);
  });

  test('sums all subject nets', () {
    expect(totalNet({'subjects': [
      {'correct': 30, 'wrong': 4},
      {'correct': 12, 'wrong': 3},
    ]}), 40.25);
  });

  test('latest five exams are ordered chronologically', () {
    final exams = [
      for (var day = 7; day >= 1; day--)
        {'type': 'TYT', 'date': '2026-11-${day.toString().padLeft(2, '0')}'},
      {'type': 'AYT', 'date': '2026-11-09'},
    ];
    final result = latestExams(exams, 'TYT');
    expect(result.length, 5);
    expect(result.first['date'], '2026-11-03');
    expect(result.last['date'], '2026-11-07');
  });
}
