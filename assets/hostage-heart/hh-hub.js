(function () {
  "use strict";

  // 1. Mobile Navigation Toggle
  var toggleBtn = document.querySelector(".nav-toggle");
  var nav = document.getElementById("hub-nav");
  if (toggleBtn && nav) {
    toggleBtn.addEventListener("click", function () {
      var expanded = toggleBtn.getAttribute("aria-expanded") === "true";
      toggleBtn.setAttribute("aria-expanded", String(!expanded));
      nav.classList.toggle("open", !expanded);
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && nav.classList.contains("open")) {
        nav.classList.remove("open");
        toggleBtn.setAttribute("aria-expanded", "false");
        toggleBtn.focus();
      }
    });
  }

  // 2. Generic F4 Table Search / Filter / Sort / Deep-Link / Anchor-Unlock
  var widgets = document.querySelectorAll("[data-filter-table]");
  widgets.forEach(function (wrap) {
    var tableId = wrap.getAttribute("data-filter-table");
    var table = document.getElementById(tableId);
    if (!table || !table.tBodies.length) return;
    var tbody = table.tBodies[0];
    var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-item]"));
    var emptyRow = tbody.querySelector("tr.empty-row");
    var searchInput = wrap.querySelector("[data-filter-search]");
    var selects = Array.prototype.slice.call(wrap.querySelectorAll("select[data-filter-key]"));
    var sortSelect = wrap.querySelector("select[data-filter-sort]");
    var resetBtn = wrap.querySelector("[data-filter-reset]");
    var countEl = document.querySelector('[data-filter-count="' + tableId + '"]');
    var activeEntitySlug = "";

    // Read URL query params for pre-selection (e.g., ?route=nuri&timer=timed&entity=karina)
    var params = new URLSearchParams(window.location.search);
    selects.forEach(function (sel) {
      var key = sel.getAttribute("data-filter-key");
      var qv = params.get(key);
      if (qv) {
        for (var i = 0; i < sel.options.length; i++) {
          if (sel.options[i].value === qv) {
            sel.value = qv;
            break;
          }
        }
      }
    });
    var entityParam = params.get("entity");
    if (entityParam) {
      activeEntitySlug = entityParam.trim().toLowerCase();
      if (searchInput) searchInput.value = activeEntitySlug;
    }

    function rowSearchText(tr) {
      var parts = [];
      for (var i = 0; i < tr.cells.length; i++) {
        parts.push((tr.cells[i].textContent || "").trim());
      }
      var slug = tr.getAttribute("data-slug") || "";
      if (slug) parts.push(slug);
      return parts.join(" ").toLowerCase();
    }

    function applySort() {
      if (!sortSelect) return;
      var mode = sortSelect.value;
      var sorted = rows.slice().sort(function (a, b) {
        if (mode === "name-asc") {
          return (a.getAttribute("data-name") || "").localeCompare(b.getAttribute("data-name") || "");
        }
        if (mode === "name-desc") {
          return (b.getAttribute("data-name") || "").localeCompare(a.getAttribute("data-name") || "");
        }
        if (mode === "timer-asc") {
          return Number(a.getAttribute("data-timer-num") || 99) - Number(b.getAttribute("data-timer-num") || 99);
        }
        return Number(a.getAttribute("data-order") || 0) - Number(b.getAttribute("data-order") || 0);
      });
      sorted.forEach(function (tr) {
        tbody.appendChild(tr);
      });
      if (emptyRow) tbody.appendChild(emptyRow);
    }

    function applyFilter() {
      applySort();
      var q = searchInput ? searchInput.value.trim().toLowerCase() : "";
      var visible = 0;
      rows.forEach(function (tr) {
        var ok = true;
        selects.forEach(function (sel) {
          var key = sel.getAttribute("data-filter-key");
          var val = sel.value;
          if (val && val !== "all") {
            var attr = (tr.getAttribute("data-" + key) || "").toLowerCase();
            if (attr !== val.toLowerCase()) ok = false;
          }
        });
        if (ok && activeEntitySlug) {
          var rowSlug = (tr.getAttribute("data-slug") || "").toLowerCase();
          if (rowSlug !== activeEntitySlug) ok = false;
        } else if (ok && q) {
          if (rowSearchText(tr).indexOf(q) === -1) ok = false;
        }
        tr.hidden = !ok;
        if (ok) visible++;
      });
      if (emptyRow) {
        emptyRow.hidden = visible > 0;
      }
      if (countEl) {
        var unit = countEl.getAttribute("data-unit") || "entries";
        countEl.textContent = "Showing " + visible + " of " + rows.length + " " + unit;
      }
    }

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        activeEntitySlug = "";
        applyFilter();
      });
    }
    selects.forEach(function (sel) {
      sel.addEventListener("change", applyFilter);
    });
    if (sortSelect) {
      sortSelect.addEventListener("change", applyFilter);
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        activeEntitySlug = "";
        if (searchInput) searchInput.value = "";
        selects.forEach(function (sel) {
          sel.value = "all";
        });
        if (sortSelect) sortSelect.value = "order";
        applyFilter();
      });
    }

    // Unlock hidden target row when clicking in-page #anchor
    document.addEventListener("click", function (ev) {
      var a = ev.target && ev.target.closest ? ev.target.closest('a[href^="#"]') : null;
      if (!a) return;
      var id = a.getAttribute("href").slice(1);
      if (!id) return;
      var target = document.getElementById(id);
      if (target && target.closest("#" + tableId) && target.hidden) {
        activeEntitySlug = "";
        if (searchInput) searchInput.value = "";
        selects.forEach(function (sel) {
          sel.value = "all";
        });
        applyFilter();
      }
    });

    applyFilter();
  });

  // 3. Interactive Ending Path Finder (All Endings page)
  var finder = document.getElementById("ending-finder");
  if (finder) {
    var routeSel = document.getElementById("ef-route");
    var branchSel = document.getElementById("ef-branch");
    var affSel = document.getElementById("ef-affection");
    var resTitle = document.getElementById("ef-result-title");
    var resBadge = document.getElementById("ef-result-badge");
    var resDesc = document.getElementById("ef-result-desc");
    var resReq = document.getElementById("ef-result-req");

    var branchMap = {
      common: [
        { v: "fail-phone", t: "Refuse phone (C2) or Bad hide spot (C6) / Timeout" }
      ],
      nuri: [
        { v: "adrien-stay", t: "Give Adrien's location -> Stay still. (3.5s)" },
        { v: "adrien-protect", t: "Give Adrien's location -> Protect Adrien / Timeout (3.5s)" },
        { v: "stop-nuri", t: "Try to stop this (Confront Nuri)" }
      ],
      karina: [
        { v: "neg-maya", t: "Tell police about Nuri -> 'Maya mattered to you.' (3.5s)" },
        { v: "neg-fail", t: "Tell police about Nuri -> Any other reply / Timeout (3.5s)" },
        { v: "lawful", t: "Give police the layout (Wait or Trust Karina)" }
      ]
    };

    function syncBranches() {
      var r = routeSel.value;
      var list = branchMap[r] || [];
      while (branchSel.firstChild) branchSel.removeChild(branchSel.firstChild);
      list.forEach(function (item) {
        var opt = document.createElement("option");
        opt.value = item.v;
        opt.textContent = item.t;
        branchSel.appendChild(opt);
      });
    }

    function computeEnding(route, branch, aff) {
      if (route === "common") {
        return {
          title: "MC Got Shot (ending.mc_got_shot)",
          badge: "Early Bad End · Quick Retry",
          cls: "badge badge-bad",
          desc: "Selvi catches you refusing orders or hiding your phone in your back pocket / sleeve.",
          req: "Recovery: Click 'Back to previous choice' to jump straight back to Choice 2 or Choice 6."
        };
      }
      if (route === "nuri") {
        if (branch === "adrien-protect") {
          return {
            title: "Nuri Death (ending.nuri_death)",
            badge: "Early Bad End · Quick Retry",
            cls: "badge badge-bad",
            desc: "Stepping in to shield Adrien or timing out on the 3.5s clock gets Nuri killed.",
            req: "Recovery: Click 'Back to previous choice' and select 'Stay still.' within 3.5 seconds."
          };
        }
        if (branch === "adrien-stay") {
          if (aff >= 3) {
            return {
              title: "Nuri Romantic Ending (ending.nuri_romantic)",
              badge: "True Ending · Unlocks CG",
              cls: "badge badge-true",
              desc: "Triggers nuri_affection > 2 (3/3). Unlocks cg nuri_ending and rolls Credits.",
              req: "Required: Choice 3 'You sound familiar.' + Choice 4 NOT purple hair + Choice 7 'Tease her' + Nuri C1 'You don't look like a Maya.'"
            };
          }
          return {
            title: "Nuri Normal Ending (ending.nuri_normal)",
            badge: "True Ending · Credits",
            cls: "badge badge-true",
            desc: "Triggers when nuri_affection <= 2 (0–2 points). Rolls Credits without the romantic CG.",
            req: "Tip: Missing even 1 of the 3 Nuri +1 picks or taking the Choice 4 -1 penalty drops you here."
          };
        }
        if (aff >= 3) {
          return {
            title: "Nuri Arrested Ending (ending.nuri_arrested)",
            badge: "Credits Branch · Survives",
            cls: "badge badge-branch",
            desc: "Because nuri_affection > 2 (3/3), Nuri lowers her gun and surrenders instead of shooting.",
            req: "Required: Hold all 3/3 Nuri affection before picking 'Try to stop this' at Nuri Choice 2."
          };
        }
        return {
          title: "Nuri Confrontation Fail (ending.nuri_confrontation_fail)",
          badge: "Early Bad End · No Retry Prompt",
          cls: "badge badge-bad",
          desc: "With nuri_affection <= 2, Nuri breaks free and shoots you, returning straight to the Main Menu.",
          req: "Warning: Save manually at Nuri Choice 2 because this ending skips bad_ending_choice."
        };
      }
      // Karina route
      if (branch === "lawful") {
        return {
          title: "Lawful Path Ending (ending.lawful_path)",
          badge: "Credits Branch · 10-Min Early Breach",
          cls: "badge badge-branch",
          desc: "Police breach immediately, Nuri is shot, hostages survive, and Karina texts about promotion dinner.",
          req: "Note: Affection does not alter this branch; both 'Tell Karina to wait' and 'Trust Karina' lead here."
        };
      }
      if (branch === "neg-fail") {
        return {
          title: "Negotiation Fail (ending.negotiation_fail)",
          badge: "Early Bad End · Quick Retry",
          cls: "badge badge-bad",
          desc: "Any reply other than 'Maya mattered to you.' (or timing out after 3.5s) triggers the bomb.",
          req: "Recovery: Click 'Back to previous choice' and immediately select the top option 'Maya mattered to you.'"
        };
      }
      if (aff >= 2) {
        return {
          title: "Karina Romantic Ending (ending.karina_romantic)",
          badge: "True Ending · Unlocks CG",
          cls: "badge badge-true",
          desc: "Triggers karina_affection >= 2 (2 or 3 points). Unlocks Karina's romantic CG and rolls Credits.",
          req: "Required: Any 2 of 3 Karina +1 picks (C4 injured man, C5 Heart react, Negotiate C1 Go in first)."
        };
      }
      return {
        title: "Karina Normal Ending (ending.karina_normal)",
        badge: "True Ending · Credits",
        cls: "badge badge-true",
        desc: "Triggers when karina_affection < 2 (0 or 1 point). You stay friends and collect EverTrust files.",
        req: "Upgrade: Reload Common Choice 5 for Heart react or Negotiate Choice 1 for 'Go in first'."
      };
    }

    function updateFinder() {
      var res = computeEnding(routeSel.value, branchSel.value, Number(affSel.value));
      resTitle.textContent = res.title;
      resBadge.textContent = res.badge;
      resBadge.className = res.cls;
      resDesc.textContent = res.desc;
      resReq.textContent = res.req;
    }

    routeSel.addEventListener("change", function () {
      syncBranches();
      updateFinder();
    });
    branchSel.addEventListener("change", updateFinder);
    affSel.addEventListener("change", updateFinder);

    syncBranches();
    updateFinder();
  }
})();
