import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'api.dart';

ThemeData pusulaTheme(Brightness brightness) {
  final dark=brightness==Brightness.dark;
  final scheme=ColorScheme.fromSeed(seedColor:const Color(0xFF397FF5),brightness:brightness);
  return ThemeData(useMaterial3:true,colorScheme:scheme,
    scaffoldBackgroundColor:dark?const Color(0xFF101827):const Color(0xFFF1F5FC),
    appBarTheme:const AppBarTheme(backgroundColor:Color(0xFF17264C),foregroundColor:Colors.white,elevation:0),
    navigationBarTheme:NavigationBarThemeData(height:72,backgroundColor:scheme.surface,indicatorColor:scheme.secondaryContainer,
      labelTextStyle:WidgetStateProperty.all(TextStyle(color:scheme.onSurface,fontSize:11,fontWeight:FontWeight.w700))),
    dividerTheme:DividerThemeData(color:scheme.outlineVariant),
    listTileTheme:ListTileThemeData(iconColor:scheme.onSurfaceVariant,textColor:scheme.onSurface),
    cardTheme:CardThemeData(color:scheme.surface,elevation:0,margin:EdgeInsets.zero,shape:RoundedRectangleBorder(borderRadius:BorderRadius.circular(18))),
    inputDecorationTheme:InputDecorationTheme(filled:true,fillColor:scheme.surfaceContainerLow,
      border:OutlineInputBorder(borderRadius:BorderRadius.circular(14)),contentPadding:const EdgeInsets.all(16)),
    snackBarTheme:const SnackBarThemeData(behavior:SnackBarBehavior.floating),
    filledButtonTheme:FilledButtonThemeData(style:FilledButton.styleFrom(minimumSize:const Size(48,48))));
}

class PusulaSkeleton extends StatelessWidget {
  const PusulaSkeleton({super.key});
  @override Widget build(BuildContext context) {
    final c=Theme.of(context).colorScheme;
    return Semantics(label:'Veriler yükleniyor',liveRegion:true,child:ListView(padding:const EdgeInsets.all(20),children:[
      for(final h in [32.0,16.0,112.0,112.0,112.0]) Padding(padding:const EdgeInsets.only(bottom:16),child:Container(height:h,decoration:BoxDecoration(color:c.surfaceContainerHighest,borderRadius:BorderRadius.circular(16))))
    ]));
  }
}
class PusulaEmpty extends StatelessWidget {
  const PusulaEmpty({super.key,required this.title,required this.description,required this.icon,this.action});
  final String title,description; final IconData icon; final Widget? action;
  @override Widget build(BuildContext context) => Card(child:Padding(padding:const EdgeInsets.all(24),child:Column(mainAxisSize:MainAxisSize.min,children:[
    CircleAvatar(radius:34,backgroundColor:Theme.of(context).colorScheme.primaryContainer,child:Icon(icon,size:32,color:Theme.of(context).colorScheme.onPrimaryContainer)),
    const SizedBox(height:12),Text(title,textAlign:TextAlign.center,style:Theme.of(context).textTheme.titleMedium),
    const SizedBox(height:8),Text(description,textAlign:TextAlign.center),if(action!=null)...[const SizedBox(height:12),action!]])));
}

