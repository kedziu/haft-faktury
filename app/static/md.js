/* Markdown karteczek Memo — skopiowane 1:1 z aplikacji vault (src/Index.html, między // <md> a // </md>). */
// <md> Prosty, bezpieczny Markdown dla karteczek (najpierw escapowanie HTML, potem znaczniki; linki tylko http/https)
function md(src) {
  const E = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const inl = t => {
    const codes = []; let s = E(t).replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000'; });
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
      .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/~~(.+?)~~/g, '<del>$1</del>')
      .replace(/(^|[^*\w])\*([^*\s](?:[^*]*?[^*\s])?)\*(?![*\w])/g, '$1<em>$2</em>').replace(/(^|[^\w])_([^_\s](?:[^_]*?[^_\s])?)_(?![\w])/g, '$1<em>$2</em>');
    return s.replace(/\u0000(\d+)\u0000/g, (_, i) => '<code>' + codes[i] + '</code>');
  };
  const L = String(src == null ? '' : src).replace(/\r\n?/g, '\n').split('\n'), out = [];
  let i = 0;
  while (i < L.length) {
    const ln = L[i];
    if (/^\s*```/.test(ln)) { const buf = []; i++; while (i < L.length && !/^\s*```/.test(L[i])) buf.push(L[i++]); i++; out.push('<pre>' + E(buf.join('\n')) + '</pre>'); continue; }
    if (!ln.trim()) { i++; continue; }
    let m;
    if ((m = ln.match(/^\s{0,3}(#{1,6})\s+(.*)$/))) { out.push('<div class="mh h' + Math.min(m[1].length, 3) + '">' + inl(m[2]) + '</div>'); i++; continue; }
    if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(ln)) { out.push('<hr>'); i++; continue; }
    if (/^\s{0,3}>/.test(ln)) { const buf = []; while (i < L.length && /^\s{0,3}>/.test(L[i])) buf.push(L[i++].replace(/^\s{0,3}>\s?/, '')); out.push('<blockquote>' + buf.map(inl).join('<br>') + '</blockquote>'); continue; }
    const li = /^\s*([-*+]|\d+[.)])\s+(.*)$/;
    if (li.test(ln)) { const ord = /^\s*\d/.test(ln), buf = []; while (i < L.length && (m = L[i].match(li)) && /^\s*\d/.test(L[i]) === ord) { buf.push('<li>' + inl(m[2]) + '</li>'); i++; } out.push((ord ? '<ol>' : '<ul>') + buf.join('') + (ord ? '</ol>' : '</ul>')); continue; }
    const buf = []; while (i < L.length && L[i].trim() && !/^\s*```/.test(L[i]) && !/^\s{0,3}(#{1,6}\s|>)/.test(L[i]) && !li.test(L[i])) buf.push(inl(L[i++]));
    out.push('<p>' + buf.join('<br>') + '</p>');
  }
  return out.join('');
}
// </md>
