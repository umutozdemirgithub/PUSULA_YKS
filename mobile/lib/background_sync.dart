import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:workmanager/workmanager.dart';
import 'api.dart';

const syncTask='app.pusulayks.mobile.student-sync';
@pragma('vm:entry-point')
void pusulaBackgroundDispatcher(){
  WidgetsFlutterBinding.ensureInitialized();
  Workmanager().executeTask((task,input) async {
    if(task!=syncTask)return true;
    final api=PusulaApi();
    try{return await api.backgroundSync();}catch(_){return false;}finally{api.dispose();}
  });
}
class BackgroundSync {
  static bool get supported=>!kIsWeb&&{TargetPlatform.android,TargetPlatform.iOS}.contains(defaultTargetPlatform);
  static Future<void> schedule() async {
    if(!supported)return;
    await Workmanager().initialize(pusulaBackgroundDispatcher);
    await Workmanager().registerPeriodicTask(syncTask,syncTask,frequency:const Duration(minutes:15),constraints:Constraints(networkType:NetworkType.connected));
  }
  static Future<void> cancel() async {if(supported)await Workmanager().cancelByUniqueName(syncTask);}
}
