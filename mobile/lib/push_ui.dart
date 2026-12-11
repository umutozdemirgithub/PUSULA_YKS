import 'package:flutter/material.dart';
import 'api.dart';
import 'design_system.dart';
import 'native_tools.dart';

Future<void> showRemotePushSettings(BuildContext context, PusulaApi api) async {
  if (!NativeTools.android || api.offline) {
    return;
  }
  final enable = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Uzaktan bildirimler'),
      content: const Text('Sunucu FCM yapılandırması ve cihaz izni gerekir. Bildirimlerde akademik kişisel veri bulunmaz.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Vazgeç')),
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Kapat')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Etkinleştir')),
      ],
    ),
  );
  if (enable == null || !context.mounted) {
    return;
  }
  try {
    if (enable) {
      await api.enablePush();
    } else {
      await api.disablePush();
    }
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(enable
        ? 'Cihaz kaydı oluşturuldu; teslimat henüz doğrulanmadı.'
        : 'Abonelik kapatıldı.')));
    }
  } catch (e) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
    }
  }
}

/// Keeps every workspace action accessible without a fixed-width toolbar row.
/// AppBar has only two action targets (refresh and this menu) at all widths.
class WorkspaceActionMenu extends StatelessWidget {
  const WorkspaceActionMenu({super.key, required this.api, required this.refresh,
    required this.onLogout, this.onThemeChanged,this.onServerSettings});
  final PusulaApi api;
  final Future<void> Function() refresh, onLogout;
  final Future<void> Function(ThemeMode)? onThemeChanged;
  final Future<void> Function()? onServerSettings;

  @override
  Widget build(BuildContext context) => PopupMenuButton<String>(
    tooltip: 'Çalışma alanı işlemleri',
    icon: const Icon(Icons.more_vert),
    onSelected: (action) async {
      if (action == 'pending') {
        await showPendingOperations(context, api, refresh);
      } else if (action == 'push') {
        await showRemotePushSettings(context, api);
      } else if (action == 'server') {
        await onServerSettings?.call();
      } else if (action == 'logout') {
        await onLogout();
      } else if (onThemeChanged != null) {
        await onThemeChanged!(ThemeMode.values.firstWhere((mode) => mode.name == action));
      }
    },
    itemBuilder: (_) => <PopupMenuEntry<String>>[
      const PopupMenuItem(value: 'pending', child: Text('Bekleyen işlemler')),
      if (NativeTools.android)
        PopupMenuItem(value: 'push', enabled: !api.offline, child: const Text('Uzaktan bildirimler')),
      if (onThemeChanged != null) ...const <PopupMenuEntry<String>>[
        PopupMenuDivider(),
        PopupMenuItem(value: 'system', child: Text('Görünüm: Sistem')),
        PopupMenuItem(value: 'light', child: Text('Görünüm: Açık')),
        PopupMenuItem(value: 'dark', child: Text('Görünüm: Koyu')),
      ],
      if(onServerSettings!=null)const PopupMenuItem(value:'server',child:Text('Sunucu ayarları')),
      const PopupMenuDivider(),
      const PopupMenuItem(value: 'logout', child: Text('Çıkış yap')),
    ],
  );
}
