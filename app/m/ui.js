/* Общие элементы страницы телефона: глобальный объект UI. Стили живут в phone.html.
Разметка, которую создаёт каждый элемент:
  card      section.card > div.head > h2, дальше содержимое (без заголовка нет .head); .head доступен как node.head
  button    button.btn[.primary|.danger][.icon] > svg.ico + span; во время работы disabled + aria-busy="true"; .icon: без видимой подписи
  seg       div.seg[role=radiogroup] > button[role=radio][aria-checked]; выбранная ещё и .on
  toggle    label.toggle > span + input[type=checkbox][role=switch]   (вид переключателя рисует сам input: appearance:none, :checked)
  slider    div.slider > div.row > label + output.num;  input[type=range]   (доля заполнения 0..100% в --p у input)
  select    label.field > span + select
  meter     div.meter > div.row > span + b.num;  div.bar[.good|.warn|.bad][role=meter] > i[style=width]; нет датчика: .meter.off
  empty     p.empty
  toast     div.toasts (один на страницу, живая область) > div.toast[.good|.warn|.bad] > svg.ico + span
  icon      svg.ico viewBox 24x24, stroke=currentColor, размер задаёт CSS
У seg, toggle, slider, select, meter есть node.set(value) для новых данных (onchange не зовёт), у полей ещё node.disable(bool).
Если onchange или onclick вернул отказавший Promise, поле возвращает прежнее значение, а код ошибки уходит в App.error. */
"use strict";
const UI=(()=>{
const NS="http://www.w3.org/2000/svg";
let L=/^ru\b/i.test(navigator.language||"")?"ru":"en",uid=0;
const t=(ru,en)=>L==="ru"?ru:en,lang=()=>L,loc=()=>L==="ru"?"ru-RU":"en-GB";
function setLang(l){if((l==="ru"||l==="en")&&l!==L)L=l;document.documentElement.lang=L;return L}

function add(e,kids){for(const k of kids.flat(Infinity))if(k!=null&&k!==false&&k!==true)e.append(k);return e}
function el(tag,props,...kids){
  const e=document.createElement(tag);
  for(const[k,v]of Object.entries(props||{})){
    if(v==null)continue;
    if(k==="dataset")Object.assign(e.dataset,v);
    else if(k==="style"&&typeof v==="object"){for(const[a,b]of Object.entries(v))a.includes("-")?e.style.setProperty(a,b):e.style[a]=b}
    else if(/^on/.test(k)&&typeof v==="function")e.addEventListener(k.slice(2).toLowerCase(),v);
    else if(k==="class")e.className=v;
    else if(k in e&&!/^(aria|data)-|^(role|list|form|style)$/.test(k))e[k]=v;
    else if(v!==false||k.startsWith("aria-"))e.setAttribute(k,v===true&&!k.startsWith("aria-")?"":v);
  }
  return add(e,kids);
}
function svg(tag,attrs,...kids){
  const e=document.createElementNS(NS,tag);
  for(const[k,v]of Object.entries(attrs||{})){
    if(v==null)continue;
    if(/^on/.test(k)&&typeof v==="function")e.addEventListener(k.slice(2).toLowerCase(),v);
    else if(k==="dataset")Object.assign(e.dataset,v);
    else if(k==="textContent")e.textContent=v;
    else e.setAttribute(k==="className"?"class":k,v);
  }
  return add(e,kids);
}
// меняем только при отличии: иначе экранный диктор повторял бы одно и то же
const put=(e,s)=>{s=s==null?"":String(s);if(e&&e.textContent!==s)e.textContent=s};
const show=(e,on)=>{if(e&&e.hidden===!!on)e.hidden=!on};

// --- время и числа ---
const now=()=>{try{const n=Net.now();if(n>0)return n}catch(e){}return Date.now()/1000};
// время сервера переводим в часы телефона, чтобы оно совпадало с тем, что видно на его экране
const local=ts=>{const o=now()-Date.now()/1000;return new Date((ts-(Math.abs(o)>1.5?o:0))*1000)};
function dur(s){
  if(!(s>=60))return t("меньше минуты","less than a minute");
  s=Math.round(s/60);const d=Math.floor(s/1440),h=Math.floor(s%1440/60),m=s%60,D=t("д","d"),H=t("ч","h"),M=t("мин","min");
  return d?`${d} ${D} ${h} ${H}`:h?`${h} ${H} ${m} ${M}`:`${m} ${M}`;
}
function clock(s){s=Math.max(0,Math.floor(s)||0);const h=Math.floor(s/3600),m=Math.floor(s%3600/60),p=x=>String(x).padStart(2,"0");return h?`${h}:${p(m)}:${p(s%60)}`:`${m}:${p(s%60)}`}
const time=d=>d.toLocaleTimeString(loc(),{hour:"2-digit",minute:"2-digit"}),hm=ts=>time(local(ts));
function at(ts){const d=local(ts);return d.toDateString()===new Date().toDateString()?time(d):d.toLocaleDateString(loc(),{weekday:"short",day:"numeric",month:"short"})+", "+time(d)}
const num=n=>{n=+n||0;return n>=999500?(n/1e6).toFixed(1)+"M":n>=1e3?Math.round(n/1e3)+"K":String(Math.round(n))};

// --- значки ---
const ICONS={
  home:"M4 11l8-7 8 7M6 9.5V20h12V9.5M10 20v-6h4v6",
  chart:"M4 4v16h16M8 15l4-5 3 3 5-7",
  folder:"M3 6.5h6.5l2 2.5H21v10.5H3z",
  chip:"M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4",
  stick:"M7 2.5h10v19H7zM9.5 5.5h5v7h-5zM11 17h2",
  gear:"M4 7h9M17 7h3M4 17h3M11 17h9M15 4.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4zM9 14.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4z",
  refresh:"M20 5v5h-5M4 19v-5h5M19.2 10A7.6 7.6 0 0 0 5.6 7.6M4.8 14a7.6 7.6 0 0 0 13.6 2.4",
  bell:"M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15zM10 21h4",
  sound:"M4 9.5h3.5L12 5.5v13l-4.5-4H4zM15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.8 7.8 0 0 1 0 11",
  search:"M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.3 15.3L20.5 20.5",
  send:"M4 4.5L20.5 12 4 19.5 6.5 12zM6.5 12h7",
  back:"M19 12H5M11 6l-6 6 6 6",
  check:"M5 12.5l4.5 4.5L19.5 7",
  warn:"M12 4l9 16H3zM12 10v4.5M12 17.2v.1"
};
const icon=name=>svg("svg",{class:"ico",viewBox:"0 0 24 24",width:24,height:24,"aria-hidden":"true",focusable:"false",fill:"none",stroke:"currentColor","stroke-width":1.8,"stroke-linecap":"round","stroke-linejoin":"round"},
  svg("path",{d:ICONS[name]||"M12 11.9v.2"}));

// --- ошибки ---
const ERR={
  net:["Нет связи с компьютером. Проверьте, что он включён и телефон в той же сети Wi-Fi.","Can't reach the computer. Check that it is on and the phone is on the same Wi-Fi."],
  http:["LimitStick ответил ошибкой. Попробуйте ещё раз.","LimitStick returned an error. Try again."],
  token:["Ссылка больше не действует. Отсканируйте новый QR-код в настройках LimitStick на компьютере.","This link is no longer valid. Scan the new QR code in LimitStick settings on the computer."],
  missing:["В адресе нет ключа доступа. Отсканируйте QR-код в настройках LimitStick на компьютере.","The address has no access key. Scan the QR code in LimitStick settings on the computer."],
  off:["Страница для телефона выключена. Включите её в настройках LimitStick на компьютере.","The phone page is turned off. Turn it on in LimitStick settings on the computer."],
  lan:["Доступ только из домашней сети. Подключите телефон к той же сети Wi-Fi, что и компьютер.","Available on the home network only. Connect the phone to the same Wi-Fi as the computer."],
  readonly:["На компьютере включён режим просмотра","View only mode is on"],
  bad_value:["Такое значение не подходит","This value is not allowed"],
  bad_op:["LimitStick на компьютере не знает такой команды. Обновите страницу.","LimitStick on the computer doesn't know this command. Reload the page."],
  bad_request:["LimitStick не понял запрос. Обновите страницу.","LimitStick didn't understand the request. Reload the page."],
  replay:["Запрос уже был выполнен. Попробуйте ещё раз.","This request was already handled. Try again."],
  time:["Время на телефоне и компьютере не совпало. Попробуйте ещё раз.","The phone and computer clocks don't match. Try again."],
  busy:["LimitStick занят. Попробуйте через несколько секунд.","LimitStick is busy. Try again in a few seconds."]
};
const errText=code=>{const c=code&&typeof code==="object"?code.code:code,e=Object.prototype.hasOwnProperty.call(ERR,c)?ERR[c]:["Не получилось. Попробуйте ещё раз.","Something went wrong. Try again."];return t(e[0],e[1])};
function fail(e){
  if(!e||!e.code)console.error(e);
  const code=e&&e.code||"other";
  try{if(typeof App!=="undefined"&&App.error){App.error(code);return}}catch(x){console.error(x)}
  toast(errText(code),"bad");
}

// --- всплывающее сообщение ---
let box=null,gone=0;
function toast(text,kind){
  if(!box||!box.isConnected){box=el("div",{className:"toasts",role:"status","aria-live":"polite"});document.body.append(box)}
  clearTimeout(gone);
  const n=el("div",{className:"toast"+(kind?" "+kind:"")},kind&&icon(kind==="good"?"check":"warn"),el("span",{textContent:text}));
  n.onclick=()=>n.remove();
  box.replaceChildren(n);
  gone=setTimeout(()=>n.remove(),Math.max(3500,1500+String(text).length*60));
  return n;
}

// --- карточка и кнопка ---
function card(title,...kids){
  const head=title==null||title===""?null:el("div",{className:"head"},title instanceof Node?title:el("h2",{textContent:title}));
  const c=el("section",{className:"card"},head,kids);c.head=head;return c;
}
function button(text,o={}){
  const b=el("button",{type:"button",className:"btn"+(o.kind&&o.kind!=="plain"?" "+o.kind:"")+(o.iconOnly?" icon":""),disabled:!!o.disabled},o.icon&&icon(o.icon),!o.iconOnly&&el("span",{textContent:text}));
  if(o.iconOnly){b.setAttribute("aria-label",text);b.title=text}
  let off=!!o.disabled,busy=false;
  b.disable=on=>{off=!!on;b.disabled=off||busy};
  b.addEventListener("click",async ev=>{
    if(busy||!o.onclick)return;
    let r;try{r=o.onclick(ev)}catch(e){fail(e);return}
    if(!r||typeof r.then!=="function")return;
    const had=document.activeElement===b;
    busy=true;b.disabled=true;b.setAttribute("aria-busy","true");
    try{await r}catch(e){fail(e)}
    busy=false;b.disabled=off;b.removeAttribute("aria-busy");
    // отключённая кнопка теряет фокус: возвращаем, если его никто не забрал
    if(had&&!off&&b.isConnected&&(document.activeElement===document.body||!document.activeElement))b.focus({preventScroll:true});
  });
  return b;
}

// Значение поля: показываем сразу, при отказе возвращаем последнее принятое. Важен только самый новый запрос.
function keeper(value,paint,onchange){
  let good=value,cur=value,n=0,goodN=0,pending=0;
  return{
    get value(){return cur},
    // пока запрос не закончен, пришедшее старое значение не перебивает выбранное
    set(v){if(pending)return;good=cur=v;paint(v)},
    async pick(v){
      if(v===cur){paint(v);return}
      const my=++n;cur=v;paint(v);pending++;
      try{if(onchange)await onchange(v);if(my>goodN){goodN=my;good=v}}
      catch(e){if(my===n){cur=good;paint(good)}fail(e)}
      finally{pending--}
    }
  };
}
function seg(options,value,onchange,label){
  const btns=options.map(([v,text])=>el("button",{type:"button",role:"radio",onclick:()=>k.pick(v)},text));
  const paint=v=>{let any=false;btns.forEach((b,i)=>{const on=options[i][0]===v;any=any||on;b.classList.toggle("on",on);b.setAttribute("aria-checked",on);b.tabIndex=on?0:-1});if(!any&&btns[0])btns[0].tabIndex=0};
  const k=keeper(value,paint,onchange);paint(value);
  const box=el("div",{className:"seg",role:"radiogroup","aria-label":label,onkeydown:e=>{
    const i=btns.indexOf(e.target),d={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1}[e.key];
    const j=e.key==="Home"?0:e.key==="End"?btns.length-1:d&&(i+d+btns.length)%btns.length;
    if(i<0||j===undefined||btns[j].disabled)return;
    e.preventDefault();btns[j].focus();k.pick(options[j][0]);
  }},btns);
  box.set=k.set;box.disable=on=>btns.forEach(b=>b.disabled=!!on);
  return box;
}
function toggle(label,value,onchange){
  const i=el("input",{type:"checkbox",onchange:()=>k.pick(i.checked)});i.setAttribute("role","switch");
  const paint=v=>{i.checked=!!v},k=keeper(!!value,paint,onchange);paint(value);
  const w=el("label",{className:"toggle"},el("span",{textContent:label}),i);
  w.set=v=>k.set(!!v);w.disable=on=>i.disabled=!!on;w.input=i;
  return w;
}
function slider(label,min,max,value,fmt,onchange){
  const id="ui"+ ++uid,out=el("output",{className:"num"});out.setAttribute("for",id);
  const i=el("input",{type:"range",id,min,max,step:1});i.style.touchAction="pan-y";
  const text=v=>fmt?String(fmt(v)):String(v);
  const label2=v=>{put(out,text(v));i.setAttribute("aria-valuetext",text(v));i.style.setProperty("--p",(max>min?(v-min)/(max-min)*100:0)+"%")};
  const paint=v=>{i.value=v;label2(+i.value)},k=keeper(+value,paint,onchange);paint(value);
  let g=null,wait=0;
  const flush=()=>{clearTimeout(wait);wait=0;k.pick(+i.value)};
  const revert=()=>{clearTimeout(wait);wait=0;paint(k.value)};
  // Палец мог просто листать страницу: такой жест значение не меняет.
  const start=(x,y)=>{if(wait)flush();g={x,y,dx:0,dy:0,dead:false}};
  const move=(x,y)=>{if(!g||g.dead)return;g.dx=Math.max(g.dx,Math.abs(x-g.x));g.dy=Math.max(g.dy,Math.abs(y-g.y));if(g.dy>10&&g.dy>2*g.dx){g.dead=true;revert()}};
  const end=()=>{if(!g)return;const dead=g.dead;
    // событие change может прийти чуть позже отпускания
    setTimeout(()=>{g=null;dead?revert():flush()},0)};
  const cancel=()=>{if(g)g.dead=true;end()};
  const over=e=>{removeEventListener("pointerup",over);removeEventListener("pointercancel",over);e.type==="pointercancel"?cancel():end()};
  i.addEventListener("pointerdown",e=>{if(!e.isPrimary||e.button||i.disabled)return;
    start(e.clientX,e.clientY);addEventListener("pointerup",over);addEventListener("pointercancel",over)});
  i.addEventListener("pointermove",e=>{if(e.pointerType!=="mouse")move(e.clientX,e.clientY)});
  // отпустить палец или мышь можно и за пределами ползунка, поэтому конец жеста ловим на всём окне
  i.addEventListener("touchend",end,{passive:true});i.addEventListener("touchcancel",cancel,{passive:true});
  i.addEventListener("input",()=>{if(g&&g.dead){paint(k.value);return}label2(+i.value)});
  // с клавиатуры change идёт на каждое нажатие: ждём паузу, чтобы не слать запрос на каждый шаг
  i.addEventListener("change",()=>{if(g){if(g.dead)paint(k.value);return}clearTimeout(wait);wait=setTimeout(flush,500)});
  i.addEventListener("blur",()=>{if(wait)flush()});
  const w=el("div",{className:"slider"},el("div",{className:"row"},el("label",{htmlFor:id,textContent:label}),out),i);
  // пока ползунок держат, новые данные с компьютера его не двигают
  w.set=v=>{if(g||wait)return;k.set(+v)};w.disable=on=>i.disabled=!!on;w.input=i;
  return w;
}
function select(label,options,value,onchange){
  const s=el("select",{onchange:()=>{const o=options[s.selectedIndex];if(o)k.pick(o[0])}},options.map(([,text])=>el("option",{textContent:text})));
  const paint=v=>{s.selectedIndex=options.findIndex(o=>o[0]===v)},k=keeper(value,paint,onchange);paint(value);
  const w=el("label",{className:"field"},el("span",{textContent:label}),s);
  w.set=k.set;w.disable=on=>s.disabled=!!on;w.input=s;
  return w;
}
function meter(label,value,text,kind){
  const b=el("b",{className:"num"}),i=el("i"),bar=el("div",{role:"meter","aria-label":label,"aria-valuemin":0,"aria-valuemax":100},i);
  const w=el("div",{className:"meter"},el("div",{className:"row"},el("span",{textContent:label}),b),bar);
  w.set=(v,text,kind)=>{
    const has=v!=null&&v>=0,p=has?Math.min(100,+v):0,s=text!=null?String(text):has?Math.round(p)+"%":t("нет данных","no data"),c="bar"+(kind?" "+kind:"");
    w.classList.toggle("off",!has);put(b,s);if(bar.className!==c)bar.className=c;
    if(i.style.width!==p+"%")i.style.width=p+"%";
    if(has)bar.setAttribute("aria-valuenow",Math.round(p));else bar.removeAttribute("aria-valuenow");
    bar.setAttribute("aria-valuetext",s);
  };
  w.set(value,text,kind);return w;
}
const empty=text=>el("p",{className:"empty",textContent:text});

return{el,svg,t,lang,setLang,put,show,dur,clock,hm,at,num,icon,icons:Object.keys(ICONS),card,button,seg,toggle,slider,select,meter,empty,toast,errText};
})();
