(function(){
const COL={ok:'#3fb27f',watch:'#d9b43b',warn:'#e08a3c',alert:'#e5484d',info:'#5b8def'};
const RANGES={'3M':92,'6M':183,'1Y':365,'2Y':730,'5Y':1826};let RANGE='1Y',CACHE={};
function spark(h,st){if(!h||h.length<2)return'';const mn=Math.min(...h),mx=Math.max(...h),r=(mx-mn)||1;
const p=h.map((v,i)=>(i/(h.length-1)*200).toFixed(1)+','+(38-(v-mn)/r*34).toFixed(1)).join(' ');
return `<svg class="sp" viewBox="0 0 200 40" preserveAspectRatio="none"><polyline fill="none" stroke="${COL[st]}" stroke-width="1.6" points="${p}"/></svg>`}
function lev(i){const L=(i.levels||[]).map(l=>{const cur=i.value!=null&&(l.lo==null||i.value>=l.lo)&&(l.hi==null||i.value<l.hi);return `<div class="${l.s}${cur?' cur':''}">${l.t}</div>`}).join('');
 return `<details><summary>Poziomy z lekcji${i.src?' ('+i.src+')':''}</summary>${L?`<div class="lv">${L}</div>`:'<div>Brak progu liczbowego w lekcji.</div>'}<div>${i.rule}</div></details>`}
async function load(){
 const [ind,st]=await Promise.all([fetch('/gielda/wskazniki/api/indicators').then(r=>r.json()),fetch('/gielda/wskazniki/api/status').then(r=>r.json())]);
 const b=document.getElementById('wsk-banner');
 if(!st.key_set){b.style.display='block';b.textContent='Brak klucza FRED_API_KEY (plik .env) – aplikacja nie pobiera danych.'}
 else if(!ind.length){b.style.display='block';b.textContent='Brak danych – kliknij „Odśwież dane” lub sprawdź stan serii poniżej.'}else b.style.display='none';
 const secs={};ind.forEach(i=>(secs[i.section]=secs[i.section]||[]).push(i));
 document.getElementById('wsk-root').innerHTML=['Sentyment','Płynność systemowa','Sytuacja rynkowa'].filter(s=>secs[s]).map(s=>
  `<h2>${s}</h2><div class="grid">`+secs[s].map(i=>`<div class="card ${i.status}"><div class="name">${i.name}</div>
  <div class="val">${i.value??'–'} <span class="unit">${i.unit}</span></div><div class="sub">${i.date||''}</div>${spark(i.hist,i.status)}<div class="note">${i.note}</div>${lev(i)}</div>`).join('')+'</div>').join('');
 document.getElementById('wsk-st').innerHTML=`Obserwacji w bazie: ${st.observations}<table class="st">`+st.series.map(s=>`<tr><td>${s.series}</td><td>${s.fetched||'—'}</td><td>${s.error||''}</td></tr>`).join('')+'</table>';
}
async function wskRefresh(){await fetch('/gielda/wskazniki/api/refresh',{method:'POST'});CACHE={};load();loadPanels()}

/* ---------- panele w stylu TradingView ---------- */
function wskSetRange(r){RANGE=r;document.querySelectorAll('.rb').forEach(b=>b.classList.toggle('on',b.dataset.r===r));
 document.getElementById('wsk-rng').textContent=r;for(const id in CACHE)draw(id)}
async function loadPanels(){
 const list=await fetch('/gielda/wskazniki/api/panels').then(r=>r.json());const box=document.getElementById('wsk-panels');
 box.innerHTML=`<div style="margin-bottom:10px">`+Object.keys(RANGES).map(r=>`<button class="rb ${r===RANGE?'on':''}" data-r="${r}" onclick="wskSetRange('${r}')">${r}</button>`).join(' ')+`</div>`+
  list.map(p=>`<div class="panel" id="p_${p.id}"><div class="ph"><b>…</b></div><div class="cv"></div></div>`).join('');
 document.getElementById('wsk-rng').textContent=RANGE;
 for(const p of list){fetch('/gielda/wskazniki/api/panel/'+p.id+'?bars=1300').then(r=>r.json()).then(d=>{CACHE[p.id]=d;draw(p.id)})}
}
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function draw(id){
 const D=CACHE[id],el=document.getElementById('p_'+id);if(!el)return;
 if(!D||D.error){el.innerHTML=`<div class="ph"><b>${id}</b></div><div class="pi">Błąd: ${D?esc(D.error):'brak'}</div>`;return}
 const cut=new Date(Date.parse(D.dates[D.dates.length-1])-RANGES[RANGE]*864e5).toISOString().slice(0,10);
 let o=D.dates.findIndex(d=>d>=cut);if(o<0)o=0;if(D.dates.length-o<10)o=Math.max(0,D.dates.length-10);const N=D.dates.length-o;
 const sl=a=>a?a.slice(o):null,dates=sl(D.dates);
 const info=D.info||{};
 el.innerHTML=`<div class="ph"><b>${esc(D.title)}</b><span class="tf">${esc(info.tf||'')} · dane do ${dates[N-1]||'–'}</span>${D.table?`<button onclick="this.closest('.panel').querySelector('.tbl').style.display=this.classList.toggle('on')?'none':''">Ukryj tabelę</button>`:''}</div><div class="cv"></div>
 <div class="pi"><b>Skrypt:</b> ${esc(info.script||'')}<br><b>Dane:</b> ${esc(info.data||'')}<br><b>Z lekcji:</b> ${esc(info.lesson||'')}</div>`;
 const cv=el.querySelector('.cv'),W=cv.clientWidth||900,H=400,mL=8,mR=150,mT=12,mB=22,lbl=D.label&&D.label.text?D.label.text.split('\n'):null,labW=lbl?Math.min(300,Math.max(...lbl.map(l=>l.length))*6.3+26):0,pw=W-mL-mR-labW,ph=H-mT-mB,fw=pw+labW;
 const S=D.series.map(s=>({...s,vals:sl(s.vals),colors:sl(s.colors)}));
 let mn=Infinity,mx=-Infinity;
 S.forEach(s=>s.vals.forEach(v=>{if(v!=null){if(v<mn)mn=v;if(v>mx)mx=v}}));
 const span0=(mx-mn)||1;
 (D.hlines||[]).forEach(h=>{if(h.y>=mn-span0&&h.y<=mx+span0){if(h.y<mn)mn=h.y;if(h.y>mx)mx=h.y}});
 const pad=(mx-mn)*0.06||1;mn-=pad;mx+=pad;
 const X=i=>mL+(i+.5)/N*pw,Y=v=>mT+(1-(v-mn)/(mx-mn))*ph,cl=v=>Math.max(mT,Math.min(mT+ph,Y(v)));
 let g=`<rect width="${W}" height="${H}" fill="#131722"/>`;
 // tlo bgcolor
 const bg=sl(D.bg);if(bg){let i=0;while(i<N){let j=i;while(j+1<N&&bg[j+1]===bg[i])j++;if(bg[i])g+=`<rect x="${mL+i/N*pw}" y="${mT}" width="${(j-i+1)/N*pw+.5}" height="${ph}" fill="${bg[i]}"/>`;i=j+1}}
 (D.fills||[]).forEach(f=>{const y1=cl(f.y1),y2=cl(f.y2);g+=`<rect x="${mL}" y="${Math.min(y1,y2)}" width="${fw}" height="${Math.abs(y2-y1)}" fill="${f.color}"/>`});
 // siatka i os Y
 const st=niceStep((mx-mn)/6);for(let v=Math.ceil(mn/st)*st;v<=mx;v+=st){const y=Y(v);g+=`<line x1="${mL}" x2="${mL+fw}" y1="${y}" y2="${y}" stroke="#2a2e39"/><text x="${W-mR+6}" y="${y+3}" fill="#787B86" font-size="10">${fmt(v)}</text>`}
 for(let k=0;k<=5;k++){const i=Math.round(k*(N-1)/5);g+=`<text x="${X(i)}" y="${H-6}" fill="#787B86" font-size="10" text-anchor="${k==0?"start":k==5?"end":"middle"}">${dates[i]}</text>`}
 // hline
 (D.hlines||[]).forEach(h=>{if(h.y<mn||h.y>mx)return;const y=Y(h.y);g+=`<line x1="${mL}" x2="${mL+fw}" y1="${y}" y2="${y}" stroke="${h.color}"${h.solid?"":" stroke-dasharray=\"4 4\""}/><text x="${W-mR+44}" y="${y+3}" fill="${h.color.startsWith('rgba')?'#9aa0ac':h.color}" font-size="10">${esc(h.label||'')}</text>`});
 // serie
 S.forEach(s=>{
  if(s.kind==='hist'){const y0=Y(s.base);s.vals.forEach((v,i)=>{if(v==null)return;const y=Y(v);g+=`<rect x="${X(i)-pw/N*.4}" y="${Math.min(y,y0)}" width="${Math.max(1,pw/N*.8)}" height="${Math.abs(y-y0)}" fill="${s.colors[i]}"/>`});return}
  const cA=k=>s.colors?s.colors[k]:s.color;let k=1;
  while(k<N){if(s.vals[k-1]==null||s.vals[k]==null){k++;continue}
   const c=cA(k);let pts=`${X(k-1)},${Y(s.vals[k-1])} ${X(k)},${Y(s.vals[k])}`,m=k+1;
   while(m<N&&s.vals[m]!=null&&cA(m)===c){pts+=` ${X(m)},${Y(s.vals[m])}`;m++}
   g+=`<polyline fill="none" stroke="${c}" stroke-width="${s.width}" stroke-linejoin="round" points="${pts}"/>`;k=m}
 });
 // etykieta ostatniej swiecy (label.style_label_left)
 const lb=D.label;if(lb&&lb.text&&lb.y!=null){const lines=lbl,w=labW-12,h=lines.length*14+8;
  const lx=X(N-1)+8,ly=Math.max(mT,Math.min(mT+ph-h,Y(lb.y)-h/2));
  g+=`<rect x="${lx}" y="${ly}" width="${w}" height="${h}" rx="3" fill="${lb.color}"/><path d="M${lx} ${Y(lb.y)-4}L${lx-6} ${Y(lb.y)}L${lx} ${Y(lb.y)+4}Z" fill="${lb.color}"/>`+lines.map((l,k)=>`<text x="${lx+6}" y="${ly+14+k*14}" fill="${lb.tc}" font-size="11" font-weight="600">${esc(l)}</text>`).join('')}
 g+=`<line class="vx" y1="${mT}" y2="${mT+ph}" stroke="#787B86" stroke-dasharray="3 3" style="display:none"/>`;
 cv.innerHTML=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${g}</svg><div class="tip"></div>`;
 if(D.table){const rows=D.table.rows.map(r=>'<tr>'+r.map(c=>`<td style="${c[1]?'background:'+c[1]+';':''}color:${c[2]||'#fff'}">${esc(c[0])}</td>`).join('')+'</tr>').join('');
  cv.insertAdjacentHTML('beforeend',`<table class="tbl">${rows}</table>`)}
 // kursor
 const svg=cv.querySelector('svg'),vx=cv.querySelector('.vx'),tip=cv.querySelector('.tip');
 svg.addEventListener('mousemove',e=>{const r=svg.getBoundingClientRect(),px=(e.clientX-r.left)/r.width*W;const i=Math.round((px-mL)/pw*N-.5);
  if(i<0||i>=N){vx.style.display='none';tip.style.display='none';return}
  vx.setAttribute('x1',X(i));vx.setAttribute('x2',X(i));vx.style.display='';
  tip.innerHTML=`<b>${dates[i]}</b><br>`+S.filter(s=>s.vals[i]!=null).map(s=>`<span style="color:${s.color||(s.colors&&s.colors[i])||'#ccc'}">●</span> ${esc(s.name)}: ${fmt(s.vals[i])}`).join('<br>');
  tip.style.display='block';tip.style.left=Math.min(e.clientX-r.left+14,r.width-230)+'px';tip.style.top=(e.clientY-r.top+14)+'px'});
 svg.addEventListener('mouseleave',()=>{vx.style.display='none';tip.style.display='none'});
}
function niceStep(r){const p=Math.pow(10,Math.floor(Math.log10(r))),f=r/p;return (f<1.5?1:f<3?2:f<7?5:10)*p}
function fmt(v){return Math.abs(v)>=1000?Math.round(v).toLocaleString('pl'):(+v.toFixed(2)).toString()}
window.wskRefresh=wskRefresh;window.wskSetRange=wskSetRange;
load();loadPanels();setInterval(load,600000);
})();
