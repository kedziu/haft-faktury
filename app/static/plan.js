/* Osobiste › Zdrowie › Trening: plan treningu z minutnikiem. Dane i zapis: app/services/plan_treningu.py (POST /osobiste/plan/…).
   Blok <plan> kopiujemy z aplikacji vault bez zmian; niżej tylko to, czego tam używa z otoczenia. */
(() => {
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const gymDay = iso => (+iso.slice(8)) + '.' + iso.slice(5, 7);
const HOME = '/osobiste?tab=trening';
const api = async (fn, ...args) => {
  let r; try { r = await fetch('/osobiste/plan/' + fn, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(args) }); } catch (e) { throw new Error('Brak połączenia z serwerem.'); }
  if (r.redirected) { if (confirm('Sesja wygasła. Przejść do logowania? Trening zostanie w przeglądarce.')) location.href = '/login?next=' + encodeURIComponent(HOME); throw new Error('Sesja wygasła, zaloguj się ponownie.'); }
  let d; try { d = await r.json(); } catch (e) { throw new Error('Serwer odpowiedział błędem ' + r.status + '.'); }
  if (!r.ok) throw new Error(d.error || 'Serwer odpowiedział błędem ' + r.status + '.');
  return d.ok;
};

// <plan> ten sam blok jest w aplikacji vault: google-vault src/Index.html
/* Plan treningu z poczekalni: odhaczanie serii, minutnik przerw, zapis do zakładki Treningi.
   Przebieg żyje w localStorage, więc przetrwa brak zasięgu, zamknięcie karty i wygaszony ekran; sieć jest potrzebna na początku i przy zapisie. */
const PLN_KEY = 'vault.trening', PLN_MSG = 'vault.trening.msg';
const plnGet = k => { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } };
let plnS = plnGet(PLN_KEY), plnBar = null, plnTick = 0, plnAudio = null, plnLock = null;   // plnS = trwający trening
const plnSave = () => { try { if (plnS) localStorage.setItem(PLN_KEY, JSON.stringify(plnS)); else localStorage.removeItem(PLN_KEY); } catch (e) { } };   // bez localStorage trening trwa do zamknięcia karty
const plnNum = x => { const n = parseFloat(String(x == null ? '' : x).replace(',', '.')); return isFinite(n) && n >= 0 ? n : null; };
const plnF = n => n == null ? '' : String(Math.round(n * 100) / 100).replace('.', ',');
const plnClock = s => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0');
const plnRest = s => s >= 60 && s % 30 === 0 ? plnF(s / 60) + ' min' : s + ' s';
const plnShort = n => { const k = n.indexOf(':'); return k > 0 ? n.slice(k + 1).trim() : n; };
const plnToday = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
const plnGoal = e => `${e.sets} × ${plnF(e.lo)}${e.hi !== e.lo ? '–' + plnF(e.hi) : ''}${e.unit ? ' ' + e.unit : ''}${e.weight ? ' · ' + (e.plus ? '+' : '') + plnF(e.weight) + ' kg' : ''}${e.sets > 1 && e.rest ? ' · przerwa ' + plnRest(e.rest) : ''}`;
const plnLeft = () => plnS.ex.reduce((a, e) => a + e.rows.filter(r => !r.ok).length, 0);
const plnDone = () => plnS.ex.reduce((a, e) => a + e.rows.filter(r => r.ok).length, 0);

