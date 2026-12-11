package app.pusulayks.mobile

import android.Manifest
import android.app.Activity
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import android.util.Base64
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.max
import kotlin.math.roundToInt

class MainActivity : FlutterActivity() {
    private val workspaceStore by lazy { EncryptedWorkspaceStore(this) }
    private var photoResult: MethodChannel.Result? = null
    private var cameraFile: File? = null
    private var notificationResult: MethodChannel.Result? = null
    private var pendingTimes: List<Long> = emptyList()
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        File(cacheDir,"camera").listFiles()?.filter { System.currentTimeMillis()-it.lastModified()>3600000 }?.forEach { it.delete() }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "app.pusulayks.mobile/native").setMethodCallHandler { call, result ->
            when(call.method) {
                "cachePut", "cacheGet", "cacheClear" -> {
                    try { when(call.method) {
                        "cachePut" -> {workspaceStore.put(requireNotNull(call.argument<String>("key")),requireNotNull(call.argument<String>("value")));result.success(null)}
                        "cacheGet" -> result.success(workspaceStore.get(requireNotNull(call.argument<String>("key"))))
                        else -> {workspaceStore.clear();result.success(null)}
                    } }catch(e:Exception){result.error("CACHE","Yerel şifreli veri deposu işlemi başarısız.",null)}
                }
                "pushToken" -> {
                    if (Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED) {
                        if(call.argument<Boolean>("askPermission")==true) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS),803)
                        result.error("PERMISSION","Bildirim iznini verip yeniden deneyin.",null)
                    } else try {
                        if (com.google.firebase.FirebaseApp.getApps(this).isEmpty()) throw IllegalStateException()
                        com.google.firebase.messaging.FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
                            if(task.isSuccessful) result.success(task.result) else result.error("FCM","Cihaz kaydı alınamadı.",null)
                        }
                    } catch(e: Exception) { result.error("FCM","Firebase yapılandırılmamış.",null) }
                }
                "pushDelete" -> {
                    try { com.google.firebase.messaging.FirebaseMessaging.getInstance().deleteToken().addOnCompleteListener { t -> if(t.isSuccessful)result.success(null) else result.error("FCM","Cihaz token iptali tamamlanmadı.",null) } }
                    catch(e:Exception){result.success(null)}
                }
                "photo" -> {
                    if (photoResult != null) { result.error("BUSY", "Fotoğraf seçici açık.", null); return@setMethodCallHandler }
                    photoResult = result
                    try {
                        val camera = call.argument<Boolean>("camera") == true
                        val intent = if(camera) {
                            val dir = File(cacheDir, "camera").apply { mkdirs() }
                            val file = File.createTempFile("question-", ".jpg", dir); cameraFile = file
                            val uri = FileProvider.getUriForFile(this, "$packageName.camera", file)
                            Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
                                putExtra(MediaStore.EXTRA_OUTPUT, uri)
                                clipData = android.content.ClipData.newRawUri("photo", uri)
                                addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
                            }
                        } else Intent(Intent.ACTION_OPEN_DOCUMENT).apply { type="image/*"; addCategory(Intent.CATEGORY_OPENABLE) }
                        startActivityForResult(intent, 801)
                    } catch(e: Exception) { cameraFile?.delete(); cameraFile=null; photoResult=null; result.error("PHOTO", "Kamera veya galeri açılamadı.", null) }
                }
                "reminders" -> {
                    if(notificationResult!=null){result.error("BUSY","Bildirim izni bekleniyor.",null);return@setMethodCallHandler}
                    val times=(call.argument<List<Number>>("times") ?: emptyList()).map { it.toLong() }
                    if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED) {
                        if(call.argument<Boolean>("askPermission")==false){result.success(false);return@setMethodCallHandler}
                        notificationResult=result;pendingTimes=times
                        requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS),802)
                    } else { ReminderReceiver.schedule(this,times);result.success(true) }
                }
                "cancelReminders" -> { pendingTimes=emptyList();notificationResult?.success(false);notificationResult=null;ReminderReceiver.cancel(this);result.success(null) }
                else -> result.notImplemented()
            }
        }
    }
    override fun onRequestPermissionsResult(requestCode:Int, permissions:Array<out String>, grantResults:IntArray) {
        super.onRequestPermissionsResult(requestCode,permissions,grantResults)
        if(requestCode==802){
            val allowed=grantResults.firstOrNull()==PackageManager.PERMISSION_GRANTED
            if(allowed&&notificationResult!=null) ReminderReceiver.schedule(this,pendingTimes)
            notificationResult?.success(allowed);notificationResult=null;pendingTimes=emptyList()
        }
    }
    override fun onActivityResult(requestCode:Int,resultCode:Int,data:Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        if(requestCode!=801)return
        val result=photoResult;photoResult=null
        val file=cameraFile;cameraFile=null
        if(result==null || resultCode!=Activity.RESULT_OK) { file?.delete();result?.success(null);return }
        val uri=if(file!=null) Uri.fromFile(file) else data?.data
        if(uri==null){file?.delete();result.error("PHOTO","Görsel seçilmedi.",null);return}
        Thread {
            try {
                val encoded=compress(uri)
                runOnUiThread { result.success(encoded) }
            } catch(e:Exception){runOnUiThread { result.error("PHOTO","Görsel işlenemedi. JPEG veya PNG seçin.",null) }}
            finally {file?.delete()}
        }.start()
    }
    private fun compress(uri:Uri):String {
        val bounds=BitmapFactory.Options().apply{inJustDecodeBounds=true}
        contentResolver.openInputStream(uri)?.use{BitmapFactory.decodeStream(it,null,bounds)}
        require(bounds.outWidth>0&&bounds.outHeight>0&&bounds.outWidth<=32000&&bounds.outHeight<=32000)
        var sample=1
        while(max(bounds.outWidth,bounds.outHeight)/sample>3200) sample*=2
        var bitmap=contentResolver.openInputStream(uri)?.use{BitmapFactory.decodeStream(it,null,BitmapFactory.Options().apply{inSampleSize=sample})}?:error("decode")
        try {
            if(Build.VERSION.SDK_INT>=24){
                val orientation=try {contentResolver.openInputStream(uri)?.use {ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION,ExifInterface.ORIENTATION_NORMAL)} ?: ExifInterface.ORIENTATION_NORMAL} catch(_:Exception){ExifInterface.ORIENTATION_NORMAL}
                val matrix=Matrix()
                when(orientation){
                    ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> matrix.setScale(-1f,1f)
                    ExifInterface.ORIENTATION_ROTATE_180 -> matrix.setRotate(180f)
                    ExifInterface.ORIENTATION_FLIP_VERTICAL -> matrix.setScale(1f,-1f)
                    ExifInterface.ORIENTATION_TRANSPOSE -> {matrix.setRotate(90f);matrix.postScale(-1f,1f)}
                    ExifInterface.ORIENTATION_ROTATE_90 -> matrix.setRotate(90f)
                    ExifInterface.ORIENTATION_TRANSVERSE -> {matrix.setRotate(-90f);matrix.postScale(-1f,1f)}
                    ExifInterface.ORIENTATION_ROTATE_270 -> matrix.setRotate(-90f)
                }
                if(!matrix.isIdentity){val oriented=Bitmap.createBitmap(bitmap,0,0,bitmap.width,bitmap.height,matrix,true);if(oriented!==bitmap){bitmap.recycle();bitmap=oriented}}
            }
            val ratio=1600.0/max(bitmap.width,bitmap.height)
            if(ratio<1){val scaled=Bitmap.createScaledBitmap(bitmap,max(1,(bitmap.width*ratio).roundToInt()),max(1,(bitmap.height*ratio).roundToInt()),true);if(scaled!==bitmap){bitmap.recycle();bitmap=scaled}}
            // JPEG encoding strips image metadata. Lower quality/size until the upload limit fits.
            var quality=80
            while(true){
                val out=ByteArrayOutputStream();check(bitmap.compress(Bitmap.CompressFormat.JPEG,quality,out))
                val bytes=out.toByteArray();if(bytes.size<=1024*1024)return Base64.encodeToString(bytes,Base64.NO_WRAP)
                if(quality>45)quality-=10 else {val scaled=Bitmap.createScaledBitmap(bitmap,max(1,bitmap.width*3/4),max(1,bitmap.height*3/4),true);if(scaled===bitmap)error("size");bitmap.recycle();bitmap=scaled;quality=80}
            }
        } finally {bitmap.recycle()}
    }
}

