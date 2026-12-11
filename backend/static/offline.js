'use strict';
// Offline web vault is opt-in, encrypted with a separate passphrase. No API
// responses in CacheStorage; no authentication token in this vault.
const offlineVaultKey='pusula-offline-vault';
const offlineMaxAge=24*60*60*1000;
let offlineView=false,offlineTime=null;
let vaultSession=null,vaultRenewing=false;
function lockVaultSession(){vaultSession=null}
function rememberVaultSession(pass,user){vaultSession={pass,id:user.id,role:user.role,stamp:Date.now()}}
async function enrichOfflineArchive(data,user){
 if(user?.role!=='student'||!data.students?.[0]?.id)return data;
 const catalog=await doReq(`/api/v1/coaching/students/${encodeURIComponent(data.students[0].id)}/catalog`);
 if(!Array.isArray(catalog))throw Error('Müfredat arşivi alınamadı.');
 const workspace=await doReq('/api/v1/coaching/workspace');
 if(!Array.isArray(workspace.checkins))throw Error('Check-in arşivi alınamadı.');
 // Optional extra workspace reads: a failed module does not destroy the existing archive.
 const sid=encodeURIComponent(data.students[0].id),extras={};
 for(const [key,path] of [['ecosystem',`/api/v1/ecosystem/students/${sid}/workspace`],['messages',`/api/v1/ecosystem/students/${sid}/messages`],['matrix',`/api/v1/advanced/students/${sid}/resource-matrix`]]){
  try{extras[key]=await doReq(path)}catch{}
 }
 // Keep the private archive small. A failed download does not invalidate the rest.
 extras.errorPhotos=[];let photoBytes=0;
 if(typeof fetch==='function')for(const row of (workspace.errors||[]).filter(r=>r.student_id===data.students[0].id&&r.has_image).slice(0,8)){
  try{const res=await fetch(`/api/v1/coaching/errors/${encodeURIComponent(row.id)}/image`,{credentials:'same-origin',cache:'no-store'});if(!res.ok)continue;const bytes=new Uint8Array(await res.arrayBuffer());if(bytes.length<3||bytes[0]!==255||bytes[1]!==216||bytes[2]!==255||photoBytes+bytes.length>512*1024)continue;photoBytes+=bytes.length;extras.errorPhotos.push({id:row.id,note:row.note||'',jpeg:bytes64(bytes)})}catch{}
 }
 return {...data,offlineExtras:extras,offlineCatalog:catalog,offlineCheckinRevisions:Object.fromEntries(workspace.checkins.filter(x=>x.student_id===data.students[0].id).map(x=>[x.day,x.revision]))};
}
async function renewVault(data,user=state.me){
 const v=vaultSession;if(!v||vaultRenewing||offlineView||!user||user.id!==v.id||user.role!==v.role||Date.now()-v.stamp<300000||!readVault()||!navigator.locks)return false;
 vaultRenewing=true;try{return await navigator.locks.request(offlineVaultKey,async()=>{
  const raw=localStorage.getItem(offlineVaultKey);if(!raw||vaultSession!==v||state.me!==user)return false;
  const old=await unsealWorkspace(v.pass,JSON.parse(raw),true);if(old.user.id!==v.id||old.user.role!==v.role)return false;
  const archive=await sealWorkspace(v.pass,user,await enrichOfflineArchive(data,user));if(vaultSession!==v||state.me!==user||localStorage.getItem(offlineVaultKey)!==raw)return false;
  localStorage.setItem(offlineVaultKey,JSON.stringify(archive));v.stamp=Date.now();return true;
 })}catch{ return false }finally{vaultRenewing=false}
}
const bytes64=bytes=>btoa(Array.from(new Uint8Array(bytes),b=>String.fromCharCode(b)).join(''));
const from64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function readVault(){try{return JSON.parse(localStorage.getItem(offlineVaultKey)||'null')}catch{return null}}
function eraseVault(){lockVaultSession();try{localStorage.removeItem(offlineVaultKey)}catch{}}
function vaultAvailable(){return !!globalThis.crypto?.subtle && !!readVault()}
async function vaultKey(pass,salt){const raw=await crypto.subtle.importKey('raw',new TextEncoder().encode(pass),'PBKDF2',false,['deriveKey']);return crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:600000,hash:'SHA-256'},raw,{name:'AES-GCM',length:256},false,['encrypt','decrypt'])}
async function sealWorkspace(pass,user,data,stamp=Date.now()){
 if(pass.length<12)throw Error('En az 12 karakterli ayrı bir çevrimdışı parola kullanın.');
 const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
 const key=await vaultKey(pass,salt),encoded=new TextEncoder().encode(JSON.stringify({user,data,stamp}));
 const cipher=await crypto.subtle.encrypt({name:'AES-GCM',iv},key,encoded);
 return {format:1,salt:bytes64(salt),iv:bytes64(iv),cipher:bytes64(cipher)};
}
async function unsealWorkspace(pass,vault,allowExpired=false){
 if(vault?.format!==1)throw Error('Çevrimdışı arşiv geçersiz.');
 const key=await vaultKey(pass,from64(vault.salt));
 const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:from64(vault.iv)},key,from64(vault.cipher));
 const payload=JSON.parse(new TextDecoder().decode(plain));
 const age=Date.now()-payload.stamp;
 if(!Number.isFinite(age)||age<0||(!allowExpired&&age>=offlineMaxAge))throw Error('Çevrimdışı arşivin süresi doldu.');
 if(!['coach','assistant','student','parent'].includes(payload.user?.role)||!Array.isArray(payload.data?.students))throw Error('Arşiv geçersiz.');
 return payload;
}
function offlineLanding(){
 lockVaultSession();if(typeof lockOutbox==='function')lockOutbox();state.me=null;state.data=null;offlineView=false;offlineTime=null;document.querySelector('.milestone-message')?.remove();
 showAuth();
 document.querySelector('.auth-card')?.insertAdjacentHTML('afterbegin',`<section class="offline-entry" role="status"><h3>Sunucuya ulaşılamıyor</h3><p>Bağlantıyı yeniden deneyebilir${vaultAvailable()?' veya bu cihazda önceden kaydettiğiniz şifreli çalışma alanını açabilirsiniz.':'siniz. Bu cihazda kullanılabilir çevrimdışı arşiv yok.'}</p><button type="button" class="btn" data-offline-reconnect>Yeniden bağlan</button>${vaultAvailable()?'<form id="offlineUnlock"><label for="offlinePass">Çevrimdışı parola</label><input class="input" id="offlinePass" type="password" required autocomplete="off"><button class="btn primary" type="submit">Çevrimdışı aç</button></form>':''}</section>`);
}
async function connectWorkspace(){
 const info=await doReq('/api/auth/me');state.me=info.user;state.data=await doReq('/api/v1/snapshot');offlineView=false;offlineTime=null;state.page='overview';state.selected='all';shell();
}
const offlineRenderBase=render;
render=function(){
 try{offlineRenderBase()}catch(error){console.error('Pusula render',error);const main=document.querySelector('#content');if(main)main.innerHTML=v1Empty('Bu ekran yüklenemedi. Bağlantıyı kontrol edip yeniden deneyin.','<button class="btn" data-refresh>Yenile</button>');toast('Ekran oluşturulamadı.');throw error}
 const main=document.querySelector('#content');if(!main)return;
 // Standard illustration and live status even for legacy empty blocks.
 main.querySelectorAll('.empty,.flow-empty').forEach(e=>{
  e.setAttribute('role','status');
  if(!e.querySelector('.empty-art')){const temp=document.createElement('template');temp.innerHTML=v1Empty('');const art=temp.content.querySelector('.empty-art');if(art)e.prepend(art);e.classList.add('experience-empty')}
 });
 if(!offlineView && state.page==='settings' && globalThis.crypto?.subtle){main.insertAdjacentHTML('beforeend',`<section class="card offline-vault"><h2>Çevrimdışı çalışma alanı</h2><p>Bu cihazda son sunucu onaylı veriyi ayrı bir parola ile şifreleyerek en fazla 24 saat saklayın. Ortak cihazlarda kullanmayın. Arşiv parolası bu oturumda açıkken çevrimiçi veriler en fazla beş dakikada bir yenilenir; yeniden girişte parolayı tekrar açın. Öğrenci bekleyen işlemleri ayrı şifreli kuyrukta saklayabilir. Çevrimdışı yetki iptali anında doğrulanamaz.</p><div class="actions"><button class="btn primary" data-offline-save>Şifreli arşiv oluştur / yenile</button><button class="btn" data-offline-erase>Yerel arşivi sil</button></div></section>`)}
 if(offlineView){
  if(Date.now()-offlineTime>=offlineMaxAge){offlineLanding();return}
  document.querySelector('#syncLabel').textContent='Çevrimdışı · '+new Date(offlineTime).toLocaleString('tr-TR');
  main.insertAdjacentHTML('afterbegin','<section class="offline-banner" role="status">Şifreli anlık görüntü · Sunucu verisi değişmiş olabilir. Öğrenci çevrimdışı giriş merkezinden kayıt hazırlayabilir. <button class="btn mini" data-offline-reconnect>Yeniden bağlan</button> <button class="btn mini" data-offline-lock>Arşivi kilitle</button></section>');
  // Keep navigation/filter controls; block writes and report downloads centrally.
  main.querySelectorAll('button[data-task-review],button[data-exam-review],button[data-work],button[data-open],button[data-vopen],button[data-measure],button[data-task-toggle],input[data-task-toggle],button[data-delete-task],a[href^="/api/"],button[data-vaction],button[data-flow],button[data-premium-action]').forEach(e=>{
    if(e.dataset.vaction==='profile'||e.dataset.flow==='navigate')return;
    if(e.tagName==='A'){e.removeAttribute('href');e.setAttribute('aria-disabled','true')}else{e.disabled=true;e.title='Çevrimdışı arşiv salt okunurdur.'}
  });
 }
};
const offlineShellBase=shell;
shell=function(){offlineShellBase();if(offlineView){document.querySelectorAll('[data-signout]').forEach(b=>{b.removeAttribute('data-signout');b.setAttribute('data-offline-lock','');b.textContent='Kilitle'});document.querySelectorAll('[data-refresh]').forEach(b=>{b.removeAttribute('data-refresh');b.setAttribute('data-offline-reconnect','')});document.querySelectorAll('[data-premium-command]').forEach(b=>b.disabled=true)}};
document.addEventListener('keydown',e=>{if(offlineView&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();e.stopImmediatePropagation()}},true);
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.hasAttribute('data-offline-save')){
  openModal('Şifreli çevrimdışı arşiv',`<form id="offlineSaveForm"><p>Sunucu hesabınızdan farklı, en az 12 karakterli bir parola seçin. Unutursanız arşivi açamazsınız.</p><label for="vaultPass">Çevrimdışı parola</label><input id="vaultPass" class="input" type="password" minlength="12" required autocomplete="new-password"><button class="btn primary" type="submit">Şifrele ve kaydet</button></form>`);
 }else if(b.hasAttribute('data-offline-erase')){eraseVault();toast('Yerel çevrimdışı arşiv silindi.');}
 else if(b.hasAttribute('data-offline-lock')){closeModal();offlineLanding();}
 else if(b.hasAttribute('data-offline-reconnect')){b.disabled=true;try{offlineView=false;state.me=null;state.data=null;await connectWorkspace();if(typeof syncOutbox==='function')await syncOutbox();toast('Sunucu bağlantısı doğrulandı.')}catch(err){if(err.network)offlineLanding();else showAuth();toast(err.message)}finally{if(b.isConnected)b.disabled=false}}
},true);
document.addEventListener('submit',async e=>{
 if(!['offlineSaveForm','offlineUnlock'].includes(e.target.id))return;
 e.preventDefault();e.stopImmediatePropagation();const form=e.target,b=form.querySelector('button');b.disabled=true;
 try{
  if(form.id==='offlineSaveForm'){
   const pass=form.querySelector('input').value,who=state.me;
   const data=await doReq('/api/v1/snapshot');const archive=await sealWorkspace(pass,who,await enrichOfflineArchive(data,who));
   if(state.me!==who)throw Error('Oturum değişti.');localStorage.setItem(offlineVaultKey,JSON.stringify(archive));rememberVaultSession(pass,who);closeModal();toast('Şifreli arşiv kaydedildi · 24 saat geçerli.');
  }else{
   const payload=await unsealWorkspace(form.querySelector('input').value,readVault());
   if(typeof unlockOutbox==='function'&&payload.user.role==='student'){try{await unlockOutbox(form.querySelector('input').value,payload.user)}catch(err){toast('Kuyruk ayrı parola veya hesapla korunuyor; kuyruğu açın.')}}
   rememberVaultSession(form.querySelector('input').value,payload.user);offlineView=true;offlineTime=payload.stamp;state.me=payload.user;state.data=payload.data;state.page='overview';state.selected='all';shell();
  }
 }catch(err){toast(form.id==='offlineUnlock'?'Arşiv açılamadı. Parolayı, arşivi ve geçerlilik süresini kontrol edin.':err.message)}finally{if(b.isConnected)b.disabled=false}
},true);
// Never submit changes or automatically refresh an unlocked offline archive.
const onlineRefresh=refresh;refresh=async function(quiet=false){if(offlineView)return;return onlineRefresh(quiet)};
window.addEventListener('storage',e=>{if(e.key===offlineVaultKey){lockVaultSession();if(offlineView)offlineLanding()}});
setInterval(()=>{if(offlineView&&Date.now()-offlineTime>=offlineMaxAge)offlineLanding()},30000);
