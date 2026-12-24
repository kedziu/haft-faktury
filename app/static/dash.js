// Pulpit: przeciąganie nagłówka = zmiana kolejności, prawa krawędź = szerokość (1/3, 1/2, 2/3, całość),
// dolna krawędź = wysokość (140–1200 px co 10; dwuklik = wg zawartości). Układ w localStorage tej przeglądarki.
(function () {
  var KEY = 'haft.dash', SPANS = [4, 6, 8, 12], grid = document.querySelector('.dash');
  if (!grid) return;
  var cards = [].slice.call(grid.querySelectorAll('.pan'));
  var st; try { st = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { st = {}; }
  st.order = st.order || []; st.w = st.w || {}; st.h = st.h || {}; st.hidden = st.hidden || [];
  function save() { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} }

  cards.forEach(function (c) {          // treść pod nagłówkiem do przewijanego pojemnika
    var body = document.createElement('div'); body.className = 'pbody';
    while (c.children.length > 1) body.appendChild(c.children[1]);
    c.appendChild(body);
    var rz = document.createElement('div'); rz.className = 'rz'; rz.title = 'Szerokość';
    var rv = document.createElement('div'); rv.className = 'rzv'; rv.title = 'Wysokość (dwuklik: wg zawartości)';
    c.appendChild(rz); c.appendChild(rv);
    c.draggable = false;
    drag(c); resizeW(c, rz); resizeH(c, rv);
  });

  function apply() {
    var by = {}; cards.forEach(function (c) { by[c.dataset.k] = c; });
    st.order.forEach(function (k) { if (by[k]) grid.appendChild(by[k]); });
    cards.forEach(function (c) { if (st.order.indexOf(c.dataset.k) < 0) grid.appendChild(c); });
    cards.forEach(function (c) {
      var w = st.w[c.dataset.k], h = st.h[c.dataset.k];
      c.style.gridColumn = w ? 'span ' + w : '';
      c.style.height = h ? h + 'px' : ''; c.classList.toggle('hasH', !!h);
      c.hidden = st.hidden.indexOf(c.dataset.k) >= 0;
    });
    var ph = document.getElementById('pcz-hidden');   // coś czeka, a karta poczekalni ukryta → pasek nad pulpitem
    if (ph) ph.hidden = st.hidden.indexOf('pcz') < 0;
  }
  function order() { return [].map.call(grid.querySelectorAll('.pan'), function (c) { return c.dataset.k; }); }

  function drag(c) {
    var head = c.firstElementChild;
    head.addEventListener('mousedown', function (e) { c.draggable = !e.target.closest('a,button'); });
    c.addEventListener('dragstart', function (e) { if (!c.draggable) return; c.classList.add('drag'); e.dataTransfer.setData('text/plain', c.dataset.k); e.dataTransfer.effectAllowed = 'move'; });
    c.addEventListener('dragend', function () { c.draggable = false; c.classList.remove('drag'); cards.forEach(function (x) { x.classList.remove('over'); }); });
    c.addEventListener('dragover', function (e) { e.preventDefault(); c.classList.add('over'); });
    c.addEventListener('dragleave', function () { c.classList.remove('over'); });
    c.addEventListener('drop', function (e) {      // zamiana miejscami
      e.preventDefault(); c.classList.remove('over');
      var from = grid.querySelector('.pan[data-k="' + e.dataTransfer.getData('text/plain') + '"]');
      if (!from || from === c) return;
      var a = order(), i = a.indexOf(from.dataset.k), j = a.indexOf(c.dataset.k);
      a[i] = c.dataset.k; a[j] = from.dataset.k; st.order = a; save(); apply();
    });
  }
  function track(el, move) {
    el.addEventListener('pointerdown', function (e) {
      e.preventDefault(); el.setPointerCapture(e.pointerId);
      var mv = function (ev) { move(ev); };
      el.addEventListener('pointermove', mv);
      el.addEventListener('pointerup', function up() { el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', up); save(); }, { once: true });
    });
  }
  function resizeW(c, el) {
    track(el, function (ev) {
      var g = grid.getBoundingClientRect(), left = c.getBoundingClientRect().left;
      var want = (ev.clientX - left) / g.width * 12, best = SPANS[0];
      SPANS.forEach(function (s) { if (Math.abs(s - want) < Math.abs(best - want)) best = s; });
      st.w[c.dataset.k] = best; c.style.gridColumn = 'span ' + best;
    });
  }
  function resizeH(c, el) {
    track(el, function (ev) {
      var h = Math.min(1200, Math.max(140, Math.round((ev.clientY - c.getBoundingClientRect().top) / 10) * 10));
      st.h[c.dataset.k] = h; c.style.height = h + 'px'; c.classList.add('hasH');
    });
    el.addEventListener('dblclick', function () { delete st.h[c.dataset.k]; c.style.height = ''; c.classList.remove('hasH'); save(); });
  }
  function title(c) { var h = c.querySelector('h2'); return h ? h.textContent.trim() : c.dataset.k; }
  function toggle(k, show) {
    st.hidden = st.hidden.filter(function (x) { return x !== k; });
    if (!show) st.hidden.push(k);
    save(); apply(); cfg();
  }
  function cfg() {   // „Karty”: przełącznik na każdą kartę (jak Ustawienia → Karty pulpitu w aplikacji vault)
    var box = document.getElementById('dash-cfg-list'); if (!box) return;
    box.innerHTML = '';
    cards.forEach(function (c) {
      var l = document.createElement('label'); l.className = 'check';
      var i = document.createElement('input'); i.type = 'checkbox'; i.checked = st.hidden.indexOf(c.dataset.k) < 0;
      i.addEventListener('change', function () { toggle(c.dataset.k, i.checked); });
      l.appendChild(i); l.appendChild(document.createTextNode(' ' + title(c))); box.appendChild(l);
    });
  }
  var btn = document.getElementById('dash-cards'), panel = document.getElementById('dash-cfg');
  if (btn && panel) btn.addEventListener('click', function () { panel.hidden = !panel.hidden; btn.setAttribute('aria-expanded', String(!panel.hidden)); cfg(); });
  var show = document.getElementById('pcz-show');
  if (show) show.addEventListener('click', function () { toggle('pcz', true); });
  var reset = document.getElementById('dash-reset');
  if (reset) reset.addEventListener('click', function () { st = { order: [], w: {}, h: {}, hidden: [] }; save(); location.reload(); });
  apply();
})();

/* Trening w poczekalni: wybrana kolumna może mieć już wpis z tego dnia (wtedy zostaje bez zmian). */
document.querySelectorAll('.trn select').forEach(s => s.addEventListener('change', () => {
  const cur = s.selectedOptions[0].dataset.cur, w = s.closest('.w').querySelector('.w.c');
  w.hidden = !cur;
  w.textContent = cur ? `W arkuszu jest już „${cur}”. Zostaje bez zmian.` : '';
}));
