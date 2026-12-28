"use strict";
const el=id=>document.getElementById(id);
const data=[
 {category:"Small plates",name:"Charred aubergine dip",description:"Smoky aubergine, tahini, lemon, olive oil and warm flatbread.",cents:1100,diets:["Vegan","Vegetarian"]},
 {category:"Small plates",name:"Crisped chickpeas",description:"Sumac, sea salt and preserved lemon.",cents:750,diets:["Vegan","Vegetarian","Gluten-free"]},
 {category:"Small plates",name:"Halloumi & honey",description:"Golden grilled vegetarian halloumi, orange blossom honey and thyme.",cents:1250,diets:["Vegetarian","Gluten-free"]},
 {category:"Small plates",name:"Roasted pepper mezze",description:"Sweet peppers, walnuts, herbs and pita.",cents:1000,diets:["Vegan","Vegetarian"]},
 {category:"Mains",name:"Wood-fired chicken",description:"Lemon-herb chicken, roasted potatoes and citrus greens.",cents:2400,diets:["Gluten-free"]},
 {category:"Mains",name:"Harissa cauliflower",description:"Roasted cauliflower, herbed lentils, tahini and pomegranate.",cents:1950,diets:["Vegan","Vegetarian","Gluten-free"]},
 {category:"Mains",name:"Market fish",description:"Seared white fish, olive oil, lemon and seasonal vegetables.",cents:2800,diets:["Gluten-free"]},
 {category:"Mains",name:"Mushroom orzo",description:"Creamy orzo, roasted mushrooms, spinach and vegetarian hard cheese.",cents:2100,diets:["Vegetarian"]},
 {category:"Desserts",name:"Orange olive oil cake",description:"Citrus sponge, yogurt and roasted pistachios.",cents:850,diets:["Vegetarian"]},
 {category:"Desserts",name:"Dark chocolate tahini pot",description:"Dark chocolate, sesame, coconut cream and cocoa nibs.",cents:900,diets:["Vegan","Vegetarian","Gluten-free"]},
 {category:"Desserts",name:"Rosewater rice pudding",description:"Creamy rice pudding, rosewater and toasted almonds.",cents:750,diets:["Vegetarian","Gluten-free"]},
 {category:"Drinks",name:"Citrus & mint spritz",description:"Sparkling citrus, mint and ice. Alcohol-free.",cents:650,diets:["Vegan","Vegetarian","Gluten-free"]},
 {category:"Drinks",name:"Iced hibiscus tea",description:"Tart hibiscus, orange and cane sugar. Alcohol-free.",cents:550,diets:["Vegan","Vegetarian","Gluten-free"]},
 {category:"Drinks",name:"Cardamom coffee",description:"Fresh coffee with a fragrant cardamom finish. Alcohol-free.",cents:450,diets:["Vegan","Vegetarian","Gluten-free"]}
];
let category="All";
function make(tag,className,text){const node=document.createElement(tag);if(className)node.className=className;if(text!==undefined)node.textContent=text;return node;}
function renderMenu(){const diet=el("diet").value;const selected=data.filter(x=>(category==="All"||x.category===category)&&(diet==="All"||x.diets.includes(diet)));const list=el("menu-list");list.replaceChildren();el("menu-count").textContent=`${selected.length} of ${data.length} illustrative menu items`;
for(const item of selected){const article=make("article","dish");article.append(make("div","category",item.category),make("h3","",item.name),make("span","price",new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(item.cents/100)),make("p","",item.description));const tags=make("div","tags");for(const tag of item.diets)tags.append(make("span","tag",tag));article.append(tags);list.append(article);}
if(!selected.length)list.append(make("p","empty","No dishes match both filters. Choose another category or dietary option."));}
document.querySelectorAll(".tab").forEach(tab=>tab.addEventListener("click",()=>{category=tab.dataset.category;document.querySelectorAll(".tab").forEach(t=>{const on=t===tab;t.classList.toggle("active",on);t.setAttribute("aria-pressed",String(on));});renderMenu();}));
el("diet").addEventListener("change",renderMenu);renderMenu();
const toggle=el("nav-toggle"),nav=el("nav");
function closeNav(){nav.classList.remove("open");toggle.setAttribute("aria-expanded","false");toggle.setAttribute("aria-label","Open navigation")}
toggle.addEventListener("click",()=>{if(nav.classList.contains("open"))closeNav();else{nav.classList.add("open");toggle.setAttribute("aria-expanded","true");toggle.setAttribute("aria-label","Close navigation")}});
nav.querySelectorAll('a[href^="#"]').forEach(a=>a.addEventListener("click",()=>{const wasOpen=nav.classList.contains("open");closeNav();if(wasOpen){const target=document.querySelector(a.getAttribute("href"));target.setAttribute("tabindex","-1");target.focus({preventScroll:true})}}));
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&nav.classList.contains("open")){closeNav();toggle.focus()}});
const form=el("booking"),date=el("date"),party=el("party"),occasion=el("occasion"),submit=el("submit"),slots=el("slots"),status=el("slot-status"),error=el("form-error"),connection=el("connection"),confirmBox=el("confirmation");
let selected="",epoch=0,pending=false,request=null,ready=false;
const timeLabel=s=>{const [h,m]=s.split(":").map(Number);return `${h%12||12}:${String(m).padStart(2,"0")} ${h>=12?"PM":"AM"}`};
const dateLabel=s=>new Date(s+"T12:00:00").toLocaleDateString("en-US",{weekday:"long",month:"long",day:"numeric",year:"numeric"});
function err(message){error.textContent=message;error.hidden=!message}
function updateSubmit(){submit.disabled=pending||!ready||!selected}
let csrf=""; async function api(path,body){const res=await fetch(path,body?{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Demo-CSRF":csrf},body:JSON.stringify(body)}:{credentials:"same-origin"});const payload=await res.json();if(payload.csrf)csrf=payload.csrf;if(!res.ok){let e=new Error(payload.error||"Request failed.");e.status=res.status;throw e}return payload}
function makeKey(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,"0")).join("")}
function setPending(on){pending=on;date.disabled=on;party.disabled=on;occasion.disabled=on;slots.querySelectorAll("button").forEach(b=>b.disabled=on||Number(b.dataset.remaining)<Number(party.value));submit.textContent=on?"Saving to local diary…":"Reserve demo table";updateSubmit()}
async function refresh(keep=false){const version=++epoch,old=keep?selected:"";selected="";slots.replaceChildren();status.textContent="Checking local availability…";ready=false;updateSubmit();if(!date.value){status.textContent="Choose a date.";return}
 try{const data=await api("/api/availability?date="+encodeURIComponent(date.value));if(version!==epoch)return;let enabled=0;for(const s of data.slots){const b=make("button","slot");b.type="button";b.dataset.time=s.time;b.dataset.remaining=String(s.remaining);b.setAttribute("aria-pressed","false");b.disabled=s.remaining<Number(party.value)||pending;if(!b.disabled)enabled++;b.append(make("span","",timeLabel(s.time)),make("small","",s.remaining===0?"Full":s.remaining+" seats left"));b.addEventListener("click",()=>{selected=s.time;request=null;err("");slots.querySelectorAll("button").forEach(x=>x.setAttribute("aria-pressed",String(x===b)));updateSubmit()});if(s.time===old&&!b.disabled){selected=old;b.setAttribute("aria-pressed","true")}slots.append(b)}
 status.textContent=data.slots.length?(enabled?enabled+" seating options for this party.":"No seatings fit this party size."):"Closed or no future seatings on this date. Choose another day.";ready=true;connection.textContent="Demo backend connected";updateSubmit();
 }catch(e){if(version!==epoch)return;status.textContent=e.message||"Could not load availability.";connection.textContent="Demo unavailable";updateSubmit()}}
date.addEventListener("change",()=>{if(!pending){request=null;err("");refresh()}});
party.addEventListener("change",()=>{if(!pending){request=null;err("");refresh()}});
occasion.addEventListener("change",()=>{if(!pending){request=null;err("")}});
form.addEventListener("submit",async e=>{e.preventDefault();if(pending||!selected||!ready)return;const snapshot={date:date.value,time:selected,guests:Number(party.value),occasion:occasion.value};
 if(!request||Object.keys(snapshot).some(k=>request[k]!==snapshot[k]))request={...snapshot,request_key:makeKey()};
 setPending(true);err("");try{const data=await api("/api/reservations",request);const summary=el("summary");summary.replaceChildren();for(const [label,val] of [["Reference",data.ref],["Date",dateLabel(data.date)],["Seating",timeLabel(data.time)],["Guests",data.guests],["Occasion",data.occasion],["Status",data.status]])summary.append(make("dt","",label),make("dd","",String(val)));confirmBox.querySelector("h3").textContent=data.status==="Booked"?"Demo table reserved":"Demo reservation was cancelled";form.hidden=true;confirmBox.hidden=false;confirmBox.focus();request=null
 }catch(e){if(e.status){request=null;err(e.message);await refresh()}else{err("Connection interrupted. Retry the same selection to safely check or complete the request, or inspect the local staff diary first.")}}
 finally{setPending(false)}});
el("new-booking").addEventListener("click",()=>{confirmBox.hidden=true;form.hidden=false;request=null;selected="";err("");refresh();date.focus()});
(async()=>{try{const cfg=await api("/api/config");date.min=cfg.min;date.max=cfg.max;date.value=cfg.suggested;connection.textContent="Demo backend connected";await refresh()}catch(e){connection.textContent="Server unavailable";err("The demonstration may be waking up. Reload in a moment.")}})();
