/* ==========================================================================
   Neoxone — Kettlegrok Gym Tracker & Weekly Progression Ledger
   Zero-dependency vanilla JS progressive enhancement for /gym/.
   Preserves verbatim Kettlegrok v5 tables and window.toggleDetails().
   ========================================================================== */
(function () {
  "use strict";

  var STORAGE_KEY = "neoxone-gym-v1";
  var DEFAULT_BW = 85;
  var MAX_SESSIONS = 400;

  var BW_FACTORS = {
    howtek_1_5: 0.65, // Push-ups
    howtek_1_6: 0.25, // KB Plank Drag (weighted plank base)
    howtek_2_5: 0.85, // Jump Squats
    howtek_2_6: 0.50, // Mountain Climbers
    howtek_3_1: 0.60, // Chin-ups (inverted tabletop pull angle, feet on floor)
    howtek_3_5: 0.50, // Superman Holds
    howtek_3_6: 0.35, // Bicycle Crunches
    howtek_4_5: 0.85, // Burpees
    howtek_4_6: 0.50, // Plank with Shoulder Taps
    howtek_5_2: 0.75, // Pike Push-ups
    howtek_5_6: 0.35, // Leg Raises
    howtek_6_1: 0.60, // Pull-ups (inverted tabletop pull angle, feet on floor)
    howtek_6_5: 0.65, // Push-ups
    howtek_6_6: 0.45  // Stability Ball Hamstring Curls
  };

  var DAY_SHORT_NAMES = {
    D1: "Push",
    D2: "Legs",
    D3: "Pull",
    D4: "Full",
    D5: "Shoulders",
    D6: "Back/Chest"
  };

  /* ------------------------------------------------------------------------
     Utility helpers
     ------------------------------------------------------------------------ */

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function todayIso() {
    var d = new Date();
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
  }

  function parseLocalDate(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    if (!m) return new Date();
    return new Date(parseInt(m[1], 10), parseInt(m[2], 10) - 1, parseInt(m[3], 10));
  }

  function formatIsoFromDate(d) {
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
  }

  function formatShortDate(iso) {
    var d = parseLocalDate(iso);
    var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return months[d.getMonth()] + " " + d.getDate();
  }

  function daysAgoLabel(iso) {
    if (!iso) return "—";
    var then = parseLocalDate(iso);
    var now = parseLocalDate(todayIso());
    var diff = Math.round((now.getTime() - then.getTime()) / 86400000);
    if (diff <= 0) return "Today";
    if (diff === 1) return "Yesterday";
    if (diff < 14) return diff + "d ago";
    return formatShortDate(iso);
  }

  function getIsoWeekInfo(dateObj) {
    var d = new Date(Date.UTC(dateObj.getFullYear(), dateObj.getMonth(), dateObj.getDate()));
    var dayNum = d.getUTCDay() || 7;
    d.setUTCDate(d.getUTCDate() + 4 - dayNum);
    var yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
    var weekNo = Math.ceil(((d - yearStart) / 86400000 + 1) / 7);
    var monday = new Date(dateObj.getFullYear(), dateObj.getMonth(), dateObj.getDate());
    var localDay = monday.getDay() || 7;
    monday.setDate(monday.getDate() - (localDay - 1));
    return {
      key: d.getUTCFullYear() + "-W" + pad2(weekNo),
      shortLabel: "W" + pad2(weekNo),
      mondayIso: formatIsoFromDate(monday),
      mondayDate: monday
    };
  }

  function getIsoWeekKey(iso) {
    return getIsoWeekInfo(parseLocalDate(iso)).key;
  }

  function fmtNum(n, decimals) {
    if (typeof n !== "number" || !isFinite(n)) return "—";
    var d = typeof decimals === "number" ? decimals : 0;
    if (d === 0) return Math.round(n).toLocaleString("en-US");
    var s = n.toFixed(d);
    return s.replace(/\.0$/, "");
  }

  function fmtWeightBadge(isBodyweight, bells, weightKg) {
    var w = Number(weightKg) || 0;
    if (isBodyweight) {
      return w > 0 ? "BW+" + fmtNum(w, 1) + "kg" : "BW";
    }
    var b = bells === 2 ? 2 : 1;
    return b + "×" + fmtNum(w, 1) + "kg";
  }

  function fmtVolume(kg) {
    if (!kg || kg <= 0) return "0 kg";
    if (kg >= 10000) return (kg / 1000).toFixed(1).replace(/\.0$/, "") + " t";
    return Math.round(kg).toLocaleString("en-US") + " kg";
  }

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function clampNum(v, min, max, fallback) {
    var n = parseFloat(v);
    if (!isFinite(n)) return fallback;
    if (n < min) return min;
    if (n > max) return max;
    return n;
  }

  /* ------------------------------------------------------------------------
     Plan Parser (reads verbatim Kettlegrok tables from DOM)
     ------------------------------------------------------------------------ */

  function parsePlanFromDOM(gymRoot) {
    var plan = {
      simple: [],
      simpleById: {},
      exercises: [],
      exercisesById: {},
      sections: {}
    };

    function parseSimpleSection(sectionId, kind, title) {
      var sec = document.getElementById(sectionId);
      if (!sec) return;
      var table = sec.querySelector("table");
      if (!table) return;
      var items = [];
      var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
      for (var i = 0; i < rows.length; i++) {
        var row = rows[i];
        if (row.id) continue;
        var next = rows[i + 1];
        var id = next && next.id ? next.id : kind + "_" + (items.length + 1);
        var cells = row.querySelectorAll("td");
        var nameEl = cells[1] ? cells[1].querySelector("span[onclick]") || cells[1] : null;
        var item = {
          id: id,
          kind: kind,
          sectionId: sectionId,
          name: nameEl ? nameEl.textContent.trim() : id,
          target: cells[2] ? cells[2].textContent.trim() : "",
          row: row,
          detailRow: next && next.id === id ? next : null
        };
        items.push(item);
        plan.simple.push(item);
        plan.simpleById[id] = item;
      }
      plan.sections[sectionId] = {
        id: sectionId,
        kind: kind,
        title: title,
        sectionEl: sec,
        tableEl: table,
        items: items
      };
    }

    parseSimpleSection("warm-up-routine", "warmup", "Warm-up");
    parseSimpleSection("cool-down-routine", "cooldown", "Cool-down");

    var daySections = Array.prototype.slice.call(gymRoot.querySelectorAll('section.level2[id^="day-"]'));
    daySections.forEach(function (sec, idx) {
      var dayNum = idx + 1;
      var dayCode = "D" + dayNum;
      var h2 = sec.querySelector("h2");
      var table = sec.querySelector("table");
      if (!table) return;
      var items = [];
      var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));

      for (var i = 0; i < rows.length; i++) {
        var row = rows[i];
        if (row.id) continue;
        var detailRow = rows[i + 1] && rows[i + 1].id ? rows[i + 1] : null;
        var cells = row.querySelectorAll("td");
        if (cells.length < 6) continue;

        var id = detailRow ? detailRow.id : "howtek_" + dayNum + "_" + (items.length + 1);
        var nameEl = cells[1].querySelector("span[onclick]") || cells[1];
        var name = nameEl.textContent.trim();
        var weightText = cells[2].textContent.trim();
        var repsText = cells[3].textContent.trim();
        var tempoText = cells[4].textContent.trim();
        var setsText = cells[5].textContent.trim();
        var detailText = detailRow ? detailRow.textContent.trim() : "";

        // Weight parsing
        var isBodyweight = true;
        var planBells = 0;
        var planWeightKg = 0;
        var wm = /(\d+)\s*x\s*(\d+(?:\.\d+)?)\s*kg/i.exec(weightText);
        if (wm) {
          isBodyweight = false;
          planBells = parseInt(wm[1], 10) === 2 ? 2 : 1;
          planWeightKg = parseFloat(wm[2]) || 0;
        }

        // Reps vs Timed Hold parsing
        var mode = "reps";
        var perSide = false;
        var perSideUnit = "";
        var planMin = 10;
        var planMax = 10;
        var planMid = 10;

        if (repsText) {
          var sm = /per\s+(side|leg|arm)/i.exec(repsText);
          if (sm) {
            perSide = true;
            perSideUnit = sm[1].toLowerCase();
          }
          var rm = /(\d+)(?:\s*[-–]\s*(\d+))?/.exec(repsText);
          if (rm) {
            planMin = parseInt(rm[1], 10);
            planMax = rm[2] ? parseInt(rm[2], 10) : planMin;
            planMid = (planMin + planMax) / 2;
          }
        } else {
          mode = "sec";
          var tm = /Time:\s*(\d+)(?:\s*[-–]\s*(\d+))?\s*seconds?/i.exec(detailText);
          if (tm) {
            planMin = parseInt(tm[1], 10);
            planMax = tm[2] ? parseInt(tm[2], 10) : planMin;
            planMid = (planMin + planMax) / 2;
          } else {
            planMin = 30;
            planMax = 30;
            planMid = 30;
          }
        }

        var planSets = parseInt(setsText, 10) || 3;
        var bwFactor = BW_FACTORS[id] || (isBodyweight ? 0.65 : 0);

        var ex = {
          id: id,
          day: dayCode,
          dayNum: dayNum,
          sectionId: sec.id,
          name: name,
          weightText: weightText,
          repsText: repsText,
          tempoText: tempoText,
          isBodyweight: isBodyweight,
          bwFactor: bwFactor,
          planBells: planBells,
          planWeightKg: planWeightKg,
          mode: mode,
          perSide: perSide,
          perSideUnit: perSideUnit,
          planMin: planMin,
          planMax: planMax,
          planMid: planMid,
          defaultReps: Math.round(planMid),
          planSets: planSets,
          row: row,
          detailRow: detailRow
        };

        items.push(ex);
        plan.exercises.push(ex);
        plan.exercisesById[id] = ex;
      }

      plan.sections[sec.id] = {
        id: sec.id,
        kind: "day",
        day: dayCode,
        title: h2 ? h2.textContent.trim() : "Day " + dayNum,
        sectionEl: sec,
        tableEl: table,
        items: items
      };
    });

    return plan;
  }

  /* ------------------------------------------------------------------------
     Strength Formula Engine (Epley e1RM + Kettlegrok Strength Index — KSI)
     ------------------------------------------------------------------------ */

  function getSafeBw(bwKg) {
    var n = parseFloat(bwKg);
    return isFinite(n) && n >= 30 && n <= 250 ? n : DEFAULT_BW;
  }

  function effectiveLoadKg(ex, set, bwKg) {
    var bw = getSafeBw(bwKg);
    var w = Math.max(0, Number(set.weightKg) || 0);
    if (ex.isBodyweight) {
      return ex.bwFactor * bw + w;
    }
    var bells = set.bells === 2 ? 2 : 1;
    if (ex.bwFactor > 0) {
      // Weighted bodyweight stabilization moves (e.g., KB Plank Drag)
      return ex.bwFactor * bw + bells * w;
    }
    return bells * w;
  }

  function effectiveReps(ex, set) {
    var raw = Math.max(0, Number(set.reps) || 0);
    return ex.mode === "sec" ? raw / 3 : raw;
  }

  function calcSetE1rm(ex, set, bwKg) {
    var load = effectiveLoadKg(ex, set, bwKg);
    var r = Math.min(effectiveReps(ex, set), 30);
    if (load <= 0 || r <= 0) return 0;
    return load * (1 + r / 30);
  }

  function calcSetTonnage(ex, set, bwKg) {
    var load = effectiveLoadKg(ex, set, bwKg);
    var r = effectiveReps(ex, set);
    var sideMult = ex.perSide ? 2 : 1;
    return load * r * sideMult;
  }

  function calcExercisePlanBaseline(ex, bwKg) {
    var planSet = {
      reps: ex.planMid,
      weightKg: ex.planWeightKg,
      bells: ex.planBells
    };
    return {
      e1rm: calcSetE1rm(ex, planSet, bwKg),
      tonnage: calcSetTonnage(ex, planSet, bwKg) * ex.planSets
    };
  }

  function evaluateExerciseSets(ex, sets, bwKg) {
    var doneSets = sets.filter(function (s) {
      return s.done !== false;
    });
    if (!doneSets.length) {
      return {
        doneCount: 0,
        repsTotal: 0,
        secondsTotal: 0,
        peakE1rm: 0,
        tonnageKg: 0,
        score: null
      };
    }

    var peakE1rm = 0;
    var tonnageKg = 0;
    var repsTotal = 0;
    var secondsTotal = 0;
    var sideMult = ex.perSide ? 2 : 1;

    doneSets.forEach(function (s) {
      var e1 = calcSetE1rm(ex, s, bwKg);
      if (e1 > peakE1rm) peakE1rm = e1;
      tonnageKg += calcSetTonnage(ex, s, bwKg);
      if (ex.mode === "sec") {
        secondsTotal += Math.max(0, Number(s.reps) || 0);
      } else {
        repsTotal += Math.max(0, Number(s.reps) || 0) * sideMult;
      }
    });

    var base = calcExercisePlanBaseline(ex, bwKg);
    var e1Ratio = base.e1rm > 0 ? peakE1rm / base.e1rm : 1;
    var volRatio = base.tonnage > 0 ? tonnageKg / base.tonnage : 1;
    var score = 100 * (0.7 * e1Ratio + 0.3 * volRatio);

    return {
      doneCount: doneSets.length,
      repsTotal: repsTotal,
      secondsTotal: secondsTotal,
      peakE1rm: Math.round(peakE1rm * 10) / 10,
      tonnageKg: Math.round(tonnageKg),
      score: Math.round(score * 10) / 10
    };
  }

  /* ------------------------------------------------------------------------
     State Persistence & Initialization
     ------------------------------------------------------------------------ */

  function createEmptyState() {
    return {
      version: 1,
      prefs: {
        ledgerOpen: false,
        chartMetric: "ksi",
        chartExercise: "all",
        chartRange: "12w",
        ledgerTab: "prs",
        bodyweightKg: DEFAULT_BW
      },
      active: {
        startedAt: "",
        bodyweightKg: DEFAULT_BW,
        simple: {},
        exercises: {}
      },
      defaults: {},
      weighIns: [],
      sessions: []
    };
  }

  function loadState() {
    var base = createEmptyState();
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return base;
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return base;
      return normalizeState(parsed);
    } catch (e) {
      return base;
    }
  }

  function normalizeState(raw) {
    var st = createEmptyState();
    if (raw.prefs && typeof raw.prefs === "object") {
      st.prefs.ledgerOpen = !!raw.prefs.ledgerOpen;
      if (["ksi", "volume", "bodyweight", "exercise"].indexOf(raw.prefs.chartMetric) !== -1) {
        st.prefs.chartMetric = raw.prefs.chartMetric;
      }
      if (typeof raw.prefs.chartExercise === "string") {
        st.prefs.chartExercise = raw.prefs.chartExercise;
      }
      if (["8w", "12w", "16w", "all"].indexOf(raw.prefs.chartRange) !== -1) {
        st.prefs.chartRange = raw.prefs.chartRange;
      }
      if (["prs", "history"].indexOf(raw.prefs.ledgerTab) !== -1) {
        st.prefs.ledgerTab = raw.prefs.ledgerTab;
      }
      st.prefs.bodyweightKg = clampNum(raw.prefs.bodyweightKg, 30, 250, DEFAULT_BW);
    }
    if (raw.active && typeof raw.active === "object") {
      st.active.startedAt = typeof raw.active.startedAt === "string" ? raw.active.startedAt : "";
      st.active.bodyweightKg = clampNum(raw.active.bodyweightKg, 30, 250, st.prefs.bodyweightKg);
      if (raw.active.simple && typeof raw.active.simple === "object") {
        st.active.simple = raw.active.simple;
      }
      if (raw.active.exercises && typeof raw.active.exercises === "object") {
        st.active.exercises = raw.active.exercises;
      }
    } else {
      st.active.bodyweightKg = st.prefs.bodyweightKg;
    }
    if (raw.defaults && typeof raw.defaults === "object") {
      st.defaults = raw.defaults;
    }
    if (Array.isArray(raw.weighIns)) {
      st.weighIns = raw.weighIns
        .filter(function (w) {
          return w && typeof w.date === "string" && isFinite(Number(w.kg));
        })
        .map(function (w) {
          return {
            date: w.date.slice(0, 10),
            ts: w.ts || w.date + "T12:00:00.000Z",
            kg: Math.round(clampNum(w.kg, 30, 250, DEFAULT_BW) * 10) / 10
          };
        })
        .sort(function (a, b) {
          return a.date < b.date ? -1 : a.date > b.date ? 1 : 0;
        });
    }
    if (Array.isArray(raw.sessions)) {
      st.sessions = raw.sessions
        .filter(function (s) {
          return s && typeof s.date === "string" && typeof s.id === "string";
        })
        .slice(-MAX_SESSIONS)
        .sort(function (a, b) {
          var ta = a.ts || a.date;
          var tb = b.ts || b.date;
          return ta < tb ? -1 : ta > tb ? 1 : 0;
        });
    }
    return st;
  }

  function saveState(state) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (e) {}
  }

  function getStartingConfig(state, ex) {
    var def = state.defaults[ex.id];
    if (def && typeof def === "object") {
      return {
        reps: clampNum(def.reps, 1, 300, ex.defaultReps),
        weightKg: clampNum(def.weightKg, 0, 200, ex.planWeightKg),
        bells: ex.isBodyweight ? 0 : def.bells === 2 ? 2 : 1,
        setCount: Math.round(clampNum(def.setCount, 1, 8, ex.planSets))
      };
    }
    return {
      reps: ex.defaultReps,
      weightKg: ex.planWeightKg,
      bells: ex.planBells,
      setCount: ex.planSets
    };
  }

  function ensureExerciseState(state, ex) {
    var entry = state.active.exercises[ex.id];
    var cfg = getStartingConfig(state, ex);
    if (!entry || !Array.isArray(entry.sets) || entry.sets.length === 0) {
      var sets = [];
      for (var i = 0; i < cfg.setCount; i++) {
        sets.push({
          done: false,
          reps: cfg.reps,
          weightKg: cfg.weightKg,
          bells: cfg.bells
        });
      }
      entry = { perSetOpen: false, sets: sets };
      state.active.exercises[ex.id] = entry;
    } else {
      for (var j = 0; j < entry.sets.length; j++) {
        var s = entry.sets[j];
        if (!s || typeof s !== "object") {
          entry.sets[j] = {
            done: false,
            reps: cfg.reps,
            weightKg: cfg.weightKg,
            bells: cfg.bells
          };
        } else {
          s.done = !!s.done;
          s.reps = clampNum(s.reps, 1, 300, cfg.reps);
          s.weightKg = clampNum(s.weightKg, 0, 200, cfg.weightKg);
          s.bells = ex.isBodyweight ? 0 : s.bells === 2 ? 2 : 1;
        }
      }
    }
    return entry;
  }

  function setsDiverge(sets) {
    if (sets.length <= 1) return false;
    var first = sets[0];
    for (var i = 1; i < sets.length; i++) {
      if (
        sets[i].reps !== first.reps ||
        sets[i].weightKg !== first.weightKg ||
        sets[i].bells !== first.bells
      ) {
        return true;
      }
    }
    return false;
  }

  function formatSplitSummary(ex, sets) {
    var repList = sets.map(function (s) {
      return ex.mode === "sec" ? s.reps + "s" : String(s.reps);
    });
    var wList = sets.map(function (s) {
      return fmtWeightBadge(ex.isBodyweight, s.bells, s.weightKg);
    });
    var sameW = wList.every(function (w) {
      return w === wList[0];
    });
    if (sameW) return repList.join("/");
    return sets
      .map(function (s) {
        return s.reps + "@" + fmtWeightBadge(ex.isBodyweight, s.bells, s.weightKg);
      })
      .join(" · ");
  }

  /* ------------------------------------------------------------------------
     Active Session & Historical Analytics
     ------------------------------------------------------------------------ */

  function computeActiveSummary(plan, state) {
    var bwKg = getSafeBw(state.active.bodyweightKg);
    var warmupDone = 0;
    var warmupTotal = 0;
    var cooldownDone = 0;
    var cooldownTotal = 0;

    plan.simple.forEach(function (item) {
      var ticked = !!state.active.simple[item.id];
      if (item.kind === "warmup") {
        warmupTotal += 1;
        if (ticked) warmupDone += 1;
      } else {
        cooldownTotal += 1;
        if (ticked) cooldownDone += 1;
      }
    });

    var totalSets = 0;
    var targetSetsInActiveDays = 0;
    var totalReps = 0;
    var totalSeconds = 0;
    var tonnageKg = 0;
    var scores = [];
    var activeDaysMap = {};
    var doneExercises = {};

    plan.exercises.forEach(function (ex) {
      var entry = ensureExerciseState(state, ex);
      var ev = evaluateExerciseSets(ex, entry.sets, bwKg);
      if (ev.doneCount > 0) {
        activeDaysMap[ex.day] = true;
        totalSets += ev.doneCount;
        totalReps += ev.repsTotal;
        totalSeconds += ev.secondsTotal;
        tonnageKg += ev.tonnageKg;
        if (ev.score !== null) scores.push(ev.score);
        doneExercises[ex.id] = {
          name: ex.name,
          day: ex.day,
          mode: ex.mode,
          perSide: ex.perSide,
          isBodyweight: ex.isBodyweight,
          sets: entry.sets
            .filter(function (s) {
              return s.done;
            })
            .map(function (s) {
              return { reps: s.reps, weightKg: s.weightKg, bells: s.bells };
            }),
          peakE1rm: ev.peakE1rm,
          tonnageKg: ev.tonnageKg,
          score: ev.score
        };
      }
    });

    var activeDays = Object.keys(activeDaysMap).sort();
    plan.exercises.forEach(function (ex) {
      if (activeDaysMap[ex.day]) {
        targetSetsInActiveDays += ensureExerciseState(state, ex).sets.length;
      }
    });

    var ksi = null;
    if (scores.length) {
      var sum = scores.reduce(function (a, b) {
        return a + b;
      }, 0);
      ksi = Math.round((sum / scores.length) * 10) / 10;
    }

    return {
      bwKg: bwKg,
      warmupDone: warmupDone,
      warmupTotal: warmupTotal,
      cooldownDone: cooldownDone,
      cooldownTotal: cooldownTotal,
      totalSets: totalSets,
      targetSets: targetSetsInActiveDays,
      totalReps: totalReps,
      totalSeconds: totalSeconds,
      tonnageKg: Math.round(tonnageKg),
      ksi: ksi,
      activeDays: activeDays,
      hasAnyTick: totalSets > 0 || warmupDone > 0 || cooldownDone > 0,
      exercises: doneExercises
    };
  }

  function computeHistoryStats(plan, state) {
    var sessions = state.sessions;
    var weighIns = state.weighIns;
    var prs = {};
    var lastByExercise = {};
    var dayStats = {};
    ["D1", "D2", "D3", "D4", "D5", "D6"].forEach(function (d) {
      dayStats[d] = { code: d, count: 0, lastDate: "", ksiSum: 0, ksiCount: 0 };
    });

    var lifetimeTonnage = 0;
    var lifetimeReps = 0;
    var lifetimeSets = 0;

    sessions.forEach(function (sess) {
      lifetimeTonnage += Number(sess.tonnageKg) || 0;
      lifetimeReps += Number(sess.totalReps) || 0;
      lifetimeSets += Number(sess.totalSets) || 0;

      if (Array.isArray(sess.days)) {
        sess.days.forEach(function (d) {
          if (dayStats[d]) {
            dayStats[d].count += 1;
            if (!dayStats[d].lastDate || sess.date > dayStats[d].lastDate) {
              dayStats[d].lastDate = sess.date;
            }
            if (typeof sess.ksi === "number" && isFinite(sess.ksi)) {
              dayStats[d].ksiSum += sess.ksi;
              dayStats[d].ksiCount += 1;
            }
          }
        });
      }

      if (sess.exercises && typeof sess.exercises === "object") {
        Object.keys(sess.exercises).forEach(function (exId) {
          var rec = sess.exercises[exId];
          var exMeta = plan.exercisesById[exId];
          if (!rec || !Array.isArray(rec.sets) || !rec.sets.length) return;

          lastByExercise[exId] = {
            date: sess.date,
            sets: rec.sets,
            score: rec.score,
            peakE1rm: rec.peakE1rm
          };

          var bestWeightLoad = 0;
          var bestWeightLabel = "";
          var bestReps = 0;
          rec.sets.forEach(function (s) {
            var load = rec.isBodyweight ? Number(s.weightKg) || 0 : (s.bells === 2 ? 2 : 1) * (Number(s.weightKg) || 0);
            if (load >= bestWeightLoad) {
              bestWeightLoad = load;
              bestWeightLabel = fmtWeightBadge(rec.isBodyweight, s.bells, s.weightKg);
            }
            if ((Number(s.reps) || 0) > bestReps) {
              bestReps = Number(s.reps) || 0;
            }
          });

          if (!prs[exId]) {
            prs[exId] = {
              id: exId,
              name: exMeta ? exMeta.name : rec.name || exId,
              day: exMeta ? exMeta.day : rec.day || "",
              mode: exMeta ? exMeta.mode : rec.mode || "reps",
              perSide: exMeta ? exMeta.perSide : !!rec.perSide,
              isBodyweight: exMeta ? exMeta.isBodyweight : !!rec.isBodyweight,
              bestWeightLoad: bestWeightLoad,
              bestWeightLabel: bestWeightLabel,
              bestReps: bestReps,
              bestE1rm: Number(rec.peakE1rm) || 0,
              bestScore: Number(rec.score) || 0,
              bestTonnage: Number(rec.tonnageKg) || 0,
              sessionsCount: 1,
              lastDate: sess.date
            };
          } else {
            var p = prs[exId];
            p.sessionsCount += 1;
            if (sess.date >= p.lastDate) p.lastDate = sess.date;
            if (bestWeightLoad > p.bestWeightLoad) {
              p.bestWeightLoad = bestWeightLoad;
              p.bestWeightLabel = bestWeightLabel;
            }
            if (bestReps > p.bestReps) p.bestReps = bestReps;
            if ((Number(rec.peakE1rm) || 0) > p.bestE1rm) p.bestE1rm = Number(rec.peakE1rm) || 0;
            if ((Number(rec.score) || 0) > p.bestScore) p.bestScore = Number(rec.score) || 0;
            if ((Number(rec.tonnageKg) || 0) > p.bestTonnage) p.bestTonnage = Number(rec.tonnageKg) || 0;
          }
        });
      }
    });

    // Weekly buckets
    var weekMap = {};
    var currentWeekInfo = getIsoWeekInfo(parseLocalDate(todayIso()));

    function ensureWeek(dateIso) {
      var info = getIsoWeekInfo(parseLocalDate(dateIso));
      if (!weekMap[info.key]) {
        weekMap[info.key] = {
          key: info.key,
          shortLabel: info.shortLabel,
          dateLabel: formatShortDate(info.mondayIso),
          mondayIso: info.mondayIso,
          sessions: 0,
          totalSets: 0,
          totalReps: 0,
          tonnageKg: 0,
          ksiValues: [],
          bwValues: [],
          exercises: {}
        };
      }
      return weekMap[info.key];
    }

    sessions.forEach(function (sess) {
      var w = ensureWeek(sess.date);
      w.sessions += 1;
      w.totalSets += Number(sess.totalSets) || 0;
      w.totalReps += Number(sess.totalReps) || 0;
      w.tonnageKg += Number(sess.tonnageKg) || 0;
      if (typeof sess.ksi === "number" && isFinite(sess.ksi)) {
        w.ksiValues.push(sess.ksi);
      }
      if (typeof sess.bodyweightKg === "number" && isFinite(sess.bodyweightKg)) {
        w.bwValues.push(sess.bodyweightKg);
      }
      if (sess.exercises && typeof sess.exercises === "object") {
        Object.keys(sess.exercises).forEach(function (exId) {
          var rec = sess.exercises[exId];
          if (!rec || !rec.peakE1rm) return;
          var prev = w.exercises[exId];
          if (!prev || rec.peakE1rm > prev.peakE1rm) {
            var topSet = rec.sets && rec.sets.length ? rec.sets[0] : null;
            w.exercises[exId] = {
              peakE1rm: rec.peakE1rm,
              score: rec.score,
              tonnageKg: rec.tonnageKg,
              label: topSet
                ? fmtWeightBadge(rec.isBodyweight, topSet.bells, topSet.weightKg) +
                  " × " +
                  rec.sets
                    .map(function (s) {
                      return rec.mode === "sec" ? s.reps + "s" : s.reps;
                    })
                    .join("/")
                : ""
            };
          }
        });
      }
    });

    weighIns.forEach(function (wi) {
      var w = ensureWeek(wi.date);
      w.bwValues.push(wi.kg);
    });

    // Build contiguous weekly timeline from earliest data week to current week
    var existingKeys = Object.keys(weekMap).sort();
    var weeks = [];
    if (existingKeys.length > 0) {
      var startMonday = parseLocalDate(weekMap[existingKeys[0]].mondayIso);
      var endMonday = parseLocalDate(currentWeekInfo.mondayIso);
      if (weekMap[existingKeys[existingKeys.length - 1]].mondayIso > currentWeekInfo.mondayIso) {
        endMonday = parseLocalDate(weekMap[existingKeys[existingKeys.length - 1]].mondayIso);
      }
      var cursor = new Date(startMonday.getTime());
      var guard = 0;
      while (cursor.getTime() <= endMonday.getTime() && guard < 156) {
        guard += 1;
        var info = getIsoWeekInfo(cursor);
        var b = weekMap[info.key] || {
          key: info.key,
          shortLabel: info.shortLabel,
          dateLabel: formatShortDate(info.mondayIso),
          mondayIso: info.mondayIso,
          sessions: 0,
          totalSets: 0,
          totalReps: 0,
          tonnageKg: 0,
          ksiValues: [],
          bwValues: [],
          exercises: {}
        };
        var avgKsi = b.ksiValues.length
          ? Math.round(
              (b.ksiValues.reduce(function (x, y) {
                return x + y;
              }, 0) /
                b.ksiValues.length) *
                10
            ) / 10
          : null;
        var avgBw = b.bwValues.length
          ? Math.round(
              (b.bwValues.reduce(function (x, y) {
                return x + y;
              }, 0) /
                b.bwValues.length) *
                10
            ) / 10
          : null;
        weeks.push({
          key: b.key,
          shortLabel: b.shortLabel,
          dateLabel: b.dateLabel,
          mondayIso: b.mondayIso,
          sessions: b.sessions,
          totalSets: b.totalSets,
          totalReps: b.totalReps,
          tonnageKg: Math.round(b.tonnageKg),
          avgKsi: avgKsi,
          avgBw: avgBw,
          exercises: b.exercises
        });
        cursor.setDate(cursor.getDate() + 7);
      }
    }

    // Current week sessions & consecutive active-week streak
    var thisWeekObj = weeks.length ? weeks[weeks.length - 1] : null;
    var sessionsThisWeek =
      thisWeekObj && thisWeekObj.key === currentWeekInfo.key ? thisWeekObj.sessions : 0;

    var weekStreak = 0;
    for (var wi = weeks.length - 1; wi >= 0; wi--) {
      if (weeks[wi].sessions > 0) {
        weekStreak += 1;
      } else if (wi === weeks.length - 1 && weeks[wi].key === currentWeekInfo.key) {
        // Don't break streak if current week hasn't finished yet
        continue;
      } else {
        break;
      }
    }

    // KSI trend delta (latest active week vs first active week)
    var ksiWeeks = weeks.filter(function (w) {
      return w.avgKsi !== null;
    });
    var latestKsi = ksiWeeks.length ? ksiWeeks[ksiWeeks.length - 1].avgKsi : null;
    var firstKsi = ksiWeeks.length > 1 ? ksiWeeks[0].avgKsi : null;
    var ksiDelta =
      latestKsi !== null && firstKsi !== null ? Math.round((latestKsi - firstKsi) * 10) / 10 : null;
    var firstKsiLabel = ksiWeeks.length > 1 ? ksiWeeks[0].shortLabel : "";

    // Bodyweight trend
    var latestBw = weighIns.length ? weighIns[weighIns.length - 1].kg : null;
    var firstBw = weighIns.length > 1 ? weighIns[0].kg : null;
    var bwDelta =
      latestBw !== null && firstBw !== null ? Math.round((latestBw - firstBw) * 10) / 10 : null;

    // Suggest next day in 6-day cycle
    var lastSess = sessions.length ? sessions[sessions.length - 1] : null;
    var nextDayCode = "D1";
    if (lastSess && Array.isArray(lastSess.days) && lastSess.days.length) {
      var lastD = lastSess.days[lastSess.days.length - 1];
      var lastNum = parseInt(lastD.replace("D", ""), 10);
      if (lastNum >= 1 && lastNum <= 6) {
        nextDayCode = "D" + ((lastNum % 6) + 1);
      }
    }

    return {
      totalSessions: sessions.length,
      sessionsThisWeek: sessionsThisWeek,
      weekStreak: weekStreak,
      lifetimeTonnage: Math.round(lifetimeTonnage),
      lifetimeReps: lifetimeReps,
      lifetimeSets: lifetimeSets,
      latestKsi: latestKsi,
      ksiDelta: ksiDelta,
      firstKsiLabel: firstKsiLabel,
      latestBw: latestBw,
      bwDelta: bwDelta,
      nextDayCode: nextDayCode,
      dayStats: dayStats,
      prs: prs,
      lastByExercise: lastByExercise,
      weeks: weeks
    };
  }

  /* ------------------------------------------------------------------------
     Pure Vanilla SVG Weekly Progression Chart
     ------------------------------------------------------------------------ */

  function buildChartSvg(plan, state, history, selectedIdx) {
    var metric = state.prefs.chartMetric || "ksi";
    var range = state.prefs.chartRange || "12w";
    var allWeeks = history.weeks || [];

    var sliceCount = range === "8w" ? 8 : range === "12w" ? 12 : range === "16w" ? 16 : allWeeks.length;
    var weeks = sliceCount > 0 && allWeeks.length > sliceCount ? allWeeks.slice(-sliceCount) : allWeeks.slice();

    // Ensure exercise selector has a sensible choice when in "exercise" mode
    var exId = state.prefs.chartExercise;
    if (metric === "exercise") {
      if (!exId || exId === "all" || !plan.exercisesById[exId]) {
        var prKeys = Object.keys(history.prs);
        exId = prKeys.length ? prKeys[0] : plan.exercises.length ? plan.exercises[0].id : "";
      }
    }
    var selectedEx = exId ? plan.exercisesById[exId] : null;

    // Extract series points
    var points = weeks.map(function (w, idx) {
      var val = null;
      var sub = "";
      if (metric === "ksi") {
        val = w.avgKsi;
        sub = w.sessions + " sess · " + fmtVolume(w.tonnageKg);
      } else if (metric === "volume") {
        val = w.tonnageKg;
        sub = w.sessions + " sess · " + w.totalSets + " sets";
      } else if (metric === "bodyweight") {
        val = w.avgBw;
        sub = w.sessions > 0 ? w.sessions + " workouts" : "weigh-in only";
      } else if (metric === "exercise" && selectedEx) {
        var rec = w.exercises[selectedEx.id];
        val = rec ? rec.peakE1rm : null;
        sub = rec ? rec.label + (rec.score ? " · KSI " + fmtNum(rec.score, 1) : "") : "not logged";
      }
      return {
        idx: idx,
        week: w,
        val: val,
        sub: sub
      };
    });

    var validPoints = points.filter(function (p) {
      return p.val !== null && isFinite(p.val) && (metric !== "volume" || p.val > 0);
    });

    if (!validPoints.length) {
      var emptyMsg =
        metric === "bodyweight"
          ? "Save a bodyweight check-in above (or log a workout) to plot your weekly weight curve."
          : metric === "exercise" && selectedEx
          ? "Log at least one session with " + selectedEx.name + " to chart its estimated 1RM progression."
          : "Tick off sets below and click Log Session to start plotting your weekly Kettlegrok progression.";
      return {
        html:
          '<div class="ledger-chart-empty">' +
          '<p class="ledger-chart-empty-title">No weekly data recorded yet</p>' +
          '<p class="ledger-chart-empty-sub">' +
          escHtml(emptyMsg) +
          "</p></div>",
        points: points,
        activeIdx: -1,
        exId: exId
      };
    }

    var W = 680;
    var H = 212;
    var padL = 50;
    var padR = 20;
    var padT = 18;
    var padB = 34;
    var plotW = W - padL - padR;
    var plotH = H - padT - padB;
    var edgePad = metric === "volume" ? Math.min(28, plotW / Math.max(2, points.length * 2)) : 10;

    // Y bounds & reference line
    var vals = validPoints.map(function (p) {
      return p.val;
    });
    var minV = Math.min.apply(null, vals);
    var maxV = Math.max.apply(null, vals);
    var refLineVal = null;
    var refLineLabel = "";

    if (metric === "ksi") {
      refLineVal = 100;
      refLineLabel = "100 plan";
      minV = Math.min(minV, 90);
      maxV = Math.max(maxV, 110);
      var kSpan = Math.max(16, maxV - minV);
      minV = Math.max(0, Math.floor((minV - kSpan * 0.14) / 5) * 5);
      maxV = Math.ceil((maxV + kSpan * 0.16) / 5) * 5;
    } else if (metric === "volume") {
      minV = 0;
      maxV = Math.max(1000, Math.ceil((maxV * 1.16) / 500) * 500);
    } else if (metric === "bodyweight") {
      var bSpan = Math.max(2, maxV - minV);
      minV = Math.floor((minV - bSpan * 0.28) * 2) / 2;
      maxV = Math.ceil((maxV + bSpan * 0.28) * 2) / 2;
    } else if (metric === "exercise" && selectedEx) {
      var base = calcExercisePlanBaseline(selectedEx, state.active.bodyweightKg);
      if (base.e1rm > 0) {
        refLineVal = Math.round(base.e1rm * 10) / 10;
        refLineLabel = "plan " + fmtNum(refLineVal, 1) + "kg";
        minV = Math.min(minV, refLineVal * 0.9);
        maxV = Math.max(maxV, refLineVal * 1.08);
      }
      var eSpan = Math.max(8, maxV - minV);
      minV = Math.max(0, Math.floor((minV - eSpan * 0.15) / 2) * 2);
      maxV = Math.ceil((maxV + eSpan * 0.16) / 2) * 2;
    }

    if (maxV <= minV) maxV = minV + 10;

    function xFor(i) {
      if (points.length <= 1) return padL + plotW / 2;
      var innerW = Math.max(10, plotW - edgePad * 2);
      return padL + edgePad + (i / (points.length - 1)) * innerW;
    }

    function yFor(v) {
      return padT + plotH - ((v - minV) / (maxV - minV)) * plotH;
    }

    // Resolve active inspected point
    var activeIdx =
      typeof selectedIdx === "number" && selectedIdx >= 0 && selectedIdx < points.length && points[selectedIdx].val !== null
        ? selectedIdx
        : validPoints[validPoints.length - 1].idx;

    var svgParts = [];
    svgParts.push(
      '<svg class="ledger-svg" viewBox="0 0 ' +
        W +
        " " +
        H +
        '" role="img" aria-label="Weekly ' +
        escHtml(metric) +
        ' progression chart">'
    );

    // Subtle area gradient using currentColor/accent
    svgParts.push(
      '<defs><linearGradient id="gymChartGrad" x1="0" y1="0" x2="0" y2="1">' +
        '<stop offset="0%" class="chart-grad-top" />' +
        '<stop offset="100%" class="chart-grad-bot" />' +
        "</linearGradient></defs>"
    );

    // Horizontal grid lines (4 ticks)
    for (var g = 0; g <= 3; g++) {
      var gv = minV + ((maxV - minV) * g) / 3;
      var gy = yFor(gv);
      var gLabel =
        metric === "volume"
          ? gv >= 1000
            ? (gv / 1000).toFixed(1).replace(/\.0$/, "") + "t"
            : String(Math.round(gv))
          : fmtNum(gv, metric === "bodyweight" ? 1 : 0);
      svgParts.push(
        '<line class="chart-grid-line" x1="' +
          padL +
          '" y1="' +
          gy.toFixed(1) +
          '" x2="' +
          (W - padR) +
          '" y2="' +
          gy.toFixed(1) +
          '" />'
      );
      svgParts.push(
        '<text class="chart-axis-text" x="' +
          (padL - 7) +
          '" y="' +
          (gy + 3.5).toFixed(1) +
          '" text-anchor="end">' +
          escHtml(gLabel) +
          "</text>"
      );
    }

    // Reference baseline line (KSI 100 or Exercise Plan e1RM)
    if (refLineVal !== null && refLineVal >= minV && refLineVal <= maxV) {
      var ry = yFor(refLineVal);
      svgParts.push(
        '<line class="chart-ref-line" x1="' +
          padL +
          '" y1="' +
          ry.toFixed(1) +
          '" x2="' +
          (W - padR) +
          '" y2="' +
          ry.toFixed(1) +
          '" />'
      );
      svgParts.push(
        '<text class="chart-ref-label" x="' +
          (W - padR) +
          '" y="' +
          (ry - 4).toFixed(1) +
          '" text-anchor="end">' +
          escHtml(refLineLabel) +
          "</text>"
      );
    }

    // X-axis week labels (thin out automatically if many weeks)
    var labelStep = points.length > 10 ? Math.ceil(points.length / 8) : 1;
    points.forEach(function (p, i) {
      if (i % labelStep !== 0 && i !== points.length - 1) return;
      var px = xFor(i);
      svgParts.push(
        '<text class="chart-axis-text" x="' +
          px.toFixed(1) +
          '" y="' +
          (H - 10) +
          '" text-anchor="middle">' +
          escHtml(p.week.shortLabel) +
          "</text>"
      );
    });

    if (metric === "volume") {
      // Archival Bar Chart
      var innerW = Math.max(10, plotW - edgePad * 2);
      var slotW = points.length > 1 ? innerW / (points.length - 1) : 54;
      var barW = Math.max(4, Math.min(34, slotW * 0.62));
      points.forEach(function (p, i) {
        var cx = xFor(i);
        var v = p.val || 0;
        var yTop = yFor(v);
        var h = Math.max(v > 0 ? 3 : 0, padT + plotH - yTop);
        var isSel = i === activeIdx;
        svgParts.push(
          '<rect class="chart-bar' +
            (isSel ? " is-selected" : "") +
            '" data-chart-idx="' +
            i +
            '" x="' +
            (cx - barW / 2).toFixed(1) +
            '" y="' +
            (padT + plotH - h).toFixed(1) +
            '" width="' +
            barW.toFixed(1) +
            '" height="' +
            h.toFixed(1) +
            '" rx="2" tabindex="0" role="button" aria-label="' +
            escHtml(p.week.shortLabel + " (" + p.week.dateLabel + "): " + fmtVolume(v)) +
            '" />'
        );
      });
    } else {
      // Line + Area Chart (skip nulls by connecting observed points with dashed bridges across gaps)
      var lineColorClass = metric === "bodyweight" ? "is-gold" : "is-accent";

      // Area under observed curve
      if (validPoints.length >= 2) {
        var areaCoords = [];
        validPoints.forEach(function (vp, k) {
          var vx = xFor(vp.idx);
          var vy = yFor(vp.val);
          areaCoords.push((k === 0 ? "M" : "L") + vx.toFixed(1) + "," + vy.toFixed(1));
        });
        var lastVx = xFor(validPoints[validPoints.length - 1].idx);
        var firstVx = xFor(validPoints[0].idx);
        var baseY = padT + plotH;
        areaCoords.push("L" + lastVx.toFixed(1) + "," + baseY.toFixed(1));
        areaCoords.push("L" + firstVx.toFixed(1) + "," + baseY.toFixed(1) + "Z");
        svgParts.push('<path class="chart-area ' + lineColorClass + '" d="' + areaCoords.join(" ") + '" />');
      }

      // Line segments (solid when adjacent, dashed across skipped weeks)
      for (var k = 1; k < validPoints.length; k++) {
        var a = validPoints[k - 1];
        var b = validPoints[k];
        var isGap = b.idx - a.idx > 1;
        svgParts.push(
          '<line class="chart-line ' +
            lineColorClass +
            (isGap ? " is-gap" : "") +
            '" x1="' +
            xFor(a.idx).toFixed(1) +
            '" y1="' +
            yFor(a.val).toFixed(1) +
            '" x2="' +
            xFor(b.idx).toFixed(1) +
            '" y2="' +
            yFor(b.val).toFixed(1) +
            '" />'
        );
      }

      // Interactive nodes
      validPoints.forEach(function (vp) {
        var cx = xFor(vp.idx);
        var cy = yFor(vp.val);
        var isSel = vp.idx === activeIdx;
        var unit = metric === "ksi" ? " KSI" : " kg";
        svgParts.push(
          '<g class="chart-node ' +
            lineColorClass +
            (isSel ? " is-selected" : "") +
            '" data-chart-idx="' +
            vp.idx +
            '" tabindex="0" role="button" aria-label="' +
            escHtml(vp.week.shortLabel + " (" + vp.week.dateLabel + "): " + fmtNum(vp.val, 1) + unit) +
            '">' +
            '<circle class="chart-hit" cx="' +
            cx.toFixed(1) +
            '" cy="' +
            cy.toFixed(1) +
            '" r="13" />' +
            '<circle class="chart-dot" cx="' +
            cx.toFixed(1) +
            '" cy="' +
            cy.toFixed(1) +
            '" r="' +
            (isSel ? "5.2" : "3.8") +
            '" />' +
            "</g>"
        );
      });
    }

    svgParts.push("</svg>");

    return {
      html: svgParts.join(""),
      points: points,
      activeIdx: activeIdx,
      exId: exId
    };
  }

  /* ------------------------------------------------------------------------
     Session Recalculation, Raw JSON Schema Validator & Cross-Device Merge
     ------------------------------------------------------------------------ */

  function isValidIsoDate(str) {
    if (typeof str !== "string") return false;
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(str);
    if (!m) return false;
    var y = parseInt(m[1], 10);
    var mo = parseInt(m[2], 10);
    var d = parseInt(m[3], 10);
    if (y < 2000 || y > 2100 || mo < 1 || mo > 12 || d < 1 || d > 31) return false;
    var dt = new Date(y, mo - 1, d);
    return dt.getFullYear() === y && dt.getMonth() === mo - 1 && dt.getDate() === d;
  }

  function cloneJson(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function recalculateSession(sess, plan) {
    var clean = cloneJson(sess || {});
    var dateStr = isValidIsoDate(clean.date) ? clean.date : todayIso();
    var bwKg = getSafeBw(clean.bodyweightKg);
    clean.date = dateStr;
    clean.week = getIsoWeekKey(dateStr);
    clean.bodyweightKg = Math.round(bwKg * 10) / 10;
    clean.warmupDone = Math.round(clampNum(clean.warmupDone, 0, 12, 0));
    clean.warmupTotal = Math.round(clampNum(clean.warmupTotal, 0, 12, 6));
    clean.cooldownDone = Math.round(clampNum(clean.cooldownDone, 0, 12, 0));
    clean.cooldownTotal = Math.round(clampNum(clean.cooldownTotal, 0, 12, 6));

    var rawEx = clean.exercises && typeof clean.exercises === "object" ? clean.exercises : {};
    var nextEx = {};
    var daysMap = {};
    var totalSets = 0;
    var totalReps = 0;
    var totalSeconds = 0;
    var tonnageKg = 0;
    var scores = [];

    Object.keys(rawEx).forEach(function (exId) {
      var rec = rawEx[exId];
      if (!rec || !Array.isArray(rec.sets) || rec.sets.length === 0) return;
      var exMeta = plan.exercisesById[exId];
      var isBw = exMeta ? exMeta.isBodyweight : !!rec.isBodyweight;
      var mode = exMeta ? exMeta.mode : rec.mode === "sec" ? "sec" : "reps";
      var perSide = exMeta ? exMeta.perSide : !!rec.perSide;
      var dayCode = exMeta ? exMeta.day : rec.day || "";
      var sets = rec.sets.map(function (s) {
        return {
          reps: Math.round(clampNum(s && s.reps, 1, 300, exMeta ? exMeta.defaultReps : 10)),
          weightKg: Math.round(clampNum(s && s.weightKg, 0, 200, exMeta ? exMeta.planWeightKg : 0) * 10) / 10,
          bells: isBw ? 0 : s && s.bells === 2 ? 2 : 1
        };
      });

      var ev;
      if (exMeta) {
        ev = evaluateExerciseSets(exMeta, sets, bwKg);
      } else {
        // Fallback metric calculation for unknown/custom exercise IDs
        var sideMult = perSide ? 2 : 1;
        var fReps = 0;
        var fSec = 0;
        var fTon = 0;
        var fPeak = 0;
        sets.forEach(function (s) {
          var l = isBw ? 0.65 * bwKg + s.weightKg : (s.bells === 2 ? 2 : 1) * s.weightKg;
          var r = mode === "sec" ? s.reps / 3 : s.reps;
          var e1 = l * (1 + Math.min(r, 30) / 30);
          if (e1 > fPeak) fPeak = e1;
          fTon += l * r * sideMult;
          if (mode === "sec") fSec += s.reps;
          else fReps += s.reps * sideMult;
        });
        ev = {
          doneCount: sets.length,
          repsTotal: fReps,
          secondsTotal: fSec,
          peakE1rm: Math.round(fPeak * 10) / 10,
          tonnageKg: Math.round(fTon),
          score: typeof rec.score === "number" && isFinite(rec.score) ? rec.score : null
        };
      }

      if (dayCode) daysMap[dayCode] = true;
      totalSets += ev.doneCount;
      totalReps += ev.repsTotal;
      totalSeconds += ev.secondsTotal;
      tonnageKg += ev.tonnageKg;
      if (ev.score !== null) scores.push(ev.score);

      nextEx[exId] = {
        name: exMeta ? exMeta.name : rec.name || exId,
        day: dayCode,
        mode: mode,
        perSide: perSide,
        isBodyweight: isBw,
        sets: sets,
        peakE1rm: ev.peakE1rm,
        tonnageKg: ev.tonnageKg,
        score: ev.score
      };
    });

    clean.exercises = nextEx;
    clean.days = Object.keys(daysMap).sort();
    clean.totalSets = totalSets;
    clean.totalReps = totalReps;
    clean.totalSeconds = totalSeconds;
    clean.tonnageKg = Math.round(tonnageKg);
    clean.ksi = scores.length
      ? Math.round(
          (scores.reduce(function (a, b) {
            return a + b;
          }, 0) /
            scores.length) *
            10
        ) / 10
      : null;

    if (!clean.ts || typeof clean.ts !== "string") {
      clean.ts = dateStr + "T12:00:00.000Z";
    } else if (clean.ts.slice(0, 10) !== dateStr) {
      clean.ts = dateStr + clean.ts.slice(10);
    }

    return clean;
  }

  function validateRawLedgerText(rawText, plan, currentState, recalcMetrics) {
    var errors = [];
    var warnings = [];
    var text = String(rawText == null ? "" : rawText).trim();

    if (!text) {
      return { ok: false, errors: ["Input is empty. Paste or edit valid Kettlegrok ledger JSON."], warnings: [] };
    }

    var parsed;
    try {
      parsed = JSON.parse(text);
    } catch (err) {
      var msg = err && err.message ? err.message : "Invalid JSON syntax";
      var posMatch = /position\s+(\d+)/i.exec(msg);
      if (posMatch) {
        var pos = parseInt(posMatch[1], 10);
        var before = text.slice(0, pos);
        var line = before.split("\n").length;
        var col = pos - before.lastIndexOf("\n");
        msg += " (line " + line + ", col " + col + ")";
      }
      return { ok: false, errors: ["JSON syntax error: " + msg], warnings: [] };
    }

    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return { ok: false, errors: ["Root value must be a JSON object."], warnings: [] };
    }

    if (parsed.version !== undefined && parsed.version !== 1) {
      errors.push("version: expected 1 (got " + JSON.stringify(parsed.version) + ").");
    }

    if (parsed.sessions === undefined && parsed.weighIns === undefined && parsed.active === undefined) {
      errors.push("Payload must include at least one of: sessions, weighIns, or active.");
    }

    // Validate prefs
    if (parsed.prefs !== undefined) {
      if (!parsed.prefs || typeof parsed.prefs !== "object" || Array.isArray(parsed.prefs)) {
        errors.push("prefs: must be an object.");
      } else if (parsed.prefs.bodyweightKg !== undefined) {
        var pbw = Number(parsed.prefs.bodyweightKg);
        if (!isFinite(pbw) || pbw < 30 || pbw > 250) {
          errors.push("prefs.bodyweightKg: must be a number between 30 and 250.");
        }
      }
    }

    // Validate weighIns
    var seenWeighDates = {};
    if (parsed.weighIns !== undefined) {
      if (!Array.isArray(parsed.weighIns)) {
        errors.push("weighIns: must be an array.");
      } else {
        parsed.weighIns.forEach(function (w, idx) {
          var path = "weighIns[" + idx + "]";
          if (!w || typeof w !== "object" || Array.isArray(w)) {
            errors.push(path + ": must be an object { date, kg }.");
            return;
          }
          if (!isValidIsoDate(w.date)) {
            errors.push(path + ".date: must be a valid YYYY-MM-DD date.");
          } else if (seenWeighDates[w.date]) {
            warnings.push(path + ".date: duplicate date " + w.date + " (latest entry will be kept).");
          } else {
            seenWeighDates[w.date] = true;
          }
          var kg = Number(w.kg);
          if (!isFinite(kg) || kg < 30 || kg > 250) {
            errors.push(path + ".kg: must be a number between 30 and 250.");
          }
        });
      }
    }

    // Validate sessions
    var seenSessionIds = {};
    if (parsed.sessions !== undefined) {
      if (!Array.isArray(parsed.sessions)) {
        errors.push("sessions: must be an array.");
      } else {
        parsed.sessions.forEach(function (s, idx) {
          var sp = "sessions[" + idx + "]";
          if (!s || typeof s !== "object" || Array.isArray(s)) {
            errors.push(sp + ": must be an object.");
            return;
          }
          if (typeof s.id !== "string" || !s.id.trim()) {
            errors.push(sp + ".id: must be a non-empty string.");
          } else if (seenSessionIds[s.id]) {
            errors.push(sp + ".id: duplicate session id '" + s.id + "'.");
          } else {
            seenSessionIds[s.id] = true;
          }
          if (!isValidIsoDate(s.date)) {
            errors.push(sp + ".date: must be a valid YYYY-MM-DD date.");
          } else if (s.week && s.week !== getIsoWeekKey(s.date)) {
            warnings.push(sp + ".week: '" + s.week + "' does not match date " + s.date + " (will recalculate to " + getIsoWeekKey(s.date) + ").");
          }
          if (s.bodyweightKg !== undefined && s.bodyweightKg !== null) {
            var sbw = Number(s.bodyweightKg);
            if (!isFinite(sbw) || sbw < 30 || sbw > 250) {
              errors.push(sp + ".bodyweightKg: must be between 30 and 250.");
            }
          }
          if (s.exercises !== undefined) {
            if (!s.exercises || typeof s.exercises !== "object" || Array.isArray(s.exercises)) {
              errors.push(sp + ".exercises: must be an object keyed by exercise id.");
            } else {
              Object.keys(s.exercises).forEach(function (exId) {
                var ep = sp + ".exercises." + exId;
                var rec = s.exercises[exId];
                if (!plan.exercisesById[exId]) {
                  warnings.push(ep + ": unknown Kettlegrok exercise id (kept with generic e1RM math).");
                }
                if (!rec || typeof rec !== "object" || Array.isArray(rec)) {
                  errors.push(ep + ": must be an object.");
                  return;
                }
                if (!Array.isArray(rec.sets) || rec.sets.length === 0) {
                  errors.push(ep + ".sets: must be a non-empty array.");
                  return;
                }
                rec.sets.forEach(function (st, sIdx) {
                  var stp = ep + ".sets[" + sIdx + "]";
                  if (!st || typeof st !== "object") {
                    errors.push(stp + ": must be an object.");
                    return;
                  }
                  var reps = Number(st.reps);
                  if (!isFinite(reps) || reps < 1 || reps > 300) {
                    errors.push(stp + ".reps: must be a number between 1 and 300.");
                  }
                  var wkg = Number(st.weightKg);
                  if (!isFinite(wkg) || wkg < 0 || wkg > 200) {
                    errors.push(stp + ".weightKg: must be a number between 0 and 200.");
                  }
                  if (st.bells !== undefined && [0, 1, 2].indexOf(Number(st.bells)) === -1) {
                    errors.push(stp + ".bells: must be 0, 1, or 2.");
                  }
                });
              });
            }
          }
        });
      }
    }

    if (errors.length > 0) {
      return { ok: false, errors: errors, warnings: warnings };
    }

    // Build normalized + optionally recalculated state & compute merge preview diff
    var normalized = normalizeState(parsed);
    // Deduplicate weighIns by date (keeping last entry in array)
    var wByDate = {};
    normalized.weighIns.forEach(function (w) {
      wByDate[w.date] = w;
    });
    normalized.weighIns = Object.keys(wByDate)
      .sort()
      .map(function (d) {
        return wByDate[d];
      });

    if (recalcMetrics) {
      normalized.sessions = normalized.sessions.map(function (s) {
        return recalculateSession(s, plan);
      });
    }

    var preview = mergeLedgerStates(currentState, normalized, plan, false);
    var totalSets = normalized.sessions.reduce(function (acc, s) {
      return acc + (Number(s.totalSets) || 0);
    }, 0);

    return {
      ok: true,
      errors: [],
      warnings: warnings,
      normalized: normalized,
      summary: {
        sessions: normalized.sessions.length,
        weighIns: normalized.weighIns.length,
        sets: totalSets
      },
      diff: preview.stats
    };
  }

  function mergeLedgerStates(localState, incomingState, plan, recalcMetrics) {
    var merged = cloneJson(localState);

    // 1. Merge sessions by id (fallback signature dedupe for legacy/copied logs)
    var byId = {};
    var bySig = {};
    function sigOf(s) {
      return [s.date, (s.days || []).join(","), s.totalSets || 0, s.tonnageKg || 0, s.ts || ""].join("|");
    }

    (localState.sessions || []).forEach(function (s) {
      byId[s.id] = cloneJson(s);
      bySig[sigOf(s)] = s.id;
    });

    var addedSessions = 0;
    var updatedSessions = 0;

    (incomingState.sessions || []).forEach(function (incRaw) {
      var inc = recalcMetrics ? recalculateSession(incRaw, plan) : cloneJson(incRaw);
      var existing = byId[inc.id];
      if (!existing) {
        var sigMatchId = bySig[sigOf(inc)];
        if (sigMatchId && byId[sigMatchId]) {
          // Exact duplicate session already present
          return;
        }
        byId[inc.id] = inc;
        bySig[sigOf(inc)] = inc.id;
        addedSessions += 1;
      } else {
        var localStamp = existing.updatedAt || existing.ts || existing.date || "";
        var incStamp = inc.updatedAt || inc.ts || inc.date || "";
        var contentDiffers = JSON.stringify(existing) !== JSON.stringify(inc);
        if (contentDiffers && incStamp >= localStamp) {
          byId[inc.id] = inc;
          updatedSessions += 1;
        }
      }
    });

    merged.sessions = Object.keys(byId)
      .map(function (k) {
        return byId[k];
      })
      .sort(function (a, b) {
        var ta = a.ts || a.date;
        var tb = b.ts || b.date;
        return ta < tb ? -1 : ta > tb ? 1 : 0;
      })
      .slice(-MAX_SESSIONS);

    // 2. Merge weigh-ins by date (newer ts wins)
    var wMap = {};
    (localState.weighIns || []).forEach(function (w) {
      wMap[w.date] = cloneJson(w);
    });
    var addedWeighIns = 0;
    var updatedWeighIns = 0;
    (incomingState.weighIns || []).forEach(function (w) {
      var cur = wMap[w.date];
      if (!cur) {
        wMap[w.date] = cloneJson(w);
        addedWeighIns += 1;
      } else if ((w.ts || w.date) >= (cur.ts || cur.date) && w.kg !== cur.kg) {
        wMap[w.date] = cloneJson(w);
        updatedWeighIns += 1;
      }
    });
    merged.weighIns = Object.keys(wMap)
      .sort()
      .map(function (d) {
        return wMap[d];
      });

    if (merged.weighIns.length) {
      var newestBw = merged.weighIns[merged.weighIns.length - 1].kg;
      merged.prefs.bodyweightKg = newestBw;
      if (!localState.active || !localState.active.startedAt) {
        merged.active.bodyweightKg = newestBw;
      }
    }

    // 3. Merge defaults (incoming defaults fill gaps, then latest merged session updates progressive defaults)
    merged.defaults = cloneJson(localState.defaults || {});
    Object.keys(incomingState.defaults || {}).forEach(function (exId) {
      if (!merged.defaults[exId]) {
        merged.defaults[exId] = cloneJson(incomingState.defaults[exId]);
      }
    });
    merged.sessions.forEach(function (sess) {
      if (!sess.exercises) return;
      Object.keys(sess.exercises).forEach(function (exId) {
        var rec = sess.exercises[exId];
        var ex = plan.exercisesById[exId];
        if (!ex || !rec || !Array.isArray(rec.sets) || !rec.sets.length) return;
        var lastSet = rec.sets[rec.sets.length - 1];
        merged.defaults[exId] = {
          reps: lastSet.reps,
          weightKg: lastSet.weightKg,
          bells: ex.isBodyweight ? 0 : lastSet.bells === 2 ? 2 : 1,
          setCount: rec.sets.length
        };
      });
    });

    // 4. Preserve local active workout unless local is empty and incoming has active progress
    var localHasActive = computeActiveSummary(plan, localState).hasAnyTick;
    var incHasActive = incomingState.active && computeActiveSummary(plan, incomingState).hasAnyTick;
    if (!localHasActive && incHasActive) {
      merged.active = cloneJson(incomingState.active);
    }

    return {
      mergedState: merged,
      stats: {
        addedSessions: addedSessions,
        updatedSessions: updatedSessions,
        addedWeighIns: addedWeighIns,
        updatedWeighIns: updatedWeighIns,
        totalSessions: merged.sessions.length
      }
    };
  }

  /* ------------------------------------------------------------------------
     Main Application Controller
     ------------------------------------------------------------------------ */

  function initGymTracker() {
    var gymRoot = document.querySelector(".gym-content");
    var ledgerMount = document.getElementById("gym-ledger");
    if (!gymRoot || !ledgerMount) return;

    var plan = parsePlanFromDOM(gymRoot);
    var state = loadState();

    // Ensure every exercise has initialized active set state
    plan.exercises.forEach(function (ex) {
      ensureExerciseState(state, ex);
    });

    // Transient UI state
    var resetArmed = false;
    var resetTimerId = null;
    var clearHistoryArmed = false;
    var clearHistoryTimerId = null;
    var toastTimerId = null;
    var toastMsg = "";
    var toastTone = "accent";
    var inspectedChartIdx = null;
    var expandedSessionIds = {};
    var editingSessionId = null;
    var editDraft = null;
    var rawOpen = false;
    var rawText = "";
    var rawRecalc = true;
    var rawReplaceArmed = false;
    var rawReplaceTimerId = null;
    var rawSourceLabel = "Current ledger";
    var rawValidateTimerId = null;

    // DOM registry for fast in-place updates without full table rebuilds
    var simpleUI = {};
    var sectionBadgeUI = {};
    var exerciseUI = {};
    var daySummaryUI = {};

    function showToast(msg, tone) {
      toastMsg = msg;
      toastTone = tone || "accent";
      if (toastTimerId !== null) clearTimeout(toastTimerId);
      renderToast();
      toastTimerId = window.setTimeout(function () {
        toastMsg = "";
        renderToast();
      }, 4200);
    }

    function disarmReset() {
      resetArmed = false;
      if (resetTimerId !== null) {
        clearTimeout(resetTimerId);
        resetTimerId = null;
      }
      syncResetBtn();
    }

    function disarmClearHistory() {
      clearHistoryArmed = false;
      if (clearHistoryTimerId !== null) {
        clearTimeout(clearHistoryTimerId);
        clearHistoryTimerId = null;
      }
    }

    function disarmRawReplace() {
      rawReplaceArmed = false;
      if (rawReplaceTimerId !== null) {
        clearTimeout(rawReplaceTimerId);
        rawReplaceTimerId = null;
      }
    }

    function renderRawValidationBanner(drawer, res) {
      var box = drawer.querySelector("[data-raw-status]");
      var mergeBtn = drawer.querySelector("[data-raw-merge]");
      var replaceBtn = drawer.querySelector("[data-raw-replace]");
      if (!box) return;

      if (mergeBtn) mergeBtn.disabled = !res.ok;
      if (replaceBtn) replaceBtn.disabled = !res.ok;

      if (!res.ok) {
        box.className = "raw-status is-error";
        box.innerHTML =
          '<div class="raw-status-head">Validation failed (' +
          res.errors.length +
          " error" +
          (res.errors.length === 1 ? "" : "s") +
          ")</div>" +
          '<ul class="raw-status-list">' +
          res.errors
            .slice(0, 12)
            .map(function (e) {
              return "<li>" + escHtml(e) + "</li>";
            })
            .join("") +
          (res.errors.length > 12 ? "<li>…and " + (res.errors.length - 12) + " more</li>" : "") +
          "</ul>";
        return;
      }

      var diffParts = [];
      if (res.diff.addedSessions > 0) diffParts.push("+" + res.diff.addedSessions + " new sess");
      if (res.diff.updatedSessions > 0) diffParts.push(res.diff.updatedSessions + " updated sess");
      if (res.diff.addedWeighIns > 0) diffParts.push("+" + res.diff.addedWeighIns + " weigh-in");
      if (res.diff.updatedWeighIns > 0) diffParts.push(res.diff.updatedWeighIns + " updated wt");
      var diffStr = diffParts.length ? "Merge preview: " + diffParts.join(", ") : "Merge preview: already up to date";

      var warnHtml = res.warnings.length
        ? '<ul class="raw-status-list raw-warnings">' +
          res.warnings
            .slice(0, 6)
            .map(function (w) {
              return "<li>Warning: " + escHtml(w) + "</li>";
            })
            .join("") +
          "</ul>"
        : "";

      box.className = "raw-status " + (res.warnings.length ? "is-warn" : "is-valid");
      box.innerHTML =
        '<div class="raw-status-head">Valid ledger JSON &middot; ' +
        res.summary.sessions +
        " sessions &middot; " +
        res.summary.weighIns +
        " weigh-ins &middot; " +
        res.summary.sets +
        " sets</div>" +
        '<div class="raw-status-diff">' +
        escHtml(diffStr) +
        "</div>" +
        warnHtml;
    }

    function buildSessionEditorHtml(draft) {
      var preview = recalculateSession(draft, plan);
      var exKeys = Object.keys(draft.exercises || {});
      var availableToAdd = plan.exercises.filter(function (ex) {
        return !draft.exercises || !draft.exercises[ex.id];
      });

      var exBlocks = exKeys.length
        ? exKeys
            .map(function (ek) {
              var er = draft.exercises[ek];
              var exMeta = plan.exercisesById[ek];
              var bwKg = getSafeBw(draft.bodyweightKg);
              var isBw = exMeta ? exMeta.isBodyweight : !!er.isBodyweight;
              var mode = exMeta ? exMeta.mode : er.mode === "sec" ? "sec" : "reps";
              var unitLabel = mode === "sec" ? "s" : exMeta && exMeta.perSide ? "/" + exMeta.perSideUnit : "r";

              var setsRows = er.sets
                .map(function (st, sIdx) {
                  var e1 = exMeta ? calcSetE1rm(exMeta, st, bwKg) : 0;
                  return (
                    '<div class="edit-set-row">' +
                    '<span class="edit-set-num">S' +
                    (sIdx + 1) +
                    "</span>" +
                    '<div class="trk-field">' +
                    (isBw
                      ? '<span class="trk-bw-tag">BW+</span>'
                      : '<button type="button" class="trk-bells-btn" data-edit-bells="' +
                        escHtml(ek) +
                        '" data-edit-sidx="' +
                        sIdx +
                        '">' +
                        (st.bells === 2 ? 2 : 1) +
                        "×</button>") +
                    '<input type="number" class="trk-num trk-num-w" min="0" max="200" step="any" value="' +
                    escHtml(st.weightKg) +
                    '" data-edit-w="' +
                    escHtml(ek) +
                    '" data-edit-sidx="' +
                    sIdx +
                    '" aria-label="Set ' +
                    (sIdx + 1) +
                    ' weight kg" />' +
                    '<span class="trk-unit">kg</span></div>' +
                    '<div class="trk-field">' +
                    '<input type="number" class="trk-num trk-num-r" min="1" max="300" step="1" value="' +
                    escHtml(st.reps) +
                    '" data-edit-r="' +
                    escHtml(ek) +
                    '" data-edit-sidx="' +
                    sIdx +
                    '" aria-label="Set ' +
                    (sIdx + 1) +
                    " " +
                    escHtml(unitLabel) +
                    '" />' +
                    '<span class="trk-unit">' +
                    escHtml(unitLabel) +
                    "</span></div>" +
                    (e1 > 0 ? '<span class="edit-set-e1rm">e1RM ' + fmtNum(e1, 1) + "kg</span>" : "") +
                    (er.sets.length > 1
                      ? '<button type="button" class="perset-remove-btn" data-edit-rm-set="' +
                        escHtml(ek) +
                        '" data-edit-sidx="' +
                        sIdx +
                        '" title="Remove set" aria-label="Remove set">×</button>'
                      : "") +
                    "</div>"
                  );
                })
                .join("");

              return (
                '<div class="edit-ex-card">' +
                '<div class="edit-ex-head">' +
                '<span class="edit-ex-name">' +
                (er.day ? '<span class="hist-day-pill">' + escHtml(er.day) + "</span> " : "") +
                escHtml(er.name) +
                "</span>" +
                '<div class="edit-ex-actions">' +
                '<button type="button" class="gym-mini-btn" data-edit-add-set="' +
                escHtml(ek) +
                '"' +
                (er.sets.length >= 8 ? " disabled" : "") +
                ">+ Set</button>" +
                '<button type="button" class="gym-mini-btn gym-mini-danger" data-edit-rm-ex="' +
                escHtml(ek) +
                '">Remove</button>' +
                "</div></div>" +
                '<div class="edit-sets-list">' +
                setsRows +
                "</div></div>"
              );
            })
            .join("")
        : '<p class="edit-empty-ex">No exercises in this session yet. Add one below or keep as a mobility-only log.</p>';

      var addExBar = availableToAdd.length
        ? '<div class="edit-add-ex">' +
          '<select class="ledger-ex-select" data-edit-add-ex-select aria-label="Add exercise to session">' +
          availableToAdd
            .map(function (ex) {
              return '<option value="' + escHtml(ex.id) + '">' + escHtml(ex.day + " · " + ex.name) + "</option>";
            })
            .join("") +
          "</select>" +
          '<button type="button" class="gym-mini-btn" data-edit-add-ex-btn>+ Add exercise</button>' +
          "</div>"
        : "";

      return (
        '<div class="hist-editor">' +
        '  <div class="edit-meta-grid">' +
        '    <label class="edit-meta-field"><span>Date</span><input type="date" class="edit-input-date" value="' +
        escHtml(draft.date) +
        '" data-edit-date /></label>' +
        '    <label class="edit-meta-field"><span>BW (kg)</span><input type="number" class="trk-num edit-input-num" min="30" max="250" step="0.1" value="' +
        escHtml(draft.bodyweightKg != null ? draft.bodyweightKg : state.active.bodyweightKg) +
        '" data-edit-bw /></label>' +
        '    <label class="edit-meta-field"><span>Warm-up</span><input type="number" class="trk-num edit-input-sm" min="0" max="6" step="1" value="' +
        escHtml(draft.warmupDone || 0) +
        '" data-edit-wu /></label>' +
        '    <label class="edit-meta-field"><span>Cool-down</span><input type="number" class="trk-num edit-input-sm" min="0" max="6" step="1" value="' +
        escHtml(draft.cooldownDone || 0) +
        '" data-edit-cd /></label>' +
        "  </div>" +
        '  <div class="edit-ex-list">' +
        exBlocks +
        "</div>" +
        addExBar +
        '  <div class="edit-footer">' +
        '    <span class="edit-preview">Recalculated: <strong>' +
        preview.totalSets +
        " sets</strong> · " +
        fmtNum(preview.totalReps, 0) +
        " reps · " +
        fmtVolume(preview.tonnageKg) +
        (preview.ksi !== null ? " · <strong>KSI " + fmtNum(preview.ksi, 1) + "</strong>" : "") +
        "</span>" +
        '    <div class="edit-footer-btns">' +
        '      <button type="button" class="ledger-btn ledger-btn-primary" data-edit-save>Save Changes</button>' +
        '      <button type="button" class="ledger-btn" data-edit-cancel>Cancel</button>' +
        "    </div>" +
        "  </div>" +
        "</div>"
      );
    }

    function buildRawPanelHtml() {
      if (!rawOpen) return "";
      return (
        '<div class="raw-panel" data-raw-panel>' +
        '  <div class="raw-panel-head">' +
        '    <div><span class="ledger-subhead raw-title">Raw Ledger JSON &amp; Consolidate Validator</span>' +
        '    <span class="raw-source-pill">' +
        escHtml(rawSourceLabel) +
        "</span></div>" +
        '    <div class="raw-head-btns">' +
        '      <button type="button" class="gym-mini-btn" data-raw-format>Format</button>' +
        '      <button type="button" class="gym-mini-btn" data-raw-copy>Copy JSON</button>' +
        '      <button type="button" class="gym-mini-btn" data-raw-reload>Reload Current</button>' +
        '      <button type="button" class="gym-mini-btn" data-raw-close>Close</button>' +
        "    </div>" +
        "  </div>" +
        '  <p class="raw-hint">Edit raw entries directly or paste JSON exported from another device. Schema validation runs before re-entry; use <strong>Merge &amp; Consolidate</strong> to combine sessions across mobile, laptop, and PC without losing logs.</p>' +
        '  <textarea class="raw-textarea" data-raw-textarea spellcheck="false" rows="12" aria-label="Raw Kettlegrok ledger JSON">' +
        escHtml(rawText) +
        "</textarea>" +
        '  <div class="raw-status" data-raw-status></div>' +
        '  <div class="raw-actions">' +
        '    <label class="raw-recalc-check"><input type="checkbox" data-raw-recalc' +
        (rawRecalc ? " checked" : "") +
        " /> Recalculate KSI, e1RM, tonnage &amp; ISO weeks on apply</label>" +
        '    <div class="raw-apply-btns">' +
        '      <button type="button" class="ledger-btn ledger-btn-primary" data-raw-merge>Merge &amp; Consolidate</button>' +
        '      <button type="button" class="ledger-btn ledger-btn-reset' +
        (rawReplaceArmed ? " is-armed" : "") +
        '" data-raw-replace>' +
        (rawReplaceArmed ? "Confirm Replace All?" : "Replace All") +
        "</button>" +
        "    </div>" +
        "  </div>" +
        "</div>"
      );
    }

    function maybeTriggerAutoRest() {
      if (window.NeoxoneGymTimer && typeof window.NeoxoneGymTimer.isAutoEnabled === "function") {
        if (window.NeoxoneGymTimer.isAutoEnabled()) {
          window.NeoxoneGymTimer.startRest();
        }
        return;
      }
      // Fallback only when site.js was served from an older cache without NeoxoneGymTimer
      var autoBtn = document.querySelector("[data-timer-auto]");
      var isOn = autoBtn ? autoBtn.getAttribute("aria-pressed") !== "false" : true;
      if (!isOn) return;
      var timerBar = document.getElementById("gym-timer");
      if (!timerBar) return;
      var resetBtn = timerBar.querySelector("[data-timer-reset]");
      var toggleBtn = timerBar.querySelector("[data-timer-toggle]");
      if (resetBtn) resetBtn.click();
      if (toggleBtn) toggleBtn.click();
    }

    function recordWeighIn(kg, silent) {
      var clean = Math.round(clampNum(kg, 30, 250, DEFAULT_BW) * 10) / 10;
      state.active.bodyweightKg = clean;
      state.prefs.bodyweightKg = clean;
      var d = todayIso();
      var idx = -1;
      for (var i = 0; i < state.weighIns.length; i++) {
        if (state.weighIns[i].date === d) {
          idx = i;
          break;
        }
      }
      var entry = { date: d, ts: new Date().toISOString(), kg: clean };
      if (idx >= 0) {
        state.weighIns[idx] = entry;
      } else {
        state.weighIns.push(entry);
        state.weighIns.sort(function (a, b) {
          return a.date < b.date ? -1 : a.date > b.date ? 1 : 0;
        });
      }
      saveState(state);
      if (!silent) {
        showToast("Recorded weigh-in: " + fmtNum(clean, 1) + " kg (" + formatShortDate(d) + ")", "gold");
      }
    }

    /* ----------------------------------------------------------------------
       Enhance Verbatim Tables with Theme-Matched Inline Trackers
       ---------------------------------------------------------------------- */

    function enhanceSimpleTables() {
      ["warm-up-routine", "cool-down-routine"].forEach(function (secId) {
        var secInfo = plan.sections[secId];
        if (!secInfo) return;
        var table = secInfo.tableEl;
        table.classList.add("gym-table-tracked", "gym-table-simple");

        // Header column
        var headRow = table.querySelector("thead tr");
        if (headRow) {
          var th = document.createElement("th");
          th.className = "gym-track-th";
          th.textContent = "Track";
          headRow.appendChild(th);
        }

        // Section heading progress & quick toggle
        var h1 = secInfo.sectionEl.querySelector("h1");
        if (h1) {
          h1.classList.add("gym-sec-heading");
          var controls = document.createElement("span");
          controls.className = "gym-sec-meta";

          var badge = document.createElement("span");
          badge.className = "gym-sec-progress";
          controls.appendChild(badge);

          var toggleAllBtn = document.createElement("button");
          toggleAllBtn.type = "button";
          toggleAllBtn.className = "gym-mini-btn";
          toggleAllBtn.textContent = "Tick all";
          toggleAllBtn.addEventListener("click", function () {
            var allDone = secInfo.items.every(function (it) {
              return !!state.active.simple[it.id];
            });
            secInfo.items.forEach(function (it) {
              state.active.simple[it.id] = !allDone;
            });
            if (!allDone && !state.active.startedAt) {
              state.active.startedAt = new Date().toISOString();
            }
            saveState(state);
            syncAllUI();
          });
          controls.appendChild(toggleAllBtn);
          h1.appendChild(controls);

          sectionBadgeUI[secId] = { badge: badge, toggleAllBtn: toggleAllBtn, secInfo: secInfo };
        }

        var labels = ["Order", "Pose", "Target"];
        secInfo.items.forEach(function (item) {
          var tds = item.row.querySelectorAll("td");
          for (var c = 0; c < tds.length && c < labels.length; c++) {
            tds[c].setAttribute("data-label", labels[c]);
          }
          if (item.detailRow) {
            var dtd = item.detailRow.querySelector("td");
            if (dtd) dtd.setAttribute("colspan", "4");
          }

          var trackTd = document.createElement("td");
          trackTd.className = "gym-track-cell gym-track-simple-cell";
          trackTd.setAttribute("data-label", "Track");

          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "simple-tick-btn";
          btn.setAttribute("aria-label", "Mark " + item.name + " done");
          btn.innerHTML = '<span class="tick-box" aria-hidden="true"></span><span class="tick-text">Done</span>';
          btn.addEventListener("click", function () {
            var next = !state.active.simple[item.id];
            state.active.simple[item.id] = next;
            if (next && !state.active.startedAt) {
              state.active.startedAt = new Date().toISOString();
            }
            saveState(state);
            syncAllUI();
          });

          trackTd.appendChild(btn);
          item.row.appendChild(trackTd);
          simpleUI[item.id] = { row: item.row, btn: btn };
        });
      });
    }

    function buildPerSetEditorContent(ex, editorTd) {
      var entry = ensureExerciseState(state, ex);
      var bwKg = getSafeBw(state.active.bodyweightKg);
      var unitSuffix = ex.mode === "sec" ? "s" : ex.perSide ? "/" + ex.perSideUnit : "reps";

      editorTd.innerHTML = "";
      var wrap = document.createElement("div");
      wrap.className = "perset-drawer";

      var head = document.createElement("div");
      head.className = "perset-head";
      head.innerHTML =
        '<span class="perset-title">Per-set log &middot; <strong>' +
        escHtml(ex.name) +
        '</strong> <span class="perset-sub">(overrides exercise default per set)</span></span>';

      var headActions = document.createElement("div");
      headActions.className = "perset-head-actions";

      var addBtn = document.createElement("button");
      addBtn.type = "button";
      addBtn.className = "gym-mini-btn";
      addBtn.textContent = "+ Add set";
      addBtn.disabled = entry.sets.length >= 8;
      addBtn.addEventListener("click", function () {
        if (entry.sets.length >= 8) return;
        var last = entry.sets[entry.sets.length - 1];
        entry.sets.push({
          done: false,
          reps: last.reps,
          weightKg: last.weightKg,
          bells: last.bells
        });
        saveState(state);
        syncExerciseRow(ex);
        syncLedgerAndBadges();
      });

      var closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "gym-mini-btn";
      closeBtn.textContent = "Collapse";
      closeBtn.addEventListener("click", function () {
        entry.perSetOpen = false;
        saveState(state);
        syncExerciseRow(ex);
      });

      headActions.appendChild(addBtn);
      headActions.appendChild(closeBtn);
      head.appendChild(headActions);
      wrap.appendChild(head);

      var list = document.createElement("div");
      list.className = "perset-list";

      entry.sets.forEach(function (setObj, sIdx) {
        var item = document.createElement("div");
        item.className = "perset-item" + (setObj.done ? " is-done" : "");

        var checkBtn = document.createElement("button");
        checkBtn.type = "button";
        checkBtn.className = "set-chip" + (setObj.done ? " is-done" : "");
        checkBtn.setAttribute("aria-pressed", String(!!setObj.done));
        checkBtn.setAttribute("aria-label", ex.name + " set " + (sIdx + 1));
        checkBtn.textContent = setObj.done ? "✓" : String(sIdx + 1);
        checkBtn.addEventListener("click", function () {
          var next = !setObj.done;
          setObj.done = next;
          if (next) {
            if (!state.active.startedAt) state.active.startedAt = new Date().toISOString();
            maybeTriggerAutoRest();
          }
          saveState(state);
          syncExerciseRow(ex);
          syncLedgerAndBadges();
        });

        var label = document.createElement("span");
        label.className = "perset-set-label";
        label.textContent = "Set " + (sIdx + 1);

        // Weight controls per set
        var wGroup = document.createElement("div");
        wGroup.className = "trk-field";

        if (ex.isBodyweight) {
          var bwTag = document.createElement("span");
          bwTag.className = "trk-bw-tag";
          bwTag.textContent = "BW+";
          wGroup.appendChild(bwTag);
        } else {
          var bellsBtn = document.createElement("button");
          bellsBtn.type = "button";
          bellsBtn.className = "trk-bells-btn";
          bellsBtn.textContent = (setObj.bells === 2 ? 2 : 1) + "×";
          bellsBtn.title = "Toggle 1 or 2 kettlebells for Set " + (sIdx + 1);
          bellsBtn.addEventListener("click", function () {
            setObj.bells = setObj.bells === 2 ? 1 : 2;
            saveState(state);
            syncExerciseRow(ex);
            syncLedgerAndBadges();
          });
          wGroup.appendChild(bellsBtn);
        }

        var wInput = document.createElement("input");
        wInput.type = "number";
        wInput.className = "trk-num trk-num-w";
        wInput.min = "0";
        wInput.max = "200";
        wInput.step = "any";
        wInput.value = String(setObj.weightKg);
        wInput.setAttribute("aria-label", ex.name + " set " + (sIdx + 1) + " weight kg");
        wInput.addEventListener("change", function () {
          setObj.weightKg = Math.round(clampNum(wInput.value, 0, 200, setObj.weightKg) * 10) / 10;
          saveState(state);
          syncExerciseRow(ex);
          syncLedgerAndBadges();
        });
        wGroup.appendChild(wInput);

        var wUnit = document.createElement("span");
        wUnit.className = "trk-unit";
        wUnit.textContent = "kg";
        wGroup.appendChild(wUnit);

        // Reps/Seconds controls per set
        var rGroup = document.createElement("div");
        rGroup.className = "trk-field trk-stepper";

        var minusBtn = document.createElement("button");
        minusBtn.type = "button";
        minusBtn.className = "trk-step-btn";
        minusBtn.textContent = "−";
        minusBtn.setAttribute("aria-label", "Decrease set " + (sIdx + 1) + " " + unitSuffix);
        minusBtn.addEventListener("click", function () {
          var step = ex.mode === "sec" ? 5 : 1;
          setObj.reps = Math.max(1, setObj.reps - step);
          saveState(state);
          syncExerciseRow(ex);
          syncLedgerAndBadges();
        });

        var rInput = document.createElement("input");
        rInput.type = "number";
        rInput.className = "trk-num trk-num-r";
        rInput.min = "1";
        rInput.max = "300";
        rInput.step = "1";
        rInput.value = String(setObj.reps);
        rInput.setAttribute("aria-label", ex.name + " set " + (sIdx + 1) + " " + unitSuffix);
        rInput.addEventListener("change", function () {
          setObj.reps = Math.round(clampNum(rInput.value, 1, 300, setObj.reps));
          saveState(state);
          syncExerciseRow(ex);
          syncLedgerAndBadges();
        });

        var plusBtn = document.createElement("button");
        plusBtn.type = "button";
        plusBtn.className = "trk-step-btn";
        plusBtn.textContent = "+";
        plusBtn.setAttribute("aria-label", "Increase set " + (sIdx + 1) + " " + unitSuffix);
        plusBtn.addEventListener("click", function () {
          var step = ex.mode === "sec" ? 5 : 1;
          setObj.reps = Math.min(300, setObj.reps + step);
          saveState(state);
          syncExerciseRow(ex);
          syncLedgerAndBadges();
        });

        var rUnit = document.createElement("span");
        rUnit.className = "trk-unit";
        rUnit.textContent = unitSuffix;

        rGroup.appendChild(minusBtn);
        rGroup.appendChild(rInput);
        rGroup.appendChild(plusBtn);
        rGroup.appendChild(rUnit);

        var e1rmBadge = document.createElement("span");
        e1rmBadge.className = "perset-e1rm";
        e1rmBadge.textContent = "e1RM " + fmtNum(calcSetE1rm(ex, setObj, bwKg), 1) + "kg";

        item.appendChild(checkBtn);
        item.appendChild(label);
        item.appendChild(wGroup);
        item.appendChild(rGroup);
        item.appendChild(e1rmBadge);

        if (entry.sets.length > 1) {
          var rmBtn = document.createElement("button");
          rmBtn.type = "button";
          rmBtn.className = "perset-remove-btn";
          rmBtn.textContent = "×";
          rmBtn.title = "Remove Set " + (sIdx + 1);
          rmBtn.setAttribute("aria-label", "Remove set " + (sIdx + 1));
          rmBtn.addEventListener("click", function () {
            entry.sets.splice(sIdx, 1);
            saveState(state);
            syncExerciseRow(ex);
            syncLedgerAndBadges();
          });
          item.appendChild(rmBtn);
        }

        list.appendChild(item);
      });

      wrap.appendChild(list);
      editorTd.appendChild(wrap);
    }

    function enhanceDayTables() {
      var labels = ["Order", "Exercise", "Weight", "Reps", "Tempo", "Sets"];

      Object.keys(plan.sections).forEach(function (secId) {
        var secInfo = plan.sections[secId];
        if (secInfo.kind !== "day") return;
        var table = secInfo.tableEl;
        table.classList.add("gym-table-tracked", "gym-table-day");

        // Append Track header
        var headRow = table.querySelector("thead tr");
        if (headRow) {
          var th = document.createElement("th");
          th.className = "gym-track-th";
          th.textContent = "Track";
          headRow.appendChild(th);
        }

        // Day heading progress bar + quick badge
        var h2 = secInfo.sectionEl.querySelector("h2");
        if (h2) {
          h2.classList.add("gym-sec-heading");
          var controls = document.createElement("span");
          controls.className = "gym-sec-meta";

          var badge = document.createElement("span");
          badge.className = "gym-sec-progress";
          controls.appendChild(badge);

          var ksiTag = document.createElement("span");
          ksiTag.className = "gym-sec-ksi";
          ksiTag.hidden = true;
          controls.appendChild(ksiTag);

          h2.appendChild(controls);
          daySummaryUI[secInfo.day] = { badge: badge, ksiTag: ksiTag, secInfo: secInfo };
        }

        secInfo.items.forEach(function (ex) {
          var tds = ex.row.querySelectorAll("td");
          for (var c = 0; c < tds.length && c < labels.length; c++) {
            tds[c].setAttribute("data-label", labels[c]);
          }
          if (ex.detailRow) {
            var dtd = ex.detailRow.querySelector("td");
            if (dtd) dtd.setAttribute("colspan", "7");
          }

          var trackTd = document.createElement("td");
          trackTd.className = "gym-track-cell gym-track-ex-cell";
          trackTd.setAttribute("data-label", "Track");

          // Top bar: set chips + per-set toggle
          var topRow = document.createElement("div");
          topRow.className = "trk-top-row";

          var chipsWrap = document.createElement("div");
          chipsWrap.className = "set-chips";

          var perSetBtn = document.createElement("button");
          perSetBtn.type = "button";
          perSetBtn.className = "perset-toggle";
          perSetBtn.setAttribute("aria-expanded", "false");
          perSetBtn.title = "Customize individual sets or add an extra set";
          perSetBtn.textContent = "Sets ▾";
          perSetBtn.addEventListener("click", function () {
            var entry = ensureExerciseState(state, ex);
            entry.perSetOpen = !entry.perSetOpen;
            saveState(state);
            syncExerciseRow(ex);
          });

          topRow.appendChild(chipsWrap);
          topRow.appendChild(perSetBtn);

          // Inline per-exercise defaults bar (Weight + Reps/Sec)
          var inputsRow = document.createElement("div");
          inputsRow.className = "trk-inputs-row";

          // Weight field
          var wField = document.createElement("div");
          wField.className = "trk-field";
          var bellsBtn = null;
          if (ex.isBodyweight) {
            var bwSpan = document.createElement("span");
            bwSpan.className = "trk-bw-tag";
            bwSpan.textContent = "BW+";
            bwSpan.title = "Bodyweight exercise (optional extra weight in kg)";
            wField.appendChild(bwSpan);
          } else {
            bellsBtn = document.createElement("button");
            bellsBtn.type = "button";
            bellsBtn.className = "trk-bells-btn";
            bellsBtn.title = "Click to toggle 1× or 2× kettlebells";
            bellsBtn.addEventListener("click", function () {
              var entry = ensureExerciseState(state, ex);
              var nextBells = entry.sets[0].bells === 2 ? 1 : 2;
              entry.sets.forEach(function (s) {
                s.bells = nextBells;
              });
              saveState(state);
              syncExerciseRow(ex);
              syncLedgerAndBadges();
            });
            wField.appendChild(bellsBtn);
          }

          var wInput = document.createElement("input");
          wInput.type = "number";
          wInput.className = "trk-num trk-num-w";
          wInput.min = "0";
          wInput.max = "200";
          wInput.step = "any";
          wInput.setAttribute("aria-label", ex.name + (ex.isBodyweight ? " added weight kg" : " kettlebell weight kg"));
          wInput.addEventListener("change", function () {
            var entry = ensureExerciseState(state, ex);
            var nextW = Math.round(clampNum(wInput.value, 0, 200, entry.sets[0].weightKg) * 10) / 10;
            entry.sets.forEach(function (s) {
              s.weightKg = nextW;
            });
            saveState(state);
            syncExerciseRow(ex);
            syncLedgerAndBadges();
          });

          var wUnit = document.createElement("span");
          wUnit.className = "trk-unit";
          wUnit.textContent = "kg";

          wField.appendChild(wInput);
          wField.appendChild(wUnit);

          // Reps/Seconds stepper
          var rField = document.createElement("div");
          rField.className = "trk-field trk-stepper";
          var unitShort = ex.mode === "sec" ? "s" : ex.perSide ? "/" + ex.perSideUnit : "r";

          var rMinus = document.createElement("button");
          rMinus.type = "button";
          rMinus.className = "trk-step-btn";
          rMinus.textContent = "−";
          rMinus.setAttribute("aria-label", "Decrease " + ex.name + " reps");
          rMinus.addEventListener("click", function () {
            var entry = ensureExerciseState(state, ex);
            var step = ex.mode === "sec" ? 5 : 1;
            var nextR = Math.max(1, entry.sets[0].reps - step);
            entry.sets.forEach(function (s) {
              s.reps = nextR;
            });
            saveState(state);
            syncExerciseRow(ex);
            syncLedgerAndBadges();
          });

          var rInput = document.createElement("input");
          rInput.type = "number";
          rInput.className = "trk-num trk-num-r";
          rInput.min = "1";
          rInput.max = "300";
          rInput.step = "1";
          rInput.setAttribute("aria-label", ex.name + (ex.mode === "sec" ? " seconds" : " reps"));
          rInput.addEventListener("change", function () {
            var entry = ensureExerciseState(state, ex);
            var nextR = Math.round(clampNum(rInput.value, 1, 300, entry.sets[0].reps));
            entry.sets.forEach(function (s) {
              s.reps = nextR;
            });
            saveState(state);
            syncExerciseRow(ex);
            syncLedgerAndBadges();
          });

          var rPlus = document.createElement("button");
          rPlus.type = "button";
          rPlus.className = "trk-step-btn";
          rPlus.textContent = "+";
          rPlus.setAttribute("aria-label", "Increase " + ex.name + " reps");
          rPlus.addEventListener("click", function () {
            var entry = ensureExerciseState(state, ex);
            var step = ex.mode === "sec" ? 5 : 1;
            var nextR = Math.min(300, entry.sets[0].reps + step);
            entry.sets.forEach(function (s) {
              s.reps = nextR;
            });
            saveState(state);
            syncExerciseRow(ex);
            syncLedgerAndBadges();
          });

          var rUnit = document.createElement("span");
          rUnit.className = "trk-unit";
          rUnit.textContent = unitShort;

          rField.appendChild(rMinus);
          rField.appendChild(rInput);
          rField.appendChild(rPlus);
          rField.appendChild(rUnit);

          inputsRow.appendChild(wField);
          inputsRow.appendChild(rField);

          // Split summary (shown only when per-set values diverge)
          var splitNote = document.createElement("div");
          splitNote.className = "trk-split-note";
          splitNote.hidden = true;

          // Last-session ghost line
          var ghostNote = document.createElement("div");
          ghostNote.className = "trk-ghost-note";
          ghostNote.hidden = true;

          trackTd.appendChild(topRow);
          trackTd.appendChild(inputsRow);
          trackTd.appendChild(splitNote);
          trackTd.appendChild(ghostNote);
          ex.row.appendChild(trackTd);

          // Dedicated Per-Set Editor Row (NO id attr -> never touched by toggleDetails / expand-all)
          var editorTr = document.createElement("tr");
          editorTr.className = "gym-set-editor-row";
          editorTr.setAttribute("data-editor-for", ex.id);
          editorTr.hidden = true;
          var editorTd = document.createElement("td");
          editorTd.setAttribute("colspan", "7");
          editorTr.appendChild(editorTd);

          var anchorAfter = ex.detailRow || ex.row;
          if (anchorAfter.parentNode) {
            anchorAfter.parentNode.insertBefore(editorTr, anchorAfter.nextSibling);
          }

          exerciseUI[ex.id] = {
            row: ex.row,
            chipsWrap: chipsWrap,
            perSetBtn: perSetBtn,
            bellsBtn: bellsBtn,
            wInput: wInput,
            rInput: rInput,
            splitNote: splitNote,
            ghostNote: ghostNote,
            editorTr: editorTr,
            editorTd: editorTd
          };
        });
      });
    }

    function syncExerciseRow(ex, historyCache) {
      var ui = exerciseUI[ex.id];
      if (!ui) return;
      var entry = ensureExerciseState(state, ex);
      var sets = entry.sets;
      var doneCount = 0;

      // Render set chips
      ui.chipsWrap.innerHTML = "";
      sets.forEach(function (setObj, idx) {
        if (setObj.done) doneCount += 1;
        var chip = document.createElement("button");
        chip.type = "button";
        chip.className = "set-chip" + (setObj.done ? " is-done" : "");
        chip.setAttribute("aria-pressed", String(!!setObj.done));
        chip.setAttribute(
          "aria-label",
          ex.name +
            " set " +
            (idx + 1) +
            " (" +
            setObj.reps +
            (ex.mode === "sec" ? "s" : " reps") +
            " at " +
            fmtWeightBadge(ex.isBodyweight, setObj.bells, setObj.weightKg) +
            ")"
        );
        chip.title =
          "Set " +
          (idx + 1) +
          ": " +
          fmtWeightBadge(ex.isBodyweight, setObj.bells, setObj.weightKg) +
          " × " +
          setObj.reps +
          (ex.mode === "sec" ? "s" : "");
        chip.textContent = setObj.done ? "✓" : String(idx + 1);
        chip.addEventListener("click", function () {
          var liveSet = ensureExerciseState(state, ex).sets[idx];
          if (!liveSet) return;
          var next = !liveSet.done;
          liveSet.done = next;
          if (next) {
            if (!state.active.startedAt) state.active.startedAt = new Date().toISOString();
            maybeTriggerAutoRest();
          }
          saveState(state);
          syncExerciseRow(ex);
          syncLedgerAndBadges();
        });
        ui.chipsWrap.appendChild(chip);
      });

      // Row completion highlight
      var allDone = sets.length > 0 && doneCount === sets.length;
      ui.row.classList.toggle("is-row-done", allDone);
      ui.row.classList.toggle("is-row-partial", doneCount > 0 && !allDone);

      // Sync exercise-level controls to Set 1 (default mirror)
      if (ui.bellsBtn) {
        ui.bellsBtn.textContent = (sets[0].bells === 2 ? 2 : 1) + "×";
      }
      if (document.activeElement !== ui.wInput) {
        ui.wInput.value = String(sets[0].weightKg);
      }
      if (document.activeElement !== ui.rInput) {
        ui.rInput.value = String(sets[0].reps);
      }

      // Split indicator when individual sets differ
      var diverged = setsDiverge(sets);
      ui.splitNote.hidden = !diverged;
      if (diverged) {
        ui.splitNote.textContent = "Per-set: " + formatSplitSummary(ex, sets);
      }

      // Per-set toggle & drawer
      ui.perSetBtn.setAttribute("aria-expanded", String(!!entry.perSetOpen));
      ui.perSetBtn.classList.toggle("is-open", !!entry.perSetOpen);
      ui.perSetBtn.classList.toggle("has-custom", diverged || sets.length !== ex.planSets);
      ui.perSetBtn.textContent = entry.perSetOpen ? "Sets ▴" : "Sets ▾";
      ui.editorTr.hidden = !entry.perSetOpen;
      if (entry.perSetOpen) {
        buildPerSetEditorContent(ex, ui.editorTd);
      }

      // Last-session ghost line
      var hist = historyCache || computeHistoryStats(plan, state);
      var lastRec = hist.lastByExercise[ex.id];
      if (lastRec && lastRec.sets && lastRec.sets.length) {
        var firstS = lastRec.sets[0];
        var repsStr = lastRec.sets
          .map(function (s) {
            return ex.mode === "sec" ? s.reps + "s" : s.reps;
          })
          .join("/");
        ui.ghostNote.hidden = false;
        ui.ghostNote.textContent =
          "Last (" +
          daysAgoLabel(lastRec.date) +
          "): " +
          fmtWeightBadge(ex.isBodyweight, firstS.bells, firstS.weightKg) +
          " · " +
          repsStr +
          (lastRec.score ? " · KSI " + fmtNum(lastRec.score, 0) : "");
      } else {
        ui.ghostNote.hidden = true;
      }
    }

    /* ----------------------------------------------------------------------
       Training Ledger Shell, Session Bar, KPIs, Charts, PRs & History
       ---------------------------------------------------------------------- */

    function buildLedgerShell() {
      ledgerMount.innerHTML =
        '<div class="session-bar">' +
        '  <div class="session-live" data-session-live></div>' +
        '  <div class="session-actions">' +
        '    <div class="bw-quick" title="Track body weight (feeds bodyweight exercise strength & weekly curve)">' +
        '      <label class="bw-label" for="gym-bw-input">BW</label>' +
        '      <input id="gym-bw-input" class="trk-num bw-input" type="number" min="30" max="250" step="0.1" inputmode="decimal" />' +
        '      <span class="trk-unit">kg</span>' +
        '      <button type="button" class="gym-mini-btn" data-bw-save title="Record today\'s weigh-in">Log wt</button>' +
        "    </div>" +
        '    <div class="session-btn-group">' +
        '      <button type="button" class="ledger-btn ledger-btn-primary" data-log-session disabled>Log Session</button>' +
        '      <button type="button" class="ledger-btn ledger-btn-reset" data-global-reset>Reset</button>' +
        '      <button type="button" class="ledger-btn ledger-btn-cancel" data-global-reset-cancel hidden>Cancel</button>' +
        '      <button type="button" class="ledger-btn ledger-btn-toggle" data-toggle-ledger aria-expanded="false">' +
        '        <span>Training Ledger</span> <span class="ledger-count-pill" data-ledger-count>0</span> <span class="ledger-caret" aria-hidden="true">▾</span>' +
        "      </button>" +
        "    </div>" +
        "  </div>" +
        "</div>" +
        '<div class="gym-toast" data-gym-toast role="status" aria-live="polite" hidden></div>' +
        '<div class="ledger-drawer" data-ledger-drawer hidden></div>';

      var bwInput = ledgerMount.querySelector("#gym-bw-input");
      var bwSaveBtn = ledgerMount.querySelector("[data-bw-save]");
      var logBtn = ledgerMount.querySelector("[data-log-session]");
      var resetBtn = ledgerMount.querySelector("[data-global-reset]");
      var cancelResetBtn = ledgerMount.querySelector("[data-global-reset-cancel]");
      var toggleLedgerBtn = ledgerMount.querySelector("[data-toggle-ledger]");

      bwInput.value = String(state.active.bodyweightKg);
      bwInput.addEventListener("change", function () {
        var val = Math.round(clampNum(bwInput.value, 30, 250, state.active.bodyweightKg) * 10) / 10;
        bwInput.value = String(val);
        state.active.bodyweightKg = val;
        state.prefs.bodyweightKg = val;
        saveState(state);
        syncAllUI();
      });
      bwInput.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
          e.preventDefault();
          recordWeighIn(bwInput.value, false);
          syncLedgerAndBadges();
        }
      });
      bwSaveBtn.addEventListener("click", function () {
        recordWeighIn(bwInput.value, false);
        syncLedgerAndBadges();
      });

      logBtn.addEventListener("click", function () {
        disarmReset();
        logCurrentSession();
      });

      resetBtn.addEventListener("click", function () {
        if (!resetArmed) {
          resetArmed = true;
          syncResetBtn();
          resetTimerId = window.setTimeout(disarmReset, 5500);
        } else {
          disarmReset();
          performGlobalReset();
        }
      });

      cancelResetBtn.addEventListener("click", disarmReset);

      toggleLedgerBtn.addEventListener("click", function () {
        state.prefs.ledgerOpen = !state.prefs.ledgerOpen;
        saveState(state);
        syncLedgerAndBadges();
      });

      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") {
          if (resetArmed) disarmReset();
          if (clearHistoryArmed) {
            disarmClearHistory();
            syncLedgerAndBadges();
          }
        }
      });
    }

    function syncResetBtn() {
      var resetBtn = ledgerMount.querySelector("[data-global-reset]");
      var cancelBtn = ledgerMount.querySelector("[data-global-reset-cancel]");
      if (!resetBtn || !cancelBtn) return;
      resetBtn.classList.toggle("is-armed", resetArmed);
      resetBtn.textContent = resetArmed ? "Confirm Reset?" : "Reset";
      cancelBtn.hidden = !resetArmed;
    }

    function renderToast() {
      var el = ledgerMount.querySelector("[data-gym-toast]");
      if (!el) return;
      if (!toastMsg) {
        el.hidden = true;
        el.textContent = "";
        return;
      }
      el.hidden = false;
      el.setAttribute("data-tone", toastTone);
      el.textContent = toastMsg;
    }

    function logCurrentSession() {
      var summary = computeActiveSummary(plan, state);
      if (!summary.hasAnyTick) {
        showToast("Tick at least one set or pose before logging a session.", "stamp");
        return;
      }

      var now = new Date();
      var dateStr = todayIso();
      var bwKg = summary.bwKg;

      // Also save today's weigh-in silently so bodyweight trend tracks with sessions
      recordWeighIn(bwKg, true);

      // Update remembered progressive defaults for any exercise with completed sets
      Object.keys(summary.exercises).forEach(function (exId) {
        var rec = summary.exercises[exId];
        var ex = plan.exercisesById[exId];
        if (!ex || !rec.sets.length) return;
        var entry = ensureExerciseState(state, ex);
        var lastSet = rec.sets[rec.sets.length - 1];
        state.defaults[exId] = {
          reps: lastSet.reps,
          weightKg: lastSet.weightKg,
          bells: ex.isBodyweight ? 0 : lastSet.bells === 2 ? 2 : 1,
          setCount: entry.sets.length
        };
      });

      var sessionRecord = {
        id: "s-" + now.getTime(),
        ts: now.toISOString(),
        date: dateStr,
        week: getIsoWeekKey(dateStr),
        days: summary.activeDays.slice(),
        bodyweightKg: bwKg,
        warmupDone: summary.warmupDone,
        warmupTotal: summary.warmupTotal,
        cooldownDone: summary.cooldownDone,
        cooldownTotal: summary.cooldownTotal,
        totalSets: summary.totalSets,
        totalReps: summary.totalReps,
        totalSeconds: summary.totalSeconds,
        tonnageKg: summary.tonnageKg,
        ksi: summary.ksi,
        exercises: summary.exercises
      };

      state.sessions.push(sessionRecord);
      if (state.sessions.length > MAX_SESSIONS) {
        state.sessions = state.sessions.slice(-MAX_SESSIONS);
      }

      // Clear active ticks while starting next session from updated progressive defaults
      clearActiveStateOnly();
      saveState(state);
      inspectedChartIdx = null;
      syncAllUI();

      var dayLabel = sessionRecord.days.length ? sessionRecord.days.join("+") : "Mobility";
      var msg =
        "Logged " +
        dayLabel +
        " · " +
        (sessionRecord.totalSets > 0
          ? sessionRecord.totalSets +
            " sets · " +
            fmtVolume(sessionRecord.tonnageKg) +
            (sessionRecord.ksi !== null ? " · KSI " + fmtNum(sessionRecord.ksi, 1) : "")
          : sessionRecord.warmupDone + sessionRecord.cooldownDone + " poses");
      showToast(msg, "accent");
    }

    function clearActiveStateOnly() {
      state.active.startedAt = "";
      state.active.simple = {};
      state.active.exercises = {};
      plan.exercises.forEach(function (ex) {
        ensureExerciseState(state, ex);
      });
    }

    function performGlobalReset() {
      clearActiveStateOnly();
      saveState(state);
      syncAllUI();
      showToast("Cleared active ticks and restored exercise inputs to defaults. History preserved.", "stamp");
    }

    function renderLedgerDrawer(history) {
      var drawer = ledgerMount.querySelector("[data-ledger-drawer]");
      if (!drawer) return;

      drawer.hidden = !state.prefs.ledgerOpen;
      if (!state.prefs.ledgerOpen) return;

      var chartRes = buildChartSvg(plan, state, history, inspectedChartIdx);
      var metric = state.prefs.chartMetric || "ksi";
      var range = state.prefs.chartRange || "12w";
      var tab = state.prefs.ledgerTab || "prs";

      // Chart inspection readout
      var inspectHtml = "";
      if (chartRes.activeIdx >= 0 && chartRes.points[chartRes.activeIdx]) {
        var pt = chartRes.points[chartRes.activeIdx];
        var valStr =
          metric === "ksi"
            ? "KSI " + fmtNum(pt.val, 1)
            : metric === "volume"
            ? fmtVolume(pt.val)
            : metric === "bodyweight"
            ? fmtNum(pt.val, 1) + " kg"
            : "e1RM " + fmtNum(pt.val, 1) + " kg";
        inspectHtml =
          '<span class="chart-readout-week">' +
          escHtml(pt.week.shortLabel + " · week of " + pt.week.dateLabel) +
          "</span>" +
          '<strong class="chart-readout-val">' +
          escHtml(valStr) +
          "</strong>" +
          '<span class="chart-readout-sub">' +
          escHtml(pt.sub) +
          "</span>";
      } else {
        inspectHtml = '<span class="chart-readout-sub">Weekly progression updates as you log sessions</span>';
      }

      // Exercise dropdown options for "By Exercise" mode
      var exOptionsHtml = "";
      if (metric === "exercise") {
        var loggedIds = Object.keys(history.prs);
        var sortedEx = plan.exercises.slice().sort(function (a, b) {
          var al = loggedIds.indexOf(a.id) !== -1 ? 0 : 1;
          var bl = loggedIds.indexOf(b.id) !== -1 ? 0 : 1;
          if (al !== bl) return al - bl;
          return a.dayNum - b.dayNum;
        });
        exOptionsHtml =
          '<select class="ledger-ex-select" data-chart-exercise aria-label="Select exercise for e1RM chart">' +
          sortedEx
            .map(function (ex) {
              var hasData = !!history.prs[ex.id];
              var sel = ex.id === chartRes.exId ? " selected" : "";
              return (
                '<option value="' +
                escHtml(ex.id) +
                '"' +
                sel +
                ">" +
                escHtml(ex.day + " · " + ex.name + (hasData ? "" : " (no logs)")) +
                "</option>"
              );
            })
            .join("") +
          "</select>";
      }

      // KPI Strip
      var ksiDeltaHtml =
        history.ksiDelta !== null
          ? '<span class="kpi-delta ' +
            (history.ksiDelta >= 0 ? "is-up" : "is-down") +
            '">' +
            (history.ksiDelta >= 0 ? "+" : "") +
            fmtNum(history.ksiDelta, 1) +
            " vs " +
            escHtml(history.firstKsiLabel) +
            "</span>"
          : '<span class="kpi-sub">100 = v5 baseline</span>';

      var bwDeltaHtml =
        history.bwDelta !== null
          ? '<span class="kpi-sub">' +
            (history.bwDelta > 0 ? "+" : "") +
            fmtNum(history.bwDelta, 1) +
            " kg vs start</span>"
          : '<span class="kpi-sub">' +
            (state.weighIns.length ? state.weighIns.length + " weigh-in" : "Default 85kg") +
            "</span>";

      // 6-Day Cycle Strip
      var cycleHtml = ["D1", "D2", "D3", "D4", "D5", "D6"]
        .map(function (code) {
          var ds = history.dayStats[code];
          var avgKsi = ds.ksiCount > 0 ? fmtNum(ds.ksiSum / ds.ksiCount, 0) : "—";
          var isNext = code === history.nextDayCode;
          var targetAnchor = "#day-" + code.slice(1) + "-";
          var sec = Object.keys(plan.sections).find(function (k) {
            return plan.sections[k].day === code;
          });
          var href = sec ? "#" + sec : targetAnchor;
          return (
            '<a class="cycle-card' +
            (isNext ? " is-next" : "") +
            (ds.count > 0 ? " has-logs" : "") +
            '" href="' +
            escHtml(href) +
            '">' +
            '<div class="cycle-top"><span class="cycle-code">' +
            code +
            '</span><span class="cycle-name">' +
            DAY_SHORT_NAMES[code] +
            "</span>" +
            (isNext ? '<span class="cycle-next-tag">Next</span>' : "") +
            "</div>" +
            '<div class="cycle-meta"><span>' +
            escHtml(daysAgoLabel(ds.lastDate)) +
            '</span><span>' +
            ds.count +
            '× · KSI ' +
            avgKsi +
            "</span></div></a>"
          );
        })
        .join("");

      // Bottom Tab Content: PRs or Session History
      var bottomHtml = "";
      if (tab === "prs") {
        var prList = Object.keys(history.prs)
          .map(function (k) {
            return history.prs[k];
          })
          .sort(function (a, b) {
            return b.bestScore - a.bestScore;
          });
        if (!prList.length) {
          bottomHtml =
            '<p class="ledger-empty-note">Personal Bests populate automatically as you log sessions. Click any exercise row here later to jump straight to its weekly e1RM curve.</p>';
        } else {
          bottomHtml =
            '<div class="ledger-table-wrap"><table class="ledger-table">' +
            "<thead><tr><th>Day</th><th>Exercise</th><th>Best Load</th><th>Best Reps</th><th>Peak e1RM</th><th>Best KSI</th><th>Last</th></tr></thead><tbody>" +
            prList
              .map(function (p) {
                var repTxt = p.mode === "sec" ? p.bestReps + "s" : p.bestReps + (p.perSide ? "/s" : "");
                return (
                  '<tr class="pr-row" data-inspect-ex="' +
                  escHtml(p.id) +
                  '" title="Plot weekly e1RM progression for ' +
                  escHtml(p.name) +
                  '">' +
                  '<td class="mono">' +
                  escHtml(p.day) +
                  "</td>" +
                  '<td class="pr-name">' +
                  escHtml(p.name) +
                  "</td>" +
                  '<td class="mono">' +
                  escHtml(p.bestWeightLabel) +
                  "</td>" +
                  '<td class="mono">' +
                  escHtml(repTxt) +
                  "</td>" +
                  '<td class="mono strong">' +
                  fmtNum(p.bestE1rm, 1) +
                  " kg</td>" +
                  '<td class="mono accent">' +
                  fmtNum(p.bestScore, 1) +
                  "</td>" +
                  '<td class="mono muted">' +
                  escHtml(daysAgoLabel(p.lastDate)) +
                  "</td></tr>"
                );
              })
              .join("") +
            "</tbody></table></div>";
        }
      } else {
        var revSessions = state.sessions.slice().reverse();
        if (!revSessions.length) {
          bottomHtml =
            '<p class="ledger-empty-note">No logged sessions yet. Complete your sets and click <strong>Log Session</strong> above to archive your workout.</p>';
        } else {
          bottomHtml =
            '<div class="ledger-history-list">' +
            revSessions
              .slice(0, 30)
              .map(function (s) {
                var isExp = !!expandedSessionIds[s.id];
                var isEditing = editingSessionId === s.id && editDraft;
                var dayTag = s.days && s.days.length ? s.days.join("+") : "Mobility";
                var exKeys = s.exercises ? Object.keys(s.exercises) : [];
                var detailHtml = "";
                if (isEditing) {
                  detailHtml = buildSessionEditorHtml(editDraft);
                } else if (isExp && exKeys.length) {
                  detailHtml =
                    '<div class="hist-detail">' +
                    exKeys
                      .map(function (ek) {
                        var er = s.exercises[ek];
                        var setTxt = er.sets
                          .map(function (st) {
                            return (
                              fmtWeightBadge(er.isBodyweight, st.bells, st.weightKg) +
                              "×" +
                              (er.mode === "sec" ? st.reps + "s" : st.reps)
                            );
                          })
                          .join(", ");
                        return (
                          '<div class="hist-ex-line"><span class="hist-ex-name">' +
                          escHtml(er.name) +
                          '</span><span class="hist-ex-sets">' +
                          escHtml(setTxt) +
                          '</span><span class="hist-ex-ksi">KSI ' +
                          fmtNum(er.score, 0) +
                          "</span></div>"
                        );
                      })
                      .join("") +
                    "</div>";
                }
                return (
                  '<div class="hist-item' +
                  (isEditing ? " is-editing" : "") +
                  '">' +
                  '<div class="hist-row">' +
                  '<button type="button" class="hist-expand-btn" data-expand-sess="' +
                  escHtml(s.id) +
                  '" aria-expanded="' +
                  String(isExp || isEditing) +
                  '">' +
                  '<span class="hist-date">' +
                  escHtml(formatShortDate(s.date)) +
                  '</span>' +
                  '<span class="hist-day-pill">' +
                  escHtml(dayTag) +
                  "</span>" +
                  '<span class="hist-metrics">' +
                  s.totalSets +
                  " sets · " +
                  fmtVolume(s.tonnageKg) +
                  (s.ksi !== null ? " · <strong>KSI " + fmtNum(s.ksi, 1) + "</strong>" : "") +
                  (s.bodyweightKg ? " · " + fmtNum(s.bodyweightKg, 1) + "kg BW" : "") +
                  "</span>" +
                  '<span class="hist-caret">' +
                  (isExp || isEditing ? "▴" : "▾") +
                  "</span>" +
                  "</button>" +
                  '<button type="button" class="hist-edit-btn' +
                  (isEditing ? " is-active" : "") +
                  '" data-edit-sess="' +
                  escHtml(s.id) +
                  '" title="Edit logged session">' +
                  (isEditing ? "Editing" : "Edit") +
                  "</button>" +
                  '<button type="button" class="hist-del-btn" data-del-sess="' +
                  escHtml(s.id) +
                  '" title="Delete this logged session" aria-label="Delete session from ' +
                  escHtml(s.date) +
                  '">×</button>' +
                  "</div>" +
                  detailHtml +
                  "</div>"
                );
              })
              .join("") +
            "</div>";
        }
      }

      drawer.innerHTML =
        '<div class="ledger-kpis">' +
        '  <div class="kpi-tile">' +
        '    <span class="kpi-label">Strength Index (KSI)</span>' +
        '    <span class="kpi-value accent">' +
        (history.latestKsi !== null ? fmtNum(history.latestKsi, 1) : "—") +
        "</span>" +
        ksiDeltaHtml +
        "  </div>" +
        '  <div class="kpi-tile">' +
        '    <span class="kpi-label">Sessions &amp; Cadence</span>' +
        '    <span class="kpi-value">' +
        history.totalSessions +
        "</span>" +
        '    <span class="kpi-sub">' +
        history.sessionsThisWeek +
        "/6 this wk · " +
        history.weekStreak +
        "w streak</span>" +
        "  </div>" +
        '  <div class="kpi-tile">' +
        '    <span class="kpi-label">Lifetime Volume</span>' +
        '    <span class="kpi-value">' +
        fmtVolume(history.lifetimeTonnage) +
        "</span>" +
        '    <span class="kpi-sub">' +
        fmtNum(history.lifetimeSets, 0) +
        " sets · " +
        fmtNum(history.lifetimeReps, 0) +
        " reps</span>" +
        "  </div>" +
        '  <div class="kpi-tile">' +
        '    <span class="kpi-label">Bodyweight</span>' +
        '    <span class="kpi-value gold">' +
        (history.latestBw !== null ? fmtNum(history.latestBw, 1) + " kg" : fmtNum(state.active.bodyweightKg, 1) + " kg") +
        "</span>" +
        bwDeltaHtml +
        "  </div>" +
        "</div>" +
        '<div class="ledger-chart-box">' +
        '  <div class="ledger-chart-head">' +
        '    <div class="chart-tabs" role="tablist" aria-label="Progression chart metric">' +
        '      <button type="button" class="chart-tab' +
        (metric === "ksi" ? " is-active" : "") +
        '" data-chart-metric="ksi">Strength (KSI)</button>' +
        '      <button type="button" class="chart-tab' +
        (metric === "volume" ? " is-active" : "") +
        '" data-chart-metric="volume">Volume (kg)</button>' +
        '      <button type="button" class="chart-tab' +
        (metric === "bodyweight" ? " is-active" : "") +
        '" data-chart-metric="bodyweight">Bodyweight</button>' +
        '      <button type="button" class="chart-tab' +
        (metric === "exercise" ? " is-active" : "") +
        '" data-chart-metric="exercise">By Exercise</button>' +
        "    </div>" +
        '    <div class="chart-right-controls">' +
        exOptionsHtml +
        '      <div class="chart-range" aria-label="Time window">' +
        ["8w", "12w", "16w", "all"]
          .map(function (r) {
            return (
              '<button type="button" class="range-chip' +
              (range === r ? " is-active" : "") +
              '" data-chart-range="' +
              r +
              '">' +
              r.toUpperCase() +
              "</button>"
            );
          })
          .join("") +
        "      </div>" +
        "    </div>" +
        "  </div>" +
        '  <div class="chart-readout">' +
        inspectHtml +
        "</div>" +
        '  <div class="ledger-svg-wrap">' +
        chartRes.html +
        "</div>" +
        '  <p class="ledger-formula-note"><strong>Formula:</strong> <code>KSI = 100 × (0.70 · e1RM/plan + 0.30 · volume/plan)</code> using Epley <code>e1RM = L × (1 + r/30)</code>. <strong>100</strong> equals Kettlegrok v5 midpoint across all 6 days (kettlebell load + biomechanical bodyweight % + timed hold tension).</p>' +
        "</div>" +
        '<div class="ledger-cycle-wrap">' +
        '  <div class="ledger-subhead">6-Day Cycle Cadence</div>' +
        '  <div class="ledger-cycle-grid">' +
        cycleHtml +
        "</div>" +
        "</div>" +
        '<div class="ledger-records">' +
        '  <div class="ledger-records-head">' +
        '    <div class="chart-tabs">' +
        '      <button type="button" class="chart-tab' +
        (tab === "prs" ? " is-active" : "") +
        '" data-ledger-tab="prs">Personal Bests (' +
        Object.keys(history.prs).length +
        ")</button>" +
        '      <button type="button" class="chart-tab' +
        (tab === "history" ? " is-active" : "") +
        '" data-ledger-tab="history">Session Log (' +
        history.totalSessions +
        ")</button>" +
        "    </div>" +
        "  </div>" +
        bottomHtml +
        "</div>" +
        '<div class="ledger-footer">' +
        '  <div class="ledger-footer-group">' +
        '    <button type="button" class="gym-mini-btn" data-export-json>Export JSON</button>' +
        '    <label class="gym-mini-btn ledger-import-label" title="Validate and merge/replace from an exported JSON file">Import / Merge JSON<input type="file" accept="application/json,.json" data-import-json hidden /></label>' +
        '    <button type="button" class="gym-mini-btn' +
        (rawOpen ? " is-active" : "") +
        '" data-toggle-raw aria-expanded="' +
        String(rawOpen) +
        '">Raw Data / Validate</button>' +
        '    <button type="button" class="gym-mini-btn" data-reset-defaults title="Restore remembered exercise weights & reps back to verbatim Kettlegrok v5 plan">Restore v5 defaults</button>' +
        "  </div>" +
        '  <div class="ledger-footer-group">' +
        '    <button type="button" class="gym-mini-btn gym-mini-danger' +
        (clearHistoryArmed ? " is-armed" : "") +
        '" data-clear-history>' +
        (clearHistoryArmed ? "Confirm Erase All Stats?" : "Erase All History") +
        "</button>" +
        "  </div>" +
        "</div>" +
        buildRawPanelHtml();

      // Wire interactive events inside drawer
      drawer.querySelectorAll("[data-chart-metric]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          state.prefs.chartMetric = btn.getAttribute("data-chart-metric");
          inspectedChartIdx = null;
          saveState(state);
          renderLedgerDrawer(history);
        });
      });

      drawer.querySelectorAll("[data-chart-range]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          state.prefs.chartRange = btn.getAttribute("data-chart-range");
          inspectedChartIdx = null;
          saveState(state);
          renderLedgerDrawer(history);
        });
      });

      var exSelect = drawer.querySelector("[data-chart-exercise]");
      if (exSelect) {
        exSelect.addEventListener("change", function () {
          state.prefs.chartExercise = exSelect.value;
          inspectedChartIdx = null;
          saveState(state);
          renderLedgerDrawer(history);
        });
      }

      drawer.querySelectorAll("[data-chart-idx]").forEach(function (el) {
        function pick() {
          var idx = parseInt(el.getAttribute("data-chart-idx"), 10);
          if (!isFinite(idx) || !chartRes.points[idx]) return;
          inspectedChartIdx = idx;
          var pt = chartRes.points[idx];
          var readoutEl = drawer.querySelector(".chart-readout");
          if (readoutEl) {
            var valStr =
              metric === "ksi"
                ? "KSI " + fmtNum(pt.val, 1)
                : metric === "volume"
                ? fmtVolume(pt.val)
                : metric === "bodyweight"
                ? fmtNum(pt.val, 1) + " kg"
                : "e1RM " + fmtNum(pt.val, 1) + " kg";
            readoutEl.innerHTML =
              '<span class="chart-readout-week">' +
              escHtml(pt.week.shortLabel + " · week of " + pt.week.dateLabel) +
              "</span>" +
              '<strong class="chart-readout-val">' +
              escHtml(valStr) +
              "</strong>" +
              '<span class="chart-readout-sub">' +
              escHtml(pt.sub) +
              "</span>";
          }
          drawer.querySelectorAll("[data-chart-idx]").forEach(function (other) {
            var on = parseInt(other.getAttribute("data-chart-idx"), 10) === idx;
            other.classList.toggle("is-selected", on);
            var dot = other.querySelector(".chart-dot");
            if (dot) dot.setAttribute("r", on ? "5.2" : "3.8");
          });
        }
        el.addEventListener("click", pick);
        el.addEventListener("mouseenter", pick);
        el.addEventListener("focus", pick);
        el.addEventListener("keydown", function (e) {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            pick();
          }
        });
      });

      drawer.querySelectorAll("[data-ledger-tab]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          state.prefs.ledgerTab = btn.getAttribute("data-ledger-tab");
          saveState(state);
          renderLedgerDrawer(history);
        });
      });

      drawer.querySelectorAll("[data-inspect-ex]").forEach(function (tr) {
        tr.addEventListener("click", function () {
          state.prefs.chartMetric = "exercise";
          state.prefs.chartExercise = tr.getAttribute("data-inspect-ex");
          inspectedChartIdx = null;
          saveState(state);
          renderLedgerDrawer(history);
          var chartBox = drawer.querySelector(".ledger-chart-box");
          if (chartBox && typeof chartBox.scrollIntoView === "function") {
            chartBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        });
      });

      drawer.querySelectorAll("[data-expand-sess]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var sid = btn.getAttribute("data-expand-sess");
          expandedSessionIds[sid] = !expandedSessionIds[sid];
          renderLedgerDrawer(history);
        });
      });

      drawer.querySelectorAll("[data-edit-sess]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var sid = btn.getAttribute("data-edit-sess");
          if (editingSessionId === sid) {
            editingSessionId = null;
            editDraft = null;
          } else {
            var target = state.sessions.find(function (s) {
              return s.id === sid;
            });
            if (!target) return;
            editingSessionId = sid;
            editDraft = cloneJson(target);
            if (!editDraft.exercises || typeof editDraft.exercises !== "object") {
              editDraft.exercises = {};
            }
          }
          renderLedgerDrawer(history);
        });
      });

      // Wire inline Session Editor controls when editing a saved session
      if (editingSessionId && editDraft) {
        var edDate = drawer.querySelector("[data-edit-date]");
        if (edDate) {
          edDate.addEventListener("change", function () {
            if (isValidIsoDate(edDate.value)) {
              editDraft.date = edDate.value;
              renderLedgerDrawer(history);
            }
          });
        }
        var edBw = drawer.querySelector("[data-edit-bw]");
        if (edBw) {
          edBw.addEventListener("change", function () {
            editDraft.bodyweightKg = Math.round(clampNum(edBw.value, 30, 250, state.active.bodyweightKg) * 10) / 10;
            renderLedgerDrawer(history);
          });
        }
        var edWu = drawer.querySelector("[data-edit-wu]");
        if (edWu) {
          edWu.addEventListener("change", function () {
            editDraft.warmupDone = Math.round(clampNum(edWu.value, 0, 6, 0));
          });
        }
        var edCd = drawer.querySelector("[data-edit-cd]");
        if (edCd) {
          edCd.addEventListener("change", function () {
            editDraft.cooldownDone = Math.round(clampNum(edCd.value, 0, 6, 0));
          });
        }

        drawer.querySelectorAll("[data-edit-bells]").forEach(function (b) {
          b.addEventListener("click", function () {
            var ek = b.getAttribute("data-edit-bells");
            var idx = parseInt(b.getAttribute("data-edit-sidx"), 10);
            var st = editDraft.exercises[ek] && editDraft.exercises[ek].sets[idx];
            if (!st) return;
            st.bells = st.bells === 2 ? 1 : 2;
            renderLedgerDrawer(history);
          });
        });

        drawer.querySelectorAll("[data-edit-w]").forEach(function (inp) {
          inp.addEventListener("change", function () {
            var ek = inp.getAttribute("data-edit-w");
            var idx = parseInt(inp.getAttribute("data-edit-sidx"), 10);
            var st = editDraft.exercises[ek] && editDraft.exercises[ek].sets[idx];
            if (!st) return;
            st.weightKg = Math.round(clampNum(inp.value, 0, 200, st.weightKg) * 10) / 10;
            renderLedgerDrawer(history);
          });
        });

        drawer.querySelectorAll("[data-edit-r]").forEach(function (inp) {
          inp.addEventListener("change", function () {
            var ek = inp.getAttribute("data-edit-r");
            var idx = parseInt(inp.getAttribute("data-edit-sidx"), 10);
            var st = editDraft.exercises[ek] && editDraft.exercises[ek].sets[idx];
            if (!st) return;
            st.reps = Math.round(clampNum(inp.value, 1, 300, st.reps));
            renderLedgerDrawer(history);
          });
        });

        drawer.querySelectorAll("[data-edit-add-set]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            var ek = btn.getAttribute("data-edit-add-set");
            var er = editDraft.exercises[ek];
            if (!er || er.sets.length >= 8) return;
            var last = er.sets[er.sets.length - 1] || { reps: 10, weightKg: 0, bells: 0 };
            er.sets.push({ reps: last.reps, weightKg: last.weightKg, bells: last.bells });
            renderLedgerDrawer(history);
          });
        });

        drawer.querySelectorAll("[data-edit-rm-set]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            var ek = btn.getAttribute("data-edit-rm-set");
            var idx = parseInt(btn.getAttribute("data-edit-sidx"), 10);
            var er = editDraft.exercises[ek];
            if (!er || er.sets.length <= 1) return;
            er.sets.splice(idx, 1);
            renderLedgerDrawer(history);
          });
        });

        drawer.querySelectorAll("[data-edit-rm-ex]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            var ek = btn.getAttribute("data-edit-rm-ex");
            delete editDraft.exercises[ek];
            renderLedgerDrawer(history);
          });
        });

        var addExBtn = drawer.querySelector("[data-edit-add-ex-btn]");
        var addExSel = drawer.querySelector("[data-edit-add-ex-select]");
        if (addExBtn && addExSel) {
          addExBtn.addEventListener("click", function () {
            var ex = plan.exercisesById[addExSel.value];
            if (!ex) return;
            var cfg = getStartingConfig(state, ex);
            var sets = [];
            for (var i = 0; i < cfg.setCount; i++) {
              sets.push({ reps: cfg.reps, weightKg: cfg.weightKg, bells: cfg.bells });
            }
            editDraft.exercises[ex.id] = {
              name: ex.name,
              day: ex.day,
              mode: ex.mode,
              perSide: ex.perSide,
              isBodyweight: ex.isBodyweight,
              sets: sets
            };
            renderLedgerDrawer(history);
          });
        }

        var saveEditBtn = drawer.querySelector("[data-edit-save]");
        if (saveEditBtn) {
          saveEditBtn.addEventListener("click", function () {
            var recomputed = recalculateSession(editDraft, plan);
            recomputed.updatedAt = new Date().toISOString();
            var idx = state.sessions.findIndex(function (s) {
              return s.id === editingSessionId;
            });
            if (idx >= 0) {
              state.sessions[idx] = recomputed;
              state.sessions.sort(function (a, b) {
                var ta = a.ts || a.date;
                var tb = b.ts || b.date;
                return ta < tb ? -1 : ta > tb ? 1 : 0;
              });
            }
            // Keep weighIns aligned for that date if bodyweight was updated
            if (recomputed.bodyweightKg) {
              var wiIdx = state.weighIns.findIndex(function (w) {
                return w.date === recomputed.date;
              });
              var wiEntry = { date: recomputed.date, ts: recomputed.updatedAt, kg: recomputed.bodyweightKg };
              if (wiIdx >= 0) state.weighIns[wiIdx] = wiEntry;
              else {
                state.weighIns.push(wiEntry);
                state.weighIns.sort(function (a, b) {
                  return a.date < b.date ? -1 : a.date > b.date ? 1 : 0;
                });
              }
            }
            editingSessionId = null;
            editDraft = null;
            saveState(state);
            inspectedChartIdx = null;
            syncAllUI();
            showToast(
              "Saved edits (" +
                formatShortDate(recomputed.date) +
                " · " +
                recomputed.totalSets +
                " sets" +
                (recomputed.ksi !== null ? " · KSI " + fmtNum(recomputed.ksi, 1) : "") +
                ").",
              "accent"
            );
          });
        }

        var cancelEditBtn = drawer.querySelector("[data-edit-cancel]");
        if (cancelEditBtn) {
          cancelEditBtn.addEventListener("click", function () {
            editingSessionId = null;
            editDraft = null;
            renderLedgerDrawer(history);
          });
        }
      }

      drawer.querySelectorAll("[data-del-sess]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var sid = btn.getAttribute("data-del-sess");
          if (btn.getAttribute("data-armed") !== "true") {
            btn.setAttribute("data-armed", "true");
            btn.textContent = "Del?";
            btn.classList.add("is-armed");
            return;
          }
          if (editingSessionId === sid) {
            editingSessionId = null;
            editDraft = null;
          }
          state.sessions = state.sessions.filter(function (s) {
            return s.id !== sid;
          });
          saveState(state);
          inspectedChartIdx = null;
          syncAllUI();
          showToast("Removed logged session.", "stamp");
        });
      });

      var exportBtn = drawer.querySelector("[data-export-json]");
      if (exportBtn) {
        exportBtn.addEventListener("click", function () {
          var blob = new Blob([JSON.stringify(state, null, 2)], { type: "application/json" });
          var url = URL.createObjectURL(blob);
          var a = document.createElement("a");
          a.href = url;
          a.download = "kettlegrok-ledger-" + todayIso() + ".json";
          document.body.appendChild(a);
          a.click();
          document.body.removeChild(a);
          URL.revokeObjectURL(url);
          showToast("Exported Kettlegrok ledger JSON backup.", "accent");
        });
      }

      var importInput = drawer.querySelector("[data-import-json]");
      if (importInput) {
        importInput.addEventListener("change", function () {
          var file = importInput.files && importInput.files[0];
          if (!file) return;
          var reader = new FileReader();
          reader.onload = function () {
            rawOpen = true;
            rawText = String(reader.result || "");
            rawSourceLabel = "File: " + file.name;
            disarmRawReplace();
            renderLedgerDrawer(history);
            var panel = drawer.querySelector("[data-raw-panel]");
            if (panel && typeof panel.scrollIntoView === "function") {
              panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
            }
          };
          reader.readAsText(file);
        });
      }

      var toggleRawBtn = drawer.querySelector("[data-toggle-raw]");
      if (toggleRawBtn) {
        toggleRawBtn.addEventListener("click", function () {
          rawOpen = !rawOpen;
          disarmRawReplace();
          if (rawOpen) {
            rawText = JSON.stringify(state, null, 2);
            rawSourceLabel = "Current ledger";
          }
          renderLedgerDrawer(history);
        });
      }

      // Wire Raw Data & Validator Panel
      if (rawOpen) {
        var rawTa = drawer.querySelector("[data-raw-textarea]");
        var runLiveValidation = function () {
          var res = validateRawLedgerText(rawText, plan, state, rawRecalc);
          renderRawValidationBanner(drawer, res);
          return res;
        };
        runLiveValidation();

        if (rawTa) {
          rawTa.addEventListener("input", function () {
            rawText = rawTa.value;
            disarmRawReplace();
            var repBtn = drawer.querySelector("[data-raw-replace]");
            if (repBtn) {
              repBtn.classList.remove("is-armed");
              repBtn.textContent = "Replace All";
            }
            if (rawValidateTimerId !== null) clearTimeout(rawValidateTimerId);
            rawValidateTimerId = window.setTimeout(runLiveValidation, 180);
          });
        }

        var rawRecalcCb = drawer.querySelector("[data-raw-recalc]");
        if (rawRecalcCb) {
          rawRecalcCb.addEventListener("change", function () {
            rawRecalc = !!rawRecalcCb.checked;
            runLiveValidation();
          });
        }

        var rawFmtBtn = drawer.querySelector("[data-raw-format]");
        if (rawFmtBtn) {
          rawFmtBtn.addEventListener("click", function () {
            try {
              rawText = JSON.stringify(JSON.parse(rawText), null, 2);
              if (rawTa) rawTa.value = rawText;
              runLiveValidation();
            } catch (e) {
              runLiveValidation();
            }
          });
        }

        var rawCopyBtn = drawer.querySelector("[data-raw-copy]");
        if (rawCopyBtn) {
          rawCopyBtn.addEventListener("click", function () {
            if (navigator.clipboard && navigator.clipboard.writeText) {
              navigator.clipboard.writeText(rawText).then(
                function () {
                  showToast("Copied ledger JSON to clipboard.", "accent");
                },
                function () {
                  showToast("Copy blocked by browser — select and copy from the editor.", "stamp");
                }
              );
            } else if (rawTa) {
              rawTa.select();
              try {
                document.execCommand("copy");
                showToast("Copied ledger JSON to clipboard.", "accent");
              } catch (e) {
                showToast("Select and copy the JSON directly.", "stamp");
              }
            }
          });
        }

        var rawReloadBtn = drawer.querySelector("[data-raw-reload]");
        if (rawReloadBtn) {
          rawReloadBtn.addEventListener("click", function () {
            rawText = JSON.stringify(state, null, 2);
            rawSourceLabel = "Current ledger";
            disarmRawReplace();
            if (rawTa) rawTa.value = rawText;
            runLiveValidation();
          });
        }

        var rawCloseBtn = drawer.querySelector("[data-raw-close]");
        if (rawCloseBtn) {
          rawCloseBtn.addEventListener("click", function () {
            rawOpen = false;
            disarmRawReplace();
            renderLedgerDrawer(history);
          });
        }

        var rawMergeBtn = drawer.querySelector("[data-raw-merge]");
        if (rawMergeBtn) {
          rawMergeBtn.addEventListener("click", function () {
            var res = runLiveValidation();
            if (!res.ok) return;
            var mergedOut = mergeLedgerStates(state, res.normalized, plan, false);
            state = mergedOut.mergedState;
            plan.exercises.forEach(function (ex) {
              ensureExerciseState(state, ex);
            });
            saveState(state);
            rawText = JSON.stringify(state, null, 2);
            rawSourceLabel = "Current ledger (consolidated)";
            disarmRawReplace();
            inspectedChartIdx = null;
            syncAllUI();
            showToast(
              "Consolidated ledger: +" +
                mergedOut.stats.addedSessions +
                " sessions, " +
                mergedOut.stats.updatedSessions +
                " updated, +" +
                mergedOut.stats.addedWeighIns +
                " weigh-ins (" +
                mergedOut.stats.totalSessions +
                " total).",
              "accent"
            );
          });
        }

        var rawReplaceBtn = drawer.querySelector("[data-raw-replace]");
        if (rawReplaceBtn) {
          rawReplaceBtn.addEventListener("click", function () {
            var res = runLiveValidation();
            if (!res.ok) return;
            if (!rawReplaceArmed) {
              rawReplaceArmed = true;
              rawReplaceBtn.classList.add("is-armed");
              rawReplaceBtn.textContent = "Confirm Replace All?";
              rawReplaceTimerId = window.setTimeout(function () {
                disarmRawReplace();
                var rb = drawer.querySelector("[data-raw-replace]");
                if (rb) {
                  rb.classList.remove("is-armed");
                  rb.textContent = "Replace All";
                }
              }, 5500);
              return;
            }
            disarmRawReplace();
            state = res.normalized;
            plan.exercises.forEach(function (ex) {
              ensureExerciseState(state, ex);
            });
            saveState(state);
            rawText = JSON.stringify(state, null, 2);
            rawSourceLabel = "Current ledger";
            inspectedChartIdx = null;
            syncAllUI();
            showToast(
              "Replaced ledger with validated JSON (" + state.sessions.length + " sessions, " + state.weighIns.length + " weigh-ins).",
              "accent"
            );
          });
        }
      }

      var resetDefsBtn = drawer.querySelector("[data-reset-defaults]");
      if (resetDefsBtn) {
        resetDefsBtn.addEventListener("click", function () {
          state.defaults = {};
          clearActiveStateOnly();
          saveState(state);
          syncAllUI();
          showToast("Restored all exercise weights & reps to Kettlegrok v5 defaults.", "accent");
        });
      }

      var clearHistBtn = drawer.querySelector("[data-clear-history]");
      if (clearHistBtn) {
        clearHistBtn.addEventListener("click", function () {
          if (!clearHistoryArmed) {
            clearHistoryArmed = true;
            renderLedgerDrawer(history);
            clearHistoryTimerId = window.setTimeout(function () {
              disarmClearHistory();
              renderLedgerDrawer(computeHistoryStats(plan, state));
            }, 5500);
          } else {
            disarmClearHistory();
            state.sessions = [];
            state.weighIns = [];
            saveState(state);
            inspectedChartIdx = null;
            syncAllUI();
            showToast("Erased all committed session history and weigh-ins.", "stamp");
          }
        });
      }
    }

    function syncLedgerAndBadges() {
      var summary = computeActiveSummary(plan, state);
      var history = computeHistoryStats(plan, state);

      // Update simple rows & section progress badges
      plan.simple.forEach(function (item) {
        var ui = simpleUI[item.id];
        if (!ui) return;
        var done = !!state.active.simple[item.id];
        ui.btn.classList.toggle("is-done", done);
        ui.btn.setAttribute("aria-pressed", String(done));
        ui.row.classList.toggle("is-row-done", done);
      });

      Object.keys(sectionBadgeUI).forEach(function (secId) {
        var b = sectionBadgeUI[secId];
        var done = 0;
        b.secInfo.items.forEach(function (it) {
          if (state.active.simple[it.id]) done += 1;
        });
        var total = b.secInfo.items.length;
        b.badge.textContent = done + "/" + total;
        b.badge.classList.toggle("is-complete", done === total && total > 0);
        b.toggleAllBtn.textContent = done === total ? "Clear" : "Tick all";

        var jumpLink = document.querySelector('.gym-jump a[href="#' + secId + '"]');
        if (jumpLink) {
          jumpLink.setAttribute("data-progress", done === total ? "done" : done > 0 ? "partial" : "");
        }
      });

      // Update Day section badges & sticky jump pills
      Object.keys(daySummaryUI).forEach(function (dayCode) {
        var dUI = daySummaryUI[dayCode];
        var setsDone = 0;
        var setsTotal = 0;
        var scores = [];
        dUI.secInfo.items.forEach(function (ex) {
          var entry = ensureExerciseState(state, ex);
          setsTotal += entry.sets.length;
          var ev = evaluateExerciseSets(ex, entry.sets, summary.bwKg);
          setsDone += ev.doneCount;
          if (ev.score !== null) scores.push(ev.score);
        });
        dUI.badge.textContent = setsDone + "/" + setsTotal + " sets";
        dUI.badge.classList.toggle("is-complete", setsDone === setsTotal && setsTotal > 0);
        if (scores.length) {
          var avg = scores.reduce(function (a, b) {
            return a + b;
          }, 0) / scores.length;
          dUI.ksiTag.hidden = false;
          dUI.ksiTag.textContent = "KSI " + fmtNum(avg, 0);
        } else {
          dUI.ksiTag.hidden = true;
        }

        var jumpLink = document.querySelector('.gym-jump a[href="#' + dUI.secInfo.id + '"]');
        if (jumpLink) {
          jumpLink.setAttribute("data-progress", setsDone === setsTotal && setsTotal > 0 ? "done" : setsDone > 0 ? "partial" : "");
        }
      });

      // Update Session Bar live telemetry
      var liveEl = ledgerMount.querySelector("[data-session-live]");
      if (liveEl) {
        var dayPrefix = summary.activeDays.length ? summary.activeDays.join("+") : "Ready";
        var setRatio = summary.targetSets > 0 ? summary.totalSets + "/" + summary.targetSets : String(summary.totalSets);
        liveEl.innerHTML =
          '<span class="live-day-pill' +
          (summary.hasAnyTick ? " is-active" : "") +
          '">' +
          escHtml(dayPrefix) +
          "</span>" +
          '<span class="live-stat"><strong>' +
          escHtml(setRatio) +
          "</strong> sets</span>" +
          '<span class="live-sep" aria-hidden="true">&middot;</span>' +
          '<span class="live-stat"><strong>' +
          fmtNum(summary.totalReps, 0) +
          "</strong> reps" +
          (summary.totalSeconds > 0 ? " +" + summary.totalSeconds + "s" : "") +
          "</span>" +
          '<span class="live-sep" aria-hidden="true">&middot;</span>' +
          '<span class="live-stat"><strong>' +
          fmtVolume(summary.tonnageKg) +
          "</strong></span>" +
          (summary.ksi !== null
            ? '<span class="live-sep" aria-hidden="true">&middot;</span><span class="live-stat live-ksi">KSI <strong>' +
              fmtNum(summary.ksi, 1) +
              "</strong></span>"
            : "");
      }

      var bwInput = ledgerMount.querySelector("#gym-bw-input");
      if (bwInput && document.activeElement !== bwInput) {
        bwInput.value = String(state.active.bodyweightKg);
      }

      var logBtn = ledgerMount.querySelector("[data-log-session]");
      if (logBtn) {
        logBtn.disabled = !summary.hasAnyTick;
      }

      var countEl = ledgerMount.querySelector("[data-ledger-count]");
      if (countEl) {
        countEl.textContent = String(history.totalSessions);
      }

      var toggleBtn = ledgerMount.querySelector("[data-toggle-ledger]");
      if (toggleBtn) {
        toggleBtn.setAttribute("aria-expanded", String(!!state.prefs.ledgerOpen));
        toggleBtn.classList.toggle("is-open", !!state.prefs.ledgerOpen);
        var caret = toggleBtn.querySelector(".ledger-caret");
        if (caret) caret.textContent = state.prefs.ledgerOpen ? "▴" : "▾";
      }

      syncResetBtn();
      renderLedgerDrawer(history);
    }

    function syncAllUI() {
      var history = computeHistoryStats(plan, state);
      plan.exercises.forEach(function (ex) {
        syncExerciseRow(ex, history);
      });
      syncLedgerAndBadges();
    }

    // Boot
    buildLedgerShell();
    enhanceSimpleTables();
    enhanceDayTables();
    syncAllUI();
  }

  document.addEventListener("DOMContentLoaded", initGymTracker);
})();
