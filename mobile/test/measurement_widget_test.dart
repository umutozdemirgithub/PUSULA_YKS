import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/measurement_ui.dart';

void main() {
  testWidgets('The learning evidence view separates tasks and topic tests', (tester) async {
    final api = PusulaApi();
    addTearDown(api.dispose);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: MeasurementPanel(
        api: api, studentId: 's1', canInput: false, canVerify: false,
        onChanged: () async {},
        snapshot: <String, dynamic>{
          'tasks': <Map<String, dynamic>>[],
          'taskResults': <Map<String, dynamic>>[],
          'topicAssessments': <Map<String, dynamic>>[],
          'topics': <Map<String, dynamic>>[],
          'achievement': <Map<String, dynamic>>[{
            'studentId': 's1', 'completedTasks': 0, 'assignedTasks': 0,
            'reportedQuestions': 0, 'assessmentCount': 0, 'verifiedTopics': 0,
          }],
        },
      )))));
    expect(find.text('Görev ve soru başarısı'), findsOneWidget);
    expect(find.text('Konu öğrenme ve tekrar'), findsOneWidget);
    expect(find.textContaining('görev tamamlanması tek başına'), findsOneWidget);
  });
}
