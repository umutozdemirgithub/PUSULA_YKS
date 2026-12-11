import 'package:flutter/material.dart';

/// Keep caller-owned input controllers alive until the route overlay is removed.
Future<T?> showFormDialog<T>({
  required BuildContext context,
  required WidgetBuilder builder,
}) async {
  ModalRoute<T>? route;
  final value = await showDialog<T>(context: context, builder: (dialogContext) {
    route = ModalRoute.of<T>(dialogContext);
    return builder(dialogContext);
  });
  await route?.completed;
  return value;
}

Future<T?> showFormSheet<T>({
  required BuildContext context,
  required WidgetBuilder builder,
  bool isScrollControlled = false,
  bool? showDragHandle,
}) async {
  ModalRoute<T>? route;
  final value = await showModalBottomSheet<T>(
    context: context,
    isScrollControlled: isScrollControlled,
    showDragHandle: showDragHandle,
    builder: (sheetContext) {
      route = ModalRoute.of<T>(sheetContext);
      return builder(sheetContext);
    },
  );
  await route?.completed;
  return value;
}