Future<void> showPendingOperations(BuildContext context,PusulaApi api,Future<void> Function() refresh) async {
  try {
    final items=await api.pendingOperations();if(!context.mounted)return;
    final choice=await showDialog<Map<String,dynamic>>(context:context,builder:(ctx)=>AlertDialog(title:const Text('Bekleyen işlemler'),content:SizedBox(width:380,height:items.isEmpty?90:320,child:items.isEmpty?const Text('Bekleyen işlem yok. Eski ölçüm taslakları varsa konu ekranından çözümleyin.'):ListView(shrinkWrap:true,children:[for(final item in items) ListTile(title:Text('${item['label']}'),subtitle:Text('${(item['body'] as Map)['title']??(item['body'] as Map)['subject']??(item['body'] as Map)['type']??''} ${(item['body'] as Map)['date']??''}\n${item['blocked']==true?'Çakışma: ${item['error']}':'Sunucu onayı bekliyor · ${item['created']}'}'),trailing:Wrap(children:[if(item['blocked']!=true&&items.first['id']==item['id'])IconButton(tooltip:'Tekrar gönder',icon:const Icon(Icons.cloud_upload_outlined),onPressed:()=>Navigator.pop(ctx,{'id':item['id'],'send':true})),IconButton(tooltip:'Kuyruktan kaldır',icon:const Icon(Icons.delete_outline),onPressed:()=>Navigator.pop(ctx,{'id':item['id'],'send':false}))]))])),actions:[if(items.isNotEmpty&&items.first['blocked']!=true) TextButton(onPressed:()=>Navigator.pop(ctx,{'all':true}),child:const Text('Sırayla gönder')),TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Kapat'))]));
    if(choice==null||!context.mounted)return;
    if(choice['all']==true){final n=await api.retryPendingOperations();await refresh();if(context.mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$n işlem sunucuda doğrulandı. Kalanları kuyruktan inceleyin.')));}
    else if(choice['send']==true){await api.retryOperation('${choice['id']}');await refresh();if(context.mounted)ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:Text('İşlem sunucuda doğrulandı.')));}
    else {
      final confirmed=await showDialog<bool>(context:context,builder:(ctx)=>AlertDialog(title:const Text('Yerel kaydı kaldır?'),content:const Text('Bu işlem sunucudaki bir kaydı silmez. Yanıtı kaybolmuş bir işlem sunucuda kaydedilmiş olabilir.'),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),TextButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Kaldır'))]));
      if(confirmed==true)await api.discardOperation('${choice['id']}');
    }
  } catch(e){if(context.mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}
}

Future<bool> confirmTaskSwipe(BuildContext context,bool done) async {
  await HapticFeedback.selectionClick();if(!context.mounted)return false;
  return await showDialog<bool>(context:context,builder:(ctx)=>AlertDialog(title:Text(done?'Görevi tamamla?':'Görevi yeniden aç?'),content:Text(done?'Tamamlama, öğrenme onayı değildir.':'Varsa ölçüm sonucu geçmişe taşınır.'),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Onayla'))]))??false;
}

class QuestionCounter extends StatelessWidget {
  const QuestionCounter({super.key, required this.label,required this.controller,required this.maximum});
  final String label;
  final TextEditingController controller;
  final int maximum;
  void change(int delta) {
    final value=((int.tryParse(controller.text)??0)+delta).clamp(0,maximum);
    controller.text='$value';
    HapticFeedback.selectionClick();
  }
  @override Widget build(BuildContext context)=>Column(children:[Row(children:[
    IconButton(tooltip:'$label azalt',onPressed:()=>change(-1),icon:const Icon(Icons.remove_circle_outline)),
    Expanded(child:TextField(controller:controller,keyboardType:TextInputType.number,
      inputFormatters:[FilteringTextInputFormatter.digitsOnly],decoration:InputDecoration(labelText:label))),
    IconButton(tooltip:'$label artır',onPressed:()=>change(1),icon:const Icon(Icons.add_circle_outline)),
  ]),Wrap(spacing:6,children:[for(final delta in [5,10,20]) OutlinedButton(onPressed:()=>change(delta),child:Text('+$delta'))])]);
}

/// Compact skeleton preserves the existing page while refreshing.
class PusulaRefreshSkeleton extends StatelessWidget {
  const PusulaRefreshSkeleton({super.key});
  @override Widget build(BuildContext context) => Semantics(
    label:'Veriler güncelleniyor',liveRegion:true,child:Padding(
      padding:const EdgeInsets.symmetric(vertical:8),child:Row(children:[
        for(var i=0;i<3;i++) Expanded(child:Padding(padding:const EdgeInsets.symmetric(horizontal:3),
          child:Container(height:12,decoration:BoxDecoration(color:Theme.of(context).colorScheme.surfaceContainerHighest,borderRadius:BorderRadius.circular(8)))))
      ])));
}
