(function(){
const COL={ok:'#3fb27f',watch:'#d9b43b',warn:'#e08a3c',alert:'#e5484d',info:'#5b8def'};
const RANGES={'3M':92,'6M':183,'1Y':365,'2Y':730,'5Y':1826};let RANGE='1Y',CACHE={};
async function load(){
 const st=await fetch('/gielda/wskazniki/api/status').then(r=>r.json());
 const b=document.getElementById('wsk-banner');
 if(!st.key_set){b.style.display='block';b.textContent='Brak klucza FRED (INVOICE_FRED_API_KEY w pliku .env) – aplikacja nie pobiera danych.'}
 else if(!st.observations){b.style.display='block';b.textContent='Brak danych – kliknij „Odśwież dane” lub sprawdź stan serii poniżej.'}else b.style.display='none';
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
function descHtml(d){if(!d)return'';
 const sec=(h,x)=>x?`<h4>${h}</h4><p>${esc(x)}</p>`:'';
 const li=a=>a&&a.length?'<ul>'+a.map(x=>`<li>${esc(x)}</li>`).join('')+'</ul>':'';
 const lv=d.levels&&d.levels.length?'<h4>Poziomy i kolory</h4><ul class="lv">'+d.levels.map(l=>`<li><i style="background:${l.c||'#787B86'}"></i>${esc(l.t)}</li>`).join('')+'</ul>':'';
 return `<details class="desc"><summary>Szczegółowy opis wskaźnika</summary>${sec('Czym jest',d.what)}${sec('Znaczenie',d.meaning)}${sec('Jak pomaga w analizie',d.use)}${d.effects&&d.effects.length?'<h4>Skutki dla gospodarki i rynków</h4>'+li(d.effects):''}${lv}${d.note?`<p class="nt"><b>Uwaga:</b> ${esc(d.note)}</p>`:''}</details>`}
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function draw(id){
 const D=CACHE[id],el=document.getElementById('p_'+id);if(!el)return;
 if(!D||D.error){el.innerHTML=`<div class="ph"><b>${id}</b></div><div class="pi">Błąd: ${D?esc(D.error):'brak'}</div>`;return}
 const cut=new Date(Date.parse(D.dates[D.dates.length-1])-RANGES[RANGE]*864e5).toISOString().slice(0,10);
 let o=D.dates.findIndex(d=>d>=cut);if(o<0)o=0;if(D.dates.length-o<10)o=Math.max(0,D.dates.length-10);const N=D.dates.length-o;
 const sl=a=>a?a.slice(o):null,dates=sl(D.dates);
 const info=D.info||{};const wasOpen=!!(el.querySelector('details.desc')||{}).open;
 el.innerHTML=`<div class="ph"><b>${esc(D.title)}</b><span class="tf">${esc(info.tf||'')} · dane do ${dates[N-1]||'–'}</span>${D.table?`<button onclick="this.closest('.panel').querySelector('.tbl').style.display=this.classList.toggle('on')?'none':''">Ukryj tabelę</button>`:''}</div><div class="cv"></div>
 <div class="pi"><b>Skrypt:</b> ${esc(info.script||'')}<br><b>Dane:</b> ${esc(info.data||'')}<br><b>Z lekcji:</b> ${esc(info.lesson||'')}</div>${descHtml(info.desc)}`;
 if(wasOpen){const dd=el.querySelector('details.desc');if(dd)dd.open=true}
 const cv=el.querySelector('.cv'),W=cv.clientWidth||900,small=W<600,H=small?300:400,mL=8,mR=small?52:150,mT=12,mB=22,lbl=D.label&&D.label.text?D.label.text.split('\n'):null,labW=lbl&&!small?Math.min(300,Math.max(...lbl.map(l=>l.length))*6.3+26):0,pw=W-mL-mR-labW,ph=H-mT-mB,fw=pw+labW;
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
 const nx=small?2:5;for(let k=0;k<=nx;k++){const i=Math.round(k*(N-1)/nx);g+=`<text x="${X(i)}" y="${H-6}" fill="#787B86" font-size="10" text-anchor="${k==0?"start":k==nx?"end":"middle"}">${dates[i]}</text>`}
 // hline
 (D.hlines||[]).forEach(h=>{if(h.y<mn||h.y>mx)return;const y=Y(h.y);g+=`<line x1="${mL}" x2="${mL+fw}" y1="${y}" y2="${y}" stroke="${h.color}"${h.solid?"":" stroke-dasharray=\"4 4\""}/><text x="${small?mL+4:W-mR+44}" y="${small?y-3:y+3}" fill="${h.color.startsWith('rgba')?'#9aa0ac':h.color}" font-size="10">${esc(h.label||'')}</text>`});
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
 const lb=D.label,ltc=lb&&(/^rgba\([^)]*,\s*0?\.[0-6]\d*\)$/.test(lb.color||'')||/^#[0-9a-f]{6}[0-9a]\w$/i.test(lb.color||''))?'#e6e9ee':lb&&lb.tc;   // półprzezroczyste tło na ciemnym panelu: jasny tekst
 if(lb&&lb.text&&lb.y!=null&&!small){const lines=lbl,w=labW-12,h=lines.length*14+8;
  const lx=X(N-1)+8,ly=Math.max(mT,Math.min(mT+ph-h,Y(lb.y)-h/2));
  g+=`<rect x="${lx}" y="${ly}" width="${w}" height="${h}" rx="3" fill="${lb.color}"/><path d="M${lx} ${Y(lb.y)-4}L${lx-6} ${Y(lb.y)}L${lx} ${Y(lb.y)+4}Z" fill="${lb.color}"/>`+lines.map((l,k)=>`<text x="${lx+6}" y="${ly+14+k*14}" fill="${ltc}" font-size="11" font-weight="600">${esc(l)}</text>`).join('')}
 g+=`<line class="vx" y1="${mT}" y2="${mT+ph}" stroke="#787B86" stroke-dasharray="3 3" style="display:none"/>`;
 cv.innerHTML=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${g}</svg><div class="tip"></div>`;
 if(lb&&lb.text&&small)cv.insertAdjacentHTML('beforeend',`<div class="lbl" style="background:${lb.color};color:${ltc}">${lbl.map(esc).join('<br>')}</div>`);   // telefon: etykieta pod wykresem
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
window.wskOpisRefresh=wskOpisRefresh;window.wskRefresh=wskRefresh;window.wskSetRange=wskSetRange;
/* ---------- opis sytuacji rynkowej (plik z Dysku od asystenta AI) ---------- */
function inl(t){let s=esc(t);
 s=s.replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<b>$1</b>').replace(/(^|[^*])\*([^*\s][^*]*)\*/g,'$1<i>$2</i>').replace(/~~([^~]+)~~/g,'<s>$1</s>');
 s=s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,'<a href="$2" target="_blank" rel="noopener">$1</a>');
 return s.replace(/(^|[\s(>])(https?:\/\/[^\s<)]+)/g,'$1<a href="$2" target="_blank" rel="noopener">$2</a>')}
function md(src){const L=src.replace(/\r/g,'').split('\n');let o='',stack=[],par=[],sec10=false;
 const flush=()=>{if(par.length){o+='<p>'+par.map(inl).join('<br>')+'</p>';par=[]}};
 const closeL=n=>{while(stack.length>n)o+='</'+stack.pop()+'>'};
 for(const raw of L){
  const h=/^(#{1,4})\s+(.*)$/.exec(raw),li=/^(\s*)([-*]|\d+[.)])\s+(.*)$/.exec(raw);
  if(h){flush();closeL(0);const t=h[2];
   if(!sec10&&/własna analiza/i.test(t)){sec10=true;o+='<div class="o10">'}
   o+=`<h${h[1].length+2}>${inl(t)}</h${h[1].length+2}>`;continue}
  const bold=/^\*\*(\d+\.?\s.*)\*\*\s*$/.exec(raw);
  if(bold){flush();closeL(0);if(!sec10&&/własna analiza/i.test(bold[1])){sec10=true;o+='<div class="o10">'}o+=`<h4>${inl(bold[1])}</h4>`;continue}
  if(li){flush();const d=Math.floor(li[1].replace(/\t/g,'    ').length/2)+1,tag=/\d/.test(li[2])?'ol':'ul';
   while(stack.length<d){o+='<'+tag+'>';stack.push(tag)}closeL(d);o+='<li>'+inl(li[3])+'</li>';continue}
  if(/^---+\s*$/.test(raw)){flush();closeL(0);o+='<hr>';continue}
  if(!raw.trim()){flush();closeL(0);continue}
  closeL(0);par.push(raw.trim())}
 flush();closeL(0);if(sec10)o+='</div>';return o}
async function loadOpis(fresh){
 const el=document.getElementById('wsk-opis');if(!el)return;
 let d;try{d=await fetch('/gielda/wskazniki/api/opis'+(fresh?'?fresh=1':'')).then(r=>r.json())}catch(e){d={error:String(e)}}
 const btn='<button onclick="wskOpisRefresh()">Odśwież opis</button>';
 if(d.error){el.innerHTML=`<div class="sub">Nie udało się wczytać opisu z Dysku: ${esc(d.error)} ${btn}</div>`;return}
 if(d.empty){el.innerHTML=`<div class="sub">${esc(d.reason||'Brak opisu.')} Opis pojawi się po uruchomieniu zadania asystenta AI (plik ${esc(d.name||'gielda-wskazniki-opis.md')} w vault-new/99-system). ${btn}</div>`;return}
 const age=d.modified?Math.round((Date.now()-Date.parse(d.modified))/36e5):null;
 const meta=`Zapisano: ${esc(d.zapisano||'—')} · dane z: ${esc(d.dane_z||'—')}${age!=null?` · plik zmieniony ${age<1?'przed chwilą':age<48?age+' h temu':Math.round(age/24)+' dni temu'}`:''} ${btn}${d.url?` <a href="${esc(d.url)}" target="_blank" rel="noopener">Otwórz na Dysku</a>`:''}`;
 el.innerHTML=`<div class="sub" style="margin-bottom:8px">${meta}</div><div class="opisb">${md(d.body)}</div><div class="sub" style="margin-top:8px">Opis napisał asystent AI na podstawie wskaźników (sekcje 1–9) i własnych źródeł (sekcja 10 — obramowana). To opis wskaźników, nie rekomendacja inwestycyjna.</div>`}
async function wskOpisRefresh(){document.getElementById('wsk-opis').innerHTML='<div class="sub">Wczytuję…</div>';loadOpis(true)}
load();loadPanels();loadOpis(false);setInterval(load,600000);setInterval(()=>loadOpis(false),600000);
})();
