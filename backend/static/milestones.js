'use strict';
// Only server-confirmed transitions; no celebrations on first load or offline reads.
function milestoneChanges(before,after){
 if(!before||!after)return [];
 const changes=[];
 for(const s of after.students||[]){
  if(!(before.students||[]).some(x=>x.id===s.id))continue;
  const week=weekOf(today()),end=addDays(week,6);
  const weekly=d=>(d.tasks||[]).filter(t=>t.studentId===s.id&&t.date>=week&&t.date<=end);
  const a=weekly(before),b=weekly(after),ad=a.filter(t=>t.done).length,bd=b.filter(t=>t.done).length;
  if(ad<3&&bd>=3)changes.push(`${s.name} · Bu hafta 3 görev tamamlandı`);
  if(b.length&&bd===b.length&&ad<bd)changes.push(`${s.name} · Haftalık plan tamamlandı`);
  const old=(before.insights||[]).find(i=>i.studentId===s.id)?.periods?.week||{},now=(after.insights||[]).find(i=>i.studentId===s.id)?.periods?.week||{};
  if(now.goalMinutes>0&&old.recordedMinutes<now.goalMinutes&&now.recordedMinutes>=now.goalMinutes)changes.push(`${s.name} · Haftalık çalışma hedefine ulaştı`);
  for(const type of ['TYT','AYT','YDT']){
   const ex=d=>(d.exams||[]).filter(e=>e.studentId===s.id&&e.type===type);
   const prev=ex(before),next=ex(after),ids=new Set(prev.map(e=>e.id));
   if(prev.length&&next.some(e=>!ids.has(e.id)&&examNet(e)>Math.max(...prev.map(examNet))))changes.push(`${s.name} · ${type} kişisel net rekoru`);
  }
 }
 return changes;
}
let milestoneTimer;
function showMilestones(items){if(!items.length)return;document.querySelector('.milestone-message')?.remove();const el=document.createElement('div');el.className='milestone-message'+(matchMedia('(prefers-reduced-motion: reduce)').matches?'':' motion');el.setAttribute('role','status');el.textContent='✓ '+items.slice(0,2).join(' • ');document.body.append(el);clearTimeout(milestoneTimer);milestoneTimer=setTimeout(()=>el.remove(),4500)}
const previousReload=reloadAfterChange;
reloadAfterChange=async function(msg){const before=state.data,who=state.me;await previousReload(msg);if(who&&state.me===who&&!offlineView)showMilestones(milestoneChanges(before,state.data))};
const milestoneRefresh=refresh;
refresh=async function(quiet=false){if(offlineView)return;const main=document.querySelector('#content');let sk;if(!quiet&&main&&!state.modal&&!snapshotRefreshing){sk=document.createElement('div');sk.className='refresh-skeleton';sk.setAttribute('role','status');sk.setAttribute('aria-label','Veriler güncelleniyor');sk.innerHTML='<span class="skeleton"></span><span class="skeleton"></span><span class="skeleton"></span>';main.prepend(sk)}try{await milestoneRefresh(quiet)}finally{sk?.remove()}};
