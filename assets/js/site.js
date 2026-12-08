/* Neoxone — Vanilla JS (theme, Kettlegrok cues & timer, lightbox, collage rail sync, journal sort, library filter) */
(function () {
  "use strict";

  var THEME_KEY = "neoxone-theme";

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    var btn = document.getElementById("theme-toggle");
    if (btn) {
      var label = btn.querySelector(".theme-label");
      var isDark = theme === "dark";
      if (label) {
        label.textContent = isDark ? "Paper" : "Ink";
      }
      btn.setAttribute("aria-label", isDark ? "Switch to archival paper light theme" : "Switch to darkroom ink dark theme");
      btn.setAttribute("aria-pressed", String(isDark));
    }
  }

  function initTheme() {
    var current = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(current);
    var btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", function () {
        var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
        try {
          localStorage.setItem(THEME_KEY, next);
        } catch (e) {}
        applyTheme(next);
      });
    }
  }

  /* Kettlegrok Gym: preserve exact global toggleDetails(id) signature & enhance UX */
  function syncTriggerState(id, isOpen) {
    var trigger = document.querySelector('span[onclick="toggleDetails(\'' + id + '\')"]');
    if (trigger) {
      trigger.setAttribute("data-open", isOpen ? "true" : "false");
      trigger.setAttribute("aria-expanded", isOpen ? "true" : "false");
    }
  }

  window.toggleDetails = function (id) {
    var element = document.getElementById(id);
    if (!element) return;
    if (element.style.display === "none" || element.style.display === "") {
      element.style.display = "table-row";
      syncTriggerState(id, true);
    } else {
      element.style.display = "none";
      syncTriggerState(id, false);
    }
  };

  function initGym() {
    var gymRoot = document.querySelector(".gym-content");
    if (!gymRoot) return;

    var triggers = gymRoot.querySelectorAll("span[onclick]");
    triggers.forEach(function (el) {
      el.setAttribute("role", "button");
      el.setAttribute("tabindex", "0");
      el.setAttribute("aria-expanded", "false");
      el.setAttribute("data-open", "false");
      el.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          el.click();
        }
      });
    });

    var expandBtn = document.getElementById("gym-expand-all");
    if (expandBtn) {
      var allOpen = false;
      expandBtn.addEventListener("click", function () {
        allOpen = !allOpen;
        var rows = gymRoot.querySelectorAll("tbody tr[id]");
        rows.forEach(function (row) {
          row.style.display = allOpen ? "table-row" : "none";
          syncTriggerState(row.id, allOpen);
        });
        expandBtn.textContent = allOpen ? "Collapse cues" : "Expand cues";
        expandBtn.setAttribute("aria-pressed", String(allOpen));
      });
    }

    var jumpLinks = Array.prototype.slice.call(document.querySelectorAll(".gym-jump a[href^='#']"));
    if (jumpLinks.length && "IntersectionObserver" in window) {
      var targets = jumpLinks
        .map(function (a) {
          return document.getElementById(a.getAttribute("href").slice(1));
        })
        .filter(Boolean);

      var observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (entry.isIntersecting) {
              var activeId = "#" + entry.target.id;
              jumpLinks.forEach(function (a) {
                a.classList.toggle("is-active", a.getAttribute("href") === activeId);
              });
            }
          });
        },
        { rootMargin: "-18% 0px -70% 0px", threshold: 0 }
      );
      targets.forEach(function (t) {
        observer.observe(t);
      });
    }

    var timerBar = document.getElementById("gym-timer");
    if (timerBar) {
      var display = timerBar.querySelector(".timer-display");
      var toggleBtn = timerBar.querySelector("[data-timer-toggle]");
      var resetBtn = timerBar.querySelector("[data-timer-reset]");
      var presetBtns = timerBar.querySelectorAll("[data-timer-preset]");
      var autoBtn = timerBar.querySelector("[data-timer-auto]");
      var announceEl = document.getElementById("gym-timer-announce");

      var AUTO_TIMER_KEY = "neoxone-gym-auto-timer";
      var autoRestEnabled = true;
      try {
        var savedAuto = localStorage.getItem(AUTO_TIMER_KEY);
        if (savedAuto === "false") autoRestEnabled = false;
      } catch (e) {}

      function syncAutoBtn() {
        if (!autoBtn) return;
        autoBtn.classList.toggle("is-selected", autoRestEnabled);
        autoBtn.setAttribute("aria-pressed", String(autoRestEnabled));
        autoBtn.title = autoRestEnabled
          ? "Auto-rest ON: ticking a set starts the rest timer"
          : "Auto-rest OFF: manual timer only";
      }

      if (autoBtn) {
        syncAutoBtn();
        autoBtn.addEventListener("click", function () {
          autoRestEnabled = !autoRestEnabled;
          try {
            localStorage.setItem(AUTO_TIMER_KEY, String(autoRestEnabled));
          } catch (e) {}
          syncAutoBtn();
          announce(autoRestEnabled ? "Auto rest timer enabled" : "Auto rest timer disabled");
        });
      }

      var splash = document.getElementById("gym-timer-splash");
      var splashDisplay = splash ? splash.querySelector("[data-splash-display]") : null;
      var splashStatus = splash ? splash.querySelector("[data-splash-status]") : null;
      var splashDismiss = splash ? splash.querySelector("[data-splash-dismiss]") : null;

      var PRESET_KEY = "neoxone-gym-timer-preset";
      var presetSeconds = 45;
      try {
        var savedPreset = parseInt(localStorage.getItem(PRESET_KEY), 10);
        if (savedPreset === 45 || savedPreset === 60 || savedPreset === 90 || savedPreset === 120) {
          presetSeconds = savedPreset;
          presetBtns.forEach(function (b) {
            b.classList.toggle("is-selected", parseInt(b.getAttribute("data-timer-preset"), 10) === presetSeconds);
          });
        }
      } catch (e) {}
      var remaining = presetSeconds;
      var state = "idle"; // "idle" | "running" | "paused" | "done"
      var endTime = 0;
      var pausedRemainingMs = 0;
      var intervalId = null;
      var announceTimerId = null;

      function fmt(sec) {
        var safe = Math.max(0, sec);
        var m = Math.floor(safe / 60);
        var s = safe % 60;
        return m + ":" + (s < 10 ? "0" + s : String(s));
      }

      function announce(msg) {
        if (!announceEl) return;
        if (announceTimerId !== null) {
          clearTimeout(announceTimerId);
          announceTimerId = null;
        }
        announceEl.textContent = "";
        if (msg) {
          announceTimerId = window.setTimeout(function () {
            announceEl.textContent = msg;
            announceTimerId = null;
          }, 20);
        }
      }

      function clearTick() {
        if (intervalId !== null) {
          clearInterval(intervalId);
          intervalId = null;
        }
      }

      function renderTimer() {
        var formatted = fmt(remaining);
        display.textContent = formatted;

        timerBar.classList.toggle("is-running", state === "running");
        timerBar.classList.toggle("is-paused", state === "paused");
        timerBar.classList.toggle("is-done", state === "done");
        toggleBtn.textContent = state === "running" ? "Pause" : "Start";

        if (splash) {
          var isVisible = state !== "idle";
          splash.hidden = !isVisible;
          splash.classList.toggle("is-visible", isVisible);
          splash.classList.toggle("is-running", state === "running");
          splash.classList.toggle("is-paused", state === "paused");
          splash.classList.toggle("is-done", state === "done");

          if (splashDisplay) {
            splashDisplay.textContent = formatted;
          }
          if (splashStatus) {
            if (state === "paused") {
              splashStatus.textContent = "Paused";
            } else if (state === "done") {
              splashStatus.textContent = "Rest Done";
            } else {
              splashStatus.textContent = "";
            }
          }
          if (splashDismiss) {
            splashDismiss.hidden = state !== "done";
          }

          var ratio = 0;
          if (state !== "done" && presetSeconds > 0) {
            ratio = Math.max(0, Math.min(1, remaining / presetSeconds));
          }
          splash.style.setProperty("--timer-progress", ratio.toFixed(4));
        }
      }

      function resetToIdle(shouldAnnounce) {
        clearTick();
        state = "idle";
        endTime = 0;
        pausedRemainingMs = 0;
        remaining = presetSeconds;
        renderTimer();
        if (shouldAnnounce) {
          announce("Rest timer reset to " + fmt(remaining));
        }
      }

      function completeTimer() {
        clearTick();
        state = "done";
        endTime = 0;
        pausedRemainingMs = 0;
        remaining = 0;
        renderTimer();
        announce("Rest timer complete");
      }

      function tick() {
        var msLeft = endTime - Date.now();
        var nextRemaining = Math.max(0, Math.ceil(msLeft / 1000));
        if (nextRemaining <= 0) {
          completeTimer();
          return;
        }
        if (nextRemaining !== remaining) {
          remaining = nextRemaining;
          renderTimer();
        }
      }

      function startTimer() {
        clearTick();
        var wasPaused = state === "paused";
        if (state === "done" || remaining <= 0) {
          remaining = presetSeconds;
          pausedRemainingMs = 0;
        }
        var durationMs = wasPaused && pausedRemainingMs > 0 ? pausedRemainingMs : remaining * 1000;
        endTime = Date.now() + durationMs;
        pausedRemainingMs = 0;
        state = "running";
        renderTimer();
        announce((wasPaused ? "Rest timer resumed: " : "Rest timer started: ") + fmt(remaining));
        intervalId = setInterval(tick, 200);
      }

      function pauseTimer() {
        clearTick();
        pausedRemainingMs = Math.max(0, endTime - Date.now());
        if (pausedRemainingMs <= 0) {
          completeTimer();
          return;
        }
        remaining = Math.ceil(pausedRemainingMs / 1000);
        state = "paused";
        renderTimer();
        announce("Rest timer paused at " + fmt(remaining));
      }

      presetBtns.forEach(function (btn) {
        btn.addEventListener("click", function () {
          presetSeconds = parseInt(btn.getAttribute("data-timer-preset"), 10) || 45;
          try {
            localStorage.setItem(PRESET_KEY, String(presetSeconds));
          } catch (e) {}
          presetBtns.forEach(function (b) {
            b.classList.toggle("is-selected", b === btn);
          });
          resetToIdle(false);
        });
      });

      toggleBtn.addEventListener("click", function () {
        if (state === "running") {
          pauseTimer();
        } else {
          startTimer();
        }
      });

      resetBtn.addEventListener("click", function () {
        resetToIdle(true);
      });

      if (splashDismiss) {
        splashDismiss.addEventListener("click", function (e) {
          e.stopPropagation();
          resetToIdle(true);
        });
      }

      if (splash) {
        splash.addEventListener("click", function () {
          if (state === "done") {
            resetToIdle(true);
          }
        });
      }

      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && state === "done" && !document.querySelector(".lightbox.is-open")) {
          resetToIdle(true);
        }
      });

      window.NeoxoneGymTimer = {
        isAutoEnabled: function () {
          return autoRestEnabled;
        },
        startRest: function () {
          clearTick();
          pausedRemainingMs = 0;
          remaining = presetSeconds;
          state = "idle";
          startTimer();
        }
      };

      renderTimer();
    }
  }

  /* Scanned Plate & Archival Clipping Lightbox */
  function initLightbox() {
    var lightbox = document.getElementById("plate-lightbox");
    if (!lightbox) return;
    var stage = lightbox.querySelector(".lightbox-stage");
    var metaBox = lightbox.querySelector(".lightbox-meta");
    var closeBtn = lightbox.querySelector(".lightbox-close");
    var lastFocus = null;

    function openLightbox(src, alt, clipMeta) {
      lastFocus = document.activeElement;
      if (stage) {
        stage.innerHTML = "";
        var img = document.createElement("img");
        img.src = src;
        img.alt = alt || "Scanned journal plate";
        stage.appendChild(img);
      }
      if (metaBox) {
        metaBox.innerHTML = "";
        if (clipMeta && (clipMeta.dateLabel || clipMeta.transcription || clipMeta.translation || clipMeta.note)) {
          var stampRow = document.createElement("div");
          stampRow.className = "lightbox-stamp-row";
          if (clipMeta.dateLabel) {
            var dtEl = document.createElement("span");
            dtEl.className = "clip-date-stamp";
            dtEl.textContent = clipMeta.dateLabel;
            stampRow.appendChild(dtEl);
          }
          if (clipMeta.lang) {
            var lgEl = document.createElement("span");
            lgEl.className = "clip-lang-pill";
            lgEl.textContent = clipMeta.lang;
            stampRow.appendChild(lgEl);
          }
          metaBox.appendChild(stampRow);

          if (clipMeta.transcription) {
            var tr = document.createElement("p");
            tr.className = "lightbox-transcription";
            tr.textContent = clipMeta.transcription;
            metaBox.appendChild(tr);
          }
          if (clipMeta.translation) {
            var gl = document.createElement("p");
            gl.className = "lightbox-gloss";
            gl.textContent = "EN: " + clipMeta.translation;
            metaBox.appendChild(gl);
          }
          if (clipMeta.note) {
            var nt = document.createElement("p");
            nt.className = "lightbox-note";
            nt.textContent = clipMeta.note;
            metaBox.appendChild(nt);
          }
          metaBox.hidden = false;
        } else {
          metaBox.hidden = true;
        }
      }
      lightbox.classList.add("is-open");
      lightbox.setAttribute("aria-hidden", "false");
      if (closeBtn) closeBtn.focus();
    }

    function closeLightbox() {
      lightbox.classList.remove("is-open");
      lightbox.setAttribute("aria-hidden", "true");
      if (stage) stage.innerHTML = "";
      if (metaBox) {
        metaBox.innerHTML = "";
        metaBox.hidden = true;
      }
      if (lastFocus && typeof lastFocus.focus === "function") {
        lastFocus.focus();
      }
    }

    document.querySelectorAll("[data-plate-zoom]").forEach(function (trigger) {
      trigger.addEventListener("click", function () {
        var img = trigger.querySelector("img");
        var src = trigger.getAttribute("data-full-src") || (img ? img.src : "");
        if (!src) return;
        var alt = (img && img.alt) || trigger.getAttribute("aria-label") || "Scanned journal plate";
        var metaLabel = trigger.getAttribute("data-clip-meta") || "";
        var metaTrans = trigger.getAttribute("data-clip-trans") || "";
        var clipMeta =
          metaLabel || metaTrans
            ? {
                dateLabel: metaLabel,
                lang: "",
                transcription: metaTrans,
                translation: "",
                note: ""
              }
            : null;
        openLightbox(src, alt, clipMeta);
      });
    });

    document.querySelectorAll("[data-clip-zoom]").forEach(function (trigger) {
      trigger.addEventListener("click", function () {
        var src = trigger.getAttribute("data-clip-src");
        if (!src) {
          var img = trigger.querySelector("img");
          src = img ? img.src : "";
        }
        if (!src) return;
        var transcription = trigger.getAttribute("data-clip-transcription") || "";
        openLightbox(src, transcription || "Handwritten notebook clipping", {
          dateLabel: trigger.getAttribute("data-clip-date-label") || trigger.getAttribute("data-clip-date") || "",
          lang: trigger.getAttribute("data-clip-lang") || "",
          transcription: transcription,
          translation: trigger.getAttribute("data-clip-translation") || "",
          note: trigger.getAttribute("data-clip-note") || ""
        });
      });
    });

    if (closeBtn) closeBtn.addEventListener("click", closeLightbox);
    lightbox.addEventListener("click", function (e) {
      if (e.target === lightbox) closeLightbox();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && lightbox.classList.contains("is-open")) {
        closeLightbox();
      }
    });
  }

  /* Synchronized Sticky Collage Rail (D-04) */
  function initCollageRail() {
    var spread = document.querySelector("[data-collage-folio]");
    if (!spread) return;

    var anchors = Array.prototype.slice.call(spread.querySelectorAll(".collage-prose [data-clips]"));
    var strips = Array.prototype.slice.call(spread.querySelectorAll(".collage-rail .clip-strip[data-clip-id]"));
    var stripMap = {};
    strips.forEach(function (s) {
      stripMap[s.getAttribute("data-clip-id")] = s;
    });

    var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function parseIds(el) {
      return (el.getAttribute("data-clips") || "")
        .split(",")
        .map(function (s) {
          return s.trim();
        })
        .filter(Boolean);
    }

    function setActiveClips(ids) {
      var set = {};
      ids.forEach(function (id) {
        set[id] = true;
      });
      var firstMatched = null;
      strips.forEach(function (s) {
        var cid = s.getAttribute("data-clip-id");
        var on = !!set[cid];
        s.classList.toggle("is-active", on);
        if (on && !firstMatched) firstMatched = s;
      });
      if (firstMatched && typeof firstMatched.scrollIntoView === "function") {
        var rail = spread.querySelector(".collage-rail-stack");
        if (rail && rail.scrollHeight > rail.clientHeight + 8) {
          firstMatched.scrollIntoView({
            block: "nearest",
            behavior: reducedMotion ? "auto" : "smooth"
          });
        }
      }
    }

    if (anchors.length && strips.length && "IntersectionObserver" in window) {
      var visibleAnchors = new Set();
      var io = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (entry.isIntersecting) {
              visibleAnchors.add(entry.target);
            } else {
              visibleAnchors.delete(entry.target);
            }
          });
          var activeIds = [];
          anchors.forEach(function (a) {
            if (visibleAnchors.has(a)) {
              parseIds(a).forEach(function (id) {
                if (activeIds.indexOf(id) === -1) activeIds.push(id);
              });
            }
          });
          if (activeIds.length) {
            setActiveClips(activeIds);
          }
        },
        { rootMargin: "-16% 0px -52% 0px", threshold: 0.05 }
      );
      anchors.forEach(function (a) {
        io.observe(a);
      });
      // Highlight first clip(s) initially
      var initIds = parseIds(anchors[0]);
      if (initIds.length) setActiveClips(initIds);
    }

    // Bidirectional hover/focus highlights
    anchors.forEach(function (anchor) {
      var ids = parseIds(anchor);
      function onEnter() {
        ids.forEach(function (id) {
          if (stripMap[id]) stripMap[id].classList.add("is-hover");
        });
      }
      function onLeave() {
        ids.forEach(function (id) {
          if (stripMap[id]) stripMap[id].classList.remove("is-hover");
        });
      }
      anchor.addEventListener("mouseenter", onEnter);
      anchor.addEventListener("mouseleave", onLeave);
      anchor.addEventListener("focusin", onEnter);
      anchor.addEventListener("focusout", onLeave);
    });

    strips.forEach(function (strip) {
      var cid = strip.getAttribute("data-clip-id");
      var matchingAnchors = anchors.filter(function (a) {
        return parseIds(a).indexOf(cid) !== -1;
      });
      function onEnter() {
        matchingAnchors.forEach(function (a) {
          a.classList.add("is-clip-hover");
        });
      }
      function onLeave() {
        matchingAnchors.forEach(function (a) {
          a.classList.remove("is-clip-hover");
        });
      }
      strip.addEventListener("mouseenter", onEnter);
      strip.addEventListener("mouseleave", onLeave);
      strip.addEventListener("focusin", onEnter);
      strip.addEventListener("focusout", onLeave);
    });

    // Paper / Darkroom contact-sheet toggle (synced across desktop rail & mobile folio bar)
    var sheetToggles = Array.prototype.slice.call(spread.querySelectorAll("[data-clip-sheet-toggle]"));
    if (sheetToggles.length) {
      sheetToggles.forEach(function (btn) {
        btn.addEventListener("click", function () {
          var rawMode = spread.classList.toggle("is-raw-paper");
          sheetToggles.forEach(function (other) {
            other.setAttribute("aria-pressed", String(rawMode));
            other.textContent = rawMode ? "Contact sheet" : "Raw paper";
          });
        });
      });
    }
  }

  /* Unified mobile Human Ink [Ink | Text] view switcher */
  function initInkViewSwitchers() {
    var cards = Array.prototype.slice.call(document.querySelectorAll("blockquote.ink-quote.has-mobile-cutout"));
    if (!cards.length) return;
    var allBtns = Array.prototype.slice.call(document.querySelectorAll("[data-ink-all]"));

    function setCardMode(card, mode) {
      var next = mode === "text" ? "text" : "ink";
      card.setAttribute("data-ink-view", next);
      card.querySelectorAll("[data-ink-mode]").forEach(function (btn) {
        var active = btn.getAttribute("data-ink-mode") === next;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", String(active));
      });
    }

    function syncAllButtons() {
      if (!allBtns.length) return;
      var allInk = cards.every(function (c) {
        return c.getAttribute("data-ink-view") !== "text";
      });
      var allText = cards.every(function (c) {
        return c.getAttribute("data-ink-view") === "text";
      });
      allBtns.forEach(function (btn) {
        var m = btn.getAttribute("data-ink-all");
        var active = (m === "ink" && allInk) || (m === "text" && allText);
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", String(active));
      });
    }

    cards.forEach(function (card) {
      card.querySelectorAll("[data-ink-mode]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          setCardMode(card, btn.getAttribute("data-ink-mode"));
          syncAllButtons();
        });
      });
    });

    allBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var mode = btn.getAttribute("data-ink-all") === "text" ? "text" : "ink";
        cards.forEach(function (card) {
          setCardMode(card, mode);
        });
        syncAllButtons();
      });
    });

    syncAllButtons();
  }

  /* Field Journal Dual-Date Sort Toggle (D-10: Composed Date vs Source Era) */
  function initJournalSort() {
    var list = document.getElementById("journal-list");
    var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-journal-sort]"));
    if (!list || !buttons.length) return;
    var statusEl = document.getElementById("journal-sort-status");

    function applySort(mode) {
      var cards = Array.prototype.slice.call(list.querySelectorAll(".journal-entry-card"));
      cards.sort(function (a, b) {
        if (mode === "source") {
          var sa = a.getAttribute("data-source-date") || "";
          var sb = b.getAttribute("data-source-date") || "";
          if (sa !== sb) return sa < sb ? -1 : 1;
        } else {
          var ca = a.getAttribute("data-composed-date") || "";
          var cb = b.getAttribute("data-composed-date") || "";
          if (ca !== cb) return ca > cb ? -1 : 1;
        }
        var fa = parseInt(a.getAttribute("data-folio"), 10) || 0;
        var fb = parseInt(b.getAttribute("data-folio"), 10) || 0;
        return mode === "source" ? fa - fb : fb - fa;
      });
      cards.forEach(function (card) {
        list.appendChild(card);
      });
      buttons.forEach(function (btn) {
        var active = btn.getAttribute("data-journal-sort") === mode;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", String(active));
      });
      if (statusEl) {
        statusEl.textContent = mode === "source" ? "Oldest notebook era first" : "Newest composed first";
      }
    }

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        applySort(btn.getAttribute("data-journal-sort") || "composed");
      });
    });
  }

  /* Shared Library Media & Concept Filters (/egregore/library/) */
  function initLibraryFilter() {
    var root = document.querySelector("[data-library-filter]");
    var grid = document.getElementById("library-grid");
    if (!root || !grid) return;

    var cards = Array.prototype.slice.call(grid.querySelectorAll(".reading-card"));
    var mediaBtns = Array.prototype.slice.call(root.querySelectorAll("[data-lib-media]"));
    var conceptBtns = Array.prototype.slice.call(root.querySelectorAll("[data-lib-concept]"));
    var countEl = document.getElementById("library-match-count");
    var emptyEl = document.getElementById("library-empty-state");

    var activeMedia = "all";
    var activeConcept = "all";

    function updateFilter() {
      var visible = 0;
      cards.forEach(function (card) {
        var m = card.getAttribute("data-media") || "";
        var cs = (card.getAttribute("data-concepts") || "").split(",").filter(Boolean);
        var matchMedia = activeMedia === "all" || m === activeMedia;
        var matchConcept = activeConcept === "all" || cs.indexOf(activeConcept) !== -1;
        var show = matchMedia && matchConcept;
        card.hidden = !show;
        if (show) visible += 1;
      });
      if (countEl) {
        countEl.textContent = "Showing " + visible + " of " + cards.length + " works";
      }
      if (emptyEl) {
        emptyEl.hidden = visible > 0;
      }
    }

    mediaBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeMedia = btn.getAttribute("data-lib-media") || "all";
        mediaBtns.forEach(function (b) {
          var on = b === btn;
          b.classList.toggle("is-active", on);
          b.setAttribute("aria-pressed", String(on));
        });
        updateFilter();
      });
    });

    conceptBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeConcept = btn.getAttribute("data-lib-concept") || "all";
        conceptBtns.forEach(function (b) {
          var on = b === btn;
          b.classList.toggle("is-active", on);
          b.setAttribute("aria-pressed", String(on));
        });
        updateFilter();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initTheme();
    initGym();
    initLightbox();
    initCollageRail();
    initInkViewSwitchers();
    initJournalSort();
    initLibraryFilter();
  });
})();
