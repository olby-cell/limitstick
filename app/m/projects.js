"use strict";
// Вкладка «Проекты»: на что уходят токены Claude Code
(()=>{
  const {el,t}=UI,EVERY=60000,OTHER="\u0000other";
  let root,data=null,err="",busy=false,shown=false,timer=0,span="week",kind="projects",open=null,n={},rows=new Map();
  const css=(e,s)=>{Object.assign(e.style,s);return e};
  const full=v=>Number(v).toLocaleString(UI.lang()==="ru"?"ru-RU":"en-GB");
  const tok=v=>`${UI.num(v)} ${t("токенов","tokens")}`;
  const pct=p=>p>0&&p<1?"<1%":Math.round(p)+"%";
  // claude-sonnet-4-5-20250929 -> Sonnet 4.5; незнакомое имя остаётся как есть
  function model(id){
    const m=/^claude-(?:(\d+)(?:-(\d{1,2}))?-)?([a-z]+)(?:-(\d{1,2})(?:-(\d{1,2}))?)?(?:-\d{8})?$/.exec(id);
    if(!m)return id;
    const v=[m[1]||m[4],m[1]?m[2]:m[5]].filter(Boolean).join(".");
    return m[3][0].toUpperCase()+m[3].slice(1)+(v?" "+v:"");
  }
  const title=k=>k===OTHER?t("Остальные","Others"):kind==="models"?model(k)||t("Без названия","No name"):k||t("Без папки","No folder");
  // Сервер отдаёт до 8 строк на список. Итог берём по более полному, разницу показываем строкой «Остальные»
  function view(){
    const s=data[span]||{},sum=(k,i)=>(s[k]||[]).reduce((a,r)=>a+r[i],0);
    const [total,cache]=s.total||[Math.max(sum("projects",1),sum("models",1)),Math.max(sum("projects",2),sum("models",2))];
    const list=(s[kind]||[]).slice(),a=total-sum(kind,1),b=cache-sum(kind,2);
    if(a>0)list.push([OTHER,a,b]);
    return {total,cache,list};
  }
  function makeRow(key){
    const r={};
    r.name=css(el("span"),{flex:"1",minWidth:"0",fontWeight:"600"});
    r.val=css(el("span",{className:"dim"}),{flex:"none",fontVariantNumeric:"tabular-nums",whiteSpace:"nowrap",fontWeight:"400"});
    r.fill=css(el("i"),{display:"block",height:"100%",background:"var(--accent)"});
    const bar=css(el("span",{className:"bar"},r.fill),{display:"block",width:"100%",height:"6px",margin:"6px 0 0"});
    r.info=css(el("dl",{className:"small"}),{margin:"0",padding:"0 0 10px",display:"grid",gridTemplateColumns:"minmax(0,1fr) auto",gap:"4px 12px"});
    r.info.id="proj-info-"+(makeRow.id=(makeRow.id||0)+1);
    r.btn=css(el("button",{type:"button",onclick(){open=open===key?null:key;draw()}},
      css(el("span"),{display:"flex",gap:"12px",alignItems:"baseline",width:"100%"}),bar),
      {display:"block",width:"100%",minHeight:"48px",margin:"0",padding:"8px 0",border:"0",borderRadius:"6px",background:"transparent",color:"inherit",font:"inherit",textAlign:"left",cursor:"pointer"});
    r.btn.firstChild.append(r.name,r.val);
    r.btn.setAttribute("aria-controls",r.info.id);
    r.box=el("div",{},r.btn,r.info);
    return r;
  }
  function drawRow(r,[key,used,cache],total){
    const on=open===key,p=total?used/total*100:0,name=title(key);
    UI.put(r.name,name);UI.put(r.val,`${UI.num(used)} · ${pct(p)}`);
    // закрытая строка обрезает длинное имя, открытая показывает целиком
    css(r.name,on?{whiteSpace:"normal",overflow:"visible",overflowWrap:"anywhere"}:{whiteSpace:"nowrap",overflow:"hidden",textOverflow:"ellipsis"});
    r.fill.style.width=(used>0?Math.max(1,p):0)+"%";
    r.btn.setAttribute("aria-expanded",on);r.btn.setAttribute("aria-label",`${name}, ${tok(used)}, ${pct(p)}`);
    r.info.hidden=!on;r.info.style.display=on?"grid":"none";
    if(!on)return;
    const line=[[t("Токены без кэша","Tokens without cache"),full(used)],[t("Доля от всех","Share of total"),p.toFixed(1)+"%"],[t("Прочитано из кэша","Read from cache"),full(cache)]];
    if(kind==="models"&&key!==OTHER&&name!==key)line.push([t("Модель","Model"),key]);
    r.info.replaceChildren(...line.flatMap(([a,b])=>[el("dt",{className:"dim",textContent:a}),
      css(el("dd",{textContent:b}),{margin:"0",textAlign:"right",overflowWrap:"anywhere",fontVariantNumeric:"tabular-nums"})]));
  }
  function draw(){
    if(!root)return;
    UI.show(n.wait,!data&&!err);UI.show(n.fail,!data&&!!err);UI.show(n.body,!!data);UI.show(n.old,!!data&&!!err);
    if(err){UI.put(n.failText,UI.errText(err));UI.put(n.old,t("Не удалось обновить, показаны прежние данные. ","Could not refresh, showing earlier data. ")+UI.errText(err))}
    if(!data)return;
    const v=view(),has=v.list.length>0;
    UI.show(n.sum,has);UI.show(n.list,has);UI.show(n.none,!has);
    UI.put(n.total,`${full(v.total)} ${t("токенов","tokens")}`);UI.put(n.cache,t(`Ещё ${UI.num(v.cache)} прочитано из кэша, в сумму и доли не входит`,`Plus ${UI.num(v.cache)} read from cache, not included in the total or shares`)+(span==="all"&&data.since?t(". Счёт идёт с ",". Counted since ")+new Date(data.since*1000).toLocaleDateString(UI.lang()==="ru"?"ru-RU":"en-GB",{day:"numeric",month:"long",year:"numeric"}):""));
    const keep=new Set(v.list.map(r=>r[0]));
    for(const [k,r] of rows)if(!keep.has(k)){r.box.remove();rows.delete(k)}
    // строки переиспользуются: фокус, раскрытая строка и прокрутка остаются на месте
    const active=document.activeElement;
    v.list.forEach((x,i)=>{
      let r=rows.get(x[0]);if(!r)rows.set(x[0],r=makeRow(x[0]));
      drawRow(r,x,v.total);
      if(n.list.children[i]!==r.box)n.list.insertBefore(r.box,n.list.children[i]||null);
    });
    if(active&&active!==document.activeElement&&n.list.contains(active))active.focus({preventScroll:true});
  }
  async function load(){
    if(busy)return;busy=true;
    try{
      const d=await Net.call("projects",{});
      if(!d||!d.week||!d.today)throw {code:"http"};
      data=d;err="";
    }catch(e){err=e&&e.code||"net";if(shown)App.error(err)}
    busy=false;draw();
  }
  function build(){
    const reset=()=>{open=null;rows.clear();n.list.replaceChildren();draw()};
    const s1=UI.seg([["today",t("Сегодня","Today")],["week",t("7 дней","7 days")],["all",t("Всё время","All time")]],span,v=>{span=v;reset()});
    const s2=UI.seg([["projects",t("Проекты","Projects")],["models",t("Модели","Models")]],kind,v=>{kind=v;reset()});
    s1.setAttribute("aria-label",t("Период","Period"));s2.setAttribute("aria-label",t("Группировка","Group by"));
    rows.clear();
    n={wait:el("div",{className:"skeleton","aria-label":t("Загрузка","Loading")}),failText:el("p",{className:"dim"}),old:el("p",{className:"small warn",role:"status"}),
      total:css(el("div"),{fontSize:"26px",fontWeight:"680",lineHeight:"1.2",fontVariantNumeric:"tabular-nums"}),cache:el("p",{className:"dim small"}),
      list:el("div",{className:"list"}),none:UI.empty(t("За это время Claude Code здесь не использовался.","Claude Code wasn't used here in this period."))};
    css(n.wait,{minHeight:"180px"});css(n.cache,{margin:"4px 0 0"});css(n.list,{marginTop:"12px"});css(n.old,{margin:"0 0 10px"});
    n.fail=el("div",{},n.failText,UI.button(t("Повторить","Try again"),{icon:"refresh",kind:"plain",onclick:load}));
    n.sum=el("div",{},n.total,n.cache);
    n.body=el("div",{},n.old,n.sum,n.none,n.list);
    root.replaceChildren(UI.card(t("На что уходят токены","Where tokens go"),
      css(el("div",{},s1,s2),{display:"flex",flexWrap:"wrap",gap:"8px",margin:"10px 0 14px"}),n.wait,n.fail,n.body,
      css(el("p",{className:"dim small",textContent:t("Считается по журналам Claude Code на этом компьютере. Чат на сайте сюда не входит.","Counted from Claude Code logs on this computer. Chats on the website are not included.")}),{margin:"14px 0 0"})));
    draw();
  }
  App.tab({id:"projects",order:20,icon:"folder",title:["Проекты","Projects"],
    mount(r){root=r;build()},
    show(){shown=true;clearInterval(timer);timer=setInterval(load,EVERY);load()},
    hide(){shown=false;clearInterval(timer);timer=0},
    lang(){if(root)build()}});
})();