/** Wykonane serie w zapisie arkusza: „45×10/10, 50×6”, „12/10”, „+10×8”, „45/45 s”, „25 min”; '' = nic nie zrobiono. */
function plnText(e) {
  const groups = [];
  e.rows.filter(r => r.ok).forEach(r => { const w = e.unit === 'min' ? 0 : plnNum(r.w) || 0, last = groups[groups.length - 1], v = plnF(plnNum(r.r)); if (last && last.w === w) last.r.push(v); else groups.push({ w: w, r: [v] }); });
  return groups.map(g => (g.w ? (e.plus ? '+' : '') + plnF(g.w) + '×' : '') + g.r.join('/') + (e.unit ? ' ' + e.unit : '')).join(', ');
}
const plnResult = () => ({ data: plnS.date, zmeczenie: plnS.fatigue == null ? '' : plnS.fatigue, komentarz: plnS.comment, cwiczenia: plnS.ex.map(e => ({ cwiczenie: e.name, serie: plnText(e) })).filter(x => x.serie) });
const plnEx = e => Object.assign({}, e, { rows: Array.from({ length: e.sets }, () => ({ w: e.weight || '', r: e.hi, ok: false })) });

/** Ekran nie gaśnie w czasie treningu: aplikacja na Androida (VaultTelefon) albo przeglądarka przez HTTPS; gdzie indziej bez zmian. */
function plnAwake(on) {
  try { if (window.VaultTelefon) { window.VaultTelefon.ekran(on); return; } } catch (e) { }
  if (!on) { if (plnLock) plnLock.release().catch(() => { }); plnLock = null; return; }
  if (navigator.wakeLock && !plnLock && !document.hidden) navigator.wakeLock.request('screen').then(l => { plnLock = l; l.addEventListener('release', () => { plnLock = null; }); }).catch(() => { });
}
function plnSignal() {
  try { if (window.VaultTelefon) window.VaultTelefon.wibracja(); else if (navigator.vibrate) navigator.vibrate([300, 150, 300]); } catch (e) { }
  try { [0, .25, .5].forEach(d => { const o = plnAudio.createOscillator(), g = plnAudio.createGain(), t = plnAudio.currentTime + d; o.frequency.value = 880; g.gain.value = .25; o.connect(g); g.connect(plnAudio.destination); o.start(t); o.stop(t + .15); }); } catch (e) { }
}
/** Pasek przerwy na dole ekranu. Liczy do zapisanej godziny końca, więc po wygaszeniu ekranu pokazuje prawdziwy czas. */
function plnTimer() {
  clearInterval(plnTick);
  if (!plnS || !plnS.end) { if (plnBar) plnBar.remove(); plnBar = null; return; }
  if (!plnBar) {
    plnBar = document.createElement('div'); plnBar.className = 'pln-bar'; plnBar.setAttribute('role', 'timer');
    plnBar.innerHTML = '<div><span></span><b></b></div><button type="button" class="btn" data-t="-15">−15 s</button><button type="button" class="btn" data-t="15">+15 s</button><button type="button" class="btn" data-t="0">Pomiń</button>';
    plnBar.onclick = ev => { const b = ev.target.closest('[data-t]'); if (!b || !plnS) return; const d = +b.dataset.t; plnS.end = d ? Math.max(plnS.end, d > 0 ? Date.now() : 0) + d * 1000 : 0; plnS.rang = false; plnSave(); plnTimer(); };
    document.body.append(plnBar);
  }
  const step = () => {
    if (!plnS || !plnS.end) { plnTimer(); return; }
    const left = Math.ceil((plnS.end - Date.now()) / 1000);
    plnBar.classList.toggle('end', left <= 0);
    plnBar.querySelector('span').textContent = (left > 0 ? 'Przerwa, potem: ' : 'Teraz: ') + plnS.next; plnBar.querySelector('b').textContent = left > 0 ? plnClock(left) : '+' + plnClock(-left);
    if (left <= 0 && !plnS.rang) { plnS.rang = true; plnSave(); if (left > -5) plnSignal(); }   // spóźniony sygnał (ekran był wygaszony) już nic nie daje
    if (left < -120) { plnS.end = 0; plnSave(); plnTimer(); }
  };
  plnTick = setInterval(step, 250); step();
}
function plnNext(from) {   // pierwsza niezrobiona seria: najpierw w tym ćwiczeniu, potem w następnych, na końcu w pominiętych
  const n = plnS.ex.length;
  for (let k = 0; k < n; k++) { const e = plnS.ex[(from + k) % n], i = e.rows.findIndex(r => !r.ok); if (i >= 0) return `${plnShort(e.name)}, seria ${i + 1}`; }
  return '';
}

