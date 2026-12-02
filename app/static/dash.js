// Pulpit: przeciąganie nagłówka = zmiana kolejności, prawa krawędź = szerokość (1/3, 1/2, 2/3, całość),
// dolna krawędź = wysokość (140–1200 px co 10; dwuklik = wg zawartości). Układ w localStorage tej przeglądarki.
(function () {
  var KEY = 'haft.dash', SPANS = [4, 6, 8, 12], grid = document.querySelector('.dash');
  if (!grid) return;
  var cards = [].slice.call(grid.querySelectorAll('.pan'));
  var st; try { st = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { st = {}; }
  st.order = st.order || []; st.w = st.w || {}; st.h = st.h || {};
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
    });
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
  var reset = document.getElementById('dash-reset');
  if (reset) reset.addEventListener('click', function () { st = { order: [], w: {}, h: {} }; save(); location.reload(); });
  apply();
})();

// Krypto w karcie Giełda: kurs USD i zmiana 24h z CoinGecko (z przeglądarki, cache 5 min) — jak w aplikacji vault.
(function () {
  var ids = { BTC: 'bitcoin', ETH: 'ethereum' }, map = {}, want = [];
  document.querySelectorAll('[data-chg24]').forEach(function (el) {
    var t = el.getAttribute('data-chg24'); if (ids[t] && want.indexOf(ids[t]) < 0) { want.push(ids[t]); map[ids[t]] = t; }
  });
  if (!want.length) return;
  function pl(v) { return Number(v).toLocaleString('pl-PL', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function apply(d) {
    Object.keys(d || {}).forEach(function (t) {
      var o = d[t] || {}, p = document.querySelector('[data-cprice="' + t + '"]'), el = document.querySelector('[data-chg24="' + t + '"]');
      if (p && o.price != null) p.textContent = pl(o.price) + ' USD';
      if (el && o.chg24 != null) {
        el.textContent = (o.chg24 > 0 ? '+' : o.chg24 < 0 ? '\u2212' : '') + pl(Math.abs(o.chg24)) + '%';
        el.className = 'r ' + (o.chg24 > 0 ? 'gain' : o.chg24 < 0 ? 'loss' : 'muted');
      }
    });
  }
  var cached = null; try { cached = JSON.parse(sessionStorage.getItem('kcChg') || 'null'); } catch (e) {}
  if (cached && cached.d && Date.now() - cached.t < 300000) { apply(cached.d); return; }
  fetch('https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&ids=' + want.join(',') + '&price_change_percentage=24h', { cache: 'no-store' })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (arr) {
      if (!arr) return; var out = {};
      arr.forEach(function (c) { var t = map[c.id]; if (t) out[t] = { price: c.current_price, chg24: c.price_change_percentage_24h }; });
      apply(out); try { sessionStorage.setItem('kcChg', JSON.stringify({ t: Date.now(), d: out })); } catch (e) {}
    }).catch(function () {});
})();
