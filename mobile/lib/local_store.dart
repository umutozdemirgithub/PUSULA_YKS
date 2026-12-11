import 'dart:convert';
import 'package:cryptography/cryptography.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:sqflite/sqflite.dart';

/// Encrypted record store, not a plaintext SQLite cache. The OS key store
/// holds the encryption key; the database holds only opaque AES-GCM records.
class LocalStore {
  LocalStore(this.storage);
  final FlutterSecureStorage storage;
  static const keyName='pusula_local_record_key';
  final cipher=AesGcm.with256bits();
  Future<Database> _open(String name) async => openDatabase('${await getDatabasesPath()}/$name',singleInstance:false,version:1,onCreate:(db,_) async {
    await db.execute('CREATE TABLE records (k TEXT PRIMARY KEY, v TEXT NOT NULL)');
  });
  // A separate database transaction provides a crash-released lock across
  // foreground and WorkManager engines. Never use the record DB for this lock.
  Future<T> serialized<T>(Future<T> Function() action) async {
    final db=await _open('pusula_sync_gate.sqlite');
    try{return await db.transaction((tx) async {
      await tx.rawInsert("INSERT OR REPLACE INTO records VALUES('gate','1')");
      return action();
    },exclusive:true);}finally{await db.close();}
  }
  Future<SecretKey> _key(DatabaseExecutor db,{required bool create}) async {
    final raw=await storage.read(key:keyName);
    if(raw!=null)return SecretKey(base64Decode(raw));
    if(!create || (Sqflite.firstIntValue(await db.rawQuery('SELECT COUNT(*) FROM records'))??0)>0){throw StateError('Yerel şifreleme anahtarı bulunamadı.');}
    final key=await cipher.newSecretKey();
    await storage.write(key:keyName,value:base64Encode(await key.extractBytes()));
    return key;
  }
  Future<String> _seal(String id,String value,SecretKey key) async {
    final box=await cipher.encrypt(utf8.encode(value),secretKey:key,aad:utf8.encode(id));
    return base64Encode(box.concatenation());
  }
  Future<String> _unseal(String id,String value,SecretKey key) async {
    final box=SecretBox.fromConcatenation(base64Decode(value),nonceLength:12,macLength:16);
    return utf8.decode(await cipher.decrypt(box,secretKey:key,aad:utf8.encode(id)));
  }
  Future<String?> read(String id) async {
    final db=await _open('pusula_private_records.sqlite');
    try{return await db.transaction((tx) async {
      final rows=await tx.query('records',where:'k=?',whereArgs:[id]);
      if(rows.isNotEmpty)return _unseal(id,rows.single['v'] as String,await _key(tx,create:false));
      // Lazy migration; do not delete the previous copy until commit.
      final old=await storage.read(key:id);
      if(old!=null){await tx.insert('records',{'k':id,'v':await _seal(id,old,await _key(tx,create:true))});}
      return old;
    },exclusive:true).then((value) async {
      // Migration keeps the legacy copy if cleanup fails; SQLite wins.
      if(value!=null){try{await storage.delete(key:id);}catch(_) {}}
      return value;
    });}finally{await db.close();}
  }
  Future<void> write(String id,String value) async {
    final db=await _open('pusula_private_records.sqlite');
    try{await db.transaction((tx) async {
      final sealed=await _seal(id,value,await _key(tx,create:true));
      await tx.insert('records',{'k':id,'v':sealed},conflictAlgorithm:ConflictAlgorithm.replace);
    },exclusive:true);}finally{await db.close();}
    try{await storage.delete(key:id);}catch(_) {}
  }
  Future<void> delete(String id) async {
    // Remove old copy first: a failed deletion cannot resurrect stale data.
    await storage.delete(key:id);
    final db=await _open('pusula_private_records.sqlite');
    try{await db.delete('records',where:'k=?',whereArgs:[id]);}finally{await db.close();}
  }
  Future<Set<String>> keys() async {
    final db = await _open('pusula_private_records.sqlite');
    try {
      return (await db.query('records',columns:['k'])).map((row)=>row['k'] as String).toSet();
    } finally { await db.close(); }
  }
  Future<void> clearPrefix(String prefix) async {
    for(final k in (await storage.readAll()).keys.where((k)=>k.startsWith(prefix))){await storage.delete(key:k);}
    final db=await _open('pusula_private_records.sqlite');
    try{await db.delete('records',where:'substr(k,1,?)=?',whereArgs:[prefix.length,prefix]);}finally{await db.close();}
  }
}
