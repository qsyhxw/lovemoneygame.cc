(function () {
  "use strict";

  // 1. Mobile navigation toggle
  var menuBtn = document.querySelector("[data-hyb-menu-btn]");
  var navLinks = document.querySelector("[data-hyb-nav-links]");
  if (menuBtn && navLinks) {
    menuBtn.addEventListener("click", function () {
      var open = navLinks.classList.toggle("is-open");
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // 2. Copy buttons with strict clipboard + execCommand fallback
  function selectElementText(el) {
    if (!el || !window.getSelection || !document.createRange) return;
    try {
      var range = document.createRange();
      range.selectNodeContents(el);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    } catch (e) {}
  }

  function legacyCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    var ok = false;
    try {
      ok = document.execCommand("copy") === true;
    } catch (e) {
      ok = false;
    }
    document.body.removeChild(ta);
    return ok;
  }

  document.querySelectorAll("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var id = btn.getAttribute("data-copy-target");
      var target = id ? document.getElementById(id) : null;
      var text = target ? target.textContent.trim() : "";
      if (!text) return;

      function onOk() {
        var orig = btn.getAttribute("data-orig-label") || btn.textContent;
        btn.setAttribute("data-orig-label", orig);
        btn.textContent = "Copied";
        window.setTimeout(function () { btn.textContent = orig; }, 1800);
      }

      function onFail() {
        selectElementText(target);
        btn.textContent = "Copy manually";
      }

      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        try {
          var p = navigator.clipboard.writeText(text);
          if (p && typeof p.then === "function") {
            p.then(onOk, function () {
              if (legacyCopy(text)) onOk(); else onFail();
            });
            return;
          }
        } catch (e) {
          if (legacyCopy(text)) { onOk(); return; }
          onFail();
          return;
        }
      }
      if (legacyCopy(text)) onOk(); else onFail();
    });
  });

  // 3. Ending route finder (all-endings page)
  var routeForm = document.querySelector("[data-ending-finder]");
  if (routeForm) {
    var selPill = routeForm.querySelector("[name='pill']");
    var selScalpel = routeForm.querySelector("[name='scalpel']");
    var selCall = routeForm.querySelector("[name='call']");
    var selIan = routeForm.querySelector("[name='ian']");
    var resultEl = document.querySelector("[data-ending-result]");
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-ending-card]"));

    function updateEndingFinder() {
      var pill = selPill ? selPill.value : "take";
      var scalpel = selScalpel ? selScalpel.value : "use";
      var call = selCall ? selCall.value : "yes";
      var ian = selIan ? selIan.value : "high";
      var match = "ending-4";
      var summary = "Ending 4: Moving Forward (Requires Adrian <= -3 for key, phone 015767438 + Silverwood address, Ian >= 40).";

      if (pill === "refuse" || scalpel === "dont") {
        match = "ending-1";
        summary = "Ending 1: My Boyfriend Is the Best (Triggered by refusing Ian's Night 1 pill or leaving the scalpel unused on Day 3; Ian affection is not required).";
      } else if (call === "no") {
        match = "ending-2";
        summary = "Ending 2: Nobody's Home (Use the scalpel and survive, then exit without calling Oliver or after giving the wrong address; Ian affection is not required).";
      } else if (ian === "low") {
        match = "ending-3";
        summary = "Ending 3: The Empty Cage (Requires Adrian <= -3 for the key, phone 015767438 + correct Silverwood address, and Ian < 40).";
      }

      if (resultEl) resultEl.textContent = summary;
      cards.forEach(function (card) {
        if (card.getAttribute("data-ending-card") === match) {
          card.classList.add("hyb-match-highlight");
        } else {
          card.classList.remove("hyb-match-highlight");
        }
      });
    }

    [selPill, selScalpel, selCall, selIan].forEach(function (el) {
      if (el) el.addEventListener("change", updateEndingFinder);
    });
    updateEndingFinder();
  }

  // 4. Character database filter & sort (F4 contract: default sort + aria-live count + empty row + space-joined search)
  var charTable = document.querySelector("[data-char-table]");
  if (charTable) {
    var searchInput = document.querySelector("[data-char-search]");
    var roleSelect = document.querySelector("[data-char-role]");
    var sortSelect = document.querySelector("[data-char-sort]");
    var countEl = document.querySelector("[data-char-count]");
    var tbody = charTable.querySelector("tbody");
    var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-role]"));
    var emptyRow = tbody.querySelector("tr[data-empty-row]");

    function sortRows() {
      var mode = sortSelect ? sortSelect.value : "order";
      rows.sort(function (a, b) {
        if (mode === "name") {
          return a.cells[0].textContent.trim().localeCompare(b.cells[0].textContent.trim());
        }
        if (mode === "voice") {
          return a.cells[2].textContent.trim().localeCompare(b.cells[2].textContent.trim());
        }
        return Number(a.getAttribute("data-order") || 0) - Number(b.getAttribute("data-order") || 0);
      });
      rows.forEach(function (r) { tbody.insertBefore(r, emptyRow || null); });
    }

    function filterChars() {
      sortRows();
      var q = (searchInput ? searchInput.value : "").trim().toLowerCase();
      var role = roleSelect ? roleSelect.value : "all";
      var shown = 0;

      rows.forEach(function (row) {
        var rowRole = row.getAttribute("data-role") || "";
        var cells = Array.prototype.slice.call(row.querySelectorAll("td"));
        var hay = cells.map(function (c) { return c.textContent.trim(); }).join(" ").toLowerCase();
        var okRole = role === "all" || rowRole === role;
        var okSearch = !q || hay.indexOf(q) !== -1;
        if (okRole && okSearch) {
          row.classList.remove("hyb-hidden");
          shown += 1;
        } else {
          row.classList.add("hyb-hidden");
        }
      });

      if (emptyRow) {
        if (shown === 0) emptyRow.classList.remove("hyb-hidden");
        else emptyRow.classList.add("hyb-hidden");
      }
      if (countEl) {
        countEl.textContent = "Showing " + shown + " of " + rows.length + " characters";
      }
    }

    if (searchInput) searchInput.addEventListener("input", filterChars);
    if (roleSelect) roleSelect.addEventListener("change", filterChars);
    if (sortSelect) sortSelect.addEventListener("change", filterChars);
    filterChars();
  }
})();
