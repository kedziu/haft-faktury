/* Sortowanie każdej tabeli przez kliknięcie w nagłówek kolumny (klik: rosnąco → malejąco → kolejność oryginalna). */
(function () {
  var coll = (typeof Intl !== 'undefined') ? new Intl.Collator('pl', { numeric: true, sensitivity: 'base' }) : null;
  var NUM = /^([+\-−]?\d[\d\s ]*(?:[.,]\d+)?)\s*(?:%|[A-Za-ząćęłńóśźż³.\/]+)?$/;

  /** Klucz sortowania komórki: {n: liczba} | {s: tekst} | null (puste → zawsze na końcu). */
  function keyOf(text) {
    var t = String(text == null ? '' : text).replace(/\s+/g, ' ').trim();
    if (t === '' || t === '—' || t === '-') return null;
    var m;
    if ((m = /^(\d{4})-(\d{2})-(\d{2})/.exec(t))) return { n: +(m[1] + m[2] + m[3]) };
    if ((m = /^(\d{1,2})\.(\d{2})\.(\d{4})/.exec(t))) return { n: +(m[3] + m[2] + ('0' + m[1]).slice(-2)) };
    if ((m = /^(\d{1,2})\.(\d{2})$/.exec(t))) return { n: +(m[2] + m[1].padStart(2, '0')) };
    if ((m = /^(-?)(\d[\d\s]*):(\d{2})$/.exec(t))) return { n: (m[1] ? -1 : 1) * (+m[2].replace(/\s/g, '') * 60 + +m[3]) };
    if ((m = NUM.exec(t))) {
      var x = parseFloat(m[1].replace(/[\s ]/g, '').replace('−', '-').replace(',', '.'));
      if (!isNaN(x)) return { n: x };
    }
    return { s: t.toLowerCase() };
  }
  function cmp(a, b) {
    if (a === null && b === null) return 0;
    if (a === null) return 1;      // puste na końcu niezależnie od kierunku (obsłużone niżej)
    if (b === null) return -1;
    if (a.n !== undefined && b.n !== undefined) return a.n - b.n;
    if (a.n !== undefined) return -1;   // liczby przed tekstem
    if (b.n !== undefined) return 1;
    var x = a.s, y = b.s;
    return coll ? coll.compare(x, y) : (x < y ? -1 : x > y ? 1 : 0);
  }
  if (typeof module !== 'undefined') module.exports = { keyOf: keyOf, cmp: cmp };
  if (typeof document === 'undefined') return;

  function init(table) {
    var head = table.tHead && table.tHead.rows[0], body = table.tBodies[0];
    if (!head || !body || table.classList.contains('open') || table.hasAttribute('data-nosort')) return;
    var cols = head.cells.length;
    var rows = [].slice.call(body.rows).filter(function (r) { return r.cells.length === cols && !r.classList.contains('sum'); });
    if (rows.length < 2) return;
    rows.forEach(function (r, i) { r._i = i; });
    var state = { col: -1, dir: 0 };
    [].forEach.call(head.cells, function (th, c) {
      if (!th.textContent.trim()) return;
      th.classList.add('sortable');
      th.title = 'Sortuj';
      th.addEventListener('click', function () {
        state.dir = state.col === c ? (state.dir === 1 ? -1 : state.dir === -1 ? 0 : 1) : 1;
        state.col = c;
        var keyed = rows.map(function (r) { var cell = r.cells[c]; return { r: r, k: keyOf(cell.getAttribute('data-sort') != null ? cell.getAttribute('data-sort') : cell.textContent) }; });
        keyed.sort(function (p, q) {
          if (state.dir === 0) return p.r._i - q.r._i;
          if (p.k === null || q.k === null) return cmp(p.k, q.k);       // puste zawsze na końcu
          return cmp(p.k, q.k) * state.dir || p.r._i - q.r._i;
        });
        var frag = document.createDocumentFragment();
        keyed.forEach(function (p) { frag.appendChild(p.r); });
        var tail = [].slice.call(body.rows).filter(function (r) { return rows.indexOf(r) < 0; });
        body.insertBefore(frag, tail.length ? tail[0] : null);
        [].forEach.call(head.cells, function (h, i) { h.removeAttribute('aria-sort'); h.dataset.dir = ''; });
        if (state.dir) { th.setAttribute('aria-sort', state.dir === 1 ? 'ascending' : 'descending'); th.dataset.dir = state.dir === 1 ? '▲' : '▼'; }
      });
    });
  }
  document.querySelectorAll('table.list').forEach(init);
})();
