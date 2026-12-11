import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/premium_ui.dart';

void main() {
  testWidgets('Pekiştirme adımları ve doğru yanlış boş', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: Column(children: [
      EvidenceSteps(stage:'waiting',readyDate:'2026-11-27'),
      QuestionResultBar(correct:8,wrong:1,blank:1),
      SyncStatus(lastSync:null,failed:true),
    ]))));
    expect(find.text('En erken tekrar: 2026-11-27'),findsOneWidget);
    expect(find.textContaining('8 doğru'),findsOneWidget);
    expect(find.textContaining('Sunucuya ulaşılamadı'),findsOneWidget);
    expect(find.byIcon(Icons.check_circle),findsOneWidget);
  });
}
