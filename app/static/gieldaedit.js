(function () {
  var dlg = document.getElementById('close-dlg'); if (!dlg) return;
  var f = dlg.querySelector('form'), title = document.getElementById('close-title');
  document.addEventListener('click', function (e) {
    var b = e.target.closest('.close-btn'); if (!b) return;
    f.row.value = b.dataset.row; f.ticker.value = b.dataset.ticker;
    f.qty.value = String(b.dataset.qty).replace('.', ',');
    f.price.value = '';
    title.textContent = 'Zamknij pozycję: ' + b.dataset.name + ' (' + b.dataset.bank + ', ' + b.dataset.cur + ')';
    dlg.showModal(); f.price.focus();
  });
  document.getElementById('close-cancel').addEventListener('click', function () { dlg.close(); });
  f.addEventListener('submit', function () { f.querySelector('.primary').disabled = true; });
  document.querySelectorAll('.addform').forEach(function (form) {
    form.addEventListener('submit', function () { var p = form.querySelector('.primary'); if (p) setTimeout(function () { p.disabled = true; }, 0); });
  });
})();