const plnWatch = () => { plnAwake(!!plnS); plnTimer(); document.onvisibilitychange = () => { if (!document.hidden && plnS) { plnAwake(true); plnTimer(); } }; };
const plnTop = () => { let m = ''; try { m = sessionStorage.getItem(PLN_MSG) || ''; sessionStorage.removeItem(PLN_MSG); } catch (e) { } return m ? `<div class="pln-ok" role="status">${esc(m)}</div>` : ''; };   // komunikat po zapisie, raz
/** Zakładka Trening: box = miejsce na plan, done() = przejście do Wyników po zapisie. */
function plnMount(box, done) {
  const show = () => { plnWatch(); if (plnS) plnTrain(box, show, done); else plnList(box, show); };
  show();
}
/** BIO i Wyniki: komunikat po zapisie i powrót do trwającego treningu; minutnik odlicza dalej. */
function plnBand(box, open) {
  box.innerHTML = plnTop() + (plnS ? `<div class="pln-band"><span>Trwa trening: <b>${esc(plnS.title)}</b>, ${plnDone()} z ${plnDone() + plnLeft()} serii</span><button type="button" class="btn primary">Wróć do treningu</button></div>` : '');
  if (!plnS) return;
  plnWatch(); box.querySelector('button').onclick = open;
}
async function plnList(box, show) {
  const top = plnTop();
  box.innerHTML = top + '<p class="muted">Sprawdzam plany…</p>';
  let d; try { d = await api('planyApi'); } catch (e) { if (!plnS && box.isConnected) box.innerHTML = top + `<div class="pln-err">Nie udało się sprawdzić planów treningu: ${esc(e.message || e)}</div>`; return; }
  if (plnS || !box.isConnected) return;
  const when = p => p.date === d.today ? 'na dziś' : 'na ' + gymDay(p.date);
  if (!d.plans.length) { box.innerHTML = top + '<section class="card pln"><div class="pln-b"><p><b>Nie ma planu treningu</b></p><p class="muted">Pojawi się tutaj, gdy trener zapisze go w skrzynce vault. Potem kliknij „↻ Odśwież”.</p></div></section>'; return; }
  box.innerHTML = top + d.plans.map((p, i) => `<section class="card pln"><header class="card-h"><h2>${esc(p.title)}</h2><span class="muted">plan ${p.date ? when(p) : ''}</span></header><div class="pln-b">
    ${p.errors.map(e => `<div class="pln-err">${esc(e)}</div>`).join('')}${p.note ? `<p>${esc(p.note)}</p>` : ''}
    ${p.exercises.map(e => `<div class="pln-l"><span>${esc(plnShort(e.name))}</span><span class="muted">${esc(plnGoal(e))}</span></div>`).join('')}
    <div class="pln-a">${p.errors.length ? '' : `<button type="button" class="btn primary" data-go="${i}">Zacznij trening</button>`}<button type="button" class="btn" data-no="${i}">Odrzuć plan</button></div></div></section>`).join('');
  box.querySelectorAll('[data-go]').forEach(b => b.onclick = () => {
    const p = d.plans[+b.dataset.go];
    plnS = { id: p.id, title: p.title, note: p.note, date: plnToday(), columns: d.columns, ex: p.exercises.map(plnEx), fatigue: null, comment: '', choices: [], end: 0, fin: false };
    plnSave(); show(); scrollTo(0, 0);
  });
  box.querySelectorAll('[data-no]').forEach(b => b.onclick = async () => {
    if (!confirm('Odrzucić ten plan? Plik trafi do folderu „odrzucone”.')) return;
    b.disabled = true; try { await api('pczRejectApi', d.plans[+b.dataset.no].id); show(); } catch (e) { b.disabled = false; alert(e.message || e); }
  });
}
function plnCard(e, i) {
  const kg = e.unit !== 'min', all = e.rows.every(r => r.ok), k = e.name.indexOf(':'), nm = esc(plnShort(e.name));
  return `<section class="card pln pln-x${all ? ' ok' : ''}" data-e="${i}"><header class="card-h"><h2>${nm}</h2><span class="muted">${all ? 'zrobione ✓' : esc(k > 0 ? e.name.slice(0, k) : '')}</span></header><div class="pln-b">
    <p><b>${esc(plnGoal(e))}</b></p>${e.note ? `<p>${esc(e.note)}</p>` : ''}${e.last ? `<p class="muted">Ostatnio ${gymDay(e.last.date)}: ${esc(e.last.text)}</p>` : ''}
    ${e.rows.map((r, j) => `<div class="pln-r${r.ok ? ' ok' : ''}" data-r="${j}"><span class="n">${j + 1}</span>${kg ? `<label><input inputmode="decimal" data-f="w" value="${esc(plnF(plnNum(r.w) || null))}" placeholder="–" aria-label="${nm}, seria ${j + 1}: ciężar"><small>${e.plus ? '+kg' : 'kg'}</small></label>` : ''}
      <label class="rp"><button type="button" class="btn" data-d="-1" aria-label="mniej">−</button><input inputmode="decimal" data-f="r" value="${esc(plnF(plnNum(r.r)))}" aria-label="${nm}, seria ${j + 1}: ${e.unit === 'min' ? 'minuty' : e.unit === 's' ? 'sekundy' : 'powtórzenia'}"><button type="button" class="btn" data-d="1" aria-label="więcej">+</button><small>${e.unit || 'powt.'}</small></label>
      <button type="button" class="btn ck" data-ok aria-pressed="${r.ok}" aria-label="Seria ${j + 1} zrobiona">✓</button></div>`).join('')}
    <div class="pln-a"><button type="button" class="btn" data-add>+ seria</button>${e.rows.length > 1 && !e.rows[e.rows.length - 1].ok ? '<button type="button" class="btn" data-del>− seria</button>' : ''}</div></div></section>`;
}
function plnTrain(box, show, done) {
  const s = plnS;
  if (s.fin) { plnFinish(box, show, done); return; }
  const free = s.columns.filter(c => !s.ex.some(e => e.name === c));
  box.innerHTML = `<div class="pln-top"><h2>${esc(s.title)}</h2><span class="muted" data-n></span></div>${s.note ? `<p class="pln-note">${esc(s.note)}</p>` : ''}<div data-list>${s.ex.map(plnCard).join('')}</div>
    <div class="pln-a pln-end">${free.length ? `<select data-new aria-label="Dodaj ćwiczenie"><option value="">+ Dodaj ćwiczenie…</option>${free.map(c => `<option>${esc(c)}</option>`).join('')}</select>` : ''}<button type="button" class="btn primary" data-fin>Zakończ trening</button><button type="button" class="btn" data-quit>Porzuć</button></div>`;
  const count = () => { box.querySelector('[data-n]').textContent = `${plnDone()} z ${plnDone() + plnLeft()} serii`; }, card = i => { box.querySelector(`[data-e="${i}"]`).outerHTML = plnCard(s.ex[i], i); count(); };
  count();
  box.querySelector('[data-list]').onclick = ev => {
    const b = ev.target.closest('button'), c = ev.target.closest('[data-e]'); if (!b || !c) return;
    const i = +c.dataset.e, e = s.ex[i], line = b.closest('[data-r]'), r = line && e.rows[+line.dataset.r];
    if (b.dataset.d) { r.r = Math.max(0, (plnNum(r.r) || 0) + b.dataset.d * (e.unit === 's' ? 5 : 1)); line.querySelector('[data-f=r]').value = plnF(r.r); plnSave(); return; }
    if ('ok' in b.dataset) {
      if (!r.ok && !plnNum(r.r)) { line.querySelector('[data-f=r]').focus(); return; }
      r.ok = !r.ok;
      if (r.ok) {
        try { plnAudio = plnAudio || new (window.AudioContext || window.webkitAudioContext)(); plnAudio.resume(); } catch (x) { }   // dźwięk wolno włączyć tylko z dotknięcia
        const next = plnNext(i); s.next = next; s.rang = false; s.end = next && e.rest && !(e.unit === 'min' && e.rows.length === 1) ? Date.now() + e.rest * 1000 : 0;
      }
      plnTimer();
    } else if ('add' in b.dataset) { const l = e.rows[e.rows.length - 1]; e.rows.push({ w: l.w, r: l.r, ok: false }); } else if ('del' in b.dataset) e.rows.pop();
    plnSave(); card(i);
  };
  box.querySelector('[data-list]').oninput = ev => {
    const f = ev.target.dataset.f; if (!f) return;
    const c = ev.target.closest('[data-e]'), e = s.ex[+c.dataset.e], j = +ev.target.closest('[data-r]').dataset.r, old = String(e.rows[j][f]);
    e.rows[j][f] = ev.target.value;
    if (f === 'w') e.rows.forEach((r, q) => { if (q > j && !r.ok && String(r.w) === old) { r.w = ev.target.value; c.querySelector(`[data-r="${q}"] [data-f=w]`).value = ev.target.value; } });   // nowy ciężar przechodzi na kolejne serie
    plnSave();
  };
  const add = box.querySelector('[data-new]');
  if (add) add.onchange = () => { if (!add.value) return; s.ex.push(plnEx({ name: add.value, sets: 3, lo: 10, hi: 10, unit: '', weight: null, plus: false, rest: 90, note: 'Dodane w czasie treningu' })); plnSave(); plnTrain(box, show, done); };
  box.querySelector('[data-fin]').onclick = () => { if (!plnDone()) { alert('Odhacz najpierw co najmniej jedną serię.'); return; } s.fin = true; s.end = 0; s.choices = []; plnSave(); show(); scrollTo(0, 0); };
  box.querySelector('[data-quit]').onclick = () => { if (!confirm('Porzucić trening? Odhaczone serie przepadną, a plan zostanie na liście.')) return; plnS = null; plnSave(); show(); };
}
function plnFinish(box, show, done) {
  const s = plnS, left = plnLeft();
  box.innerHTML = `<section class="card pln"><header class="card-h"><h2>Koniec treningu</h2><span class="muted">${plnDone()} serii${left ? `, pominięte: ${left}` : ''}</span></header><div class="pln-b">
    <p>Zmęczenie (0 = żadne, 10 = padam)</p><div class="pln-s">${Array.from({ length: 11 }, (_, i) => `<button type="button" class="btn" data-z="${i}" aria-pressed="${s.fatigue === i}">${i}</button>`).join('')}</div>
    <p><label>Komentarz<textarea rows="2" maxlength="400" placeholder="np. barki zmęczone, mało snu">${esc(s.comment)}</textarea></label></p><div data-prev></div>
    <div class="pln-a"><button type="button" class="btn primary" data-save disabled>Zapisz w historii</button><button type="button" class="btn" data-back>← Wróć do ćwiczeń</button></div></div></section>`;
  const prev = box.querySelector('[data-prev]'), save = box.querySelector('[data-save]'), back = box.querySelector('[data-back]');
  const fail = (e, retry) => { prev.innerHTML = `<div class="pln-err">${esc(e.message || e)}<br>Trening jest zapisany w tej przeglądarce i nie przepadnie. <button type="button" class="btn" data-again>Spróbuj ponownie</button></div>`; prev.querySelector('[data-again]').onclick = retry; };
  const check = async () => {
    save.disabled = true; prev.innerHTML = '<p class="muted">Sprawdzam arkusz…</p>';
    let p; try { p = await api('planCheckApi', plnResult(), Array.from(s.choices, x => x || '')); } catch (e) { if (prev.isConnected) fail(e, check); return; }
    if (!prev.isConnected) return;
    const pick = (x, i) => {
      const cur = s.choices[i] || '', col = cur.replace(/^&/, ''), opt = h => `<option value="${esc(h)}"${h === col ? ' selected' : ''}>${esc(h)}</option>`, other = p.columns.map(c => c.h).filter(h => !x.similar.includes(h));
      let w = '';
      if (x.similar.length || x.state === 'new' || col) w += `<label>${x.similar.length ? 'Podobna kolumna już jest. ' : ''}Zapisz w: <select data-c="${i}">${x.similar.length ? '<option value="">wybierz…</option>' : ''}<option value="+"${col === '+' || (!col && !x.similar.length) ? ' selected' : ''}>+ nowa kolumna</option>${x.similar.map(opt).join('')}${other.map(opt).join('')}</select></label>`;
      if (x.state === 'conflict' || cur.charAt(0) === '&') w += `<label><input type="checkbox" data-m="${i}"${cur.charAt(0) === '&' ? ' checked' : ''}> Tego dnia jest już „${esc(x.current)}”. Dopisz te serie do wpisu (bez tego zostaje, jak jest).</label>`;
      if (x.state === 'same') w += 'Już w arkuszu';
      return w ? `<small>${w}</small>` : '';
    };
    prev.innerHTML = p.exercises.map((x, i) => `<div class="pln-l"><span>${esc(x.name)}</span><b>${esc(x.text)}</b>${pick(x, i)}</div>`).join('') + p.errors.map(e => `<div class="pln-err">${esc(e)}</div>`).join('') + p.warnings.map(e => `<p class="muted">${esc(e)}</p>`).join('');
    save.disabled = !!p.errors.length || p.exercises.some(x => x.state === 'choose');
    prev.querySelectorAll('[data-c]').forEach(q => q.onchange = () => { s.choices[+q.dataset.c] = q.value; plnSave(); check(); });
    prev.querySelectorAll('[data-m]').forEach(q => q.onchange = () => { const c = (s.choices[+q.dataset.m] || '').replace(/^&/, ''); s.choices[+q.dataset.m] = (q.checked ? '&' : '') + c; plnSave(); check(); });
  };
  box.querySelectorAll('[data-z]').forEach(b => b.onclick = () => { s.fatigue = s.fatigue === +b.dataset.z ? null : +b.dataset.z; plnSave(); box.querySelectorAll('[data-z]').forEach(q => q.setAttribute('aria-pressed', s.fatigue === +q.dataset.z)); });
  box.querySelector('textarea').oninput = ev => { s.comment = ev.target.value; plnSave(); };
  back.onclick = () => { s.fin = false; plnSave(); show(); };
  save.onclick = async () => {
    save.disabled = back.disabled = true; save.textContent = 'Zapisuję…';
    try {
      const r = await api('planFinishApi', s.id, plnResult(), Array.from(s.choices, x => x || '')), skip = r.skipped || [];
      plnS = null; plnSave();
      try { sessionStorage.setItem(PLN_MSG, 'Trening zapisany w historii.' + (skip.length ? ' Bez zmian zostały: ' + skip.join(', ') + '.' : '') + (r.note ? ' ' + r.note : '')); } catch (e) { }
      plnAwake(false); plnTimer(); done();
    } catch (e) { save.textContent = 'Zapisz w historii'; back.disabled = false; fail(e, check); }
  };
  check();
}
// </plan>

const box = document.getElementById('planBox');
if (box.dataset.view === 'trening') plnMount(box, () => { location.href = '/osobiste?tab=wyniki'; });
else plnBand(box, () => { location.href = HOME; });
})();
