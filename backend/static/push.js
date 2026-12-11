'use strict';
const pushSettingsBase=v1Settings;
v1Settings=function(){return pushSettingsBase()+(!offlineView?'<section class="card"><h2>Uzaktan bildirimler</h2><p>Yeni görev, mesaj ve inceleme olayları için cihaz aboneliği. Sunucu sağlayıcısı yapılandırılmış olmalıdır. Kilit ekranına kişisel akademik veri gönderilmez.</p><div class="actions"><button class="btn primary" data-push-enable>Bu tarayıcıda etkinleştir</button><button class="btn" data-push-disable>Bu tarayıcıda kapat</button></div><p data-push-state role="status"></p></section>':'')};
async function pushBrowser(enable){
 if(!('serviceWorker'in navigator)||!('PushManager'in window)||!('Notification'in window))throw Error('Tarayıcı Web Push desteklemiyor.');
 const who=state.me;const reg=await navigator.serviceWorker.getRegistration('/');if(!reg?.active)throw Error('Service Worker henüz etkin değil. Sayfayı yeniden açın.');
 let sub=await reg.pushManager.getSubscription();
 if(!enable){if(sub)await sub.unsubscribe();if(state.me!==who)throw Error('Oturum değişti.');const status=await doReq('/api/v1/push/status');for(const d of status.devices.filter(x=>x.provider==='web'))await doReq('/api/v1/push/devices/'+encodeURIComponent(d.id),{method:'DELETE'});return 'Tarayıcı bildirimi kapatıldı. Bu oturuma ait Web Push kayıtları iptal edildi.';}
 const cfg=await doReq('/api/v1/push/config');if(!cfg.web)throw Error('Sunucu Web Push için yapılandırılmamış.');
 if(await Notification.requestPermission()!=='granted')throw Error('Bildirim izni verilmedi.');
 const key=Uint8Array.from(atob(cfg.vapidPublic.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-cfg.vapidPublic.length%4)%4)),c=>c.charCodeAt(0));
 if(!sub)sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
 if(state.me!==who)throw Error('Oturum değişti.');const data=sub.toJSON();await post('/api/v1/push/devices',{provider:'web',endpoint:data.endpoint,keys:data.keys});return 'Cihaz kaydedildi. Gerçek bildirim teslimi sağlayıcı ve cihaz testine bağlıdır.';
}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-push-enable],[data-push-disable]');if(!b||offlineView)return;e.preventDefault();b.disabled=true;try{const m=await pushBrowser(b.hasAttribute('data-push-enable'));toast(m)}catch(err){toast(err.message)}finally{b.disabled=false}});
