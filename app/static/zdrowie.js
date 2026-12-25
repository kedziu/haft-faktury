/* Osobiste › Zdrowie › BIO i Treningi: sen, kroki i postęp w ćwiczeniach. Dane liczy app/services/trening.py (JSON w #gymData).
   Blok <gym> kopiujemy z aplikacji vault bez zmian; niżej tylko to, czego tam używa z otoczenia. */
(() => {
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const err = e => `<div class="flash bad">${esc(e && e.message || e)}</div>`;
const lcNf = (x, d) => Number(x).toLocaleString('pl-PL', { maximumFractionDigits: d == null ? 1 : d });
const api = async () => JSON.parse(document.getElementById('gymData').textContent);

// <gym> ten sam blok jest w aplikacji vault: google-vault src/Index.html
const gymH = min => Math.floor(min / 60) + ':' + String(Math.round(min % 60)).padStart(2, '0');
const gymDay = iso => (+iso.slice(8)) + '.' + iso.slice(5, 7);
const GYM_PHASE = [['deep', 'głęboki', 's1'], ['rem', 'REM', 's2'], ['light', 'lekki', 's3']];   // od dołu słupka; lekki = sen razem − głęboki − REM
const gymWake = n => n === 1 ? 'wybudzenie' : n % 10 > 1 && n % 10 < 5 && (n % 100 < 10 || n % 100 > 20) ? 'wybudzenia' : 'wybudzeń';
const gymPart = (g, d) => (g.k === 'sleepMin' && d.cut) || ((g.k === 'steps' || g.k === 'kcal') && d.now);   // wartość niepełna: ucięty sen albo kroki i kalorie z trwającego dnia (jaśniejszy słupek, poza średnią)
const GYM_BIO = [
  { k: 'sleepMin', t: 'Sen', u: 'h', kind: 'stack', h: 190, tick: 120, f: gymH },
  { k: 'steps', t: 'Kroki', u: '', kind: 'bar', h: 110, tick: 5000, f: v => lcNf(v, 0) },
  { k: 'kcal', t: 'Aktywne kalorie', u: 'kcal', kind: 'bar', h: 90, tick: 500, f: v => lcNf(v, 0) },
  { k: 'train', t: 'Trening', u: 'h', kind: 'bar', h: 80, tick: 30, f: gymH },
  { k: 'weight', t: 'Masa ciała', u: 'kg', kind: 'line', h: 90, f: v => lcNf(v, 1) },   // wpisywana ręcznie, nie codziennie
];
// Puste pola porównujemy przez == null: google.script.run potrafi zwrócić obiekt bez pól o wartości null (undefined zamiast null).
/** Sen (fazy, liczba wybudzeń), kroki, aktywne kalorie, czas treningu i masa ciała na wspólnej osi dni, każdy wykres z własną skalą. */
function gymChart(days, W) {
  const L = 38, R = 12, T = 20, H = GYM_BIO.reduce((a, g) => a + T + g.h + 10, 18), slot = (W - L - R) / days.length, bw = Math.min(26, slot * .62), cx = i => L + slot * (i + .5);
  let s = '', y0 = 0;
  GYM_BIO.forEach(g => {
    y0 += T;
    const base = y0 + g.h, has = days.filter(d => d[g.k] != null), full = has.filter(d => !gymPart(g, d)).map(d => d[g.k]), num = g.kind === 'stack' && has.some(d => d.awakeN != null), tight = slot < 15, room = num ? (tight ? 32 : 20) : g.h * .05, hi = Math.max.apply(null, has.map(d => d[g.k]).concat([1])) * g.h / (g.h - room);
    if (g.kind === 'line') { s += gymDots(g, days, cx, y0, base, L, W - R); y0 = base + 10; return; }
    const y = v => base - g.h * v / hi;
    const bar = (i, a, b, cls, round) => { const y1 = y(a), y2 = y(b), q = round ? Math.min(4, y1 - y2, bw / 2) : 0, x = cx(i) - bw / 2; s += `<path d="M${x} ${y1}V${y2 + q}q0 ${-q} ${q} ${-q}h${bw - 2 * q}q${q} 0 ${q} ${q}V${y1}Z" class="${cls}${gymPart(g, days[i]) ? ' cut' : ''}"/>`; };
    s += `<text x="0" y="${y0 - 9}" class="gy-t">${g.t} <tspan class="lc-t">${g.u}</tspan></text><line x1="${L}" x2="${W - R}" y1="${base}" y2="${base}" class="lc-g"/>`;
    if (!has.length) s += `<text x="${(L + W - R) / 2}" y="${y0 + g.h / 2}" class="lc-t" text-anchor="middle">brak danych w arkuszu BIO</text>`;
    for (let v = g.tick; has.length && v <= hi; v += g.tick) s += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="lc-g"/><text x="${L - 6}" y="${y(v) + 3.5}" class="lc-t" text-anchor="end">${g.k === 'steps' ? v : g.f(v)}</text>`;
    days.forEach((d, i) => {
      if (!d[g.k]) return;
      if (g.kind !== 'stack' || d.light == null) { bar(i, 0, d[g.k], g.kind === 'stack' ? 'gy-b0' : 'gy-br', true); return; }   // noc bez faz: jeden szary słupek
      const gap = hi / g.h * 1.5; let a = 0;
      GYM_PHASE.forEach(([k, , cls], j) => { const b = a + d[k]; if (d[k]) bar(i, a + (a ? gap : 0), Math.max(b, a + gap), 'gy-b' + cls, j === 2); a = b; });
    });
    if (full.length > 1) { const a = full.reduce((p, v) => p + v, 0) / full.length; s += `<line x1="${L}" x2="${W - R}" y1="${y(a)}" y2="${y(a)}" class="gy-a"/><text x="${W - R}" y="${y0 - 7}" class="lc-t" text-anchor="end">śr. ${g.f(a)}</text>`; }
    // liczba wybudzeń w kółku nad słupkiem; gdy słupki są za wąskie (telefon), kółka stoją na przemian w dwóch rzędach u góry
    if (num) days.forEach((d, i) => { if (d.awakeN == null || !d[g.k]) return; const r = tight ? 6.5 : 7.5, cy = tight ? y0 + 7 + (i % 2) * 14 : y(d[g.k]) - r - 3; s += `<circle cx="${cx(i)}" cy="${cy}" r="${r}" class="gy-n"/><text x="${cx(i)}" y="${cy + 3}" class="gy-nt" text-anchor="middle">${d.awakeN}</text>`; });
    y0 = base + 10;
  });
  const step = slot < 24 ? 3 : 1;
  days.forEach((d, i) => { if ((days.length - 1 - i) % step === 0) s += `<text x="${cx(i)}" y="${H - 4}" class="lc-t" text-anchor="middle">${+d.date.slice(8)}</text>`; });
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" class="gy-svg" tabindex="0" role="img" aria-label="Sen z wybudzeniami, kroki, aktywne kalorie, treningi i masa ciała dzień po dniu; strzałki zmieniają dzień, liczby są w tabeli poniżej"><line class="gy-x" y1="0" y2="${H - 16}" visibility="hidden"/>${s}</svg>`;
}
/** Pomiary rzadsze niż co dzień: kropki połączone linią, skala wokół wartości (nie od zera). */
function gymDots(g, days, cx, top, base, x1, x2) {
  const P = days.map((d, i) => [i, d[g.k]]).filter(p => p[1] != null), title = `<text x="0" y="${top - 9}" class="gy-t">${g.t} <tspan class="lc-t">${g.u}</tspan></text>`;
  if (!P.length) return title + `<line x1="${x1}" x2="${x2}" y1="${base}" y2="${base}" class="lc-g"/><text x="${(x1 + x2) / 2}" y="${(top + base) / 2}" class="lc-t" text-anchor="middle">brak wpisów w arkuszu BIO</text>`;
  const v = P.map(p => p[1]), min = Math.min.apply(null, v), max = Math.max.apply(null, v), step = [.5, 1, 2, 5, 10, 20].find(k => k >= (max - min) / 3) || 50;
  const lo = Math.floor(min / step - .3) * step, hi = Math.ceil(max / step + .3) * step, y = x => base - (base - top) * (x - lo) / (hi - lo);
  let s = title + `<text x="${x2}" y="${top - 7}" class="lc-t" text-anchor="end">ost. ${g.f(v[v.length - 1])}</text>`;
  for (let k = 0; lo + k * step <= hi + 1e-9; k++) s += `<line x1="${x1}" x2="${x2}" y1="${y(lo + k * step)}" y2="${y(lo + k * step)}" class="lc-g"/><text x="${x1 - 6}" y="${y(lo + k * step) + 3.5}" class="lc-t" text-anchor="end">${g.f(lo + k * step)}</text>`;
  return s + `<path d="M${P.map(p => cx(p[0]).toFixed(1) + ' ' + y(p[1]).toFixed(1)).join('L')}" class="gy-ln"/>` + P.map(p => `<circle cx="${cx(p[0]).toFixed(1)}" cy="${y(p[1]).toFixed(1)}" r="4" class="gy-d"/>`).join('');
}
function gymBind(box, days) {
  const host = box.querySelector('.gy-c'), tip = box.querySelector('.gy-tip'); let cur = days.length - 1, last = 0;
  const show = i => {
    cur = Math.max(0, Math.min(days.length - 1, i)); const d = days[cur], W = host.clientWidth, x = 38 + (W - 50) / days.length * (cur + .5), line = host.querySelector('.gy-x');
    line.setAttribute('x1', x); line.setAttribute('x2', x); line.setAttribute('visibility', 'visible');
    tip.innerHTML = `<b>${gymDay(d.date)}</b><div><strong>${d.sleepMin == null ? '—' : gymH(d.sleepMin)}</strong> Sen${d.cut ? ' (ucięty zapis)' : ''}</div>`
      + (d.light == null ? '' : GYM_PHASE.map(p => `<div><i class="gy-k ${p[2]}"></i><strong>${gymH(d[p[0]])}</strong> ${p[1]}, ${Math.round(d[p[0]] / d.sleepMin * 100)}%</div>`).join(''))
      + (d.awakeN == null ? '' : `<div><i class="gy-k w"></i><strong>${d.awakeN}</strong> ${gymWake(d.awakeN)}${d.awake ? `, razem ${gymH(d.awake)}` : ''}</div>`)
      + `<div><i class="gy-k r"></i><strong>${d.steps == null ? '—' : lcNf(d.steps, 0)}</strong> Kroki${d.now ? ' (dzień trwa)' : ''}</div>`
      + (d.kcal == null ? '' : `<div><i class="gy-k r"></i><strong>${lcNf(d.kcal, 0)} kcal</strong> Aktywne kalorie${d.now ? ' (dzień trwa)' : ''}</div>`)
      + (d.train ? `<div><i class="gy-k r"></i><strong>${gymH(d.train)}</strong> Trening</div>` : '')
      + (d.weight == null ? '' : `<div><i class="gy-k r"></i><strong>${lcNf(d.weight, 1)} kg</strong> Masa ciała</div>`);
    tip.hidden = false; const w = tip.offsetWidth; tip.style.left = Math.max(0, x + 14 + w > W ? x - 14 - w : x + 14) + 'px';
  };
  const hide = () => { tip.hidden = true; const l = host.querySelector('.gy-x'); if (l) l.setAttribute('visibility', 'hidden'); };
  const draw = () => { const W = Math.floor(host.clientWidth); if (!W || W === last) return; last = W; host.innerHTML = gymChart(days, W); hide(); };
  const at = e => show(Math.floor((e.clientX - host.getBoundingClientRect().left - 38) / ((host.clientWidth - 50) / days.length)));
  host.onpointermove = at; host.onpointerdown = at; host.onpointerleave = e => { if (e.pointerType === 'mouse') hide(); };
  host.addEventListener('focusin', e => { if (e.target.matches(':focus-visible')) show(cur); }); host.addEventListener('focusout', hide);
  host.onkeydown = e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); show(cur + (e.key === 'ArrowLeft' ? -1 : 1)); } };
  new ResizeObserver(draw).observe(host); draw();
}
function gymBioView(box, d) {
  d.days.forEach(x => x.now = x.date === d.today);
  const cols = [GYM_BIO[0]].concat(GYM_PHASE.map(p => ({ k: p[0], t: 'Sen ' + p[1], u: 'h', f: gymH })), { k: 'awakeN', t: 'Wybudzenia', u: '', f: String }, { k: 'awake', t: 'Wybudzenia', u: 'h', f: gymH }, GYM_BIO.slice(1));
  const cell = (g, x) => x[g.k] == null ? '—' : g.f(x[g.k]) + (gymPart(g, x) ? '*' : '');
  box.innerHTML = `<div class="gy"><section class="card"><header class="card-h" style="flex-wrap:wrap"><h2>Sen, aktywność i masa ciała</h2><span class="lc-leg" style="margin:0">${GYM_PHASE.concat([['', 'liczba wybudzeń', 'w']]).map(p => `<span><i class="gy-k ${p[2]}"></i>${p[1]}</span>`).join('')}</span></header>
      <div class="gy-w"><div class="gy-c"></div><div class="gy-tip" hidden></div></div>
      <details class="gy-tab"><summary>Tabela dni</summary><div class="tablewrap"><table><thead><tr><th>Dzień</th>${cols.map(g => `<th class="num">${g.t}${g.u ? ` (${g.u})` : ''}</th>`).join('')}</tr></thead><tbody>${d.days.slice().reverse().map(x => `<tr><td class="mono">${gymDay(x.date)}</td>${cols.map(g => `<td class="num mono">${cell(g, x)}</td>`).join('')}</tr>`).join('')}</tbody></table></div><p class="muted">* ucięty zapis snu albo kroki i kalorie z trwającego dnia, pominięte w średnich</p></details></section></div>`;
  gymBind(box, d.days);
}
/* Wyniki: lista ćwiczeń według partii i jeden wykres, dla wybranego ćwiczenia. */
const GYM_KIND = { kg: ['kg', 'Największy ciężar dnia (kg)'], reps: ['powt.', 'Najwięcej powtórzeń w serii'], s: ['s', 'Najdłuższa seria (s)'], min: ['min', 'Czas w ciągu dnia (min)'] };
const gymV = v => lcNf(v, 2);
const gymSets = n => n + ' ' + (n === 1 ? 'seria' : n % 10 > 1 && n % 10 < 5 && (n % 100 < 10 || n % 100 > 20) ? 'serie' : 'serii');
const gymPct = e => e.change == null ? '<em class="d" title="Za mało treningów, żeby policzyć zmianę">—</em>' : `<em class="${e.change > 0 ? '' : 'd'}">${e.change > 0 ? '↑ ' : e.change < 0 ? '↓ ' : ''}${Math.abs(e.change)}%</em>`;
function gymLine(e, W, today) {
  const L = 34, R = 14, H = W < 420 ? 190 : 300, P = e.points, t = x => Date.parse(x) / 864e5, vals = P.map(p => p.value), min = Math.min.apply(null, vals), max = Math.max.apply(null, vals);
  const raw = Math.max((max - min) / 3, max * .02, .5), mag = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 5, 10].map(k => k * mag).find(k => k >= raw);
  const lo = Math.max(0, Math.floor(min / step - .3) * step), hi = Math.ceil(max / step + .3) * step, end = Math.max(t(P[P.length - 1].date), e.old ? 0 : t(today)), start = Math.min(t(P[0].date), end - 7);
  const X = d => L + (t(d) - start) / (end - start) * (W - L - R), Y = v => 12 + (H - 40) * (1 - (v - lo) / (hi - lo));
  let s = '';
  for (let k = 0; lo + k * step <= hi + 1e-9; k++) { const v = lo + k * step; s += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="lc-g"/><text x="${L - 7}" y="${Y(v) + 3.5}" class="lc-t" text-anchor="end">${lcNf(v, 1)}</text>`; }
  const days = Math.ceil((end - start) / 4);
  for (let q = end; q >= start; q -= days) { const d = new Date(q * 864e5).toISOString().slice(0, 10); s += `<text x="${X(d)}" y="${H - 6}" class="lc-t" text-anchor="${q === end ? 'end' : 'middle'}">${gymDay(d)}</text>`; }
  s += `<path d="M${P.map(p => X(p.date).toFixed(1) + ' ' + Y(p.value).toFixed(1)).join('L')}" class="gp-l"/>` + P.map((p, i) => `<circle cx="${X(p.date).toFixed(1)}" cy="${Y(p.value).toFixed(1)}" r="4" class="gp-d" data-i="${i}"/>`).join('');
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" class="gy-svg" role="img" aria-label="${esc(e.name)}: ${P.map(p => gymDay(p.date) + ' ' + gymV(p.value)).join(', ')} ${GYM_KIND[e.kind][0]}">${s}</svg>`;
}
function gymTrainView(box, d) {
  const T = d.training, all = [], since = e => gymDay(e.points[0].date), old = [];
  const row = (e, group) => { const i = all.push(e) - 1, p = e.points[e.points.length - 1];
    return `<button type="button" class="gp-r" data-i="${i}" aria-expanded="false"><span>${esc(e.name)}${group ? `<small>${esc(group)}, ostatnio ${gymDay(p.date)}</small>` : ''}</span><i>${esc(p.set) || gymV(p.value) + (e.kind === 'reps' ? '' : ' ' + GYM_KIND[e.kind][0])}</i><b>${gymV(e.record.value)} ${GYM_KIND[e.kind][0]}</b>${gymPct(e)}</button>`; };
  const week = g => { const sets = g.sets || g.prevSets || !(g.min || g.prevMin), v = sets ? g.sets : g.min, prev = sets ? g.prevSets : g.prevMin;
    return (sets ? gymSets(v) : v + ' min') + ' w tym tygodniu' + (prev == null ? '' : ', poprz. ' + prev); };
  const isCardio = g => !g.sets && !g.prevSets && g.items.every(e => e.kind === 'min');   // kardio na końcu, pierwsze są partie ciała
  const list = T.groups.filter(g => !isCardio(g)).concat(T.groups.filter(isCardio)).map(g => { const now = g.items.filter(e => !e.old); g.items.filter(e => e.old).forEach(e => old.push([e, g.name]));
    return now.length ? `<div class="gp-g"><span>${esc(g.name)}</span><span>${week(g)}</span></div>${now.map(e => row(e)).join('')}` : ''; }).join('');
  box.innerHTML = `<div class="gy gp"><section class="card gp-list"><div class="gp-r gp-n"><span></span><i>ostatnio</i><b>rekord</b><em class="d">zmiana</em></div>${list}${old.length ? `<details class="gy-tab"><summary>Nierobione od ${T.oldDays} dni (${old.length})</summary>${old.map(o => row(o[0], o[1])).join('')}</details>` : ''}</section><section class="card gp-side"></section></div>`;
  const side = box.querySelector('.gp-side'), view = document.createElement('div'), narrow = matchMedia('(max-width:860px)'); view.className = 'gp-v';
  let cur = -1, last = 0;
  const btn = i => box.querySelector(`.gp-r[data-i="${i}"]`);
  const draw = () => { const host = view.querySelector('.gp-c'), W = host ? Math.floor(host.clientWidth) : 0; if (!W || W === last) return; last = W; host.innerHTML = gymLine(all[cur], W, d.today); };
  const place = () => { last = 0; if (cur < 0) { view.remove(); return; } if (narrow.matches) btn(cur).after(view); else side.append(view); side.hidden = narrow.matches; draw(); };
  const pick = i => {
    cur = i === cur && narrow.matches ? -1 : i;   // na telefonie drugie dotknięcie zwija wykres
    box.querySelectorAll('button.gp-r').forEach(b => { const on = +b.dataset.i === cur; b.classList.toggle('on', on); b.setAttribute('aria-expanded', on); });
    if (cur >= 0) { const e = all[cur], cap = GYM_KIND[e.kind][1];
      view.innerHTML = `<div class="gp-h"><h3>${esc(e.name)}</h3>${e.change == null ? '' : `<em class="${e.change > 0 ? '' : 'd'}">${e.change > 0 ? '+' : e.change < 0 ? '−' : ''}${Math.abs(e.change)}% od ${since(e)}</em>`}</div><p class="gp-cap">${cap}</p><p class="gp-cap">Rekord: <b>${gymV(e.record.value)} ${GYM_KIND[e.kind][0]}</b>${e.record.set ? ' (' + esc(e.record.set) + ')' : ''}, ${gymDay(e.record.date)}</p><div class="gp-c"></div><div class="gp-t">${e.recent.map(r => `<span>${r.date === d.today ? 'Dziś' : gymDay(r.date)} <b>${esc(r.text)}</b></span>`).join('')}</div>${e.points.length < 2 ? '<p class="gp-cap">Linia pojawi się po drugim treningu tego ćwiczenia.</p>' : ''}`;
      const c = view.querySelector('.gp-cap'), host = view.querySelector('.gp-c');
      host.onpointermove = host.onpointerdown = ev => { const x = ev.clientX, dots = [...host.querySelectorAll('.gp-d')], near = dots.reduce((a, b) => { const m = q => { const r = q.getBoundingClientRect(); return Math.abs(r.left + r.width / 2 - x); }; return m(b) < m(a) ? b : a; }), p = e.points[+near.dataset.i];
        dots.forEach(q => q.classList.toggle('on', q === near)); c.innerHTML = `${gymDay(p.date)}: <b>${gymV(p.value)} ${GYM_KIND[e.kind][0]}</b>${p.set ? ', z serii ' + esc(p.set) : ''}`; };
      host.onpointerleave = ev => { if (ev.pointerType !== 'mouse') return; host.querySelectorAll('.gp-d.on').forEach(q => q.classList.remove('on')); c.textContent = cap; }; }
    place();
  };
  box.querySelectorAll('button.gp-r').forEach(b => b.onclick = () => pick(+b.dataset.i));
  narrow.addEventListener('change', () => { if (cur < 0 && !narrow.matches) pick(0); else place(); });
  new ResizeObserver(draw).observe(view);
  pick(0);
}
/* Ostatnie treningi: dzień po dniu, najnowszy rozwinięty. */
function gymLogView(box, d) {
  const wd = iso => ['nd.', 'pn.', 'wt.', 'śr.', 'czw.', 'pt.', 'sob.'][new Date(iso + 'T12:00:00').getDay()];
  box.innerHTML = !d.log.length ? '' : `<section class="card gl"><header class="card-h"><h2>Ostatnie treningi</h2></header>${d.log.map((x, i) => `<details${i ? '' : ' open'}><summary><b>${x.date === d.today ? 'Dziś' : wd(x.date) + ' ' + gymDay(x.date)}</b><span>${esc(x.items.map(e => e.group).filter((g, j, a) => a.indexOf(g) === j).join(', '))}</span>${x.fatigue ? `<i>zmęczenie ${esc(x.fatigue)}/10</i>` : ''}</summary>
      <div class="gl-b">${x.comment ? `<p class="muted">${esc(x.comment)}</p>` : ''}${x.items.map(e => `<div class="gl-i"><span>${esc(e.name)}</span><b>${esc(e.text)}</b></div>`).join('')}</div></details>`).join('')}</section>`;
}
async function gymLoad(box, view) {
  let d;
  try { d = await api('gymApi'); } catch (e) { box.innerHTML = err(e); return; }
  if (!box.isConnected) return;
  if (!d || !(view === 'bio' ? d.days.length : d.training || d.log.length)) { box.innerHTML = `<div class="note">Brak danych do pokazania: zakładka ${view === 'bio' ? 'BIO' : 'Treningi'} w arkuszu vault-osobiste jest pusta albo jej nie ma.</div>`; return d; }
  if (view === 'bio') { gymBioView(box, d); return d; }
  box.innerHTML = '<div></div><div></div>';
  gymLogView(box.firstChild, d); if (d.training) gymTrainView(box.lastChild, d);
  return d;
}
// </gym>

const gymBox = document.getElementById('gymBox');
gymLoad(gymBox, gymBox.dataset.view);
})();
