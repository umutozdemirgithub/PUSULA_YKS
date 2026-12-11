import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/main.dart';

void main() {
  testWidgets('PusulaApp root widget builds', (WidgetTester tester) async {
    await tester.pumpWidget(const PusulaApp());
    expect(find.byType(MaterialApp), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
