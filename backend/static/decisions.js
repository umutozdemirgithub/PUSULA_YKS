'use strict';
/* Pusula — a single evidence-based action layer shared with mobile. */
const flowPlan=(sid=curStudent()?.id)=>(state.data?.actionPlans||[]).find(x=>x.studentId===sid);
const flowClass=severity=>severity==='high'?'flow-high':severity==='medium'?'flow-medium':'flow-low';
const flowFocusRow=(r,sid,allow=true)=>`<div class="flow-focus">
 <div class="flow-focus-mark">${r.reviewDue?'↻':'◎'}</div>
 <div class="flow-focus-content"><b>${esc(r.examType)} · ${esc(r.subject)} · ${esc(r.title)}</b>
 <small>${esc(r.reasons?.join(' • ')||'Koç tarafından kontrol edilmeli')}</small>
 <div class="flow-chips"><span class="tag">${esc(r.status==='missing'?'Eksik':r.status==='review'?'Tekrar/ölçme':r.status==='learning'?'Çalışılıyor':'Kontrol')}</span>
 ${r.reviewDue?'<span class="tag warn">Tekrar zamanı</span>':''}${r.hasPendingTask?'<span class="tag gray">Açık görev var</span>':''}</div></div>
 ${allow&&!r.hasPendingTask?`<button class="btn primary" data-flow="assign" data-sid="${esc(sid)}" data-tid="${esc(r.topicId)}">＋ Görev ata</button>`:''}
 </div>`;
const flowGoalRow=r=>`<div class="flow-goal"><span>${esc(r.examType)} net</span><b>${r.current==null?'Henüz deneme yok':fmt(r.current)} / ${r.target==null?'Hedef yok':fmt(r.target)}</b>
 ${r.remaining!=null?`<strong>${r.aboveTarget?'Hedefe ulaşıldı':fmt(r.remaining)+' net kaldı'}</strong>`:''}
 ${r.target!=null&&r.current!=null?progress(Math.min(100,100*Math.max(0,r.current)/Math.max(.01,r.target))):''}</div>`;
