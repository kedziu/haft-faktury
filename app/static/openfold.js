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
        var p = body.querySelector('tr.grp[data-k="' + r.dataset.parent.replace(/"/g, '\\"') + '"] .tagtog');
        hide = hide || !p || p.getAttribute('aria-expanded') !== 'true';
      }
      r.hidden = hide;
    });
  }
  body.addEventListener('click', function (e) {
    var b = e.target.closest('.tog, .tagtog'); if (!b) return;
    b.setAttribute('aria-expanded', b.getAttribute('aria-expanded') === 'true' ? 'false' : 'true');
    apply();
  });
  body.addEventListener('dblclick', function (e) {
    var n = e.target.closest('[data-tv]'); if (!n) return;
    var t = n.dataset.tv.toUpperCase().split(":"), ex = t.length > 1 ? t[0] : "", sym = t[t.length - 1];
    var map = { WSE: 'GPW', LON: 'LSE', ETR: 'XETR', FRA: 'FWB', EPA: 'EURONEXT', AMS: 'EURONEXT', EBR: 'EURONEXT', ELI: 'EURONEXT', BIT: 'MIL', SWX: 'SIX', STO: 'OMXSTO', CPH: 'OMXCOPH', HEL: 'OMXHEX', TSE: 'TSX', NYSEARCA: 'AMEX', NYSEAMERICAN: 'AMEX', CURRENCY: 'FX_IDC' };
    if (ex === 'SWX') sym = sym.replace(/-[A-Z]{3}$/, '');
    window.open('https://www.tradingview.com/chart/?symbol=' + encodeURIComponent((map[ex] || ex) + ':' + sym), '_blank', 'noopener');
  });
  apply();
})();
