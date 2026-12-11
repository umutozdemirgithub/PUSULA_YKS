'use strict';
// Explicit student offline operations, using the existing encrypted, actor-bound outbox.
const offlineEcosystemRender=render;
render=function(){offlineEcosystemRender();if(!offlineView||state.me?.role!=='student')return;
 const el=document.querySelector('#content'),e=state.data?.offlineExtras;if(!el||!e)return;
 const w=e.ecosystem&&typeof e.ecosystem==='object'?e.ecosystem:{},messages=Array.isArray(e.messages)?e.messages:[],repeats=Array.isArray(w.repeats)?w.repeats:[],resources=Array.isArray(w.resources)?w.resources:[],matrix=Array.isArray(e.matrix)?e.matrix:[];
 const rows=(a,fn)=>a.length?a.map(fn).join(''):'<p class="muted">Bu modül için önceden kaydedilmiş veri yok.</p>';
 el.insertAdjacentHTML('beforeend',`<section class="card"><h2>Çevrimdışı program ve kaynaklar</h2><p>Son sunucu onaylı görünüm; eşitleme bekleyen işlemler ilerlemeye katılmaz.</p>${rows(Array.isArray(w.blocks)?w.blocks:[],r=>`<div class="list-row">${esc(r.date)} · ${esc(r.title)} · ${esc(r.minutes)} dk</div>`)}<h3>Kaynaklar</h3>${rows(resources,r=>`<div class="list-row">${esc(r.name)} · ${esc(r.completedUnits)}/${esc(r.total_units)}</div>`)}<h3>Kitap–konu matrisi</h3>${rows(matrix,r=>`<div class="list-row">${esc(r.name)} · ${esc(r.title)} · ${esc(r.completed)}/${esc(r.total)}</div>`)}</section><section class="card"><h2>Çevrimdışı mesajlar</h2>${rows(messages,r=>`<div class="list-row">${esc(r.incoming?'Koç':'Ben')} · ${esc(r.body)}</div>`)}<form id="local-ecosystem-message"><label>Koçuma mesaj<textarea class="input" name="text" required maxlength="2000"></textarea></label><button class="btn primary">Kuyruğa kaydet</button></form></section><section class="card"><h2>Bugün tekrar çöz</h2>${rows(repeats.filter(r=>r.kind==='error'&&r.state==='pending'&&r.due<=today()),r=>`<form class="local-ecosystem-repeat" data-id="${esc(r.id)}"><p>Hata tekrarı · ${esc(r.due)}</p><label>Sonuç<select name="outcome" class="input"><option value="understood">Çözdüm, anladım</option><option value="retry">Tekrar gerekli</option></select></label><label>Not<input name="note" class="input" maxlength="500"></label><button class="btn">Kuyruğa kaydet</button></form>`)}</section>`);
};
document.addEventListener('submit',async event=>{const f=event.target;if(f.id!=='local-ecosystem-message'&&!f.classList.contains('local-ecosystem-repeat'))return;event.preventDefault();event.stopImmediatePropagation();const b=f.querySelector('button');b.disabled=true;try{const fields=Object.fromEntries(new FormData(f));if(f.id==='local-ecosystem-message')await queueStudentWrite('POST',`/api/v1/ecosystem/students/${encodeURIComponent(state.data.students[0].id)}/messages`,{text:fields.text,channel:'student'},'Koçuma mesaj');else await queueStudentWrite('POST',`/api/v1/ecosystem/repeats/${encodeURIComponent(f.dataset.id)}/result`,{outcome:fields.outcome,note:fields.note},'Hata tekrarı');f.reset();toast('Şifreli kuyrukta saklandı. Sunucu eşitlemesi bekleniyor.')}catch(err){toast(err.message)}finally{b.disabled=false}},true);

