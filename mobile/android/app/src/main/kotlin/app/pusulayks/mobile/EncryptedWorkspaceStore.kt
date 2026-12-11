package app.pusulayks.mobile

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.KeyStore
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Cache only. Pending academic mutations remain in the existing durable outbox. */
class EncryptedWorkspaceStore(context: Context) : SQLiteOpenHelper(context.applicationContext, "workspace-cache.db", null, 1) {
    private val alias = "pusula-workspace-cache-aes"
    override fun onCreate(db: SQLiteDatabase) { db.execSQL("CREATE TABLE entries(k TEXT PRIMARY KEY, iv BLOB NOT NULL, cipher BLOB NOT NULL, stamp INTEGER NOT NULL)") }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) { db.execSQL("DELETE FROM entries") }
    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply { init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build()) }.generateKey()
    }
    private fun storageId(id:String):String = MessageDigest.getInstance("SHA-256").digest(id.toByteArray(Charsets.UTF_8)).joinToString(""){ "%02x".format(it.toInt() and 255) }
    @Synchronized fun put(id: String, text: String) {
        require(id.length <= 2048 && text.toByteArray(Charsets.UTF_8).size <= 2*1024*1024)
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()); updateAAD(id.toByteArray(Charsets.UTF_8)) }
        val values = ContentValues().apply { put("k",storageId(id));put("iv",c.iv);put("cipher",c.doFinal(text.toByteArray(Charsets.UTF_8)));put("stamp",System.currentTimeMillis()) }
        writableDatabase.beginTransaction()
        try { check(writableDatabase.insertWithOnConflict("entries",null,values,SQLiteDatabase.CONFLICT_REPLACE)>=0);writableDatabase.execSQL("DELETE FROM entries WHERE k IN (SELECT k FROM entries ORDER BY stamp DESC LIMIT -1 OFFSET 80)");writableDatabase.setTransactionSuccessful() }
        finally { writableDatabase.endTransaction() }
    }
    @Synchronized fun get(id: String): String? {
        readableDatabase.query("entries",arrayOf("iv","cipher"),"k=?",arrayOf(storageId(id)),null,null,null).use { cur ->
            if (!cur.moveToFirst()) return null
            val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,cur.getBlob(0)));updateAAD(id.toByteArray(Charsets.UTF_8)) }
            return String(c.doFinal(cur.getBlob(1)),Charsets.UTF_8)
        }
    }
    @Synchronized fun clear() { writableDatabase.delete("entries",null,null);KeyStore.getInstance("AndroidKeyStore").apply { load(null);deleteEntry(alias) } }
}
