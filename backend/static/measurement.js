'use strict';
/* Learning evidence: task completion != accuracy != long-term retention. */
const achievementFor=(sid=curStudent()?.id)=>(state.data?.achievement||[]).find(x=>x.studentId===sid);
const achievementTopic=(id)=>state.data?.topics?.find(t=>t.id===id);
const achievementNumber=x=>x==null?'Veri yok':fmt(x)+'%';
function achievementSummary(){
 const s=curStudent(),a=achievementFor(s?.id);
 if(!s||!a)return '';
 return `<section class="flow-section achievement" aria-label="Öğrenme kanıtları">
 <div class="flow-title"><div><div class="eyebrow">AKADEMİK BAŞARI ÖLÇÜMÜ</div><h2>Görev, soru ve öğrenme kanıtları</h2>
 <p>Görev tamamlama, soru doğruluğu ve doğrulanmış konu sayısı birbirinden ayrı değerlendirilir.</p></div></div>
 <div class="achievement-grid"><div><small>Görev tamamlama</small><b>${a.completedTasks}/${a.assignedTasks}</b></div>
 <div><small>Sonuç girilen görev</small><b>${a.tasksWithEvidence}</b></div><div><small>Çözülen soru (beyan)</small><b>${a.reportedQuestions}</b></div>
 <div><small>Görev soru doğruluğu</small><b>${achievementNumber(a.taskAccuracyPercent)}</b></div>
 <div><small>Konu test doğruluğu</small><b>${achievementNumber(a.assessmentAccuracyPercent)}</b></div>
 <div><small>Koç onaylı pekişmiş konu</small><b>${a.verifiedTopics}</b></div></div>
 <p class="info">Kaydedilen sonuçlar öğrenci veya koç beyanıdır. Konu pekiştirme için iki farklı tarihte ölçüm ve yetkili koç onayı gerekir.</p></section>`;
}
const achievementOldOverview=v1Overview;
v1Overview=function(){return achievementOldOverview()+achievementSummary()};
const achievementOldProfile=v1Profile;
v1Profile=function(){return achievementOldProfile()+achievementSummary()};
const achievementOldTasks=v1Tasks;
v1Tasks=function(){
 const old=achievementOldTasks(),sid=curStudent()?.id;
 if(!sid||state.me?.role==='student')return old;
 const tasks=state.data.tasks.filter(t=>t.studentId===sid&&t.done).slice(0,30);
 const results=new Map((state.data.taskResults||[]).filter(r=>r.studentId===sid).map(r=>[r.taskId,r]));
 return old+`<section class="flow-section achievement"><div class="flow-title"><div><div class="eyebrow">GÖREV KALİTESİ</div><h2>Gerçek soru çözümleri</h2><p>Görev bitti mi? Kaç soru çözüldü? Kaçı doğru?</p></div></div>
 ${tasks.length?tasks.map(t=>{const r=results.get(t.id);const total=r?r.correct+r.wrong+r.blank:0;
 return `<div class="list-row"><div class="row-main"><b>${esc(t.title)}</b><div class="row-sub">${esc(t.subject)} · ${dateStr(t.date)} · Hedef ${t.questionGoal||0} soru</div>
 <div class="row-sub">${r?`${total} soru · ${r.actualMinutes} dk`:'Henüz çözüm sonucu girilmedi'} </div>${r&&typeof resultBar==='function'?resultBar(r):''}</div>
 ${r?v1Badge('Öğrenci sonucu','gray'):v1Badge('Sonuç bekleniyor','warn')}</div>`}).join(''):
 '<div class="flow-empty">Öğrenci bir çalışma görevi tamamladığında gerçek soru sonuçları burada görünür.</div>'}</section>`;
};
const achievementOldTopics=v1TopicPage;
v1TopicPage=function(){
 const old=achievementOldTopics(),sid=curStudent()?.id;if(!sid)return old;
 const tests=(state.data.topicAssessments||[]).filter(a=>a.studentId===sid&&inTopicLesson(a.topicId));
 const approvedEvidence=new Set((state.data.topicVerifications||[])
   .filter(x=>x.studentId===sid).flatMap(x=>[x.firstAssessmentId,x.secondAssessmentId]));
 return old+`<section class="flow-section achievement"><div class="flow-title"><div><div class="eyebrow">KONU ÖLÇME VE TEKRAR</div><h2>Test sonuçları ve kalıcılık</h2><p>Varsayılan: ilk test ≥%80, tekrar ≥%75, 2 gün ve 10 soru. Koç öğrenci/ders/konu eşiklerini değiştirebilir; nihai koç onayı zorunlu.</p></div>
</div>
 ${tests.length?tests.slice(0,15).map(t=>{const top=achievementTopic(t.topicId);const total=t.correct+t.wrong+t.blank;
 return `<div class="list-row"><div class="row-main"><b>${esc(top?.subject||'')} · ${esc(top?.title||'Konu')}</b>
 <div class="row-sub">${dateStr(t.date)} · ${t.stage==='initial'?'Konu çalışması':'Konu tekrarı'} ${t.actualMinutes?' · '+t.actualMinutes+' dk':''} · ${t.correct}/${total} doğru (%${fmt(100*t.correct/total)})</div>${t.note?`<div class="row-sub">Öğrenci notu: ${esc(t.note)}</div>`:''}</div>
 ${approvedEvidence.has(t.id)?v1Badge('Onaya esas test',''):''}</div>`}).join(''):'<div class="flow-empty">Henüz konu testi yok.</div>'}</section>`;
};
function measureInput(label,name,value=0,max=3000){return `<div class="field"><label>${esc(label)}</label><input class="input" type="number" name="${name}" value="${value}" min="0" max="${max}" required></div>`;}
function measureDialog(kind,id,stage='initial'){
 const sid=curStudent()?.id;if(!sid||state.me?.role!=='student')return;
 if(kind==='task')return workDialog(id);
 if(kind==='assessment'){const tasks=state.data.tasks.filter(t=>t.studentId===sid&&(!id||t.topicId===id)&&['assigned','returned'].includes(t.reviewStatus));if(tasks.length===1)return workDialog(tasks[0].id);state.page='tasks';shell();toast(tasks.length?'İlgili görevi seçerek sonucu girin.':'Koçunuzun konu görevi atamasını bekleyin.');
 }
}
document.addEventListener('click',async event=>{
 const btn=event.target.closest('[data-measure]');if(!btn)return;
 const kind=btn.dataset.measure;
 if(kind==='task'||kind==='assessment')return measureDialog(kind,btn.dataset.id,btn.dataset.stage||'initial');
 if(kind==='verify'){
   const {sid,id,first,second}=btn.dataset;
   if(!sid||!id||!first||!second)return toast('Güncel test çiftini görmek için verileri yenileyin.');
   btn.disabled=true;try{await post(`/api/v1/students/${encodeURIComponent(sid)}/topics/${encodeURIComponent(id)}/verify`,{
     firstAssessmentId:first,secondAssessmentId:second});
     await reloadAfterChange('İki test doğrulandı; konu koç onayıyla pekiştirildi.');document.dispatchEvent(new Event('pusula-verified'));}
   catch(err){toast(err.message)}finally{if(btn.isConnected)btn.disabled=false}
 }
});
document.addEventListener('submit',async event=>{
 const form=event.target;if(form?.id!=='measure-assessment')return;
 event.preventDefault();event.stopImmediatePropagation();
 const submit=form.querySelector('[type="submit"]');if(submit)submit.disabled=true;
 try{
   const raw=Object.fromEntries(new FormData(form).entries());
   const p={correct:Number(raw.correct),wrong:Number(raw.wrong),blank:Number(raw.blank),note:String(raw.note||'')};
     Object.assign(p,{studentId:curStudent().id,topicId:raw.topicId,date:raw.date,stage:raw.stage});if(raw.actualMinutes)p.actualMinutes=Number(raw.actualMinutes);
     // Keep the same idempotency key after an ambiguous network failure. Changing
     // the payload is an explicit new submission, never an automatic replay.
     const serialized=JSON.stringify(p);
     if(form.dataset.lastPayload!==serialized){
       const bytes=new Uint8Array(16);crypto.getRandomValues(bytes);
       form.dataset.requestId=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
       form.dataset.lastPayload=serialized;
     }
     p.clientRequestId=form.dataset.requestId;
     await post('/api/v1/topic-assessments',p);
   closeModal();await reloadAfterChange('Ölçüm kaydedildi; doğrulama için koç değerlendirmesi gereklidir.');
 }catch(err){toast(err.message)}finally{if(submit?.isConnected)submit.disabled=false}
});
