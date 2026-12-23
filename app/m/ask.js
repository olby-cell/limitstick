/* Запрос разрешения поверх любой вкладки: что хочет сделать Claude и кнопки «Запретить» и «Разрешить». */
"use strict";
(()=>{
const {el,t}=UI,later=new Set();
let on=false,timer=0,run=0,items=[],shown="",sending=false,back=null;
const css=el("style",{textContent:`.askbg{position:fixed;inset:0;z-index:60;display:flex;align-items:flex-end;justify-content:center;background:#000a}
.askbg[hidden],.askbar[hidden]{display:none}
.askbox{width:100%;max-width:560px;max-height:92vh;display:flex;flex-direction:column;gap:12px;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:18px 18px 0 0;padding:18px 16px calc(16px + env(safe-area-inset-bottom))}
.askbox h2{margin:0;font-size:20px}.askbox p{margin:0}.askbox pre{margin:0;overflow:auto;min-height:60px;white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.45 ui-monospace,Menlo,Consolas,monospace;background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:12px}
.askbtn{display:flex;gap:10px}.askbtn .btn{flex:1;min-height:54px;font-size:17px;justify-content:center}
.askbar{position:fixed;left:12px;right:12px;bottom:calc(76px + env(safe-area-inset-bottom));z-index:50;min-height:48px;border:0;border-radius:12px;background:var(--accent);color:var(--on-accent);font:inherit;font-weight:650}`});
const box=el("div",{className:"askbox",role:"alertdialog","aria-modal":"true","aria-labelledby":"askT","aria-describedby":"askX"}),bg=el("div",{className:"askbg",hidden:true},box);
const bar=el("button",{type:"button",className:"askbar",hidden:true,onclick:()=>{later.clear();draw()}});
document.head.append(css);document.body.append(bar,bg);
function draw(){
  const open=items.filter(i=>!later.has(i.id)),i=open[0];
  bar.hidden=!!i||!items.length;bar.textContent=t("Claude ждёт ответа. Открыть","Claude is waiting. Open");
  if(!i){if(!bg.hidden){bg.hidden=true;if(back&&back.isConnected)back.focus()}shown="";return}
  const key=i.id+open.length+UI.lang();if(key===shown)return;
  const fresh=!shown.startsWith(i.id);shown=key;if(bg.hidden)back=document.activeElement;
  const btn=(text,kind,f)=>el("button",{type:"button",className:"btn "+kind,textContent:text,onclick:f});
  const h=el("h2",{id:"askT",tabIndex:-1,textContent:i.title}),no=btn(t("Запретить","Deny"),"danger",()=>answer(i,"deny")),yes=btn(t("Разрешить","Allow"),"primary",()=>answer(i,"allow"));
  box.replaceChildren(el("p",{className:"small dim",textContent:[t("Claude спрашивает","Claude asks"),i.project,open.length>1?t(`ещё запросов: ${open.length-1}`,`${open.length-1} more`):""].filter(Boolean).join(" · ")}),h,
    el("pre",{id:"askX",tabIndex:0,textContent:i.text}),
    ...(i.info||i.allow?[]:[el("p",{className:"small warn",textContent:t("Текст слишком длинный. Разрешить это можно только на компьютере.","The text is too long. You can allow this only on the computer.")})]),
    ...(i.info?[el("p",{className:"small dim",textContent:t("На этот вопрос ответьте на компьютере.","Answer this question on the computer.")})]:[el("div",{className:"askbtn"},no,i.allow?yes:null)]),
    btn(i.info?t("Понятно","OK"):t("Позже","Later"),"",()=>{later.add(i.id);draw()}));
  bg.hidden=false;
  if(fresh){h.focus();yes.disabled=true;setTimeout(()=>yes.disabled=false,900);try{navigator.vibrate&&navigator.vibrate([200,100,200])}catch(e){}}   // не разрешить случайным касанием
}
async function answer(i,d){
  if(sending)return;sending=true;for(const b of box.querySelectorAll("button"))b.disabled=true;
  try{await Net.call("answer",{id:i.id,d});UI.toast(d==="allow"?t("Разрешено","Allowed"):t("Запрещено","Denied"),"good");items=items.filter(x=>x.id!==i.id)}
  catch(e){UI.toast(e&&e.code==="gone"?t("На этот запрос уже ответили","This request was already answered"):t("Ответ не дошёл. Попробуйте ещё раз или ответьте на компьютере.","The answer didn't get through. Try again or answer on the computer."),"bad");if(e&&e.code==="gone")items=items.filter(x=>x.id!==i.id)}
  sending=false;shown=shown&&items.some(x=>x.id===i.id)?i.id:"";draw();
}
async function poll(n){
  let wait=2000;
  try{const d=await Net.call("asks");if(n!==run)return;if(!sending){items=d.items;draw()}}catch(e){if(n!==run)return;wait=5000}
  timer=setTimeout(()=>poll(n),wait);
}
function set(){clearTimeout(timer);run++;if(on&&!document.hidden)poll(run);else if(!on){items=[];draw()}}
App.on("home",d=>{if(!!d.approve!==on){on=!!d.approve;set()}});
App.on("lang",draw);document.addEventListener("visibilitychange",set);
})();
