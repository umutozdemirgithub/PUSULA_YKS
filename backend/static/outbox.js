'use strict';
// Separate encrypted outbox: never expires or gets silently deleted with the snapshot.
// Only student writes are supported. Server remains authoritative; no optimistic success.
const outboxKey='pusula-student-outbox';
let outboxPass=null,outboxOwner=null,outboxBusy=false;
function lockOutbox(){outboxPass=null;outboxOwner=null}
const ownerMatches=u=>u?.role==='student'&&u.id===outboxOwner?.id;
// Encrypted records live in IndexedDB where supported; legacy localStorage is migrated
// only after a committed transaction. Never silently fall back after an IDB failure.
function outboxDb(){return new Promise((resolve,reject)=>{const q=indexedDB.open('pusula-private-outbox',1);q.onupgradeneeded=()=>q.result.createObjectStore('encrypted');q.onsuccess=()=>resolve(q.result);q.onerror=()=>reject(q.error);q.onblocked=()=>reject(Error('Yerel veritabanı başka sekmede kilitli.'));})}
async function outboxDbOp(mode,fn){const db=await outboxDb();try{return await new Promise((resolve,reject)=>{const tx=db.transaction('encrypted',mode),store=tx.objectStore('encrypted');let value;const req=fn(store);req.onsuccess=()=>{value=req.result};tx.oncomplete=()=>resolve(value);tx.onerror=()=>reject(tx.error||req.error);tx.onabort=()=>reject(tx.error||Error('Yerel işlem iptal edildi.'));});}finally{db.close()}}
async function outboxStored(){
 if(typeof indexedDB==='undefined')return localStorage.getItem(outboxKey);
 const value=await outboxDbOp('readonly',s=>s.get(outboxKey));const legacy=localStorage.getItem(outboxKey);
 if(value!==undefined){if(legacy!==null&&legacy!==value)throw Error('İki farklı yerel kuyruk bulundu. Veri kaybını önlemek için eşitleme durduruldu.');if(legacy===value)localStorage.removeItem(outboxKey);return value;}
 if(legacy!==null){await outboxDbOp('readwrite',s=>s.put(legacy,outboxKey));if(localStorage.getItem(outboxKey)===legacy)localStorage.removeItem(outboxKey);return legacy;}return null;
}
async function persistOutbox(value){if(typeof indexedDB==='undefined'){if(value===null)localStorage.removeItem(outboxKey);else localStorage.setItem(outboxKey,value);return}await outboxDbOp('readwrite',s=>value===null?s.delete(outboxKey):s.put(value,outboxKey));}
async function unlockOutbox(pass,user){
 if(user?.role!=='student'||pass.length<12)throw Error('Öğrenci hesabı ve ayrı çevrimdışı parola gerekli.');
 const raw=await (typeof indexedDB==='undefined'?outboxStored():navigator.locks.request(outboxKey,()=>outboxStored()));if(raw){const p=await unsealWorkspace(pass,JSON.parse(raw),true);if(p.user.id!==user.id||p.user.role!=='student'||!Array.isArray(p.data.items))throw Error('Kuyruk başka hesaba ait.');}
 outboxPass=pass;outboxOwner={id:user.id,role:'student'};
}
async function withOutbox(fn){
 if(!outboxPass||!ownerMatches(state.me))throw Error('Önce öğrenci işlem kuyruğunu açın.');
 if(!navigator.locks)throw Error('Bu tarayıcı güvenli çoklu sekme kilidini desteklemiyor.');
 const pass=outboxPass,owner=outboxOwner;
 return navigator.locks.request(outboxKey,async()=>{
  if(pass!==outboxPass||!ownerMatches(state.me))throw Error('Oturum değişti.');
  const raw=await outboxStored(),p=raw?await unsealWorkspace(pass,JSON.parse(raw),true):{user:owner,data:{items:[]}};
  if(p.user.id!==owner.id||p.user.role!=='student'||!Array.isArray(p.data.items))throw Error('Kuyruk hesabı uyuşmuyor.');
  const save=async()=>{if(pass!==outboxPass||!ownerMatches(state.me))throw Error('Oturum değişti.');if(!p.data.items.length){await persistOutbox(null);return}const sealed=await sealWorkspace(pass,owner,{students:[],items:p.data.items});if(pass!==outboxPass||!ownerMatches(state.me))throw Error('Oturum değişti.');await persistOutbox(JSON.stringify(sealed))};
  return fn(p.data.items,save);
 });
}
function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
const outboxPostPaths=['/api/v1/study-sessions','/api/v1/topic-assessments','/api/v1/exams','/api/v1/coaching/errors','/api/v1/coaching/proposals'];
const outboxCheckin='/api/v1/coaching/checkins';
const outboxReschedule=path=>/^\/api\/v1\/coaching\/tasks\/[^/]+\/reschedule$/.test(path);
const outboxMessage=path=>/^\/api\/v1\/ecosystem\/students\/[^/]+\/messages$/.test(path);
const outboxRepeat=path=>/^\/api\/v1\/ecosystem\/repeats\/[^/]+\/result$/.test(path);
function validOutboxPath(method,path){return (method==='PUT'&&(/^\/api\/v1\/tasks\/[^/]+\/work$/.test(path)||path===outboxCheckin))||(method==='POST'&&(outboxPostPaths.includes(path)||outboxReschedule(path)||outboxMessage(path)||outboxRepeat(path)));}
async function queueStudentWrite(method,path,body,label){
 if(!ownerMatches(state.me)||!offlineView||Date.now()-offlineTime>=offlineMaxAge)throw Error('Geçerli öğrenci arşivi gerekli.');
 const sid=state.data.students[0]?.id;
 if(!sid)throw Error('Öğrenci bulunamadı.');
 if(!validOutboxPath(method,path))throw Error('Çevrimdışı işlem desteklenmiyor.');
 const work=method==='PUT'&&path!==outboxCheckin, move=outboxReschedule(path);
 if(work||move){
  const t=state.data.tasks.find(t=>path===(work?`/api/v1/tasks/${encodeURIComponent(t.id)}/work`:`/api/v1/coaching/tasks/${encodeURIComponent(t.id)}/reschedule`)&&t.studentId===sid&&(work?['assigned','returned'].includes(t.reviewStatus):t.reviewStatus==='assigned'));
  if(!t||body.expectedTaskVersion!==t.version)throw Error('Görev sürümü veya yetkisi geçersiz.');
 }else if(outboxMessage(path)){
  if(path!==`/api/v1/ecosystem/students/${encodeURIComponent(sid)}/messages`||body.channel!=='student'||body.parentId||typeof body.text!=='string'||!body.text.trim()||body.text.length>2000)throw Error('Mesaj yetkisi veya içeriği geçersiz.');
 }else if(outboxRepeat(path)){
  const rows=state.data.offlineExtras?.ecosystem?.repeats||[];
  if(!Array.isArray(rows)||!rows.some(r=>r.student_id===sid&&r.kind==='error'&&r.state==='pending'&&r.due<=today()&&path===`/api/v1/ecosystem/repeats/${encodeURIComponent(r.id)}/result`)||!['understood','retry'].includes(body.outcome))throw Error('Tekrar kaydı arşivde açık değil.');
 }else if(body.studentId!==sid)throw Error('Öğrenci hesabı uyuşmuyor.');
 if(body.topicId&&!assignedTopicIds(sid).has(body.topicId)&&!(path==='/api/v1/coaching/proposals'&&(state.data.offlineCatalog||[]).some(t=>t.id===body.topicId)))throw Error('Konu öğrenciye atanmamış veya arşivde yok.');
 if(path===outboxCheckin){if(!body.day||body.day>today())throw Error('Check-in tarihi geçersiz.');}
 else if(move){if(!body.date||body.date<today())throw Error('Erteleme tarihi geçersiz.');}
 else if(!outboxMessage(path)&&!outboxRepeat(path)&&path!=='/api/v1/coaching/errors'&&(!body.date||body.date>today()))throw Error('Gerçek çalışma tarihi geçersiz.');
 if(path==='/api/v1/coaching/errors'){if(body.imageBase64&&body.imageBase64.length>1400000)throw Error('Fotoğraf çok büyük.');if(body.taskId&&!state.data.tasks.some(t=>t.id===body.taskId&&t.studentId===sid))throw Error('Görev arşivde yok.');if(body.examId&&!(state.data.exams||[]).some(t=>t.id===body.examId&&t.studentId===sid))throw Error('Deneme arşivde yok.');}
 return withOutbox(async(items,save)=>{
  if(items.length>=100)throw Error('100 işlem sınırı doldu.');
  if((work||move||path===outboxCheckin||outboxRepeat(path))&&items.some(x=>x.path===path&&(path!==outboxCheckin||x.body.day===body.day)))throw Error('Bu görev için bekleyen kayıt var.');
  if(items.some(x=>x.path===path&&JSON.stringify(Object.fromEntries(Object.entries(x.body).filter(([k])=>k!=='clientRequestId')))===JSON.stringify(body)))throw Error('Aynı kayıt zaten kuyrukta.');
  const id=requestId();items.push({id,method,path,body:{...body,clientRequestId:id},label,created:new Date().toISOString()});await save();
 });
}
async function syncOutbox(){
 if(outboxBusy||offlineView||!ownerMatches(state.me)||!outboxPass)return 0;
 outboxBusy=true;
 try{return await withOutbox(async(items,save)=>{
  const me=(await doReq('/api/auth/me')).user;if(!ownerMatches(me))throw Error('Sunucu hesabı kuyrukla eşleşmiyor.');
  let sent=0;while(items.length&&!items[0].blocked){if(!ownerMatches(state.me))throw Error('Oturum değişti.');const x=items[0];if(!validOutboxPath(x.method,x.path))throw Error('Kuyruk yolu geçersiz.');try{await doReq(x.path,{method:x.method,body:JSON.stringify(x.body),headers:{'X-Pusula-Replay-Actor':outboxOwner.id}});}catch(e){if(e.status>=400&&e.status<500&&e.status!==401&&e.status!==429){x.blocked=true;x.error=e.message;await save()}break}items.shift();await save();sent++;}
  if(sent){const who=state.me,fresh=await doReq('/api/v1/snapshot');if(state.me!==who||!ownerMatches(who))return sent;state.data=fresh;if(typeof renewVault==='function')void renewVault(fresh,who);render();toast(`${sent} yerel işlem sunucuda doğrulandı.`)}return sent;
 })}catch(e){toast(e.message);return 0}finally{outboxBusy=false}
}
function offlineInput(name,label,type='number',extra=''){return `<label>${esc(label)}<input class="input" name="${name}" type="${type}" ${extra} required></label>`}
function offlineFields(max=3000){return ['correct','wrong','blank'].map((n,i)=>offlineInput(n,['Doğru','Yanlış','Boş'][i],'number',`min="0" max="${max}" value="0"`)).join('')}
function offlineForm(kind){
 const sid=state.data.students[0]?.id;if(!sid)return;const topics=(state.data.topics||[]).filter(t=>assignedTopicIds(sid).has(t.id));
 const topicSelect=`<label>Konu<select class="input" name="topicId" ${kind==='assessment'?'required':''}>${kind==='study'?'<option value="">Bağımsız çalışma</option>':''}${topics.map(t=>`<option value="${esc(t.id)}">${esc(t.subject+' · '+t.title)}</option>`).join('')}</select></label>`;
 const date=offlineInput('date','Gerçek tarih','date',`max="${today()}" value="${today()}"`);const minutes=offlineInput('minutes','Gerçek süre (dk)','number','min="1" max="900"');const note='<label>Çalışma notu<textarea class="input" name="note" maxlength="400"></textarea></label>';
 let fields='';if(kind==='task'){const tasks=state.data.tasks.filter(t=>t.studentId===sid&&['assigned','returned'].includes(t.reviewStatus));if(!tasks.length)return toast('Doldurulabilir görev yok.');fields=`<label>Görev<select class="input" name="taskId" required>${tasks.map(t=>`<option value="${esc(t.id)}">${esc(t.title+' · '+t.date)}</option>`).join('')}</select></label>${minutes}<div id="offline-task-fields">${offlineFields()}</div>${note}`;}
 else if(kind==='study')fields=offlineInput('subject','Ders','text','minlength="2" maxlength="80"')+topicSelect+minutes+note;
 else if(kind==='assessment'){return toast('Konu sonucu için ilgili görev kaydını kullanın.');}
 else if(kind==='exam'){const types=['TYT','AYT','YDT'];fields=offlineInput('examName','Deneme adı','text','maxlength="160"')+`<label>Sınav<select class="input" name="type">${types.map(t=>`<option>${t}</option>`).join('')}</select></label><div id="offlineExamFields"></div>`;}
 else if(kind==='checkin')fields=offlineInput('energy','Enerji (1–5)','number','min="1" max="5" value="3"')+offlineInput('focus','Odak (1–5)','number','min="1" max="5" value="3"')+'<label>Uyku (dk, isteğe bağlı)<input class="input" name="sleepMinutes" type="number" min="0" max="1440"></label>'+note;
 else if(kind==='error')fields='<label>Hata nedeni<select class="input" name="reason">'+[['knowledge','Bilgi'],['calculation','İşlem'],['attention','Dikkat'],['interpretation','Yorum'],['time','Süre'],['technique','Teknik']].map(([v,l])=>`<option value="${v}">${l}</option>`).join('')+'</select></label>'+`<label>Görev (isteğe bağlı)<select class="input" name="taskId"><option value="">Bağımsız</option>${state.data.tasks.filter(t=>t.studentId===sid).map(t=>`<option value="${esc(t.id)}">${esc(t.title)}</option>`).join('')}</select></label><label>Deneme (isteğe bağlı)<select class="input" name="examId"><option value="">Bağımsız</option>${(state.data.exams||[]).filter(t=>t.studentId===sid).map(t=>`<option value="${esc(t.id)}">${esc(t.examName||t.type)}</option>`).join('')}</select></label>`+'<label>Çözüm notu<textarea class="input" name="note" required maxlength="1500"></textarea></label><label>JPEG/PNG (en fazla 1 MB)<input name="photo" type="file" accept="image/jpeg,image/png"></label>';
 else if(kind==='proposal'){const catalog=state.data.offlineCatalog||[];if(!catalog.length)return toast('Müfredat arşivi yok. Çevrimiçi arşivi yenileyin.');fields=`<label>Konu<select class="input" name="topicId" required>${catalog.map(t=>`<option value="${esc(t.id)}">${esc(t.subject+' · '+t.title)}</option>`).join('')}</select></label>`+minutes+offlineFields(300)+note;}
 else if(kind==='reschedule'){const tasks=state.data.tasks.filter(t=>t.studentId===sid&&t.reviewStatus==='assigned');if(!tasks.length)return toast('Erteleme istenebilecek görev yok.');fields=`<label>Görev<select class="input" name="taskId" required>${tasks.map(t=>`<option value="${esc(t.id)}">${esc(t.title+' · '+t.date)}</option>`).join('')}</select></label>`+offlineInput('targetDate','Yeni tarih','date',`min="${today()}" value="${today()}"`)+note;}
 else return;
 openModal('Çevrimdışı öğrenci kaydı',`<form id="offlineWrite" data-kind="${kind}"><p>Yerel kuyrukta saklanır; sunucu kabul edene kadar akademik sonuç sayılmaz.</p><div class="form-grid">${['error','reschedule'].includes(kind)?'':date}${fields}</div><button class="btn primary" type="submit">Yerel kuyruğa kaydet</button></form>`);
 if(kind==='task'){const f=document.getElementById('offlineWrite'),update=()=>{const t=state.data.tasks.find(t=>t.id===f.elements.taskId.value);document.getElementById('offline-task-fields').innerHTML=t?.kind==='exam'?examTaskFields(t):offlineFields();const sel=f.elements.examType;if(sel)sel.addEventListener('change',()=>document.getElementById('exam-task-sections').innerHTML=examTaskRows(sel.value));};f.elements.taskId.addEventListener('change',update);update()}
 if(kind==='exam'){const f=document.getElementById('offlineWrite'),update=()=>{const sections=offlineExamSections(f.elements.type.value,state.data.students[0].track);document.getElementById('offlineExamFields').innerHTML=sections.map(([n,m],i)=>`<div>${esc(n)} (${m})${offlineInput('c'+i,'Doğru','number',`min="0" max="${m}" value="0"`)}${offlineInput('w'+i,'Yanlış','number',`min="0" max="${m}" value="0"`)}</div>`).join('')||'<p>Alan için uygun değil.</p>'};f.elements.type.addEventListener('change',update);update()}
}
function offlineExamSections(type,track){return type==='TYT'?[['Türkçe',40],['Sosyal',20],['Matematik',40],['Fen',20]]:type==='YDT'?[['Yabancı Dil',80]]:({'Sayısal':[['Matematik',40],['Fizik',14],['Kimya',13],['Biyoloji',13]],'Eşit Ağırlık':[['Matematik',40],['Edebiyat',24],['Tarih-1',10],['Coğrafya-1',6]],'Sözel':[['Edebiyat',24],['Tarih-1',10],['Coğrafya-1',6],['Tarih-2',11],['Coğrafya-2',11],['Felsefe',12],['Din',6]]}[track]||[])}
const outboxRender=render;render=function(){if(outboxOwner&&!ownerMatches(state.me))lockOutbox();outboxRender();const main=document.querySelector('#content');if(!main||state.me?.role!=='student')return;
 if(offlineView||state.page==='settings')main.insertAdjacentHTML('afterbegin',`<section class="card"><h3>Öğrenci işlem kuyruğu</h3><p>Şifreli yerel kayıtlar, sunucu onayı olmadan ilerleme göstergelerine katılmaz.</p><div class="actions">${offlineView&&ownerMatches(state.me)?['task','study','exam','checkin','error','proposal','reschedule'].map((k,i)=>`<button class="btn" data-offline-write="${k}">${['Görev sonucu','Çalışma günlüğü','Deneme bildirimi','Check-in','Hata defteri','Ekstra konu','Erteleme talebi'][i]}</button>`).join(''):''}<button class="btn" data-outbox-open>Kuyruğu incele / aç</button></div></section>`);
};
async function showOutbox(){if(!ownerMatches(state.me)||!outboxPass){openModal('İşlem kuyruğunu aç',`<form id="outboxUnlock"><label>Çevrimdışı parola<input type="password" class="input" minlength="12" required></label><button class="btn primary" type="submit">Aç</button></form>`);return}
 const rows=await withOutbox(items=>structuredClone(items));openModal('Bekleyen işlemler',`<p>Kayıt silmek sunucudaki sonucu silmez. Yanıt kaybolmuş olabilir.</p>${rows.map(x=>`<div class="list-row"><div>${esc(x.label)} · ${esc(x.body.date||x.body.day||x.created.slice(0,10))}<p>${esc(x.blocked?x.error:'Sunucuya gönderim bekliyor')}</p></div><button class="btn mini" data-outbox-remove="${esc(x.id)}">Yerelden kaldır</button></div>`).join('')||'<p>Bekleyen işlem yok.</p>'}${!offlineView?'<button class="btn primary" data-outbox-sync>Sırayla gönder</button>':''}`);
}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-offline-write],[data-outbox-open],[data-outbox-remove],[data-outbox-sync]');if(!b)return;try{if(b.dataset.offlineWrite)offlineForm(b.dataset.offlineWrite);else if(b.hasAttribute('data-outbox-open'))await showOutbox();else if(b.hasAttribute('data-outbox-sync')){closeModal();await syncOutbox();await showOutbox()}else if(b.dataset.outboxRemove&&confirm('Yerel işlem kaldırılsın mı?')){await withOutbox(async(items,save)=>{const i=items.findIndex(x=>x.id===b.dataset.outboxRemove);if(i>=0){items.splice(i,1);await save()}});await showOutbox()}}catch(err){toast(err.message)}},true);
document.addEventListener('submit',async e=>{const f=e.target;if(!['offlineWrite','outboxUnlock'].includes(f.id))return;e.preventDefault();e.stopImmediatePropagation();const b=f.querySelector('button[type=submit]');if(b.disabled)return;b.disabled=true;try{if(f.id==='outboxUnlock'){await unlockOutbox(f.querySelector('input').value,state.me);closeModal();await showOutbox();return}
 const raw=Object.fromEntries(new FormData(f)),sid=state.data.students[0].id,kind=f.dataset.kind,num=k=>Number(raw[k]),counts={correct:num('correct'),wrong:num('wrong'),blank:num('blank')};let method='POST',path,body,label;
 if(kind==='task'){const t=state.data.tasks.find(t=>t.id===raw.taskId);if(!t)throw Error('Görev bulunamadı.');let nested=null;if(t.kind==='exam'){const set=offlineExamSections(raw.examType,state.data.students[0].track);if(!set.length)throw Error('Sınav türü uygun değil.');const subjects=set.map(([name,max],i)=>{const correct=num('ec'+i),wrong=num('ew'+i);if(correct+wrong>max)throw Error('Soru sayısı geçersiz.');return {name,correct,wrong}});counts.correct=subjects.reduce((a,x)=>a+x.correct,0);counts.wrong=subjects.reduce((a,x)=>a+x.wrong,0);counts.blank=set.reduce((a,x)=>a+x[1],0)-counts.correct-counts.wrong;nested={studentId:sid,date:raw.date,type:raw.examType,examName:raw.examName,subjects};}if(counts.correct+counts.wrong+counts.blank>3000||(!counts.correct&&!counts.wrong&&!counts.blank&&!raw.note.trim()))throw Error('Soru toplamı veya çalışma notu geçersiz.');method='PUT';path=`/api/v1/tasks/${encodeURIComponent(t.id)}/work`;body={date:raw.date,actualMinutes:num('minutes'),...counts,note:raw.note,expectedTaskVersion:t.version,expectedRecordedAt:state.data.taskResults.find(x=>x.taskId===t.id)?.recordedAt||null,...(nested?{exam:nested}:{})};label=t.title;}
 else if(kind==='study'){path='/api/v1/study-sessions';body={studentId:sid,date:raw.date,subject:raw.topicId?(state.data.topics.find(t=>t.id===raw.topicId)?.subject||raw.subject):raw.subject,topicId:raw.topicId||null,minutes:num('minutes'),note:raw.note};label='Çalışma günlüğü';}
 else if(kind==='assessment'){const total=counts.correct+counts.wrong+counts.blank;if(total<1||total>300)throw Error('Ölçüm 1–300 soru içermeli.');path='/api/v1/topic-assessments';body={studentId:sid,date:raw.date,topicId:raw.topicId,stage:raw.stage,actualMinutes:num('minutes'),...counts,note:raw.note};label='Konu ölçümü';}
 else if(kind==='exam'){const sections=offlineExamSections(raw.type,state.data.students[0].track);if(!sections.length)throw Error('Sınav türü uygun değil.');const subjects=sections.map(([name,m],i)=>{const correct=num('c'+i),wrong=num('w'+i);if(correct+wrong>m)throw Error('Soru sayısı geçersiz.');return {name,correct,wrong}});path='/api/v1/exams';body={studentId:sid,date:raw.date,type:raw.type,examName:raw.examName,subjects};label='Deneme bildirimi';}
 else if(kind==='checkin'){method='PUT';path=outboxCheckin;body={studentId:sid,day:raw.date,energy:num('energy'),focus:num('focus'),sleepMinutes:raw.sleepMinutes===''?null:num('sleepMinutes'),note:raw.note,expectedRevision:state.data.offlineCheckinRevisions?.[raw.date]??''};if(raw.note.length>300)throw Error('Not en fazla 300 karakter.');label='Check-in';}
 else if(kind==='error'){path='/api/v1/coaching/errors';body={studentId:sid,reason:raw.reason,note:raw.note,taskId:raw.taskId||null,examId:raw.examId||null};const file=raw.photo;if(file?.size){if(file.size>1048576||!['image/jpeg','image/png'].includes(file.type))throw Error('En fazla 1 MB JPEG/PNG seçin.');body.imageBase64=bytes64(await file.arrayBuffer());}label='Hata defteri';}
 else if(kind==='proposal'){path='/api/v1/coaching/proposals';if(!raw.note.trim()||counts.correct+counts.wrong+counts.blank>300)throw Error('Not gerekli; en fazla 300 soru.');body={studentId:sid,topicId:raw.topicId,date:raw.date,minutes:num('minutes'),...counts,note:raw.note};label='Ekstra konu';}
 else if(kind==='reschedule'){const t=state.data.tasks.find(t=>t.id===raw.taskId);if(!t||raw.note.trim().length<2||raw.note.length>300)throw Error('Görev ve 2–300 karakter gerekçe gerekli.');path=`/api/v1/coaching/tasks/${encodeURIComponent(t.id)}/reschedule`;body={date:raw.targetDate,reason:raw.note,expectedTaskVersion:t.version};label='Erteleme talebi';}
 else throw Error('İşlem desteklenmiyor.');
 await queueStudentWrite(method,path,body,label);closeModal();toast('Şifreli yerel kuyrukta kaydedildi. Sunucu onayı bekliyor.');
 }catch(err){toast(err.message)}finally{if(b.isConnected)b.disabled=false}},true);
window.addEventListener('online',async()=>{if(offlineView&&outboxPass&&!state.modal){try{offlineView=false;await connectWorkspace();await syncOutbox()}catch(e){offlineLanding()}}else await syncOutbox()});
window.addEventListener('storage',e=>{if(e.key===outboxKey)lockOutbox()});

document.addEventListener('pusula-network-error',()=>{if(!offlineView&&state.me?.role==='student'&&vaultAvailable()&&!document.querySelector('[data-enter-offline]')){document.querySelector('#content')?.insertAdjacentHTML('afterbegin','<section class="offline-banner">Bağlantı kesildi. <button class="btn" data-enter-offline>Şifreli çevrimdışı alanı aç</button></section>')}});
document.addEventListener('click',e=>{if(e.target.closest('[data-enter-offline]')&&confirm('Açık form varsa kaydedilmemiş alanlar kaybolabilir. Çevrimdışı alana geçilsin mi?')){closeModal();offlineLanding()}},true);

// Retry on transient server failures too, not only on browser online events.
setInterval(()=>{if(!offlineView&&outboxPass&&ownerMatches(state.me)&&!document.hidden&&!state.modal&&!state.busy)void syncOutbox()},30000);
