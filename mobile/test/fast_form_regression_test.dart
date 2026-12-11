import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/measurement_ui.dart';

class ImmediateApi extends PusulaApi {
  Map<String, dynamic>? submitted;

  @override
  Future<void> saveTaskWork(String taskId, Map<String, dynamic> payload) async {
    submitted = payload;
  }
}

void main() {
  testWidgets('a student can close a fast task submission without a UI error', (tester) async {
    tester.view.physicalSize = const Size(1200, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = ImmediateApi();
    addTearDown(api.dispose);
    final panel = MeasurementPanel(
      api: api, studentId: 'student', snapshot: const {}, canInput: true,
      canVerify: false, onChanged: () async {},
    );
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: Builder(builder: (context) {
      return TextButton(onPressed: () => panel.taskWorkDialog(context, {
        'id': 'task', 'title': 'Örnek görev', 'subject': 'Matematik',
        'minutes': 40, 'version': 0, 'reviewStatus': 'assigned',
      }), child: const Text('Örnek görev'));
    }))));
    await tester.tap(find.text('Örnek görev'));
    await tester.pumpAndSettle();
    final values = {'Gerçek süre (dk)': '35', 'Doğru': '10', 'Yanlış': '1', 'Boş': '0'};
    for (final entry in values.entries) {
      await tester.enterText(find.widgetWithText(TextField, entry.key), entry.value);
    }
    await tester.tap(find.text('Koça gönder'));
    await tester.pumpAndSettle();
    expect(api.submitted, containsPair('correct', 10));
    expect(tester.takeException(), isNull);
  });
}
