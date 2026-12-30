// Вкладка «Настройки»: группы строятся из ответа операции settings, каждое изменение сохраняется сразу
(()=>{
"use strict";
const T={
ru:{
  gr:{limits:"Чьи лимиты показывать",warn:"Предупреждения о лимите",quiet:"Тихие часы",wait:"Сигнал: нужен ваш ответ",uac:"Сигнал: Windows просит разрешение",done:"Сигнал: Claude закончил",bg:"Сигнал: работа продолжается в фоне",limit:"Сигнал: лимит",screen:"Экран стика",pc:"Нагрузка компьютера",other:"Общие",only:"Только на компьютере"},
  show:{claude:"Только Claude",chatgpt:"Только ChatGPT",both:"Claude и ChatGPT"},
  svc:{claude:"Claude",chatgpt:"ChatGPT",both:"Оба"},
  set:{show:"Показывать",work_svc:"Чью работу показывает Пип",pip_svc:"Чей лимит у Пипа",graph_svc:"Чей лимит на графиках",warn1:"Предупредить, когда осталось, %",warn2:"Ещё раз, когда осталось, %",warn_forecast:"Предупредить, если лимита не хватит до сброса",week1:"Недельный лимит: предупредить, когда осталось, %",week2:"Недельный лимит: ещё раз, %",quiet_from:"Не шуметь с",quiet_to:"Не шуметь до",
    stop_when_here:"Не повторять, если я уже за компьютером",done_min:"Не сигналить об ответах короче, сек",party_sec:"Радоваться «готово», сек (потом сон)",dim_after:"Притушить экран через, сек (0 — никогда)",pc_awake:"Нагрузка и часы не притухают",motion_wake:"Включать экран, когда стик берут в руки",offline:"Если компьютер выключен",notify:"Уведомления Windows",lang:"Язык"},
  ev:{sound:"Звук",vol:"Громкость",repeat:"Повторять каждые, сек (0 — нет)",screen:"Включать экран",night:"Звучать и в тихие часы"},
  snd:{off:"Без звука",double:"Двойной писк",triple:"Тройной писк",squeak:"Писк Пипа",melody:"Мелодия: 2 длинных, 2 коротких",bells:"Колокольчики",rise:"Подъём",drop:"Капля"},
  off:{off:"Выключить стик",clock:"Показывать часы"},pcn:["Видеокарта","Температура","Видеопамять","Процессор","Память"],
  play:"Проиграть",played:"Стик проиграет сигнал через пару секунд.",saving:"Сохраняю…",saved:"Сохранено",failed:"Не сохранилось",
  range:(a,b)=>`Введите целое число от ${a} до ${b}.`,order:"«Ещё раз» должно быть меньше первого предупреждения.",value:"Такое значение не подходит.",one:"Оставьте хотя бы один показатель.",
  same:"Время начала и конца совпадает: тихих часов нет.",pcLead:"Что показывать на экране нагрузки.",langNote:"Язык сменится и на компьютере, и на стике.",
  stick:"Яркость, звук и общая громкость, сценки Пипа и набор экранов — на вкладке «Стик».",open:"Открыть «Стик»",view:"На компьютере включён режим просмотра",load:"Загружаю настройки…",retry:"Повторить",noLoad:"Настройки не загрузились.",
  onlyLead:"Эти настройки по ссылке с телефона не меняются: если ссылка попадёт к другому человеку, он не получит доступ к аккаунту и компьютеру.",
  only:[["Session key","Даёт доступ к вашему аккаунту claude.ai."],["Разрешение отвечать на запросы Claude","Кнопки «Разрешить» и «Запретить» на телефоне включаются в панели."],["Запуск вместе с Windows","Меняет автозагрузку Windows."],["Обновления","Устанавливают программу на компьютер."]]},
en:{
  gr:{limits:"Whose limits to show",warn:"Limit warnings",quiet:"Quiet hours",wait:"Signal: answer needed",uac:"Signal: Windows asks for permission",done:"Signal: Claude finished",bg:"Signal: work continues in the background",limit:"Signal: limit",screen:"Stick screen",pc:"Computer load",other:"General",only:"Only on the computer"},
  show:{claude:"Claude only",chatgpt:"ChatGPT only",both:"Claude and ChatGPT"},
  svc:{claude:"Claude",chatgpt:"ChatGPT",both:"Both"},
  set:{show:"Show",work_svc:"Whose work Pip shows",pip_svc:"Whose limit Pip shows",graph_svc:"Whose limit charts show",warn1:"Warn when left, %",warn2:"Warn again when left, %",warn_forecast:"Warn if the limit won't last until reset",week1:"Weekly limit: warn when left, %",week2:"Weekly limit: warn again, %",quiet_from:"Stay quiet from",quiet_to:"Stay quiet until",
    stop_when_here:"Don't repeat when I'm at the computer",done_min:"Skip answers shorter than, sec",party_sec:"Celebrate for, sec (then sleep)",dim_after:"Dim the screen after, sec (0 = never)",pc_awake:"Load and clock never dim",motion_wake:"Wake the screen when picked up",offline:"When the computer is off",notify:"Windows notifications",lang:"Language"},
  ev:{sound:"Sound",vol:"Volume",repeat:"Repeat every, sec (0 = no)",screen:"Wake the screen",night:"Sound in quiet hours too"},
  snd:{off:"Silent",double:"Double beep",triple:"Triple beep",squeak:"Pip squeak",melody:"Melody: 2 long, 2 short",bells:"Bells",rise:"Rise",drop:"Drop"},
  off:{off:"Turn the stick off",clock:"Show a clock"},pcn:["GPU","Temperature","GPU memory","CPU","Memory"],
  play:"Play",played:"The stick will play it in a couple of seconds.",saving:"Saving…",saved:"Saved",failed:"Not saved",
  range:(a,b)=>`Enter a whole number from ${a} to ${b}.`,order:"The second warning must be lower than the first.",value:"This value doesn't fit.",one:"Keep at least one reading.",
  same:"Start and end are the same, so there are no quiet hours.",pcLead:"What to show on the load screen.",langNote:"This also changes the language on the computer and the stick.",
  stick:"Brightness, sound and master volume, Pip scenes and the set of screens are on the Stick tab.",open:"Open Stick",view:"View only mode is on",load:"Loading settings…",retry:"Try again",noLoad:"The settings didn't load.",
  onlyLead:"These can't be changed through the phone link: if someone else gets the link, they won't get into your account or computer.",
  only:[["Session key","Gives access to your claude.ai account."],["Permission to answer Claude requests","Allow and Deny buttons on the phone are turned on in the dashboard."],["Start with Windows","Changes what Windows starts."],["Updates","Install software on the computer."]]}};
const CSS=`.sg{padding:0}.sg>summary{display:flex;align-items:center;gap:10px;min-height:52px;padding:12px 16px;font-weight:650;cursor:pointer;list-style:none}
.sg>summary::-webkit-details-marker{display:none}.sg>summary::after{content:"";flex:none;width:8px;height:8px;margin:0 4px 4px auto;border:solid var(--dim);border-width:0 2px 2px 0;transform:rotate(45deg)}
.sg[open]>summary::after{transform:rotate(225deg);margin-bottom:-4px}.sg-b{border:0;margin:0;min-width:0;padding:0 16px 12px}
.sg-c{padding:6px 0;border-top:1px solid var(--line)}.sg-n{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px}.sg-n>label{flex:1;min-width:0;overflow-wrap:anywhere}
.sg-n>input{flex:none;width:92px;min-height:44px;padding:8px 10px;font:inherit;font-size:16px;text-align:right;color:inherit;background:var(--bg);border:1px solid var(--dim);border-radius:10px}
.sg-n>input[aria-invalid=true]{border-color:var(--bad)}.sg .field>span,.sg .toggle>span{min-width:0;overflow-wrap:anywhere}.sg .field select{min-width:0;max-width:62%}.sg-m:empty{display:none}.sg-m{margin:2px 0 4px}.sg-o{margin:0;padding:0;list-style:none}.sg-o li{padding:8px 0;border-top:1px solid var(--line)}.sg-o b{display:block}`;
const EV=["wait","uac","done","bg","limit"];
let root=null,body=null,vals=null,rules=null,cells={},open={},chain=Promise.resolve(),busy=0,seq=0,shown=false,loading=false,ids=0;
const L=()=>T[UI.lang()==="en"?"en":"ru"],has=k=>!!vals&&k in vals&&!!rules&&k in rules;
const can=()=>!!App.control(),el=(...a)=>UI.el(...a),line=(t,c="dim small")=>el("p",{className:c,textContent:t});
const isNum=r=>Array.isArray(r)&&r.length===2&&typeof r[0]==="number";

// Строка настройки: make() рисует элемент по vals, say() пишет под ним итог
function cell(key,make){
  const box=el("div"),msg=el("div",{className:"sg-m small"}),c={key,n:0};msg.setAttribute("role","status");
  c.node=el("div",{className:"sg-c"},box,msg);
  c.draw=()=>{const q="input,select,button",f=[...box.querySelectorAll(q)].indexOf(document.activeElement);box.replaceChildren(...[].concat(make(c)));if(f>=0){const x=box.querySelectorAll(q)[f];if(x)x.focus({preventScroll:true})}};
  c.say=(t,kind="",ms=0)=>{clearTimeout(c.timer);msg.className="sg-m small "+(kind||"dim");msg.textContent=t;if(ms)c.timer=setTimeout(()=>msg.textContent="",ms)};
  c.draw();(cells[key]=cells[key]||[]).push(c);return c.node}

function why(e){const l=L();
  if(e&&e.say)return e.say;
  if(e&&e.code==="bad_value")return e.field==="warn2"||e.field==="week2"?l.order:l.value;
  return e&&e.code==="readonly"?l.view:UI.errText(e&&e.code||"net")}

// Изменения идут по очереди: calc() считает новое значение от уже сохранённых
function save(c,calc){
  const n=++c.n;busy++;seq++;c.say(L().saving);
  chain=chain.then(async()=>{let err=null,v;
    try{v=calc();const d=await Net.call("set",{changes:{[c.key]:v}});vals={...vals,[c.key]:v,...(d&&d.values)}}catch(e){err=e||{}}
    busy--;const last=n===c.n;
    if(err){if(last)c.draw();c.say(L().failed+". "+why(err),"bad");if(err.code&&err.code!=="bad_value")App.error(err.code)}
    else if(c.key==="lang"){UI.setLang(vals.lang);draw();for(const x of cells.lang||[])x.say(L().saved,"good",2500)}
    else if(c.key==="show"&&last){draw();for(const x of cells.show||[])x.say(L().saved,"good",2500)}
    else if(last){if(vals[c.key]!==v)c.draw();c.say(L().saved,"good",2500);if(c.key.startsWith("quiet_"))sameHours()}
    // после обрыва связи неясно, дошло ли изменение: спрашиваем настоящие значения
    if(err&&(err.code==="net"||err.code==="http")&&!busy)load()})}

const bool=(key,label)=>has(key)&&cell(key,c=>UI.toggle(label,!!vals[key],v=>save(c,()=>v)));
const pick=(key,label,name)=>has(key)&&cell(key,c=>UI.select(label,options(key).map(v=>[v,name(v)]),vals[key],v=>save(c,()=>options(key).find(x=>String(x)===String(v)))));
const options=k=>isNum(rules[k])?Array.from({length:rules[k][1]-rules[k][0]+1},(_,i)=>rules[k][0]+i):rules[k];
const range=(key,label)=>has(key)&&cell(key,c=>UI.slider(label,rules[key][0],rules[key][1],vals[key],v=>v+"%",v=>save(c,()=>Math.round(+v))));
const number=(key,label)=>has(key)&&cell(key,c=>{
  const[min,max]=rules[key],i=el("input"),t=el("label",{textContent:label});
  i.type="number";i.inputMode="numeric";i.min=min;i.max=max;i.step=1;i.value=vals[key];i.id="sg_"+key+(++ids);t.setAttribute("for",i.id);
  i.onkeydown=e=>{if(e.key==="Enter")i.blur()};
  i.onchange=()=>{const v=i.value.trim()===""?NaN:+i.value;
    if(!Number.isInteger(v)||v<min||v>max){c.draw();c.say(L().failed+". "+L().range(min,max),"bad");return}
    save(c,()=>v)};
  return el("div",{className:"sg-n"},t,i)});
const bit=(key,b,label)=>has(key)&&cell(key,c=>UI.toggle(label,!!(vals[key]>>b&1),on=>save(c,()=>{const v=on?vals[key]|1<<b:vals[key]&~(1<<b);if(!v)throw{say:L().one};return v})));

// Кнопка «Проиграть» со своей строкой ответа
function play(ev){const msg=el("div",{className:"sg-m small"});msg.setAttribute("role","status");let t;
  const say=(s,k,ms)=>{clearTimeout(t);msg.className="sg-m small "+k;msg.textContent=s;if(ms)t=setTimeout(()=>msg.textContent="",ms)};
  const b=UI.button(L().play,{icon:"sound",kind:"plain",onclick:async()=>{
    try{await chain;await Net.call("test",{ev});say(L().played,"dim",4000)}catch(e){say(why(e),"bad");if(e&&e.code)App.error(e.code)}}});
  b.setAttribute("aria-label",L().play+". "+L().gr[ev]);return el("div",{className:"sg-c"},b,msg)}

let same=null;
function sameHours(){if(same)UI.show(same,has("quiet_from")&&has("quiet_to")&&vals.quiet_from===vals.quiet_to)}

function group(id,rows,fixed){rows=rows.filter(Boolean);if(!rows.length)return null;
  const inner=fixed?el("div",{className:"sg-b"},...rows):el("fieldset",{className:"sg-b"},...rows),d=el("details",{className:"card sg"},el("summary",{textContent:L().gr[id]}),inner);
  if(!fixed){inner.disabled=!can();inner.setAttribute("aria-label",L().gr[id])}
  d.open=!!open[id];d.addEventListener("toggle",()=>open[id]=d.open);return d}

function signal(ev,...extra){const l=L(),k=f=>ev+"_"+f;
  const rows=[pick(k("sound"),l.ev.sound,v=>l.snd[v]||v),has(k("sound"))&&play(ev),range(k("vol"),l.ev.vol),number(k("repeat"),l.ev.repeat),bool(k("screen"),l.ev.screen),bool(k("night"),l.ev.night),...extra];
  return group(ev,rows)}

function draw(){if(!body)return;const l=L(),s=l.set,hour=v=>String(v).padStart(2,"0")+":00";cells={};same=null;
  if(!vals){body.replaceChildren(line(l.load));return}
  if(has("quiet_from")&&has("quiet_to"))same=line(l.same,"small warn");
  const extra={wait:()=>[bool("stop_when_here",s.stop_when_here)],done:()=>[number("done_min",s.done_min),number("party_sec",s.party_sec)]};
  const pcs=has("pc_items")?l.pcn.map((n,b)=>rules.pc_items[1]>>b&1?bit("pc_items",b,n):null):[];
  body.replaceChildren(...[
    can()?null:el("div",{className:"card"},line(l.view,"")),
    group("limits",[pick("show",s.show,v=>l.show[v]||v),...(vals.show==="both"?["work_svc","pip_svc","graph_svc"].map(k=>pick(k,s[k],v=>l.svc[v]||v)):[])]),
    group("warn",[number("warn1",s.warn1),number("warn2",s.warn2),bool("warn_forecast",s.warn_forecast),number("week1",s.week1),number("week2",s.week2)]),
    group("quiet",[pick("quiet_from",s.quiet_from,hour),pick("quiet_to",s.quiet_to,hour),same]),
    ...EV.map(e=>signal(e,...(extra[e]?extra[e]():[]))),
    group("screen",[number("dim_after",s.dim_after),bool("pc_awake",s.pc_awake),bool("motion_wake",s.motion_wake),pick("offline",s.offline,v=>l.off[v]||v)]),
    el("div",{className:"card"},line(l.stick),UI.button(l.open,{icon:"stick",kind:"plain",onclick:()=>App.open("stick")})),
    group("pc",pcs.length?[line(l.pcLead),...pcs]:[]),
    group("other",[bool("notify",s.notify),pick("lang",s.lang,v=>({ru:"Русский",en:"English"})[v]||v),has("lang")&&line(l.langNote)]),
    group("only",[line(l.onlyLead),el("ul",{className:"sg-o"},...l.only.map(([a,b])=>el("li",{},el("b",{textContent:a}),el("span",{className:"dim small",textContent:b}))))],true)
  ].filter(Boolean));sameHours()}

async function load(){if(loading||busy||!shown)return;loading=true;const n=seq;
  try{const d=await Net.call("settings",{});
    // пока ждали ответ, человек мог что-то изменить: тогда ответ уже старый
    if(n===seq&&d&&d.values&&d.rules){const first=!vals,old=vals,was=JSON.stringify(rules);vals=d.values;rules=d.rules;
      if(first||was!==JSON.stringify(rules)||Object.keys(old).length!==Object.keys(vals).length)draw();
      else{for(const k in cells)if(old[k]!==vals[k])for(const c of cells[k])c.draw();sameHours()}}}
  catch(e){const code=e&&e.code||"net";App.error(code);
    if(!vals&&body)body.replaceChildren(el("div",{className:"card"},line(L().noLoad+" "+UI.errText(code),"bad"),UI.button(L().retry,{icon:"refresh",kind:"plain",onclick:load})))}
  finally{loading=false}}

App.tab({id:"settings",order:50,icon:"gear",title:["Настройки","Settings"],
  mount(r){root=r;body=el("div",{className:"cards"});body.style.cssText="display:grid;gap:12px;grid-template-columns:minmax(0,1fr);min-width:0";root.append(el("style",{textContent:CSS}),body);draw();let was=can();App.on("control",()=>{if(can()!==was){was=can();draw()}})},
  show(){shown=true;load()},hide(){shown=false},lang(){draw()}});
})();
