/* Ragdoll Prison Sandbox — Local interactive controller (zero dependencies) */
(function () {
  "use strict";

  /* 1. Mobile navigation toggle */
  var navBtn = document.querySelector(".nav-toggle");
  var nav = document.getElementById("rps-nav");
  if (navBtn && nav) {
    navBtn.addEventListener("click", function () {
      var expanded = navBtn.getAttribute("aria-expanded") === "true";
      navBtn.setAttribute("aria-expanded", String(!expanded));
      nav.classList.toggle("is-open", !expanded);
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && nav.classList.contains("is-open")) {
        navBtn.setAttribute("aria-expanded", "false");
        nav.classList.remove("is-open");
        navBtn.focus();
      }
    });
  }

  /* 2. Hub interactive role switcher (click + WAI-ARIA Arrow/Home/End keyboard navigation) */
  var roleTabs = Array.prototype.slice.call(document.querySelectorAll("[data-role-tab]"));
  var rolePanels = Array.prototype.slice.call(document.querySelectorAll("[data-role-panel]"));
  if (roleTabs.length && rolePanels.length) {
    var activateRole = function (roleId, moveFocus) {
      roleTabs.forEach(function (tab) {
        var active = tab.getAttribute("data-role-tab") === roleId;
        tab.setAttribute("aria-selected", String(active));
        tab.setAttribute("tabindex", active ? "0" : "-1");
        if (active && moveFocus) tab.focus();
      });
      rolePanels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-role-panel") !== roleId;
      });
    };
    roleTabs.forEach(function (tab, idx) {
      tab.addEventListener("click", function () {
        activateRole(tab.getAttribute("data-role-tab"), false);
      });
      tab.addEventListener("keydown", function (ev) {
        var nextIdx = -1;
        if (ev.key === "ArrowRight") nextIdx = (idx + 1) % roleTabs.length;
        else if (ev.key === "ArrowLeft") nextIdx = (idx - 1 + roleTabs.length) % roleTabs.length;
        else if (ev.key === "Home") nextIdx = 0;
        else if (ev.key === "End") nextIdx = roleTabs.length - 1;
        if (nextIdx !== -1) {
          ev.preventDefault();
          activateRole(roleTabs[nextIdx].getAttribute("data-role-tab"), true);
        }
      });
    });
  }

  /* Helper: safe select value setter without CSS selector interpolation */
  function setSelectSafe(selectEl, val) {
    if (!selectEl || !val) return false;
    var target = String(val).toLowerCase();
    for (var i = 0; i < selectEl.options.length; i++) {
      if (selectEl.options[i].value.toLowerCase() === target) {
        selectEl.selectedIndex = i;
        return true;
      }
    }
    return false;
  }

  /* 3. Badges Database: filter, sort, deep-link slug, and local checklist */
  var badgeTable = document.getElementById("badges-table");
  if (badgeTable) {
    var tbody = badgeTable.querySelector("tbody");
    var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-slug]"));
    var emptyRow = document.getElementById("badges-empty-row");
    var searchInput = document.getElementById("badge-search");
    var tierSelect = document.getElementById("badge-tier");
    var modeSelect = document.getElementById("badge-mode");
    var sortSelect = document.getElementById("badge-sort");
    var countEl = document.getElementById("badges-count");
    var resetBtn = document.getElementById("badges-reset");
    var progressText = document.getElementById("badge-progress-text");
    var progressFill = document.getElementById("badge-progress-fill");
    var STORAGE_KEY = "rps_badges_collected_v1";
    var exactSlug = "";

    var loadCollected = function () {
      try {
        var raw = window.localStorage.getItem(STORAGE_KEY);
        var parsed = raw ? JSON.parse(raw) : [];
        return Array.isArray(parsed) ? parsed : [];
      } catch (e) {
        return [];
      }
    };
    var saveCollected = function (list) {
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(list));
      } catch (e) {}
    };

    var collected = loadCollected();
    var syncChecklistUI = function () {
      var total = rows.length;
      var done = 0;
      rows.forEach(function (tr) {
        var slug = tr.getAttribute("data-slug");
        var isDone = collected.indexOf(slug) !== -1;
        if (isDone) done++;
        var btn = tr.querySelector("[data-badge-check]");
        if (btn) {
          btn.setAttribute("aria-pressed", String(isDone));
          btn.textContent = isDone ? "Collected" : "Mark Done";
        }
      });
      if (progressText) {
        progressText.textContent = done + " / " + total + " Badges Collected";
      }
      if (progressFill) {
        progressFill.style.width = (total ? Math.round((done / total) * 100) : 0) + "%";
      }
    };

    rows.forEach(function (tr) {
      var btn = tr.querySelector("[data-badge-check]");
      if (btn) {
        btn.addEventListener("click", function () {
          var slug = tr.getAttribute("data-slug");
          var idx = collected.indexOf(slug);
          if (idx === -1) collected.push(slug);
          else collected.splice(idx, 1);
          saveCollected(collected);
          syncChecklistUI();
        });
      }
    });

    var rowSearchText = function (tr) {
      var cells = Array.prototype.slice.call(tr.cells);
      return cells.map(function (c) { return (c.textContent || "").trim(); }).join(" ").toLowerCase();
    };

    var applyBadgeFilters = function () {
      var q = searchInput ? searchInput.value.trim().toLowerCase() : "";
      var tierVal = tierSelect ? tierSelect.value : "all";
      var modeVal = modeSelect ? modeSelect.value : "all";
      var sortVal = sortSelect ? sortSelect.value : "rarity-asc";

      var visible = [];
      rows.forEach(function (tr) {
        var slug = tr.getAttribute("data-slug") || "";
        var tier = tr.getAttribute("data-tier") || "";
        var mode = tr.getAttribute("data-mode") || "";
        var ok = true;
        if (exactSlug) {
          ok = slug === exactSlug;
        } else {
          if (tierVal !== "all" && tier !== tierVal) ok = false;
          if (modeVal !== "all" && mode !== modeVal) ok = false;
          if (q && rowSearchText(tr).indexOf(q) === -1) ok = false;
        }
        tr.hidden = !ok;
        if (ok) visible.push(tr);
      });

      visible.sort(function (a, b) {
        var ra = parseFloat(a.getAttribute("data-rarity") || "0");
        var rb = parseFloat(b.getAttribute("data-rarity") || "0");
        var da = parseInt(a.getAttribute("data-past-day") || "0", 10);
        var db = parseInt(b.getAttribute("data-past-day") || "0", 10);
        var ta = parseInt(a.getAttribute("data-total") || "0", 10);
        var tb = parseInt(b.getAttribute("data-total") || "0", 10);
        if (sortVal === "rarity-asc") return ra - rb;
        if (sortVal === "rarity-desc") return rb - ra;
        if (sortVal === "daily-desc") return db - da;
        if (sortVal === "total-desc") return tb - ta;
        return ra - rb;
      });
      visible.forEach(function (tr) { tbody.appendChild(tr); });
      if (emptyRow) {
        emptyRow.hidden = visible.length > 0;
        tbody.appendChild(emptyRow);
      }
      if (countEl) {
        countEl.textContent = "Showing " + visible.length + " of " + rows.length + " official badges";
      }
    };

    /* URL query pre-selection */
    try {
      var params = new URLSearchParams(window.location.search);
      if (params.get("badge")) exactSlug = params.get("badge").trim().toLowerCase();
      if (params.get("tier")) setSelectSafe(tierSelect, params.get("tier"));
      if (params.get("mode")) setSelectSafe(modeSelect, params.get("mode"));
      if (params.get("sort")) setSelectSafe(sortSelect, params.get("sort"));
    } catch (e) {}

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        exactSlug = "";
        applyBadgeFilters();
      });
    }
    if (tierSelect) tierSelect.addEventListener("change", applyBadgeFilters);
    if (modeSelect) modeSelect.addEventListener("change", applyBadgeFilters);
    if (sortSelect) sortSelect.addEventListener("change", applyBadgeFilters);
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        exactSlug = "";
        if (searchInput) searchInput.value = "";
        if (tierSelect) tierSelect.selectedIndex = 0;
        if (modeSelect) modeSelect.selectedIndex = 0;
        if (sortSelect) sortSelect.selectedIndex = 0;
        applyBadgeFilters();
      });
    }

    /* Unlock filtered row if hash targets it */
    var unlockHashRow = function () {
      var h = (window.location.hash || "").replace(/^#/, "");
      if (!h) return;
      var target = document.getElementById(h);
      if (target && target.hidden) {
        exactSlug = "";
        if (searchInput) searchInput.value = "";
        if (tierSelect) tierSelect.selectedIndex = 0;
        if (modeSelect) modeSelect.selectedIndex = 0;
        applyBadgeFilters();
      }
    };
    window.addEventListener("hashchange", unlockHashRow);

    syncChecklistUI();
    applyBadgeFilters();
    unlockHashRow();
  }

  /* 4. Codes page: copy button with strict clipboard fallback */
  var copyButtons = Array.prototype.slice.call(document.querySelectorAll("[data-copy-code]"));
  copyButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var code = btn.getAttribute("data-copy-code") || "";
      var setStatus = function (txt) {
        btn.textContent = txt;
        window.setTimeout(function () { btn.textContent = "Copy"; }, 1800);
      };
      var fallbackCopy = function () {
        var ok = false;
        try {
          var ta = document.createElement("textarea");
          ta.value = code;
          ta.setAttribute("readonly", "");
          ta.style.position = "fixed";
          ta.style.opacity = "0";
          document.body.appendChild(ta);
          ta.select();
          ok = document.execCommand("copy") === true;
          document.body.removeChild(ta);
        } catch (e) {
          ok = false;
        }
        setStatus(ok ? "Copied" : "Copy manually");
      };
      try {
        if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
          navigator.clipboard.writeText(code).then(
            function () { setStatus("Copied"); },
            function () { fallbackCopy(); }
          );
        } else {
          fallbackCopy();
        }
      } catch (e) {
        fallbackCopy();
      }
    });
  });
})();
