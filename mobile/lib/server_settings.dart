import 'package:flutter/material.dart';
import 'api.dart';

class ServerSettingsPage extends StatefulWidget {
  const ServerSettingsPage({super.key, required this.api});
  final PusulaApi api;
  @override
  State<ServerSettingsPage> createState()=>_ServerSettingsPageState();
}

class _ServerSettingsPageState extends State<ServerSettingsPage> {
  late final address = TextEditingController(text:widget.api.serverAddress);
  bool busy=false;
  String? feedback;
  bool success=false;
  @override
  void dispose(){address.dispose();super.dispose();}

  Future<void> run({required bool save}) async {
    if(busy)return;
    setState((){busy=true;feedback=null;success=false;});
    try {
      final candidate=PusulaApi.validateServerAddress(address.text);
      if(save) {
        String? current;
        try {current=PusulaApi.validateServerAddress(widget.api.serverAddress,debugHttp:true);}catch(_) { /* Replace invalid address. */ }
        if(candidate==current) {
          if(mounted) Navigator.of(context).pop(false);
          return;
        }
        await widget.api.changeServerAddress(candidate);
        if(mounted) Navigator.of(context).pop(true);
      } else {
        final version=await widget.api.probeServer(candidate);
        if(mounted)setState((){success=true;feedback='Bağlantı başarılı · Pusula YKS v$version';});
      }
    } catch(e) {
      if(mounted)setState(()=>feedback='$e');
    } finally {if(mounted)setState(()=>busy=false);}
  }

  @override
  Widget build(BuildContext context)=>PopScope(
    canPop:!busy,
    child:Scaffold(appBar:AppBar(title:const Text('Sunucu ayarları')),
      body:SafeArea(child:ListView(padding:const EdgeInsets.all(20),children:[
        const Text('Sunucu bağlantısı',style:TextStyle(fontSize:24,fontWeight:FontWeight.w800)),
        const SizedBox(height:8),
        const Text('Tailscale HTTPS veya kendi güvenilir sunucunuzun kök adresini girin.'),
        const SizedBox(height:20),
        TextField(key:const Key('server-address'),controller:address,enabled:!busy,
          keyboardType:TextInputType.url,autocorrect:false,enableSuggestions:false,
          onChanged:(_)=>setState((){feedback=null;success=false;}),
          decoration:const InputDecoration(labelText:'Sunucu adresi',prefixIcon:Icon(Icons.dns_outlined))),
        const SizedBox(height:12),
        const Text('Adres değişirse mevcut oturum kapatılır. Bekleyen çevrimdışı kayıtlar varsa geçiş engellenir. Yalnızca güvendiğiniz sunucuyu seçin.'),
        const SizedBox(height:16),
        OutlinedButton.icon(onPressed:busy?null:()=>run(save:false),icon:const Icon(Icons.wifi_find),label:const Text('Bağlantıyı test et')),
        const SizedBox(height:8),
        FilledButton.icon(onPressed:busy?null:()=>run(save:true),icon:const Icon(Icons.save_outlined),label:const Text('Kaydet ve bağlan')),
        if(busy)const Padding(padding:EdgeInsets.all(16),child:LinearProgressIndicator()),
        if(feedback!=null)Padding(padding:const EdgeInsets.only(top:12),child:Text(feedback!,style:TextStyle(color:success?Theme.of(context).colorScheme.primary:Theme.of(context).colorScheme.error))),
        const SizedBox(height:16),
        const Text('HTTPS önerilir. Yerel HTTP yalnızca Debug testinde kullanılabilir. Sağlık kontrolü sunucunun güvenilir olduğunu tek başına kanıtlamaz.'),
      ]))),
  );
}
