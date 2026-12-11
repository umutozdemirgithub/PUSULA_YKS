const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict'),{webcrypto}=require('node:crypto');
const path=require('node:path');const dir=path.join(__dirname,'../static');
const ctx=vm.createContext({crypto:webcrypto,TextEncoder,TextDecoder,Uint8Array,btoa,atob,console,Date,JSON,render(){},shell(){},refresh(){},reloadAfterChange(){},document:{addEventListener(){}},window:{addEventListener(){}},setInterval(){},weekOf:()=> '2026-11-23',today:()=> '2026-11-25',addDays:()=> '2026-11-29',examNet:e=>e.subjects.reduce((a,s)=>a+s.correct-s.wrong/4,0)});
vm.runInContext(fs.readFileSync(path.join(dir,'offline.js'),'utf8')+'\n'+fs.readFileSync(path.join(dir,'milestones.js'),'utf8'),ctx);
(async()=>{
 const user={id:'u',role:'coach',name:'Test Koç'},data={students:[{id:'s',name:'Ada'}]};const pass='Separate test passphrase 123';
 const seal=ctx.sealWorkspace,open=ctx.unsealWorkspace;
 const a=await seal(pass,user,data),b=await seal(pass,user,data);
 assert.notEqual(a.cipher,b.cipher);assert(!JSON.stringify(a).includes('Ada'));assert.equal((await open(pass,a)).data.students[0].name,'Ada');
 await assert.rejects(open('wrong password 123',a));const bytes=Buffer.from(a.cipher,'base64');bytes[0]^=1;await assert.rejects(open(pass,{...a,cipher:bytes.toString('base64')}));
 await assert.rejects(open(pass,await seal(pass,user,data,Date.now()-86400000)));await assert.rejects(open(pass,await seal(pass,user,data,Date.now()+86400000)));await assert.rejects(seal('short',user,data));
 const snap=n=>({...data,tasks:Array.from({length:3},(_,i)=>({studentId:'s',id:String(i),date:'2026-11-25',done:i<n}))});
 assert.equal(ctx.milestoneChanges(snap(2),snap(3)).length,2);assert.equal(ctx.milestoneChanges(snap(3),snap(3)).length,0);assert.equal(ctx.milestoneChanges(null,snap(3)).length,0);
 console.log('PASS WebCrypto AES-GCM/PBKDF2, wrong password, tamper, TTL, future clock, milestone transitions');
})().catch(e=>{console.error(e);process.exitCode=1});
