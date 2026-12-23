"use strict";
// Связь телефона с компьютером. Ключ из ссылки по сети не передаётся: им шифруется и подписывается каждый запрос.
// Страница открыта по http, где нет crypto.subtle, поэтому SHA-256 и HMAC здесь свои.
const Net=(()=>{
const LIMIT=6000,PARALLEL=3,QUEUE=40;
const enc=new TextEncoder(),dec=new TextDecoder();

// ---------- SHA-256 и HMAC ----------
const K=new Int32Array([
0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
const H0=new Int32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
const W=new Int32Array(64);

function block(s,b,p){
  for(let i=0;i<16;i++,p+=4)W[i]=b[p]<<24|b[p+1]<<16|b[p+2]<<8|b[p+3];
  for(let i=16;i<64;i++){
    const x=W[i-15],y=W[i-2];
    W[i]=((x>>>7|x<<25)^(x>>>18|x<<14)^x>>>3)+W[i-7]+((y>>>17|y<<15)^(y>>>19|y<<13)^y>>>10)+W[i-16];
  }
  let a=s[0],c=s[1],d=s[2],e=s[3],f=s[4],g=s[5],h=s[6],k=s[7];
  for(let i=0;i<64;i++){
    const t=k+((f>>>6|f<<26)^(f>>>11|f<<21)^(f>>>25|f<<7))+(f&g^~f&h)+K[i]+W[i]|0;
    const u=((a>>>2|a<<30)^(a>>>13|a<<19)^(a>>>22|a<<10))+(a&c^a&d^c&d)|0;
    k=h;h=g;g=f;f=e+t|0;e=d;d=c;c=a;a=t+u|0;
  }
  s[0]+=a;s[1]+=c;s[2]+=d;s[3]+=e;s[4]+=f;s[5]+=g;s[6]+=h;s[7]+=k;
}
// Досчитывает хеш с состояния s; before: сколько байт в нём уже учтено
function finish(s,data,before){
  const n=data.length,full=n-n%64;
  for(let p=0;p<full;p+=64)block(s,data,p);
  const rest=n-full,tail=new Uint8Array(rest<56?64:128),bits=(before+n)*8,e=tail.length;
  tail.set(data.subarray(full));tail[rest]=128;
  new DataView(tail.buffer).setUint32(e-8,Math.floor(bits/2**32));
  new DataView(tail.buffer).setUint32(e-4,bits>>>0);
  for(let p=0;p<e;p+=64)block(s,tail,p);
  const out=new Uint8Array(32);
  for(let i=0;i<8;i++){const v=s[i];out[i*4]=v>>>24;out[i*4+1]=v>>>16;out[i*4+2]=v>>>8;out[i*4+3]=v}
  return out;
}
const sha256=data=>finish(H0.slice(),data,0);
// Половины ключа HMAC считаются один раз, дальше берутся готовыми
function pads(key){
  if(key.length>64)key=sha256(key);
  const a=new Uint8Array(64).fill(0x36),b=new Uint8Array(64).fill(0x5c),i=H0.slice(),o=H0.slice();
  key.forEach((v,n)=>{a[n]^=v;b[n]^=v});
  block(i,a,0);block(o,b,0);
  return{i,o};
}
const sign=(k,data)=>finish(k.o.slice(),finish(k.i.slice(),data,64),64);
const hmac=(key,data)=>sign(pads(key),data);

// ---------- то же, что mac и crypt в approvals.py ----------
const HEX=Array.from({length:256},(_,i)=>i.toString(16).padStart(2,"0"));
const hex=b=>{let s="";for(let i=0;i<b.length;i++)s+=HEX[b[i]];return s};
const unhex=s=>{
  if(typeof s!=="string"||s.length%2||/[^0-9a-f]/i.test(s))throw fail("net");
  const b=new Uint8Array(s.length/2);
  for(let i=0;i<b.length;i++)b[i]=parseInt(s.substr(i*2,2),16);
  return b;
};
function join(...parts){
  const out=new Uint8Array(parts.reduce((n,p)=>n+p.length,0));let at=0;
  for(const p of parts){out.set(p,at);at+=p.length}
  return out;
}
const mac=(k,kind,rid,data)=>sign(k,join(enc.encode(kind),rid,data));
function crypt(k,rid,data){
  const out=new Uint8Array(data.length),msg=join(enc.encode("enc"),rid,new Uint8Array(4)),view=new DataView(msg.buffer);
  for(let p=0,i=0;p<data.length;p+=32,i++){
    view.setUint32(msg.length-4,i);
    const s=sign(k,msg),n=Math.min(32,data.length-p);
    for(let j=0;j<n;j++)out[p+j]=data[p+j]^s[j];
  }
  return out;
}
function same(a,b){
  if(a.length!==b.length)return false;
  let d=0;for(let i=0;i<a.length;i++)d|=a[i]^b[i];
  return !d;
}

// ---------- ключ из ссылки и время компьютера ----------
let known="",keys=null,offset=null;
const key=()=>{const t=location.hash.slice(1);return /^[\w-]{8,128}$/.test(t)?t:""};
const now=()=>Math.floor(Date.now()/1000+(offset||0));
// Ссылка сменилась: старые запросы, ключи и время больше не годятся
function fresh(){
  const t=key();
  if(t===known)return;
  halt();known=t;offset=null;keys=null;
  if(t){const b=enc.encode(t);keys={c:pads(hmac(b,enc.encode("phone-c2s"))),s:pads(hmac(b,enc.encode("phone-s2c")))}}
}

// ---------- очередь ----------
const waiting=[],active=new Set();
function fail(code,more){const e=new Error(code);e.code=code;return Object.assign(e,more)}

function call(op,a){
  fresh();
  if(!keys)return Promise.reject(fail("missing"));
  if(waiting.length>=QUEUE)return Promise.reject(fail("busy"));
  return new Promise((ok,no)=>{waiting.push({op,a:a||{},keys,ok,no,ctl:null,dead:false});pump()});
}
function pump(){
  while(active.size<PARALLEL&&waiting.length){
    const job=waiting.shift();active.add(job);
    run(job).then(job.ok,e=>job.no(e&&e.code?e:fail("net"))).then(()=>{active.delete(job);pump()});
  }
}
async function run(job){
  let r=await send(job);
  if(!r.ok&&r.error==="time"&&!job.dead)r=await send(job);     // время уже исправлено по ответу
  if(job.dead)throw fail("net",{halted:true});
  if(r.ok)return r.d||{};
  const code=typeof r.error==="string"&&/^[a-z_]{1,32}$/.test(r.error)?r.error:"http";
  throw fail(code==="time"?"net":code,r.field===undefined?null:{field:r.field});
}
async function send(job){
  const rid=crypto.getRandomValues(new Uint8Array(16)),k=job.keys,ctl=job.ctl=new AbortController(),stop=setTimeout(()=>ctl.abort(),LIMIT);
  let status,text;
  try{
    const box=crypt(k.c,rid,enc.encode(JSON.stringify({op:job.op,t:offset===null?0:now(),a:job.a})));
    const r=await fetch("/m/api",{method:"POST",headers:{"Content-Type":"application/json"},cache:"no-store",credentials:"omit",
      redirect:"error",referrerPolicy:"no-referrer",signal:ctl.signal,body:JSON.stringify({id:hex(rid),box:hex(box),mac:hex(mac(k.c,"req",rid,box))})});
    status=r.status;text=await r.text();
  }catch(e){throw fail("net",job.dead?{halted:true}:null)}
  finally{clearTimeout(stop)}
  if(job.dead)throw fail("net",{halted:true});
  let d=null;try{d=JSON.parse(text)}catch(e){}
  if(status!==200)throw fail(status===403&&d&&["off","token","lan"].includes(d.error)?d.error:"http");
  if(!d)throw fail("net");
  const box=unhex(d.box);
  if(!same(unhex(d.mac),mac(k.s,"res",rid,box)))throw fail("net");   // подпись раньше расшифровки
  try{d=JSON.parse(dec.decode(crypt(k.s,rid,box)))}catch(e){d=null}
  if(!d||typeof d!=="object")throw fail("net");
  if(Number.isFinite(d.now))offset=d.now+.5-Date.now()/1000;
  return d;
}
// Останавливает всё: и ожидающие, и отправленные запросы получают отказ net с пометкой halted
function halt(){
  for(const job of waiting.splice(0))job.no(fail("net",{halted:true}));
  for(const job of active){job.dead=true;if(job.ctl)job.ctl.abort()}
}

function selftest(){
  const b=s=>enc.encode(s),f=(n,v)=>new Uint8Array(n).fill(v);
  return [
    [sha256(b("")),"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"],
    [sha256(b("abc")),"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"],
    [sha256(b("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq")),"248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"],
    [hmac(b("Jefe"),b("what do ya want for nothing?")),"5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"],
    [hmac(f(131,0xaa),b("Test Using Larger Than Block-Size Key - Hash Key First")),"60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54"]
  ].every(([got,want])=>hex(got)===want);
}

addEventListener("hashchange",fresh);
addEventListener("pagehide",halt);
document.addEventListener("visibilitychange",()=>{if(document.hidden)halt()});
return{key,call,now,sha256,hmac,halt,selftest};
})();