// Coach-only local plan drafts. Unlike student outbox, no automatic publication.
// The offline password is never stored or handed to a service worker.
async function withPlanDrafts(user,pass,fn){
 if(!['coach','assistant'].includes(user?.role)||typeof pass!=='string'||pass.length<12||!navigator.locks||typeof indexedDB==='undefined')throw Error('Şifreli taslak deposu kullanılamıyor.');
 const key='pusula-plan-drafts:'+user.id;
 return navigator.locks.request(key,async()=>{
  const raw=await outboxDbOp('readonly',s=>s.get(key));
  const p=raw?await unsealWorkspace(pass,JSON.parse(raw),true):{user:{id:user.id,role:user.role},data:{students:[],items:[]}};
  if(p.user.id!==user.id||p.user.role!==user.role||!Array.isArray(p.data.items))throw Error('Taslak hesabı uyuşmuyor.');
  return fn(p.data.items,async()=>{
   if(state.me?.id!==user.id||state.me?.role!==user.role)throw Error('Oturum değişti.');
   if(!p.data.items.length){await outboxDbOp('readwrite',s=>s.delete(key));return;}
   const enc=await sealWorkspace(pass,p.user,{students:[],items:p.data.items});
   if(state.me?.id!==user.id||state.me?.role!==user.role)throw Error('Oturum değişti.');
   await outboxDbOp('readwrite',s=>s.put(JSON.stringify(enc),key));
  });
 });
}
function planDraftPayload(fields,user,data){
 const allowed=data.students.some(s=>s.id===fields.studentId&&(user.role==='coach'||data.studentPermissions?.[s.id]===true));
 const minutes=Number(fields.minutes),questionGoal=Number(fields.questionGoal);
 if(!allowed||!/^\d{4}-\d{2}-\d{2}$/.test(fields.date)||!Number.isInteger(minutes)||minutes<5||minutes>900||!Number.isInteger(questionGoal)||questionGoal<0||questionGoal>3000||fields.title.trim().length<2||fields.subject.trim().length<2)throw Error('Taslak alanları veya öğrenci yetkisi geçersiz.');
 return {studentId:fields.studentId,date:fields.date,title:fields.title.trim(),subject:fields.subject.trim(),minutes,questionGoal,kind:'practice',workflowType:'test',clientRequestId:requestId()};
}
const draftRender=render;
render=function(){draftRender();const el=document.querySelector('#content');if(!el||!['coach','assistant'].includes(state.me?.role)||!['tasks','settings'].includes(state.page))return;
 if(offlineView){el.insertAdjacentHTML('afterbegin',`<section class="card"><h2>Yerel program taslağı</h2><p>Öğrenciye henüz gönderilmez. Sunucuya bağlandığında açık onayla yayımlanabilir.</p><form id="local-plan-draft"><label>Öğrenci<select name="studentId" class="input" required>${state.data.students.filter(s=>state.me.role==='coach'||state.data.studentPermissions?.[s.id]===true).map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('')}</select></label><label>Tarih<input class="input" type="date" name="date" value="${today()}" required></label><label>Ders<input class="input" name="subject" required maxlength="80"></label><label>Görev başlığı<input class="input" name="title" required maxlength="200"></label><label>Dakika<input class="input" name="minutes" type="number" min="5" max="900" value="40" required></label><label>Soru<input class="input" name="questionGoal" type="number" min="0" max="3000" value="20" required></label><button class="btn primary">Şifreli taslak kaydet</button></form></section>`);}
 el.insertAdjacentHTML('beforeend','<section class="card"><h3>Yerel plan taslakları</h3><button class="btn" data-local-plan-open>Şifreli taslakları incele</button></section>');
};
let draftAccess=null;
async function displayPlanDrafts(){
 const who=state.me;if(!draftAccess||draftAccess.id!==who?.id||draftAccess.role!==who.role)throw Error('Taslak parolası gerekli.');
 const items=await withPlanDrafts(who,draftAccess.pass,rows=>structuredClone(rows));
 openModal('Yerel plan taslakları',items.map(x=>`<div class="list-row"><div>${esc(x.title)} · ${esc(x.subject)} · ${esc(x.date)}<p>${esc(x.minutes)} dk · ${esc(x.questionGoal)} soru</p></div>${!offlineView?`<button class="btn primary" data-local-plan-send="${esc(x.clientRequestId)}">Gönder</button>`:''}<button class="btn" data-local-plan-delete="${esc(x.clientRequestId)}">Sil</button></div>`).join('')||'<p>Bekleyen taslak yok.</p>');
}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-local-plan-open],[data-local-plan-send],[data-local-plan-delete]');if(!b)return;try{
 if(b.hasAttribute('data-local-plan-open')){openModal('Taslakları aç','<form id="local-plan-unlock"><label>Çevrimdışı parola<input type="password" class="input" required minlength="12"></label><button class="btn primary">Aç</button></form>');return;}
 const who=state.me, id=b.dataset.localPlanSend||b.dataset.localPlanDelete;
 if(!draftAccess||draftAccess.id!==who?.id||draftAccess.role!==who.role)throw Error('Taslak oturumu değişti.');
 const send=!!b.dataset.localPlanSend;if(send&&offlineView)throw Error('Çevrimiçi bağlantı gerekli.');
 if(!confirm(send?'Bu görev öğrenciye atanacak. Onaylıyor musunuz?':'Taslak yerelden kaldırılsın mı?'))return;
 await withPlanDrafts(who,draftAccess.pass,async(items,save)=>{const at=items.findIndex(x=>x.clientRequestId===id);if(at<0)return;if(send){const me=(await doReq('/api/auth/me')).user;if(me.id!==who.id||me.role!==who.role)throw Error('Sunucu hesabı değişti.');await doReq('/api/v1/tasks',{method:'POST',body:JSON.stringify(items[at]),headers:{'X-Pusula-Draft-Actor':who.id}});}items.splice(at,1);await save()});
 await displayPlanDrafts();if(send)await refresh();
 }catch(err){toast(err.message)}},true);
