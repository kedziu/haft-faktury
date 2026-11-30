(function () {
  var b = document.getElementById('theme');
  function set(t) { document.documentElement.dataset.theme = t; try { localStorage.setItem('theme', t); } catch (e) {} if (b) b.textContent = t === 'dark' ? '☀' : '☾'; }
  if (b) { b.textContent = document.documentElement.dataset.theme === 'dark' ? '☀' : '☾';
    b.addEventListener('click', function () { set(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'); }); }
})();
