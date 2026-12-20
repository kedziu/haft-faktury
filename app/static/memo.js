/* Memo: Markdown w treści, przycinanie długich karteczek, powiększenie po kliknięciu, edycja w miejscu (jak w aplikacji vault). */
(function () {
  document.querySelectorAll('.nm.md[data-src]').forEach(el => { el.innerHTML = md(el.dataset.src); });
  const board = document.querySelector('.notes'); if (!board) return;
  board.querySelectorAll('.note-c[data-row], .note-c[data-special]').forEach(c => {
    const nm = c.querySelector('.nm');
    if (nm && nm.scrollHeight > nm.clientHeight + 1) { c.classList.add('clip'); const more = document.createElement('div'); more.className = 'more'; more.textContent = '▾ więcej'; nm.after(more); }
    c.tabIndex = 0; c.title = 'Kliknij, aby powiększyć';
    const open = () => zoom(c);
    c.addEventListener('click', e => { if (!e.target.closest('button,a,input,textarea,form,label')) open(); });
    c.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target === c) { e.preventDefault(); open(); } });
    const ed = c.querySelector('[data-edit]');
    if (ed) ed.addEventListener('click', () => { const f = c.nextElementSibling; c.hidden = true; f.hidden = false; f.querySelector('input[name=title]').focus(); });
  });
  board.querySelectorAll('form.note-c[data-editform]').forEach(f => {
    f.querySelector('[data-cancel]').addEventListener('click', () => { f.hidden = true; f.previousElementSibling.hidden = false; f.reset(); });
    f.querySelectorAll('input[name=color]').forEach(r => r.addEventListener('change', () => {   // podgląd koloru na żywo
      f.className = f.className.replace(/\bn\d\b/, r.value ? 'n' + (['yellow', 'pink', 'green', 'blue', 'orange', 'purple'].indexOf(r.value) + 1) : f.dataset.auto);
    }));
  });
  const nf = board.querySelector('form.note-c.new');
  if (nf) nf.querySelectorAll('input[name=color]').forEach(r => r.addEventListener('change', () => {
    nf.className = nf.className.replace(/\bn\d\b/, r.value ? 'n' + (['yellow', 'pink', 'green', 'blue', 'orange', 'purple'].indexOf(r.value) + 1) : 'n1');
  }));
  function zoom(orig) {                // powiększona kopia na ciemnym tle; przyciski kopii wywołują przyciski oryginału
    const back = document.createElement('div'); back.className = 'nz-back';
    const z = orig.cloneNode(true); z.classList.remove('clip'); z.classList.add('nz'); z.removeAttribute('title'); z.removeAttribute('tabindex'); z.style.setProperty('--rot', '0deg');
    const more = z.querySelector('.more'); if (more) more.remove();
    z.setAttribute('role', 'dialog'); z.setAttribute('aria-modal', 'true');
    const x = document.createElement('button'); x.className = 'mini nz-x'; x.type = 'button'; x.textContent = '✕'; x.title = 'Zamknij (Esc)'; z.prepend(x);
    const close = () => { document.removeEventListener('keydown', onKey, true); back.remove(); orig.focus({ preventScroll: true }); };
    const onKey = e => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
    z.querySelectorAll('button:not(.nz-x), a').forEach(b => {
      const sel = b.dataset.edit !== undefined ? '[data-edit]' : null;
      if (sel) b.addEventListener('click', () => { close(); orig.querySelector(sel).click(); });
    });
    x.onclick = close; back.onclick = e => { if (e.target === back) close(); };
    document.addEventListener('keydown', onKey, true);
    back.appendChild(z); document.body.appendChild(back); x.focus();
  }
})();
