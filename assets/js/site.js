/* Neoxone — Minimal vanilla JS (theme toggle, Kettlegrok details & timer, plate lightbox) */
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

    // Make every exercise cue trigger keyboard-accessible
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

    // Expand / Collapse all coaching cues button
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

    // Active section highlight in sticky jump bar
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

    // Minimalist circuit work/rest timer (45s / 60s / 90s / 2m)
    var timerBar = document.getElementById("gym-timer");
    if (timerBar) {
      var display = timerBar.querySelector(".timer-display");
      var toggleBtn = timerBar.querySelector("[data-timer-toggle]");
      var resetBtn = timerBar.querySelector("[data-timer-reset]");
      var presetBtns = timerBar.querySelectorAll("[data-timer-preset]");

      var presetSeconds = 45;
      var remaining = presetSeconds;
      var intervalId = null;

      function fmt(sec) {
        var m = Math.floor(sec / 60);
        var s = sec % 60;
        return m + ":" + (s < 10 ? "0" + s : String(s));
      }

      function renderTimer() {
        display.textContent = fmt(remaining);
      }

      function stopTimer() {
        if (intervalId !== null) {
          clearInterval(intervalId);
          intervalId = null;
        }
        timerBar.classList.remove("is-running");
        toggleBtn.textContent = "Start";
      }

      presetBtns.forEach(function (btn) {
        btn.addEventListener("click", function () {
          stopTimer();
          timerBar.classList.remove("is-done");
          presetSeconds = parseInt(btn.getAttribute("data-timer-preset"), 10) || 45;
          remaining = presetSeconds;
          presetBtns.forEach(function (b) {
            b.classList.toggle("is-selected", b === btn);
          });
          renderTimer();
        });
      });

      toggleBtn.addEventListener("click", function () {
        if (intervalId !== null) {
          stopTimer();
          return;
        }
        if (remaining <= 0) {
          remaining = presetSeconds;
        }
        timerBar.classList.remove("is-done");
        timerBar.classList.add("is-running");
        toggleBtn.textContent = "Pause";
        intervalId = setInterval(function () {
          remaining -= 1;
          renderTimer();
          if (remaining <= 0) {
            stopTimer();
            timerBar.classList.add("is-done");
          }
        }, 1000);
      });

      resetBtn.addEventListener("click", function () {
        stopTimer();
        timerBar.classList.remove("is-done");
        remaining = presetSeconds;
        renderTimer();
      });

      renderTimer();
    }
  }

  /* Scanned Journal Plate Lightbox */
  function initLightbox() {
    var lightbox = document.getElementById("plate-lightbox");
    if (!lightbox) return;
    var stage = lightbox.querySelector(".lightbox-stage");
    var closeBtn = lightbox.querySelector(".lightbox-close");
    var lastFocus = null;

    function openLightbox(src, alt) {
      lastFocus = document.activeElement;
      if (stage) {
        stage.innerHTML = "";
        var img = document.createElement("img");
        img.src = src;
        img.alt = alt || "Scanned journal plate";
        stage.appendChild(img);
      }
      lightbox.classList.add("is-open");
      lightbox.setAttribute("aria-hidden", "false");
      if (closeBtn) closeBtn.focus();
    }

    function closeLightbox() {
      lightbox.classList.remove("is-open");
      lightbox.setAttribute("aria-hidden", "true");
      if (stage) stage.innerHTML = "";
      if (lastFocus && typeof lastFocus.focus === "function") {
        lastFocus.focus();
      }
    }

    document.querySelectorAll("[data-plate-zoom]").forEach(function (trigger) {
      trigger.addEventListener("click", function () {
        var img = trigger.querySelector("img");
        if (img) openLightbox(img.src, img.alt);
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

  document.addEventListener("DOMContentLoaded", function () {
    initTheme();
    initGym();
    initLightbox();
  });
})();