/** Generic local notifications: no student name, subject, or notes on lock screen. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context:Context,intent:Intent) {
        if(Build.VERSION.SDK_INT>=33&&context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)return
        val nm=context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if(Build.VERSION.SDK_INT>=26) nm.createNotificationChannel(NotificationChannel("pusula_reminders","Pusula hatırlatıcıları",NotificationManager.IMPORTANCE_LOW))
        val launch=PendingIntent.getActivity(context,0,Intent(context,MainActivity::class.java),PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val builder=if(Build.VERSION.SDK_INT>=26)android.app.Notification.Builder(context,"pusula_reminders") else android.app.Notification.Builder(context)
        nm.notify(intent.getIntExtra("id",0),builder.setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("Pusula YKS").setContentText("Planlanan çalışmanı veya görüşmeni kontrol et.").setContentIntent(launch).setAutoCancel(true).setVisibility(android.app.Notification.VISIBILITY_PRIVATE).setDefaults(0).build())
    }
    companion object {
        private fun alarm(context:Context,id:Int):PendingIntent=PendingIntent.getBroadcast(context,id,Intent(context,ReminderReceiver::class.java).putExtra("id",id),PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        private fun prefs(context:Context)=context.getSharedPreferences("pusula_generic_reminders",Context.MODE_PRIVATE)
        private fun clearAlarms(context:Context){val am=context.getSystemService(Context.ALARM_SERVICE) as AlarmManager;for(i in 0 until 64){am.cancel(alarm(context,i))};(context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancelAll()}
        fun cancel(context:Context){prefs(context).edit().clear().commit();clearAlarms(context)}
        fun schedule(context:Context,times:List<Long>){
            clearAlarms(context)
            val future=times.filter{it>System.currentTimeMillis()}.distinct().sorted().take(64)
            // Only timestamps; no account, subject, or personal content is persisted.
            prefs(context).edit().putString("times",future.joinToString(",")).commit()
            val am=context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
            future.forEachIndexed{i,t->if(Build.VERSION.SDK_INT>=23)am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,t,alarm(context,i)) else am.set(AlarmManager.RTC_WAKEUP,t,alarm(context,i))}
        }
        fun restore(context:Context){
            if(Build.VERSION.SDK_INT>=33&&context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED){cancel(context);return}
            val times=prefs(context).getString("times",null)?:return
            schedule(context,times.split(",").mapNotNull{it.toLongOrNull()})
        }
    }
}
class ReminderBootReceiver : BroadcastReceiver() {
    override fun onReceive(context:Context,intent:Intent){if(intent.action==Intent.ACTION_BOOT_COMPLETED)ReminderReceiver.restore(context)}
}
