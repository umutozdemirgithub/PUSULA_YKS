import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/coach_home.dart';

void main() {
  final sample = <String, dynamic>{
    'students': [<String, dynamic>{
      'id': 'student-1', 'name': 'Test Öğrenci', 'grade': '12',
      'track': 'Sayısal', 'profileTheme': 'rose', 'weeklyGoal': 900,
    }],
    'tasks': <Map<String, dynamic>>[],
    'exams': <Map<String, dynamic>>[],
    'topics': <Map<String, dynamic>>[],
    'studentTopics': <Map<String, dynamic>>[],
    'insights': <Map<String, dynamic>>[],
    'motivation': <Map<String, dynamic>>[],
    'meetings': <Map<String, dynamic>>[],
    'notifications': <Map<String, dynamic>>[],
    'staff': <Map<String, dynamic>>[],
  };

  testWidgets('Koç rolü mobil kontrol paneline girer', (tester) async {
    await tester.binding.setSurfaceSize(const Size(420, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final api = PusulaApi();
    addTearDown(api.dispose);
    await tester.pumpWidget(MaterialApp(home: CoachHome(
      api: api,
      user: const {'id': 'coach-1', 'name': 'Test Koç', 'role': 'coach'},
      initialData: {...sample, 'studentPermissions': {'student-1': true}},
      onLogout: () async {},
    )));
    expect(find.text('KOÇ KONTROL MERKEZİ'), findsOneWidget);
    expect(find.text('Öğrenciler'), findsOneWidget);
    expect(find.text('Test Öğrenci'), findsWidgets);
  });

  testWidgets('Salt-okunur asistan görev atama düğmesini görmez', (tester) async {
    await tester.binding.setSurfaceSize(const Size(420, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final api = PusulaApi();
    addTearDown(api.dispose);
    await tester.pumpWidget(MaterialApp(home: CoachHome(
      api: api,
      user: const {'id': 'assistant-1', 'name': 'Test Asistan', 'role': 'assistant'},
      initialData: {...sample, 'studentPermissions': {'student-1': false}},
      onLogout: () async {},
    )));
    await tester.tap(find.text('Plan').last);
    await tester.pumpAndSettle();
    expect(find.text('Görev ata'), findsNothing);
    expect(find.text('Çalışma planı'), findsOneWidget);
  });
}
