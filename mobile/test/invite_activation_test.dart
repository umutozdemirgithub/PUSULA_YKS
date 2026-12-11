import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/main.dart';

void main() {
  testWidgets('Activation screen shows email, invitation and password fields',
      (WidgetTester tester) async {
    await tester.pumpWidget(MaterialApp(
      home: InviteActivationPage(api: PusulaApi(), initialEmail: 'test@example.com'),
    ));
    expect(find.text('Davet koduyla kayıt'), findsOneWidget);
    expect(find.byKey(const Key('invite-email')), findsOneWidget);
    expect(find.byKey(const Key('invite-code')), findsOneWidget);
    expect(find.byKey(const Key('invite-password')), findsOneWidget);
    expect(find.byKey(const Key('invite-password-confirm')), findsOneWidget);
  });

  testWidgets('Empty invitation form displays validation errors',
      (WidgetTester tester) async {
    await tester.pumpWidget(MaterialApp(
      home: InviteActivationPage(api: PusulaApi(), initialEmail: ''),
    ));
    await tester.ensureVisible(find.byKey(const Key('invite-submit')));
    await tester.tap(find.byKey(const Key('invite-submit')));
    await tester.pump();
    expect(find.text('Geçerli e-posta adresini girin.'), findsOneWidget);
    expect(find.text('Geçerli davet kodunu girin.'), findsOneWidget);
    expect(find.text('Şifre en az 12 karakter olmalı.'), findsOneWidget);
  });
}
