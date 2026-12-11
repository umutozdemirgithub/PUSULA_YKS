import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/main.dart';

class TaskRouteApi extends PusulaApi {
  TaskRouteApi(this.role, {this.status = 'assigned'});
  final String role;
  final String status;
  int submissions = 0;
  String? submittedId;
  Map<String, dynamic>? submittedPayload;
  Map<String, dynamic> get fixture => {
    'students': [{'id':'s1','name':'Test Öğrenci','grade':'11','track':'Sayısal'}],
    'tasks': [{'id':'t1','studentId':'s1','title':'Tekrar et','date':'2026-11-27',
      'subject':'Fen','minutes':60,'questionGoal':20,'topicId':'k1','kind':'study',
      'workflowType':'topic_review','version':1,'done':false,'reviewStatus':status}],
    'topics': [{'id':'k1','title':'Canlıların sınıflandırılması','examType':'TYT','subject':'Fen','unit':'Biyoloji'}],
    'studentTopics': [{'studentId':'s1','topicId':'k1','status':'review'}],
    'taskResults': <Map<String,dynamic>>[],
  };
  @override
  Future<Map<String,dynamic>?> restoreWorkspace() async => {
    'user': {'id':'u1','role':role,'name':'Test'}, 'data': fixture,
  };
  @override
  Future<Map<String,dynamic>> snapshot() async => fixture;
  @override
  Future<int> autoSyncStudent() async => 0;
  @override
  Future<void> saveTaskWork(String taskId, Map<String,dynamic> payload) async {
    submissions++;
    submittedId=taskId;
    submittedPayload=payload;
  }
}

Future<void> openApp(WidgetTester tester, TaskRouteApi api) async {
  await tester.binding.setSurfaceSize(const Size(390, 900));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(PusulaApp(apiOverride:api));
  await tester.pumpAndSettle();
}

Future<void> goTo(WidgetTester tester, String label) async {
  await tester.tap(find.text(label));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('student opens and submits assigned task from real app task card', (tester) async {
    final api=TaskRouteApi('student');
    await openApp(tester,api);
    await goTo(tester,'Görevler');
    final card=find.byKey(const ValueKey('task-entry-t1'));
    await tester.ensureVisible(card);
    await tester.tap(find.text('Tekrar et'));
    await tester.pumpAndSettle();
    expect(find.text('Çalışma ayrıntısı · Tekrar et'),findsOneWidget);
    for(final field in {'Gerçek süre (dk)':'50','Doğru':'15','Yanlış':'3','Boş':'2'}.entries) {
      final input=find.widgetWithText(TextField,field.key);
      await tester.ensureVisible(input);
      await tester.enterText(input,field.value);
    }
    await tester.tap(find.text('Koça gönder'));
    await tester.pumpAndSettle();
    expect(api.submissions,1);
    expect(api.submittedId,'t1');
    expect(api.submittedPayload,containsPair('actualMinutes',50));
    expect(api.submittedPayload,containsPair('correct',15));
    expect(api.submittedPayload,containsPair('expectedTaskVersion',1));
    expect(tester.takeException(),isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('topic-linked task opens the same result form', (tester) async {
    final api=TaskRouteApi('student');
    await openApp(tester,api);
    await goTo(tester,'Konular');
    final card=find.byKey(const ValueKey('task-entry-t1'));
    final action=find.descendant(of:card,matching:find.text('Sonuç gir'));
    expect(action,findsOneWidget);
    // Layout can place the text behind the bottom NavigationBar even when
    // the finder resolves. Center it in the scrollable viewport, then
    // require a real hit-testable target before tapping.
    await Scrollable.ensureVisible(tester.element(action),alignment:0.5);
    await tester.pumpAndSettle();
    final list=find.byType(ListView);
    expect(list,findsOneWidget);
    for(var attempt=0;attempt<4&&action.hitTestable().evaluate().isEmpty;attempt++) {
      expect(action,findsOneWidget);
      final dy=tester.getCenter(action).dy>tester.getCenter(list).dy?-160.0:160.0;
      await tester.drag(list,Offset(0,dy));
      await tester.pumpAndSettle();
    }
    expect(action.hitTestable(),findsOneWidget);
    await tester.tap(action.hitTestable());
    await tester.pumpAndSettle();
    final dialog=find.byType(AlertDialog);
    expect(dialog,findsOneWidget);
    expect(find.descendant(of:dialog,matching:find.text('Çalışma ayrıntısı · Tekrar et')),findsOneWidget);
    expect(find.descendant(of:dialog,matching:find.text('Koça gönder')),findsOneWidget);
    final cancel=find.descendant(of:dialog,matching:find.text('Vazgeç'));
    expect(cancel.hitTestable(),findsOneWidget);
    await tester.tap(cancel.hitTestable());
    await tester.pumpAndSettle();
    expect(dialog,findsNothing);
    expect(api.submissions,0);
    expect(tester.takeException(),isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('returned task offers correction and approved task is read-only', (tester) async {
    for(final status in ['returned','approved']) {
      final api=TaskRouteApi('student',status:status);
      await openApp(tester,api);
      await goTo(tester,'Görevler');
      final card=find.byKey(const ValueKey('task-entry-t1'));
      await tester.ensureVisible(card);
      expect(find.text('Sonucu düzelt'),status=='returned'?findsOneWidget:findsNothing);
      await tester.tap(find.text('Tekrar et'));
      await tester.pumpAndSettle();
      expect(find.text('Koça gönder'),status=='returned'?findsOneWidget:findsNothing);
      await tester.tap(find.text(status=='returned'?'Vazgeç':'Kapat'));
      await tester.pumpAndSettle();
      expect(api.submissions,0);
      expect(tester.takeException(),isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    }
  });

  testWidgets('parent sees task status without a result entry action', (tester) async {
    final api=TaskRouteApi('parent');
    await openApp(tester,api);
    await goTo(tester,'Görevler');
    final card=find.byKey(const ValueKey('task-entry-t1'));
    await tester.ensureVisible(card);
    expect(tester.widget<ListTile>(card).onTap,isNull);
    expect(find.text('Sonuç gir'),findsNothing);
    expect(tester.takeException(),isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('independent exam entry opens date picker from actual app', (tester) async {
    await openApp(tester,TaskRouteApi('student'));
    await goTo(tester,'Denemeler');
    final action=find.text('Deneme bildir');
    await tester.ensureVisible(action);
    await tester.tap(action);
    await tester.pumpAndSettle();
    expect(find.byType(DatePickerDialog),findsOneWidget);
    final cancel=MaterialLocalizations.of(tester.element(find.byType(DatePickerDialog))).cancelButtonLabel;
    await tester.tap(find.text(cancel));
    await tester.pumpAndSettle();
    expect(tester.takeException(),isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
