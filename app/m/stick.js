"use strict";
// Вкладка «Стик»: состояние, поиск, сообщение, проверка сигналов и быстрые настройки
(()=>{
  const {el,t}=UI,POLL=3000,SET_EVERY=5;
  const SCREENS=["Orbit","Terminal","Block","Cell","Classic","Forecast","Graph","Pip","Clock","PC","Tokens","ChatGPT"]; // бит = номер, как в panel.html
  const EV=()=>[["wait",t("Нужен ответ","Answer needed")],["done",t("Claude закончил","Claude finished")],["bg",t("Работа осталась в фоне","Work continues in the background")],["limit",t("Лимит","Limit")],["uac",t("Windows просит разрешения","Windows asks for permission")]];
  const KEYS=["bright","volume","sound","pip_set","screens"];
  let root=null,shown=false,timer=0,run=0,tick=0,lost="",st=null,conf=null,N={},ctl={},text="";
  let pending={},saving=0,failed=false,setVer=0,queue=Promise.resolve(),noteTimer=0;

  const can=()=>App.control(),live=()=>!!(st&&st.online&&!lost);
  const fail=e=>{const c=e&&e.code||"net";App.error(c);return c};
  const pct=(v,max)=>Math.round(v/max*100)+"%";
  function note(node,msg,kind){if(!node)return;node.textContent=msg;node.className="small "+(kind||"dim")}

  // ---------- настройки ----------
  const has=k=>conf&&conf[k]!==undefined;
  function make(k){
    const v=conf[k];
    if(k==="bright")return[UI.slider(t("Яркость","Brightness"),10,255,v,x=>pct(x,255),x=>save(k,()=>Math.round(+x)))];
    if(k==="volume")return[UI.slider(t("Общая громкость","Master volume"),0,255,v,x=>pct(x,255),x=>save(k,()=>Math.round(+x)))];
    if(k==="sound")return[UI.toggle(t("Звук стика","Stick sound"),v,x=>save(k,()=>!!x))];
    if(k==="pip_set")return[UI.select(t("Сценки Пипа","Pip scenes"),[["mix",t("Классика","Classic")],["seed",t("Семечка","Seed")],["wheel",t("Колесо","Wheel")],["jar",t("Банка","Jar")]],v,x=>save(k,()=>x))];
    return SCREENS.map((n,b)=>UI.toggle(n,!!(v>>b&1),x=>{
      if(!x&&!ctl[k].nodes.some(w=>w.input.checked)){ // стик не может остаться без экранов
        note(N.saved,t("Должен остаться хотя бы один экран.","At least one screen must stay on."),"warn");
        setTimeout(()=>ctl[k]&&ctl[k].nodes[b].set(true),0);return;
      }
      return save(k,old=>x?old|1<<b:old&~(1<<b));
    }));
  }
  // Новые данные не трогают поле, которое меняют или ещё сохраняют. Ползунок, пока его держат, бережёт сам UI
  function sync(k){
    const c=ctl[k];if(!c||!has(k))return;
    if(!c.nodes){c.nodes=make(k);c.box.replaceChildren(...c.nodes)}
    else if(!pending[k]&&!(k==="pip_set"&&c.box.contains(document.activeElement)&&Date.now()-c.last<15000))
      c.nodes.forEach((w,b)=>w.set(k==="screens"?!!(conf[k]>>b&1):conf[k]));
    for(const w of c.nodes)w.disable(!can());
  }
  function holder(k,cls,label){
    const c=ctl[k]={box:el("div",{className:cls||""}),nodes:null,last:0};
    if(label){c.box.setAttribute("role","group");c.box.setAttribute("aria-label",label)}
    for(const n of ["pointerdown","focusin","input","keydown"])c.box.addEventListener(n,()=>{c.last=Date.now()});
    return c.box;
  }
  // Изменения идут по очереди. fn считает новое значение от подтверждённого компьютером.
  // Отказ возвращаем полю: оно само встанет на прежнее значение и сообщит код в App.error
  function save(k,fn){
    pending[k]=(pending[k]||0)+1;saving++;setVer++;
    clearTimeout(noteTimer);note(N.saved,t("Сохраняю…","Saving…"));
    const job=queue.then(()=>Net.call("set",{changes:{[k]:fn(conf[k])}})).then(d=>{conf={...conf,...(d&&d.values||{})};return ""},e=>e||{code:"net"}).then(bad=>{
      saving--;setVer++;pending[k]--;
      if(bad){
        tick=0;failed=true; // ответ мог потеряться уже после записи: перечитаем настройки
        note(N.saved,t("Не сохранено, вернул прежнее значение. ","Not saved, the previous value is back. ")+UI.errText(bad.code),"bad");
      }else if(!saving&&!failed){
        note(N.saved,live()?t("Сохранено.","Saved."):t("Сохранено. Стик применит, когда подключится.","Saved. The stick will apply it when it connects."),"good");
        noteTimer=setTimeout(()=>note(N.saved,""),4000);
      }
      if(!saving)failed=false;
      setTimeout(()=>sync(k),0);
      if(bad)throw bad;
    });
    queue=job.catch(()=>{});
    return job;
  }
  async function loadSet(){
    if(saving)return;const v=setVer;
    const d=await Net.call("settings");
    if(v!==setVer||!d||!d.values)return; // пока ждали, значение поменяли здесь
    conf=d.values;paint();
  }

  // ---------- действия ----------
  async function act(op,a,ok,node){
    note(node,"");
    try{await Net.call(op,a);note(node,ok,"good");return true}
    catch(e){note(node,t("Не получилось. ","That didn't work. ")+UI.errText(fail(e)),"bad");return false}
  }
  function count(){
    if(!N.msg)return;text=N.msg.value;const n=text.length;
    N.count.textContent=n+" / 80";N.count.className="small num "+(n>=80?"warn":"dim");
    N.send.disable(!can()||!live()||!text.trim());
  }
  async function send(){
    const sent=N.msg.value.trim();if(!sent||!can()||!live()||N.busy)return;
    const n=N;n.busy=true;
    const ok=await act("message",{text:sent},t("Сообщение появится в течение 15 секунд.","The message will appear within 15 seconds."),n.did);
    n.busy=false;
    if(ok&&N.msg.value.trim()===sent){N.msg.value="";count()}
  }

  // ---------- вид ----------
  const fact=(a,b,k)=>el("div",{},el("span",{className:"dim small",textContent:a}),el("div",{className:"num"+(k?" "+k:""),textContent:b}));
  function wifi(r){
    if(r==null)return["—",""];
    return r>-60?[t("хороший","good"),"good"]:r>-75?[t("средний","fair"),""]:[t("слабый","weak"),"warn"];
  }
  function facts(){
    if(!st)return[];
    const ago=st.seen?Math.max(0,Math.round(Net.now()-st.seen)):null,seen=ago===null?t("ещё не подключался","never connected"):ago<15?t("только что","just now"):UI.dur(ago)+t(" назад"," ago");
    const last=fact(t("Последняя связь","Last seen"),seen);
    if(!st.online)return[last,...(st.fw?[fact(t("Прошивка","Firmware"),st.fw)]:[])];
    const w=wifi(st.rssi),low=st.bat!=null&&st.bat<=15&&!st.chg;
    return[fact(t("Заряд","Battery"),(st.bat==null?"—":st.bat+"%")+(st.chg?t(", заряжается",", charging"):""),low?"warn":""),
      fact(t("Сигнал Wi-Fi","Wi-Fi signal"),w[0],w[1]),fact(t("Открытый экран","Open screen"),st.screen||"—"),fact(t("Прошивка","Firmware"),st.fw||"—"),last];
  }
  function paint(){
    if(!root||!N.state)return;
    const on=live(),ctrl=can();
    const s=lost?[t("Нет связи с компьютером","No connection to the computer"),"warn"]:!st?[t("Загружаю…","Loading…"),"dim"]:on?[t("На связи","Connected"),"good"]:[t("Не подключён","Not connected"),"warn"];
    if(N.state.textContent!==s[0])N.state.textContent=s[0];
    N.state.className="small "+s[1];
    N.facts.replaceChildren(...facts());UI.show(N.facts,!!st);
    let h="";
    if(lost)h=UI.errText(lost)+(st?" "+t("Ниже последние полученные данные.","The last received data is shown below."):"");
    else if(st&&!on)h=t("Включите стик кнопкой питания. Он сам найдёт компьютер, если оба в одной сети. Найти стик, отправить сообщение и проверить сигнал сейчас нельзя.","Turn the stick on with its power button. It finds the computer by itself on the same network. Finding the stick, sending a message and testing signals are unavailable now.")+(ctrl?t(" Настройки менять можно: они применятся, когда стик подключится."," You can still change settings: they will apply when the stick connects."):"");
    if(N.help.textContent!==h)N.help.textContent=h;
    UI.show(N.help,!!h);UI.show(N.ro,!ctrl);
    for(const b of N.acts)b.disable(!ctrl||!on);
    if(!on)for(const n of [N.did,N.played])if(/good/.test(n.className))note(n,""); // обещание устарело: стик пропал
    N.msg.disabled=!ctrl;count();
    UI.show(N.wait,!conf);
    if(conf)for(const k of KEYS)sync(k);
  }
  function build(){
    clearTimeout(noteTimer);N={acts:[]};ctl={};
    const live_=()=>el("div",{className:"small",role:"status","aria-live":"polite"});
    N.state=el("span",{className:"small dim",role:"status"});N.facts=el("div",{className:"grid2"});N.help=el("p",{className:"small dim"});
    N.ro=el("div",{className:"card small dim",textContent:t("На компьютере включён режим просмотра","View only mode is on")});
    N.did=live_();N.played=live_();N.saved=live_();
    const find=UI.button(t("Найти стик","Find my stick"),{icon:"sound",kind:"primary",onclick:()=>act("ping",{},t("Стик подаст сигнал в течение 15 секунд.","The stick will beep within 15 seconds."),N.did)});
    N.msg=el("input",{type:"text",id:"stickMsg",maxLength:80,autocomplete:"off",value:text,oninput:count,"aria-describedby":"stickCount"});
    N.msg.setAttribute("enterkeyhint","send");N.msg.style.cssText="width:100%;min-height:44px;font-size:16px";
    N.count=el("span",{className:"small dim num",id:"stickCount"});
    N.send=UI.button(t("Показать на стике","Show on stick"),{icon:"send",onclick:send});
    const label=el("label",{className:"grow",textContent:t("Сообщение на экран","Message for the screen")});label.htmlFor="stickMsg";
    N.msg.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.isComposing){e.preventDefault();send()}});
    const tests=EV().map(([ev,name])=>{
      const b=UI.button(t("Проверить","Test"),{icon:"bell",onclick:()=>act("test",{ev},name+": "+t("стик проиграет сигнал через пару секунд.","the stick will play it in a couple of seconds."),N.played)});
      b.setAttribute("aria-label",t("Проверить сигнал: ","Test signal: ")+name);N.acts.push(b);
      const r=el("div",{className:"row"},el("span",{className:"grow",textContent:name}),b);r.style.cssText="justify-content:space-between;flex-wrap:nowrap;margin:8px 0";return r;
    });
    N.acts.push(find);
    N.wait=el("p",{className:"small dim",textContent:t("Загружаю настройки…","Loading settings…")});
    const sub=x=>{const h=el("h3",{textContent:x});h.style.cssText="font-size:14px;margin:16px 0 8px";return h};
    const row=el("div",{className:"row"},label,N.count);row.style.cssText="justify-content:space-between;margin:16px 0 6px";
    const sendRow=el("div",{className:"row"},N.send);sendRow.style.marginTop="10px";
    root.replaceChildren(N.ro,
      UI.card(t("Стик","Stick"),N.state,N.facts,N.help),
      UI.card(t("Найти и написать","Find and message"),find,row,N.msg,sendRow,N.did),
      UI.card(t("Проверка сигналов","Test signals"),...tests,N.played),
      UI.card(t("Быстрые настройки","Quick settings"),N.wait,holder("bright"),holder("volume"),holder("sound"),holder("pip_set"),sub(t("Какие экраны показывать","Screens to show")),holder("screens","grid2",t("Какие экраны показывать","Screens to show")),N.saved));
    paint();
  }

  // ---------- опрос, только пока вкладка открыта ----------
  async function poll(id){
    const jobs=[Net.call("stick").then(d=>{if(id===run){st=d;lost=""}})];
    if(!conf||tick%SET_EVERY===0)jobs.push(loadSet());
    tick++;
    const r=await Promise.allSettled(jobs);
    if(id!==run)return;
    if(r[0].status==="rejected")lost=fail(r[0].reason);
    if(r[1]&&r[1].status==="rejected"){tick=0;if(!lost)fail(r[1].reason);if(!conf)N.wait.textContent=t("Настройки не загрузились, пробую ещё раз. ","Settings didn't load, trying again. ")+UI.errText(r[1].reason&&r[1].reason.code||"net")}
    paint();
    timer=setTimeout(()=>poll(id),POLL);
  }
  App.tab({id:"stick",order:40,icon:"stick",title:["Стик","Stick"],
    mount(r){root=r;build()},
    show(){if(shown)return;shown=true;tick=0;poll(++run)},
    hide(){shown=false;run++;clearTimeout(timer)},
    lang(){if(root)build()}
  });
  App.on("control",()=>paint());
})();
