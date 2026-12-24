/* Wiersz jest ukryty, gdy odrzuca go szukanie (data-q) albo chip kategorii (data-c, chipfilter.js). */
function rowVisible(r) { r.hidden = !!(r.dataset.q || r.dataset.c); }
document.querySelectorAll('.rowfilter').forEach(function (inp) {
  inp.addEventListener('input', function () {
    var q = inp.value.toLowerCase().trim();
    document.querySelectorAll(inp.dataset.target + ' tr').forEach(function (r) { r.dataset.q = q !== '' && r.textContent.toLowerCase().indexOf(q) < 0 ? '1' : ''; rowVisible(r); });
  });
});
/* telefon: aktywna pozycja menu i sekcji zawsze widoczna w przewijanym rzędzie */
document.querySelectorAll('nav .on, .chips .on').forEach(function (b) { var r = b.parentElement; if (r.scrollWidth > r.clientWidth) r.scrollLeft = b.offsetLeft - r.offsetLeft - (r.clientWidth - b.offsetWidth) / 2; });
