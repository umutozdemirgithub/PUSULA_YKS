import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/design_system.dart';

void main() {
  testWidgets('Empty state is legible in both themes', (tester) async {
    for (final brightness in Brightness.values) {
      await tester.pumpWidget(MaterialApp(theme:pusulaTheme(brightness),home:Scaffold(body:PusulaEmpty(title:'Veri yok',description:'İlk ölçümü ekleyin.',icon:Icons.insights,action:FilledButton(onPressed:(){},child:const Text('Ekle'))))));
      expect(find.text('Veri yok'),findsOneWidget);
      expect(find.text('Ekle'),findsOneWidget);
      expect(tester.takeException(),isNull);
    }
  });
  testWidgets('Question counter clamps button input', (tester) async {
    final c=TextEditingController(text:'0');addTearDown(c.dispose);
    await tester.pumpWidget(MaterialApp(home:Scaffold(body:QuestionCounter(label:'Doğru',controller:c,maximum:2))));
    await tester.tap(find.byTooltip('Doğru azalt'));expect(c.text,'0');
    for(var i=0;i<3;i++) {await tester.tap(find.byTooltip('Doğru artır'));}
    expect(c.text,'2');
  });
  testWidgets('Fast presets respect the configured maximum', (tester) async {
    final c=TextEditingController(text:'0');addTearDown(c.dispose);
    await tester.pumpWidget(MaterialApp(home:Scaffold(body:QuestionCounter(label:'Doğru',controller:c,maximum:25))));
    await tester.tap(find.text('+10'));expect(c.text,'10');
    await tester.tap(find.text('+20'));expect(c.text,'25');
    await tester.tap(find.text('+5'));expect(c.text,'25');
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