document.addEventListener('submit',async e=>{const f=e.target;if(!['local-plan-draft','local-plan-unlock'].includes(f.id))return;e.preventDefault();e.stopImmediatePropagation();const b=f.querySelector('button');b.disabled=true;try{
 const who=state.me;
 if(f.id==='local-plan-unlock'){const pass=f.querySelector('input').value;await withPlanDrafts(who,pass,()=>null);draftAccess={id:who.id,role:who.role,pass};await displayPlanDrafts();return;}
 if(!offlineView||Date.now()-offlineTime>=offlineMaxAge||vaultSession?.id!==who.id||vaultSession?.role!==who.role)throw Error('Geçerli çevrimdışı arşiv gerekli.');
 const body=planDraftPayload(Object.fromEntries(new FormData(f)),who,state.data);
 await withPlanDrafts(who,vaultSession.pass,async(items,save)=>{if(items.length>=100)throw Error('Taslak sınırı doldu.');items.push(body);await save()});f.reset();toast('Taslak şifreli olarak kaydedildi. Öğrenciye henüz atanmadı.');
 }catch(err){toast(err.message)}finally{if(b.isConnected)b.disabled=false}},true);
const draftLockBase=lockVaultSession;lockVaultSession=function(){draftAccess=null;draftLockBase()};

const photoRender=render;render=function(){photoRender();if(!offlineView||state.me?.role!=='student'||!['errors','coaching'].includes(state.page))return;const el=document.querySelector('#content'),photos=state.data?.offlineExtras?.errorPhotos;if(!el||!Array.isArray(photos))return;el.insertAdjacentHTML('beforeend',`<section class="card"><h2>Şifreli arşivdeki soru fotoğrafları</h2><p>Son arşivde yer alan sınırlı sayıdaki görseller.</p>${photos.filter(r=>typeof r.jpeg==='string'&&/^[A-Za-z0-9+/=]+$/.test(r.jpeg)).map(r=>`<figure><img loading="lazy" style="max-width:100%;max-height:440px;object-fit:contain" src="data:image/jpeg;base64,${r.jpeg}" alt="Hata sorusu"><figcaption>${esc(r.note)}</figcaption></figure>`).join('')||'<p>Arşivde görsel yok.</p>'}</section>`)};
