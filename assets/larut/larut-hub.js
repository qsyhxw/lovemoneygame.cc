/* Larut Hub interactive module: mobile menu, Remorse ending calculator, and database filtering */
(function () {
  "use strict";

  function initMobileNav() {
    var btn = document.querySelector(".nav-toggle");
    var nav = document.getElementById("larut-nav");
    if (!btn || !nav) return;

    function closeNav() {
      nav.classList.remove("open");
      btn.setAttribute("aria-expanded", "false");
    }

    btn.addEventListener("click", function () {
      var expanded = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", expanded ? "false" : "true");
      nav.classList.toggle("open", !expanded);
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && nav.classList.contains("open")) {
        closeNav();
        btn.focus();
      }
    });
  }

  function initRemorseCalculators() {
    var boxes = document.querySelectorAll("[data-remorse-calc]");
    boxes.forEach(function (box) {
      var checks = Array.prototype.slice.call(box.querySelectorAll("input[type='checkbox'][data-remorse-point]"));
      var scoreEl = box.querySelector("[data-remorse-score]");
      var outcomeEl = box.querySelector("[data-remorse-outcome]");
      var resetBtn = box.querySelector("[data-remorse-reset]");
      var dualBtn = box.querySelector("[data-remorse-dual]");
      if (!checks.length || !scoreEl || !outcomeEl) return;

      var maxScore = checks.length;
      var threshold = parseInt(box.getAttribute("data-remorse-threshold") || "3", 10);
      if (isNaN(threshold) || threshold < 1) threshold = 3;
      var dualTarget = Math.max(0, threshold - 1);

      function update() {
        var score = 0;
        checks.forEach(function (cb) {
          if (cb.checked) score += 1;
        });
        scoreEl.textContent = "Remorse: " + score + " / " + maxScore;
        if (score >= threshold) {
          outcomeEl.textContent = "Locks Remorse Ending (CG end2, amb_sea.ogg) — Kandita inherits the throne haunted by guilt.";
        } else {
          outcomeEl.textContent = "Locks No Remorse Ending (CG end1, Humming.ogg) — Kandita embraces cruelty as Nyi Roro Kidul.";
        }
      }

      checks.forEach(function (cb) {
        cb.addEventListener("change", update);
      });

      if (resetBtn) {
        resetBtn.addEventListener("click", function () {
          checks.forEach(function (cb) {
            cb.checked = false;
          });
          update();
        });
      }

      if (dualBtn) {
        dualBtn.addEventListener("click", function () {
          checks.forEach(function (cb, idx) {
            cb.checked = idx < dualTarget && idx < maxScore - 1;
          });
          update();
        });
      }

      update();
    });
  }

  function initFilterableTable() {
    var container = document.querySelector("[data-filter-root]");
    if (!container) return;

    var searchInput = container.querySelector("[data-filter-search]");
    var catSelect = container.querySelector("[data-filter-cat]");
    var sortSelect = container.querySelector("[data-filter-sort]");
    var resetBtn = container.querySelector("[data-filter-reset]");
    var countEl = container.querySelector("[data-filter-count]");
    var tbody = container.querySelector("tbody[data-filter-body]");
    if (!tbody) return;

    var allRows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-slug]"));
    var emptyRow = tbody.querySelector("tr.empty-row");
    var total = allRows.length;
    var activeSlug = null;

    function getRowText(row) {
      return Array.prototype.slice.call(row.cells).map(function (c) {
        return (c.textContent || "").trim();
      }).join(" ").toLowerCase();
    }

    function applySort() {
      if (!sortSelect) return;
      var mode = sortSelect.value;
      allRows.sort(function (a, b) {
        if (mode === "lines-desc") {
          return parseInt(b.getAttribute("data-lines") || "0", 10) - parseInt(a.getAttribute("data-lines") || "0", 10);
        }
        if (mode === "name-asc") {
          return (a.getAttribute("data-name") || "").localeCompare(b.getAttribute("data-name") || "");
        }
        return parseInt(a.getAttribute("data-order") || "0", 10) - parseInt(b.getAttribute("data-order") || "0", 10);
      });
      allRows.forEach(function (r) {
        tbody.appendChild(r);
      });
      if (emptyRow) tbody.appendChild(emptyRow);
    }

    function applyFilter() {
      applySort();
      var q = searchInput ? searchInput.value.trim().toLowerCase() : "";
      var cat = catSelect ? catSelect.value : "all";
      var shown = 0;

      allRows.forEach(function (row) {
        var rowSlug = row.getAttribute("data-slug") || "";
        var rowCat = row.getAttribute("data-cat") || "";
        var matchCat = cat === "all" || rowCat === cat;
        var matchQuery = true;

        if (activeSlug) {
          matchQuery = rowSlug === activeSlug;
        } else if (q) {
          matchQuery = getRowText(row).indexOf(q) !== -1;
        }

        var visible = matchCat && matchQuery;
        row.hidden = !visible;
        if (visible) shown += 1;
      });

      if (emptyRow) emptyRow.hidden = shown > 0;
      if (countEl) {
        countEl.textContent = "Showing " + shown + " of " + total + " entries";
      }
    }

    // Apply URL query parameters (?entity=... or ?category=...)
    try {
      var params = new URLSearchParams(window.location.search);
      var entityParam = params.get("entity");
      var catParam = params.get("category");
      if (catParam && catSelect) {
        var optExists = Array.prototype.some.call(catSelect.options, function (o) {
          return o.value === catParam;
        });
        if (optExists) catSelect.value = catParam;
      }
      if (entityParam) {
        var exact = allRows.find(function (r) {
          return r.getAttribute("data-slug") === entityParam;
        });
        if (exact) {
          activeSlug = entityParam;
          if (searchInput) searchInput.value = exact.getAttribute("data-name") || entityParam;
        } else if (searchInput) {
          searchInput.value = entityParam;
        }
      }
    } catch (_err) {
      // Ignore malformed query strings
    }

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        activeSlug = null;
        applyFilter();
      });
    }
    if (catSelect) {
      catSelect.addEventListener("change", function () {
        applyFilter();
      });
    }
    if (sortSelect) {
      sortSelect.addEventListener("change", applyFilter);
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        activeSlug = null;
        if (searchInput) searchInput.value = "";
        if (catSelect) catSelect.value = "all";
        if (sortSelect) sortSelect.selectedIndex = 0;
        applyFilter();
      });
    }

    // Unlock hidden target rows on hash navigation
    function unlockHashTarget() {
      var hash = window.location.hash ? window.location.hash.slice(1) : "";
      if (!hash) return;
      var target = document.getElementById(hash);
      if (target && target.hidden) {
        activeSlug = null;
        if (searchInput) searchInput.value = "";
        if (catSelect) catSelect.value = "all";
        applyFilter();
        target.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }

    window.addEventListener("hashchange", unlockHashTarget);
    applyFilter();
    unlockHashTarget();
  }

  document.addEventListener("DOMContentLoaded", function () {
    initMobileNav();
    initRemorseCalculators();
    initFilterableTable();
  });
})();
