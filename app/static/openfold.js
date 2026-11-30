(function () {
  var body = document.getElementById('openbody'); if (!body) return;
  function apply() {
    var colGroups = {};
    body.querySelectorAll('tr.gsep .tog').forEach(function (b) { colGroups[b.closest('tr').nextElementSibling && b.dataset.grp] = b.getAttribute('aria-expanded') === 'false'; });
    var current = null, collapsed = false;
    body.querySelectorAll('tr').forEach(function (r) {
      if (r.classList.contains('gsep')) { current = r.querySelector('.tog'); collapsed = current.getAttribute('aria-expanded') === 'false'; return; }
      var hide = collapsed;
      if (r.classList.contains('lot')) {
        var p = body.querySelector('tr.grp[data-k="' + r.dataset.parent.replace(/"/g, '\\"') + '"] .tog');
        hide = hide || !p || p.getAttribute('aria-expanded') !== 'true';
      }
      r.hidden = hide;
    });
  }
  body.addEventListener('click', function (e) {
    var b = e.target.closest('.tog'); if (!b) return;
    b.setAttribute('aria-expanded', b.getAttribute('aria-expanded') === 'true' ? 'false' : 'true');
    apply();
  });
  body.addEventListener('dblclick', function (e) {
    var n = e.target.closest('[data-tv]'); if (!n) return;
    var t = n.dataset.tv.split(':'), ex = t.length > 1 ? t[0] : '', sym = t[t.length - 1];
    var map = { NASDAQ: 'NASDAQ', NYSE: 'NYSE', VIE: 'VIE', WSE: 'GPW', GPW: 'GPW', ETR: 'XETR', FRA: 'FWB', LON: 'LSE', EPA: 'EURONEXT', AMS: 'EURONEXT', BIT: 'MIL', STO: 'OMXSTO' };
    window.open('https://www.tradingview.com/chart/?symbol=' + encodeURIComponent((map[ex] || ex) + ':' + sym), '_blank', 'noopener');
  });
  apply();
})();
