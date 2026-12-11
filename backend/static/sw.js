/* Only versioned public shell assets. Never store API responses or private data. */
const SHELL='pusula-shell-v10001-rc22';
const ASSETS=['/','/assets/style.css','/assets/premium.css','/assets/premium.js','/assets/experience.js','/assets/offline.js','/assets/milestones.js','/assets/work.js','/assets/outbox.js','/assets/coaching.js','/assets/command_center.js','/assets/ecosystem.js','/assets/advanced.js','/assets/push.js','/assets/offline_ecosystem.js','/assets/app.js','/assets/features.js','/assets/decisions.js','/assets/measurement.js','/assets/manifest.webmanifest','/assets/icons/icon-192.png','/assets/icons/icon-512.png'].map(p=>/\.(js|css)$/.test(p)?p+'?v=10001-rc22':p);
// Do not activate over a running older page; close all app tabs to switch releases.
self.addEventListener('install',e=>e.waitUntil(caches.open(SHELL).then(c=>c.addAll(ASSETS.map(p=>new Request(p,{cache:'reload'}))))));
self.addEventListener('activate',e=>e.waitUntil((async()=>{await Promise.all((await caches.keys()).filter(k=>k.startsWith('pusula-shell-')&&k!==SHELL).map(k=>caches.delete(k)));await self.clients.claim()})()));
self.addEventListener('fetch',e=>{
 const req=e.request,url=new URL(req.url);
 if(req.method!=='GET'||url.origin!==self.location.origin||url.pathname.startsWith('/api/'))return;
 const key=req.mode==='navigate'&&url.pathname==='/'?'/':url.pathname+url.search;
 if(!ASSETS.includes(key))return;
 // An installed shell is immutable; never mix a new index with old JS assets.
 e.respondWith((async()=>{const cached=await (await caches.open(SHELL)).match(key);if(cached)return cached;return new Response('Çevrimdışı kaynak bulunamadı. Bağlantıyı kontrol edip tüm uygulama sekmelerini kapatın ve tekrar açın.',{status:503,headers:{'Content-Type':'text/plain; charset=utf-8'}})})());
});
// Generic notifications: never display student names, notes or exam results.
self.addEventListener('push',event=>event.waitUntil(self.registration.showNotification('Pusula YKS',{body:'Yeni bir güncelleme var. Uygulamayı açın.',tag:'pusula-update',icon:'/assets/icons/icon-192.png'})));
self.addEventListener('notificationclick',event=>{event.notification.close();event.waitUntil((async()=>{const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true});for(const w of windows){if(new URL(w.url).origin===self.location.origin){await w.focus();return}}await self.clients.openWindow('/')})())});
