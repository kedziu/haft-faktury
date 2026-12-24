document.querySelectorAll('.chipf').forEach(function (b) {
  b.addEventListener('click', function () {
    b.classList.toggle('off');
    var off = new Set([].map.call(document.querySelectorAll('.chipf.off'), function (x) { return x.dataset.k; }));
    document.querySelectorAll('table.list tbody tr[data-k]').forEach(function (r) { r.dataset.c = off.has(r.dataset.k) ? '1' : ''; rowVisible(r); });   // rowVisible: rowfilter.js
  });
});
