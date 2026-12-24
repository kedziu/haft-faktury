/* Osobiste › Zdrowie: gotowość na dziś i trening kontra regeneracja. Dane liczy app/services/trening.py (JSON w #gymData).
   Blok <gym> kopiujemy z aplikacji vault bez zmian; niżej tylko to, czego tam używa z otoczenia. */
(() => {
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const err = e => `<div class="flash bad">${esc(e && e.message || e)}</div>`;
const lcNf = (x, d) => Number(x).toLocaleString('pl-PL', { maximumFractionDigits: d == null ? 1 : d });
const api = async () => JSON.parse(document.getElementById('gymData').textContent);

// <gym> ten sam blok jest w aplikacji vault: google-vault src/Index.html
const GYM_LVL = { good: ['Wysoka', 'Trening zgodnie z planem.'], fair: ['Średnia', 'Trenuj, ale bez dokładania ciężaru.'], low: ['Niska', 'Lżejszy dzień: zmniejsz ciężar lub liczbę serii.'] };
const gymH = min => Math.floor(min / 60) + ':' + String(Math.round(min % 60)).padStart(2, '0');
const gymDay = iso => (+iso.slice(8)) + '.' + iso.slice(5, 7);
const GYM_PART = {
  sleep: ['Sen', p => gymH(p.value) + ' h', p => 'średnia z 14 dni: ' + gymH(p.avg) + ' h'],
  hrv: ['HRV', p => lcNf(p.value, 0) + ' ms', p => 'średnia z 14 dni: ' + lcNf(p.avg, 0) + ' ms'],
  rhr: ['Tętno spoczynkowe', p => lcNf(p.value, 0) + ' /min', p => 'z ' + gymDay(p.on) + ', średnia z 14 dni: ' + lcNf(p.avg, 0)],
  fatigue: ['Zmęczenie', p => p.value + '/10', p => 'po treningu ' + gymDay(p.on)],
};
function gymCard(d) {
  const r = d.ready, prev = new Date(Date.parse(r.date + 'T00:00:00Z') - 864e5).toISOString().slice(0, 10), lvl = GYM_LVL[r.level];
  const rows = r.parts.map(p => { const g = GYM_PART[p.key], ok = p.pts !== null;
    return `<li><span>${g[0]}<small>${ok ? esc(g[2](p)) : esc(p.skip)}</small></span><b>${p.value === null ? '—' : esc(g[1](p))}</b><i class="gy-m"><i style="width:${ok ? p.pts / p.max * 100 : 0}%"></i></i><em>${ok ? p.pts + '/' + p.max : 'pominięte'}</em></li>`; }).join('');
  return `<section class="card gy-card"><header class="card-h"><h2>Gotowość na dziś</h2><span class="muted" style="font-size:12.5px">noc ${gymDay(prev)} na ${gymDay(r.date)}</span></header>
    ${d.late ? `<div class="note warn" style="margin:12px 16px 0">W zakładce BIO nie ma jeszcze ostatniej nocy. To wynik ${d.late === 1 ? 'z wczoraj' : 'sprzed ' + d.late + ' dni'}.</div>` : ''}
    <div class="gy-top${d.late ? ' old' : ''}"><div class="gy-n">${r.score === null ? '—' : r.score}<small>/100</small></div><div>${lvl ? `<span class="gy-l ${r.level}">${lvl[0]}</span><p>${d.late > 1 ? 'Wynik jest za stary, żeby według niego planować trening.' : lvl[1]}</p>` : `<p>Nie da się policzyć: ${esc(r.reason)}.</p>`}</div></div>
    <ul class="gy-p">${rows}</ul></section>`;
}
const GYM_ROWS = [
  { k: 'score', t: 'Gotowość', u: '/100', kind: 'line', c: 'r', lo: 0, hi: 100, f: v => v },
  { k: 'sets', t: 'Siła: serie', u: '', kind: 'bar', c: 't', f: v => lcNf(v, 0) },
  { k: 'volume', t: 'Siła: objętość', u: 'kg', kind: 'bar', c: 't', f: v => lcNf(v, 0) },
  { k: 'cardio', t: 'Kardio', u: 'min', kind: 'bar', c: 't', f: v => lcNf(v, 0) },
  { k: 'sleepMin', t: 'Sen', u: 'h', kind: 'bar', c: 'r', avg: true, f: gymH },
  { k: 'hrv', t: 'HRV', u: 'ms', kind: 'line', c: 'r', avg: true, f: v => lcNf(v, 0) },
  { k: 'rhr', t: 'Tętno spoczynkowe', u: '/min', kind: 'line', c: 'r', avg: true, f: v => lcNf(v, 0) },
];
const GYM_PHASE = [['deep', 'głęboki', 's1'], ['rem', 'REM', 's2'], ['light', 'lekki', 's3']];   // od dołu słupka; lekki = sen razem − głęboki − REM
const gymPart = (g, d) => (g.k === 'sleepMin' && d.cut) || (g.k === 'steps' && d.now);   // wartość niepełna: ucięty sen albo kroki z trwającego dnia (jaśniejszy słupek, poza średnią)
const GYM_VIEW = {   // widok → tytuł wykresu i jego wiersze: BIO sen z fazami i kroki, Treningi porównanie z regeneracją
  bio: ['Sen i kroki dzień po dniu', [
    { k: 'sleepMin', t: 'Sen', u: 'h', kind: 'stack', c: 'r', h: 190, tick: 120, avg: true, f: gymH },
    { k: 'steps', t: 'Kroki', u: '', kind: 'bar', c: 'r', h: 110, tick: 5000, avg: true, f: v => lcNf(v, 0) }]],
  treningi: ['Trening kontra regeneracja', GYM_ROWS],
};
/** Wąskie wykresy na wspólnej osi dni (każdy ma własną skalę, więc nie ma dwóch osi na jednym wykresie). */
function gymChart(days, W, rows) {
  const L = 38, R = 12, T = 20, top = [0], slot = (W - L - R) / days.length, bw = Math.min(18, slot * .62), cx = i => L + slot * (i + .5);
  rows.forEach((g, r) => top.push(top[r] + T + (g.h || 46) + 10));
  const H = top[rows.length] + 18;
  let s = '';
  rows.forEach((g, r) => {
    const PH = g.h || 46, y0 = top[r] + T, has = days.filter(d => d[g.k] !== null), full = has.filter(d => !gymPart(g, d)).map(d => d[g.k]), vals = full.length ? full : has.map(d => d[g.k]);
    let lo = g.lo, hi = g.hi;
    if (g.kind !== 'line') { lo = 0; hi = Math.max.apply(null, has.map(d => d[g.k]).concat([1])) * 1.05; }
    else if (lo === undefined) { const a = Math.min.apply(null, vals), b = Math.max.apply(null, vals), p = Math.max((b - a) * .15, 1); lo = a - p; hi = b + p; }
    const y = v => y0 + PH * (1 - (v - lo) / (hi - lo || 1));
    s += `<text x="0" y="${y0 - 9}" class="gy-t">${g.t} <tspan class="lc-t">${g.u}</tspan></text><line x1="${L}" x2="${W - R}" y1="${y0 + PH}" y2="${y0 + PH}" class="lc-g"/>`;
    if (!vals.length) return;
    const mx = Math.max.apply(null, vals), mn = Math.min.apply(null, vals);
    const ticks = g.tick ? Array.from({ length: Math.floor(hi / g.tick) }, (_, i) => (i + 1) * g.tick) : g.kind === 'bar' ? [mx] : g.k === 'score' ? [100, 0] : [mx, mn];
    ticks.forEach(v => s += (g.tick ? `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="lc-g"/>` : '') + `<text x="${L - 6}" y="${y(v) + 3.5}" class="lc-t" text-anchor="end">${g.k === 'volume' ? lcNf(v / 1000, 1) + 't' : g.k === 'steps' ? v : g.f(v)}</text>`);
    const bar = (i, a, b, cls, round) => { const y1 = y(a), y2 = y(b), q = round ? Math.min(4, y1 - y2, bw / 2) : 0, x = cx(i) - bw / 2; s += `<path d="M${x} ${y1}V${y2 + q}q0 ${-q} ${q} ${-q}h${bw - 2 * q}q${q} 0 ${q} ${q}V${y1}Z" class="${cls}${gymPart(g, days[i]) ? ' cut' : ''}"/>`; };
    if (g.kind !== 'line') days.forEach((d, i) => {
      if (!d[g.k]) return;
      if (g.kind !== 'stack' || d.light === null) { bar(i, 0, d[g.k], g.kind === 'stack' ? 'gy-b0' : 'gy-b' + g.c, true); return; }   // noc bez faz: jeden szary słupek
      const gap = (hi - lo) / PH * 1.5; let a = 0;
      GYM_PHASE.forEach(([k, , cls], j) => { const b = a + d[k]; if (d[k]) bar(i, a + (a ? gap : 0), Math.max(b, a + gap), 'gy-b' + cls, j === 2); a = b; });
    });
    if (g.avg) { const a = vals.reduce((p, v) => p + v, 0) / vals.length; s += `<line x1="${L}" x2="${W - R}" y1="${y(a)}" y2="${y(a)}" class="gy-a"/><text x="${W - R}" y="${y0 - 7}" class="lc-t" text-anchor="end">śr. ${g.f(a)}</text>`; }
    if (g.kind === 'line') {
      let p = '', pen = false; days.forEach((d, i) => { const v = d[g.k]; if (v === null) { pen = false; return; } p += (pen ? 'L' : 'M') + cx(i).toFixed(1) + ' ' + y(v).toFixed(1); pen = true; });
      s += `<path d="${p}" class="gy-ln"/>`;
      const li = days.map(d => d[g.k] !== null).lastIndexOf(true); s += `<circle cx="${cx(li)}" cy="${y(days[li][g.k])}" r="4" class="gy-d"/>`;
    }
  });
  const step = slot < 24 ? 3 : 1;
  days.forEach((d, i) => { if ((days.length - 1 - i) % step === 0) s += `<text x="${cx(i)}" y="${H - 4}" class="lc-t" text-anchor="middle">${+d.date.slice(8)}</text>`; });
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" class="gy-svg" tabindex="0" role="img" aria-label="${rows.map(g => g.t).join(', ')} dzień po dniu; strzałki zmieniają dzień, liczby są w tabeli poniżej"><line class="gy-x" y1="0" y2="${H - 16}" visibility="hidden"/>${s}</svg>`;
}
function gymBind(box, days, rows) {
  const host = box.querySelector('.gy-c'), tip = box.querySelector('.gy-tip'); let cur = days.length - 1, last = 0;
  const show = i => {
    cur = Math.max(0, Math.min(days.length - 1, i)); const d = days[cur], W = host.clientWidth, x = 38 + (W - 50) / days.length * (cur + .5), line = host.querySelector('.gy-x');
    line.setAttribute('x1', x); line.setAttribute('x2', x); line.setAttribute('visibility', 'visible');
    tip.innerHTML = `<b>${gymDay(d.date)}</b>` + rows.map(g => `<div>${g.kind === 'stack' ? '' : `<i class="gy-k ${g.c}"></i>`}<strong>${d[g.k] === null ? '—' : g.f(d[g.k])}</strong> ${g.t}${gymPart(g, d) ? g.k === 'steps' ? ' (dzień trwa)' : ' (ucięty zapis)' : ''}</div>${g.kind === 'stack' && d.light !== null ? GYM_PHASE.map(p => `<div><i class="gy-k ${p[2]}"></i><strong>${gymH(d[p[0]])}</strong> ${p[1]}, ${Math.round(d[p[0]] / d.sleepMin * 100)}%</div>`).join('') : ''}`).join('') + (rows !== GYM_ROWS ? '' : `<small>${d.sets === null ? 'brak wpisu o treningu' : esc(d.groups.join(', ')) || 'bez treningu'}</small>`);
    tip.hidden = false; const w = tip.offsetWidth; tip.style.left = Math.max(0, x + 14 + w > W ? x - 14 - w : x + 14) + 'px';
  };
  const hide = () => { tip.hidden = true; const l = host.querySelector('.gy-x'); if (l) l.setAttribute('visibility', 'hidden'); };
  const draw = () => { const W = Math.floor(host.clientWidth); if (!W || W === last) return; last = W; host.innerHTML = gymChart(days, W, rows); hide(); };
  const at = e => show(Math.floor((e.clientX - host.getBoundingClientRect().left - 38) / ((host.clientWidth - 50) / days.length)));
  host.onpointermove = at; host.onpointerdown = at; host.onpointerleave = e => { if (e.pointerType === 'mouse') hide(); };
  host.addEventListener('focusin', e => { if (e.target.matches(':focus-visible')) show(cur); }); host.addEventListener('focusout', hide);
  host.onkeydown = e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); show(cur + (e.key === 'ArrowLeft' ? -1 : 1)); } };
  new ResizeObserver(draw).observe(host); draw();
}
async function gymLoad(box, view) {
  const [title, rows] = GYM_VIEW[view], bio = view === 'bio'; let d;
  try { d = await api('gymApi'); } catch (e) { box.innerHTML = err(e); return; }
  if (!box.isConnected) return;
  if (!d) { box.innerHTML = '<div class="note">Brak danych do pokazania: zakładka BIO w arkuszu vault-osobiste jest pusta albo jej nie ma.</div>'; return; }
  d.days.forEach(x => x.now = x.date === d.today);
  const cols = bio ? [rows[0]].concat(GYM_PHASE.map(p => ({ k: p[0], t: 'Sen ' + p[1], u: 'h', f: gymH })), rows[1]) : rows;
  const cell = (g, x) => x[g.k] === null ? '—' : g.f(x[g.k]) + (gymPart(g, x) ? '*' : '');
  box.innerHTML = `<div class="gy${bio ? '' : ' one'}">${bio ? gymCard(d) : ''}<section class="card"><header class="card-h"><h2>${title}</h2><span class="lc-leg" style="margin:0">${(bio ? GYM_PHASE : [[, 'trening', 't'], [, 'regeneracja', 'r']]).map(p => `<span><i class="gy-k ${p[2]}"></i>${p[1]}</span>`).join('')}</span></header>
      <div class="gy-w"><div class="gy-c"></div><div class="gy-tip" hidden></div></div>
      <details class="gy-tab"><summary>Tabela dni</summary><div class="tablewrap"><table><thead><tr><th>Dzień</th>${cols.map(g => `<th class="num">${g.t}${g.u ? ` (${g.u})` : ''}</th>`).join('')}</tr></thead><tbody>${d.days.slice().reverse().map(x => `<tr><td class="mono">${gymDay(x.date)}</td>${cols.map(g => `<td class="num mono">${cell(g, x)}</td>`).join('')}</tr>`).join('')}</tbody></table></div><p class="muted">* ${bio ? 'ucięty zapis snu albo kroki z trwającego dnia, pominięte' : 'ucięty zapis snu, pominięty'} w średnich</p></details></section></div>`;
  gymBind(box, d.days, rows);
  return d;
}
// </gym>

const gymBox = document.getElementById('gymBox');
gymLoad(gymBox, gymBox.dataset.view);
})();