function flowOverviewSection(){
 if(!state.data)return '';
 if(isStaff()){
  const workspace=state.data.todayWorkspace||{items:[],count:0};
  return `<section class="flow-section" aria-label="Bugün bakılacaklar"><div class="flow-title"><div><div class="eyebrow">AKADEMİK KARAR MERKEZİ</div><h2>Bugün bakmam gerekenler</h2><p>${workspace.evaluatedStudents||0} öğrenci kontrol edildi · ${workspace.count||0} öncelikli dosya</p></div>
  ${state.data.students.some(s=>canEditStudent(s.id))?'<button class="btn" data-flow="bulk">＋ Toplu görev ata</button>':''}</div>
  ${workspace.items?.length?`<div class="flow-today-grid">${workspace.items.slice(0,8).map(item=>`<article class="flow-today ${flowClass(item.severity)}">
    <div class="flow-today-top"><b>${esc(item.studentName)}</b>${v1Badge(item.severity==='high'?'Öncelikli':'Takip','warn')}</div>
    <div class="flow-counts"><span>${item.overdueTasks} geciken görev</span><span>${item.reviewDue} tekrar</span><span>${item.meetingCount} görüşme</span></div>
    <p>${esc(item.signals?.[0]?.title||'Yaklaşan takip maddesi')}</p>
    <div class="flow-buttons"><button class="btn mini" data-flow="navigate" data-sid="${esc(item.studentId)}" data-page="profile">Profili aç</button>
    ${item.canEdit?`<button class="btn mini" data-flow="motivation" data-sid="${esc(item.studentId)}">Mesaj</button>
    <button class="btn mini" data-flow="meeting" data-sid="${esc(item.studentId)}">Görüşme</button>`:''}</div></article>`).join('')}</div>`:
  `<div class="flow-empty"><b>Bugün kritik takip kaydı yok</b><p>Deneme ve görev verileri geldikçe öncelikler burada listelenecek.</p></div>`}
  <p class="info">Uyarılar kayıtlı akademik verilere dayanır; otomatik klinik değerlendirme veya başarı garantisi değildir.</p></section>`;
 }
 if(state.me?.role==='parent')return '';
 const p=flowPlan();if(!p)return '';
 return `<section class="flow-section" aria-label="Öğrenci gelişim merkezi"><div class="flow-title"><div><div class="eyebrow">HEDEF VE MOTİVASYON</div><h2>Hedefime giden yol</h2><p>Kayıtlı denemelere ve bu haftaki çalışmalarıma göre</p></div>${v1Badge(p.streak+' günlük seri')}</div>
 <div class="flow-goals">${p.goalGaps.map(flowGoalRow).join('')||'<p class="info">Hedef ve deneme verileri girildiğinde gelişiminiz burada görünecek.</p>'}</div>
 <div class="flow-mini-stats"><div><b>${p.weekly.done} / ${p.weekly.tasks}</b><small>Haftalık görevler</small></div><div><b>${p.weekly.recordedMinutes} / ${p.weekly.goalMinutes} dk</b><small>Çalışma / hedef</small></div><div><b>${p.reviewDue}</b><small>Tekrar zamanı</small></div></div>
 ${p.bestImprovement?`<p class="flow-positive">✦ En çok gelişen ders: <b>${esc(p.bestImprovement.examType+' '+p.bestImprovement.subject)}</b> · +${fmt(p.bestImprovement.delta)} net (son iki deneme).</p>`:'<p class="info">İki deneme kaydı oluştuğunda gelişen dersleriniz gösterilecek.</p>'}
 </section>`;
}
function flowRecommendationSection(){
 const s=curStudent(),p=flowPlan();if(!s||!p||state.me?.role==='parent')return '';
 const mayEdit=isStaff()&&state.data.studentPermissions?.[s.id]===true;
 return `<section class="flow-section" aria-label="Konu eylem önerileri"><div class="flow-title"><div><div class="eyebrow">DENEME → KONU → GÖREV → YENİDEN ÖLÇME</div><h2>Bu hafta odaklanılacak konular</h2><p>${p.hasTopicEvidence?'Son beş denemedeki işaretli konu hataları dikkate alındı.':'Konu bazlı yanlışlar henüz kaydedilmedi. Öneriler konu durumları ve tekrar tarihlerine dayanıyor.'}</p></div>
 ${mayEdit?'<button class="btn" data-flow="bulk">＋ Toplu görev</button>':''}</div>
 ${p.weeklyTopics?.length?p.weeklyTopics.slice(0,6).map(r=>flowFocusRow(r,s.id,mayEdit)).join(''):
 '<div class="flow-empty"><b>Bekleyen konu önerisi bulunmuyor</b><p>Koç tarafından tanımlanan konular burada görünür.</p></div>'}
 <p class="info">Görev onayı konu planını otomatik değiştirmez. Koç tekrar planını düzenler; pekiştirme için geçerli ölçümler ve koç onayı gerekir.</p></section>`;
}
function flowExamSection(){const p=flowPlan();if(!p||state.me?.role==='parent')return '';
 const down=(p.signals||[]).filter(s=>s.type.startsWith('subject_drop_')||s.type.startsWith('net_drop_'));
 return `<section class="flow-section" aria-label="Denemeden aksiyon"><div class="flow-title"><div><div class="eyebrow">DENEME KARAR DESTEK</div><h2>Veriden sonraki adıma</h2><p>Düşüş sinyalleri ve konu etiketli hatalar; kanıt olmayan konuda varsayım üretilmez.</p></div></div>
 ${down.length?down.map(d=>`<p class="flow-signal">↘ <b>${esc(d.title)}</b> · ${esc(d.reason)}</p>`).join(''):'<p class="info">İki ardışık düşüş gösteren üç deneme henüz yok veya düşüş tespit edilmedi.</p>'}
 ${p.topErrorTopics?.length?`<h3>İşaretlenen en yoğun 3 hata konusu</h3>${p.topErrorTopics.map(r=>flowFocusRow(r,curStudent().id,isStaff()&&state.data.studentPermissions?.[curStudent().id]===true)).join('')}`:
 '<p class="info">Konu etiketli yanlış kaydı yok. Sadece toplam yanlış sayısından hangi konunun eksik olduğunu çıkarmıyoruz.</p>'}
 <p class="info">Bu sıralama YKS puan kaybı veya tahmini sıralama hesaplaması değildir.</p></section>`;
}
const flowOldOverview=v1Overview;v1Overview=function(){return flowOldOverview()+flowOverviewSection()+(isStaff()?flowRecommendationSection():'')};
const flowOldTopicPage=v1TopicPage;v1TopicPage=function(){return flowOldTopicPage()+flowRecommendationSection()};
const flowOldExams=v1Exams;v1Exams=function(){return flowOldExams()+flowExamSection()};
const flowOldReports=v1Reports;v1Reports=function(){return flowOldReports()+(state.me?.role==='parent'?'':flowRecommendationSection())};
const flowOldOpen=v1Open;v1Open=function(kind,id){flowOldOpen(kind,id);if(kind==='study'){
 const f=document.getElementById('v1-study');if(!f)return;
 const field=document.createElement('div');field.className='field';field.innerHTML=`<label>İlişkili konu (isteğe bağlı)</label><select class="input" name="topicId" id="flowStudyTopic"><option value="">Konu seçilmedi</option>${state.data.topics.map(t=>`<option value="${esc(t.id)}">${esc(t.examType+' · '+t.subject+' · '+t.title)}</option>`).join('')}</select>`;
 const grid=f.querySelector('.form-grid');if(grid)grid.append(field);else f.insertBefore(field,f.lastElementChild);
 }};
