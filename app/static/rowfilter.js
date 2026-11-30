document.querySelectorAll('.rowfilter').forEach(function (inp) {
  inp.addEventListener('input', function () {
    var q = inp.value.toLowerCase().trim();
    document.querySelectorAll(inp.dataset.target + ' tr').forEach(function (r) { r.hidden = q !== '' && r.textContent.toLowerCase().indexOf(q) < 0; });
  });
});
