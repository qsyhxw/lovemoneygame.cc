(function () {
  "use strict";

  // Mobile navigation toggle
  var menuBtn = document.querySelector(".dk-menu-btn");
  var nav = document.getElementById("dk-primary-nav");
  if (menuBtn && nav) {
    menuBtn.addEventListener("click", function () {
      var expanded = menuBtn.getAttribute("aria-expanded") === "true";
      menuBtn.setAttribute("aria-expanded", String(!expanded));
      nav.classList.toggle("is-open", !expanded);
    });
  }

  // F4 Character Database: search, category filter, sort, aria-live count & hash anchor unlock
  var table = document.getElementById("dk-char-table");
  if (!table) return;

  var tbody = table.querySelector("tbody");
  var searchInput = document.getElementById("dk-char-search");
  var categorySelect = document.getElementById("dk-char-category");
  var sortSelect = document.getElementById("dk-char-sort");
  var countEl = document.getElementById("dk-char-count");
  var emptyRow = document.getElementById("dk-char-empty");
  var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-char-id]"));

  function getRowText(tr) {
    var cells = tr.querySelectorAll("td");
    var parts = [];
    for (var i = 0; i < cells.length; i++) {
      parts.push((cells[i].textContent || "").trim());
    }
    return parts.join(" ").toLowerCase();
  }

  function applyFilterAndSort() {
    var query = searchInput ? searchInput.value.trim().toLowerCase() : "";
    var cat = categorySelect ? categorySelect.value : "all";
    var sortBy = sortSelect ? sortSelect.value : "default";

    var sorted = rows.slice();
    sorted.sort(function (a, b) {
      if (sortBy === "name") {
        return (a.dataset.name || "").localeCompare(b.dataset.name || "");
      }
      if (sortBy === "debut") {
        return Number(a.dataset.debutOrder || 99) - Number(b.dataset.debutOrder || 99);
      }
      if (sortBy === "status") {
        return (a.dataset.status || "").localeCompare(b.dataset.status || "");
      }
      return Number(a.dataset.defaultOrder || 0) - Number(b.dataset.defaultOrder || 0);
    });

    var visible = 0;
    for (var i = 0; i < sorted.length; i++) {
      var tr = sorted[i];
      tbody.appendChild(tr);
      var matchCat = cat === "all" || tr.dataset.category === cat;
      var matchQuery = !query || getRowText(tr).indexOf(query) !== -1;
      var show = matchCat && matchQuery;
      tr.hidden = !show;
      if (show) visible++;
    }

    if (emptyRow) {
      tbody.appendChild(emptyRow);
      emptyRow.hidden = visible > 0;
    }

    if (countEl) {
      countEl.textContent = "Showing " + visible + " of " + rows.length + " characters";
    }
  }

  function unlockHashTarget() {
    var hash = window.location.hash;
    if (!hash || hash.length < 2) return;
    var target = document.getElementById(hash.slice(1));
    if (!target || !table.contains(target)) return;
    if (target.hidden) {
      if (searchInput) searchInput.value = "";
      if (categorySelect) categorySelect.value = "all";
      applyFilterAndSort();
    }
    target.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  if (searchInput) searchInput.addEventListener("input", applyFilterAndSort);
  if (categorySelect) categorySelect.addEventListener("change", applyFilterAndSort);
  if (sortSelect) sortSelect.addEventListener("change", applyFilterAndSort);

  // Listen to off-table anchor links pointing to table rows
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest ? ev.target.closest('a[href^="#char-"]') : null;
    if (!a) return;
    var id = a.getAttribute("href").slice(1);
    var target = document.getElementById(id);
    if (target && target.hidden) {
      if (searchInput) searchInput.value = "";
      if (categorySelect) categorySelect.value = "all";
      applyFilterAndSort();
    }
  });

  window.addEventListener("hashchange", unlockHashTarget);
  applyFilterAndSort();
  unlockHashTarget();
})();