document.addEventListener('change',e=>{if(e.target.id==='flowStudyTopic'&&e.target.value){const topic=state.data.topics.find(t=>t.id===e.target.value);const f=document.getElementById('v1-study');if(topic&&f)f.elements.subject.value=topic.subject}});

function flowBulkDialog(){if(!isStaff())return;
 const allowed=state.data.students.filter(s=>state.data.studentPermissions?.[s.id]===true);
 if(!allowed.length)return toast('Görev düzenleyebileceğiniz öğrenci bulunmuyor.');
 openModal('Birden fazla öğrenciye görev ata',`<form id="flow-bulk"><div class="form-grid"><div class="field full"><label>Öğrenciler</label><div class="checkbox-panel">${allowed.map(s=>`<label><input type="checkbox" name="students" value="${esc(s.id)}" ${s.id===curStudent()?.id?'checked':''}> ${esc(s.name)}</label>`).join('')}</div></div>
 <div class="field"><label>Tarih</label><input class="input" type="date" name="date" value="${today()}" required></div><div class="field"><label>Ders</label><select name="subject" class="input">${[...new Set(state.data.topics.map(t=>t.subject))].map(x=>`<option>${esc(x)}</option>`).join('')}</select></div>
 <div class="field full"><label>Görev başlığı</label><input name="title" class="input" minlength="2" maxlength="200" placeholder="Örn. Paragraf 30 soru" required></div>
 <div class="field"><label>Süre (dk)</label><input class="input" name="minutes" type="number" min="5" max="900" value="45" required></div>
 <div class="field"><label>Soru hedefi</label><input class="input" name="questionGoal" type="number" min="0" max="3000" value="25"></div>
 <div class="field"><label>Öncelik</label><select class="input" name="priority"><option value="medium">Orta</option><option value="high">Yüksek</option><option value="low">Düşük</option></select></div>
 <div class="field"><label>Görev türü</label><select class="input" name="kind"><option value="practice">Konu çalışması</option><option value="review">Tekrar</option><option value="exam">Deneme</option><option value="reading">Okuma</option></select></div></div>
 <div class="modal-actions"><button type="button" data-close class="btn">Vazgeç</button><button type="submit" class="btn primary">Seçilen öğrencilere ata</button></div></form>`);
}
document.addEventListener('click',async event=>{
 const b=event.target.closest('button[data-flow]');if(!b)return;
 try{
  if(b.dataset.flow==='bulk'){flowBulkDialog();return;}
  if(b.dataset.flow==='navigate'){state.selected=b.dataset.sid;state.page=b.dataset.page||'profile';shell();return;}
  if(['motivation','meeting'].includes(b.dataset.flow)){state.selected=b.dataset.sid;v1Open(b.dataset.flow);return;}
  if(b.dataset.flow==='assign'){
   state.selected=b.dataset.sid;topicAssignDialog(b.dataset.tid);return;
  }
 }catch(err){toast(err.message)}
});
document.addEventListener('submit',async event=>{
 if(event.target?.id!=='flow-bulk')return;
 event.preventDefault();event.stopImmediatePropagation();const f=event.target;
 const selected=new FormData(f).getAll('students');if(!selected.length)return toast('En az bir öğrenci seçin.');
 const data=Object.fromEntries(new FormData(f).entries());
 const submit=f.querySelector('[type=submit]');if(submit)submit.disabled=true;
 try{const result=await post('/api/v1/coach/tasks/bulk',{studentIds:selected,date:data.date,subject:data.subject,title:data.title,
    minutes:Number(data.minutes),questionGoal:Number(data.questionGoal),kind:data.kind,priority:data.priority});
    closeModal();await reloadAfterChange(`${result.count} öğrenciye görev atandı.`);
 }catch(err){toast(err.message)}finally{if(submit?.isConnected)submit.disabled=false}
});
