// Dodaj do vault: „Sprawdź plan” → podgląd (wiersz, folder, nazwy plików, sąsiednie wiersze) → „Zapisz” → wynik.
(function () {
  var form = document.getElementById("addform"), box = document.getElementById("plan");
  if (!form) return;
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  var busy = false, keep = false;
  var planUrl = form.dataset.plan || "/dodaj/plan", commitUrl = form.dataset.commit || "/dodaj/commit";
  function post(url) {
    return fetch(url, { method: "POST", body: new FormData(form), credentials: "same-origin" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }
  function list(cls, items) { return items && items.length ? '<div class="flash ' + cls + '">' + items.map(esc).join("<br>") + "</div>" : ""; }
  function grid(title, b) {   // lot: {row, columns, preview, neighbours} — nowy wiersz zawsze na końcu
    var h = "<h3>" + esc(title) + " · wiersz " + b.row + '</h3><div class="tablewrap"><table class="plan-t"><thead><tr><th>wiersz</th>' +
      b.columns.map(function (c) { return "<th>" + esc(c) + "</th>"; }).join("") + "</tr></thead><tbody>";
    (b.neighbours || []).forEach(function (r) { h += '<tr class="muted"><td>' + r.row + "</td>" + r.display.map(function (c) { return "<td>" + esc(c) + "</td>"; }).join("") + "</tr>"; });
    return h + '<tr class="new"><td>' + b.row + " (nowy)</td>" + b.preview.map(function (c) { return "<td>" + esc(c) + "</td>"; }).join("") + "</tr></tbody></table></div>";
  }
  function table(p) {
    var rows = (p.neighbours || []).slice(), html = "<table class=\"plan-t\"><thead><tr><th>wiersz</th>" + p.columns.map(function (c) { return "<th>" + esc(c) + "</th>"; }).join("") + "</tr></thead><tbody>";
    var mine = '<tr class="new"><td>' + p.row + (p.action === "insert" ? " (nowy)" : "") + "</td>" + p.preview.map(function (c) { return "<td>" + esc(c) + "</td>"; }).join("") + "</tr>";
    var put = false;
    rows.forEach(function (r) {
      if (r.row === p.row && p.action === "update") { html += mine; put = true; return; }
      if (!put && r.row >= p.row) { html += mine; put = true; }
      html += '<tr class="muted"><td>' + (p.action === "insert" && r.row >= p.row ? r.row + 1 : r.row) + "</td>" + r.display.map(function (c) { return "<td>" + esc(c) + "</td>"; }).join("") + "</tr>";
    });
    if (!put) html += mine;
    return '<div class="tablewrap">' + html + "</tbody></table></div>";
  }
  function bindCommit(done, once) {
    document.getElementById("do-cancel").onclick = function () { box.hidden = true; };
    document.getElementById("do-commit").onclick = function () {
      if (busy) return;
      busy = true; this.disabled = true; this.textContent = "Zapisuję…";
      post(commitUrl).then(function (r) {
        busy = false;
        if (!r.ok) { box.innerHTML = "<h2>Nie zapisano</h2>" + list("bad", [r.error]) + '<p class="muted">Nic nie zostało w arkuszu ani na Dysku.</p>'; return; }
        box.innerHTML = done(r);
        if (once) form.hidden = true; else { keep = true; form.reset(); keep = false; }   // wynik zostaje na ekranie
      }).catch(function (e) { busy = false; box.innerHTML = "<h2>Nie zapisano</h2>" + list("bad", [e.message]); });
    };
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  function showPlan(p) {
    box.hidden = false;
    if (p.errors && p.errors.length) { box.innerHTML = "<h2>Plan</h2>" + list("bad", p.errors) + list("warn", p.warnings); return; }
    if (p.logbook) {
      box.innerHTML = "<h2>Plan · lot</h2>" + list("warn", p.warnings) + grid("LOGBOOK", p.logbook) + (p.journey ? grid("JourneyBook", p.journey) : "") +
        '<div class="row"><button type="button" class="primary" id="do-commit">Zapisz lot</button><button type="button" id="do-cancel">Popraw</button></div>';
      bindCommit(function (r) {
        return '<h2>Zapisano ✓</h2><div class="flash">LOGBOOK: wiersz ' + r.logbook_row + (r.logbook_no ? " (No. " + esc(r.logbook_no) + ")" : "") +
          (r.journey_row ? " · JourneyBook: wiersz " + r.journey_row : "") + " — sprawdzone odczytem." + (r.pcz ? " Zestaw z poczekalni przeniesiony do przetworzone." : "") + "</div>" +
          '<p><a href="' + esc(r.logbook_url) + '" target="_blank" rel="noopener">LOGBOOK ↗</a>' + (r.journey_url ? ' · <a href="' + esc(r.journey_url) + '" target="_blank" rel="noopener">JourneyBook ↗</a>' : "") + "</p>";
      }, !!form.querySelector("[name=_pcz]"));
      return;
    }
    var what = p.action === "insert" ? "Nowy wiersz " + p.row : p.fill && p.fill.length ? "Uzupełnienie wiersza " + p.row : "Aktualizacja wiersza " + p.row;
    box.innerHTML = "<h2>Plan · " + esc(p.tab) + "</h2>" + list("warn", p.warnings) +
      "<p><b>" + esc(what) + "</b>" + (p.file_names.length ? " · folder <code>" + esc(p.folder) + "</code>" : "") + "</p>" +
      (p.file_names.length ? "<p>Plik" + (p.file_names.length > 1 ? "i" : "") + ": " + p.file_names.map(function (n) { return "<code>" + esc(n) + "</code>"; }).join(", ") + "</p>" : "") +
      table(p) + '<div class="row"><button type="button" class="primary" id="do-commit">Zapisz</button><button type="button" id="do-cancel">Popraw</button></div>';
    bindCommit(function (r) {
      return '<h2>Zapisano ✓</h2><div class="flash">' + esc(r.tab) + ": wiersz " + r.row + (r.action === "insert" ? " dodany" : " zaktualizowany") + " i sprawdzony odczytem.</div>" +
        (r.files.length ? "<p>" + r.files.map(function (f) { return '<a href="' + esc(f.url) + '" target="_blank" rel="noopener">' + esc(f.name) + " ↗</a>"; }).join("<br>") + "</p>" : "") +
        '<p><a href="' + esc(r.sheet_url) + '" target="_blank" rel="noopener">Wiersz w arkuszu ↗</a></p>';
    }, false);
  }
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    box.hidden = false; box.innerHTML = '<p class="muted">Sprawdzam…</p>';
    post(planUrl).then(showPlan).catch(function (e) { box.innerHTML = list("bad", [e.message]); });
  });
  form.addEventListener("reset", function () { if (!keep) box.hidden = true; });
})();
