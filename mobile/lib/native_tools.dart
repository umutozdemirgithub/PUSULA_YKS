import 'dart:convert';
import 'package:flutter/services.dart';
import 'package:flutter/foundation.dart';
import 'package:image_picker/image_picker.dart';

/// Android system photo/camera and opt-in, generic local reminders.
class NativeTools {
  static const _channel=MethodChannel('app.pusulayks.mobile/native');
  static bool get android=>!kIsWeb&&defaultTargetPlatform==TargetPlatform.android;
  static bool get supported=>android||(!kIsWeb&&defaultTargetPlatform==TargetPlatform.iOS);
  static Future<Uint8List?> photo(bool camera) async {
    if(!supported)throw UnsupportedError('Bu cihazda fotoğraf seçici desteklenmiyor.');
    if(!android){final picked=await ImagePicker().pickImage(source:camera?ImageSource.camera:ImageSource.gallery,maxWidth:1600,maxHeight:1600,imageQuality:80,requestFullMetadata:false);if(picked==null)return null;if(await picked.length()>1048576)throw StateError('Fotoğraf 1 MB sınırını aşıyor.');return picked.readAsBytes();}
    final result=await _channel.invokeMethod<String>('photo',{'camera':camera});
    return result==null?null:base64Decode(result);
  }
  static Future<bool> reminders(List<int> times,{bool askPermission=true}) async {
    if(!android)return false;
    return await _channel.invokeMethod<bool>('reminders',{'times':times,'askPermission':askPermission})??false;
  }
  static Future<void> cachePut(String key,String value) => _channel.invokeMethod<void>('cachePut',{'key':key,'value':value});
  static Future<String?> cacheGet(String key) => _channel.invokeMethod<String>('cacheGet',{'key':key});
  static Future<void> cacheClear() async {if(android)await _channel.invokeMethod<void>('cacheClear');}
  static Future<String?> pushToken({bool askPermission=false}) async {
    if(!android)return null;
    return _channel.invokeMethod<String>('pushToken',{'askPermission':askPermission});
  }
  static Future<void> pushDelete() async {
    if(android)await _channel.invokeMethod<void>('pushDelete');
  }
  static Future<void> cancelReminders() async {
    if(android) {try{await _channel.invokeMethod<void>('cancelReminders');}catch(_) {}}
  }
}
