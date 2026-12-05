/* Neoxone Egregore — Zero-dependency 3D Canvas Astrolabe, 2D Explorer & Mini Constellation */
(() => {
  "use strict";

  const REDUCED = !!matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const TYPES = ["folio", "concept", "reading", "archive"];
  const LABEL = { folio: "Folio", concept: "Concept", reading: "Reading", archive: "Archive" };
  const EDGE_LBL = { wikilink: "wikilink", explores: "explores", shared_clip: "shared clip", cites: "cites", related: "related" };
  const cache = {};
  const themeHooks = [];
  let P = {};

  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  const esc = (s) =>
    String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const nodeColor = (t) => (t === "folio" ? P.stamp : t === "concept" ? P.accent : t === "reading" ? P.read : P.muted);
  const dot = (t) => `<i class="eg-dot eg-d-${esc(t)}" aria-hidden="true"></i>`;
  const badge = (t, txt) => `<span class="eg-bdg eg-b-${esc(t)}">${esc(txt)}</span>`;
  const parseYr = (v, fb) =>
    typeof v === "number" && isFinite(v) ? v : +String(v || "").match(/\b(1\d{3}|20\d{2})\b/)?.[1] || fb;
  const cmpFolio = (a, b) =>
    (b.composed_date || "").localeCompare(a.composed_date || "") ||
    (parseInt(b.folio, 10) || 0) - (parseInt(a.folio, 10) || 0) ||
    a.label.localeCompare(b.label);
  const cmpNbr = (a, b) =>
    b.weight - a.weight ||
    (a.node.type === "folio" && b.node.type === "folio"
      ? cmpFolio(a.node, b.node)
      : a.node.label.localeCompare(b.node.label));

  function readPalette() {
    const r = document.documentElement;
    const cs = getComputedStyle(r);
    const dark = r.getAttribute("data-theme") === "dark";
    const g = (k, fb) => cs.getPropertyValue(k).trim() || fb;
    P = {
      dark,
      bg: g("--bg-elevated", dark ? "#181e1a" : "#fcfaf4"),
      ink: g("--ink", dark ? "#eee8db" : "#1b201c"),
      soft: g("--ink-soft", dark ? "#c2bcb0" : "#434942"),
      muted: g("--ink-muted", dark ? "#9a9588" : "#5d584e"),
      rule: g("--rule-strong", dark ? "#6b766e" : "#877f70"),
      accent: g("--accent", dark ? "#88bbd8" : "#265745"),
      stamp: g("--stamp", dark ? "#e68870" : "#9d3a27"),
      read: g("--gold", dark ? "#e3b24c" : "#7d530a"),
      mono: g("--font-mono", "ui-monospace, monospace")
    };
  }

  function loadGraph(url) {
    if (cache[url]) return cache[url];
    cache[url] = fetch(url, { credentials: "same-origin" })
      .then((res) => {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then((raw) => {
        const nodes = Array.isArray(raw.nodes) ? raw.nodes : [];
        const edges = Array.isArray(raw.edges) ? raw.edges : [];
        const byId = {};
        const adj = {};
        const nLen = nodes.length || 1;
        const phi = Math.PI * (3 - Math.sqrt(5));
        let lo = Infinity;
        let hi = -Infinity;

        nodes.forEach((n, i) => {
          byId[n.id] = n;
          adj[n.id] = [];
          const y = parseYr(n.era_year, parseYr(n.source_start, parseYr(n.composed_date, parseYr(n.year, 2026))));
          n._y = y;
          if (y < lo) lo = y;
          if (y > hi) hi = y;

          if (Array.isArray(n.pos_sphere) && n.pos_sphere.length === 3) {
            n._p0 = n.pos_sphere;
          } else {
            const fy = 1 - (i / Math.max(1, nLen - 1)) * 2;
            const fr = Math.sqrt(Math.max(0, 1 - fy * fy));
            n._p0 = [Math.cos(phi * i) * fr * 0.85, fy * 0.85, Math.sin(phi * i) * fr * 0.85];
          }
          n._p1 =
            Array.isArray(n.pos_strata) && n.pos_strata.length === 3
              ? n.pos_strata
              : [Math.cos(i * 0.85) * 0.65, 0, Math.sin(i * 0.85) * 0.65];
          n._q = [
            n.label,
            n.summary,
            n.creator,
            n.media,
            n.folio,
            n.source_span,
            n.composed_date,
            (n.concepts || []).join(" "),
            n.search_text
          ]
            .join(" ")
            .toLowerCase();
        });

        let eb =
          Array.isArray(raw.era_bounds) && raw.era_bounds.length === 2
            ? [Math.floor(raw.era_bounds[0]), Math.ceil(raw.era_bounds[1])]
            : isFinite(lo)
              ? [Math.floor(lo), Math.ceil(hi)]
              : [2022, 2026];
        if (eb[1] < eb[0]) eb = [eb[1], eb[0]];

        const cleanEdges = [];
        const seen = {};
        const adjMap = {};
        nodes.forEach((n) => { adjMap[n.id] = {}; });
        edges.forEach((e) => {
          const a = byId[e.source];
          const b = byId[e.target];
          if (!a || !b || a === b) return;
          const k = (e.source < e.target ? `${e.source}|${e.target}` : `${e.target}|${e.source}`) + "|" + (e.kind || "");
          if (seen[k]) return;
          seen[k] = 1;
          const ce = { source: a, target: b, kind: e.kind || "related", weight: e.weight || 1 };
          cleanEdges.push(ce);
          if (!adjMap[a.id][b.id] || ce.weight > adjMap[a.id][b.id].weight) {
            adjMap[a.id][b.id] = { node: b, kind: ce.kind, weight: ce.weight };
          }
          if (!adjMap[b.id][a.id] || ce.weight > adjMap[b.id][a.id].weight) {
            adjMap[b.id][a.id] = { node: a, kind: ce.kind, weight: ce.weight };
          }
        });
        nodes.forEach((n) => { adj[n.id] = Object.values(adjMap[n.id]); });

        const SPREAD = 1.6;
        const coreRs = nodes
          .filter((n) => n.type !== "archive")
          .map((n) => Math.hypot(...n._p0))
          .sort((a, b) => a - b);
        const medR = coreRs[Math.floor(coreRs.length / 2)] || 0.5;
        const gamma = medR < 0.42 ? 0.72 : 0.84;
        let maxR = 0.01;
        nodes.forEach((n) => {
          n._deg = Math.max(n.degree || 0, adj[n.id].length);
          const r = Math.hypot(...n._p0);
          if (r > 1e-4) {
            const nr = Math.pow(r, gamma) * SPREAD;
            const f = nr / r;
            n._p0 = [n._p0[0] * f, n._p0[1] * f, n._p0[2] * f];
            if (nr > maxR) maxR = nr;
          }
          n._p1 = [n._p1[0] * SPREAD, n._p1[1], n._p1[2] * SPREAD];
        });

        return {
          nodes,
          edges: cleanEdges,
          byId,
          adj,
          eb,
          sc: maxR > 2.6 ? 2.2 / maxR : maxR < 0.45 ? 1.2 / maxR : 1
        };
      });
    return cache[url];
  }

  /* Canvas & 3D Astrolabe Primitives */
  function fitCanvas(cv, box, minW, minH) {
    const r = box.getBoundingClientRect();
    const w = Math.max(minW, Math.round(r.width || minW));
    const h = Math.max(minH, Math.round(r.height || minH));
    const dpr = Math.min(devicePixelRatio || 1, 2);
    cv.width = Math.round(w * dpr);
    cv.height = Math.round(h * dpr);
    cv.getContext("2d").setTransform(dpr, 0, 0, dpr, 0, 0);
    return [w, h];
  }

  function proj3(x, y, z, yaw, pit, zm, w, h) {
    const cy = Math.cos(yaw), sy = Math.sin(yaw);
    const cp = Math.cos(pit), sp = Math.sin(pit);
    const x1 = x * cy + z * sy;
    const z1 = -x * sy + z * cy;
    const y2 = y * cp - z1 * sp;
    const z2 = y * sp + z1 * cp;
    const sc = (Math.min(w, h) * 0.72) / Math.max(0.75, 5.6 / zm - z2);
    return { x: w * 0.5 + x1 * sc, y: h * 0.5 - y2 * sc, z: z2, d: clamp((z2 + 1.8) / 3.6, 0.22, 1) };
  }

  function drawBg(c, w, h) {
    c.fillStyle = P.bg;
    c.fillRect(0, 0, w, h);
    const span = Math.max(w, h);
    const g = c.createRadialGradient(w * 0.5, h * 0.44, 12, w * 0.5, h * 0.5, span * 0.66);
    if (P.dark) {
      g.addColorStop(0, "rgba(136,187,216,0.11)");
      g.addColorStop(0.56, "rgba(24,30,26,0)");
      g.addColorStop(1, "rgba(8,12,9,0.48)");
    } else {
      g.addColorStop(0, "rgba(188,219,244,0.24)");
      g.addColorStop(0.56, "rgba(252,250,244,0)");
      g.addColorStop(1, "rgba(216,208,193,0.24)");
    }
    c.fillStyle = g;
    c.fillRect(0, 0, w, h);

    // Subtle sunlit birch-gold warmth in the lower-right canopy corner (hue-matched transparent end)
    const wx = P.dark ? w * 0.76 : w * 0.78;
    const wy = P.dark ? h * 0.76 : h * 0.78;
    const b = c.createRadialGradient(wx, wy, 8, wx, wy, span * 0.48);
    if (P.dark) {
      b.addColorStop(0, "rgba(227,178,76,0.05)");
      b.addColorStop(1, "rgba(24,30,26,0)");
    } else {
      b.addColorStop(0, "rgba(214,158,30,0.06)");
      b.addColorStop(1, "rgba(252,250,244,0)");
    }
    c.fillStyle = b;
    c.fillRect(0, 0, w, h);
  }

  function drawRing(c, rad, yp, xz, yaw, pit, zm, w, h, dash, ticks) {
    c.beginPath();
    if (dash) c.setLineDash([3, 5]);
    for (let i = 0; i <= 60; i++) {
      const a = (i / 60) * Math.PI * 2;
      const p = xz
        ? proj3(Math.cos(a) * rad, yp, Math.sin(a) * rad, yaw, pit, zm, w, h)
        : proj3(Math.cos(a) * rad, Math.sin(a) * rad, 0, yaw, pit, zm, w, h);
      if (i) c.lineTo(p.x, p.y);
      else c.moveTo(p.x, p.y);
    }
    c.stroke();
    if (dash) c.setLineDash([]);
    if (ticks) {
      for (let i = 0; i < 24; i++) {
        const a = (i / 24) * Math.PI * 2;
        const p1 = proj3(Math.cos(a) * rad, yp, Math.sin(a) * rad, yaw, pit, zm, w, h);
        const p2 = proj3(Math.cos(a) * (rad + 0.06), yp, Math.sin(a) * (rad + 0.06), yaw, pit, zm, w, h);
        c.beginPath();
        c.moveTo(p1.x, p1.y);
        c.lineTo(p2.x, p2.y);
        c.stroke();
      }
    }
  }

  function drawGuides(c, mo, eb, cut, yaw, pit, zm, w, h) {
    c.save();
    c.strokeStyle = P.rule;
    c.lineWidth = 1;
    c.globalAlpha = P.dark ? 0.32 : 0.38;
    const m = 12, t = 9;
    [[m, m, 1, 1], [w - m, m, -1, 1], [m, h - m, 1, -1], [w - m, h - m, -1, -1]].forEach(([x, y, dx, dy]) => {
      c.beginPath();
      c.moveTo(x, y + dy * t);
      c.lineTo(x, y);
      c.lineTo(x + dx * t, y);
      c.stroke();
    });

    if (mo < 0.99) {
      const sa = (1 - mo) * (P.dark ? 0.28 : 0.36);
      c.globalAlpha = sa;
      drawRing(c, 1.54, 0, true, yaw, pit, zm, w, h, false, true);
      c.globalAlpha = sa * 0.55;
      drawRing(c, 1.54, 0, false, yaw, pit, zm, w, h, false, false);
      c.globalAlpha = sa;
      drawRing(c, 0.8, 0, true, yaw, pit, zm, w, h, true, false);
    }

    if (mo > 0.01) {
      const [lo, hi] = eb;
      const span = Math.max(1, hi - lo);
      const step = span > 12 ? Math.ceil(span / 6) : 1;
      const bP = proj3(0, -1, 0, yaw, pit, zm, w, h);
      const tP = proj3(0, 1, 0, yaw, pit, zm, w, h);
      c.globalAlpha = mo * 0.45;
      c.setLineDash([2, 4]);
      c.beginPath();
      c.moveTo(bP.x, bP.y);
      c.lineTo(tP.x, tP.y);
      c.stroke();
      c.setLineDash([]);
      c.font = `10px ${P.mono}`;
      c.textBaseline = "middle";
      c.textAlign = "left";

      for (let yr = lo; yr <= hi; yr += step) {
        const yn = hi === lo ? 0 : -0.86 + 1.72 * ((yr - lo) / span);
        const act = cut < hi && yr === Math.floor(cut);
        c.strokeStyle = act ? P.accent : P.rule;
        c.lineWidth = act ? 1.4 : 0.9;
        c.globalAlpha = mo * (act ? (P.dark ? 0.8 : 0.78) : yr <= cut ? 0.34 : P.dark ? 0.14 : 0.15);
        drawRing(c, 1.36, yn, true, yaw, pit, zm, w, h, !act, false);
        const lp = proj3(1.42, yn, 0, yaw, pit, zm, w, h);
        c.fillStyle = act ? P.accent : P.muted;
        c.globalAlpha = mo * (act ? 0.96 : 0.75);
        c.fillText(String(yr), lp.x + 6, lp.y);
      }
    }
    c.restore();
  }

  function drawEdge(c, a, b, kind, alpha, hi) {
    c.save();
    c.globalAlpha = alpha;
    c.lineWidth = hi ? 1.65 : kind === "shared_clip" ? 1.3 : 0.95;
    c.strokeStyle =
      kind === "shared_clip" ? P.stamp : kind === "wikilink" ? P.accent : kind === "cites" ? P.read : P.rule;
    if (kind === "cites") c.setLineDash([2, 4]);
    else if (kind === "related" || kind === "shared_clip") c.setLineDash([4, 3]);
    c.beginPath();
    c.moveTo(a.x, a.y);
    c.lineTo(b.x, b.y);
    c.stroke();
    c.restore();
  }

  function drawStar(c, x, y, r, type, alpha, active, selected, hasClips) {
    const k = nodeColor(type);
    c.save();
    c.globalAlpha = alpha;
    if (active || selected) {
      c.beginPath();
      c.arc(x, y, r * 2.25, 0, Math.PI * 2);
      c.fillStyle = k;
      c.globalAlpha = alpha * (P.dark ? 0.22 : 0.14);
      c.fill();
      c.globalAlpha = alpha;
    }

    c.fillStyle = k;
    c.strokeStyle = k;
    c.lineWidth = 1.35;
    if (type === "concept") {
      const d = r * 1.18;
      c.beginPath();
      c.moveTo(x, y - d);
      c.lineTo(x + d, y);
      c.lineTo(x, y + d);
      c.lineTo(x - d, y);
      c.closePath();
      c.fill();
      c.globalAlpha = alpha * 0.42;
      c.beginPath();
      c.arc(x, y, r * 1.65, 0, Math.PI * 2);
      c.stroke();
    } else if (type === "reading") {
      const s = r * 1.55;
      c.fillStyle = P.bg;
      c.fillRect(x - s * 0.5, y - s * 0.5, s, s);
      c.strokeRect(x - s * 0.5, y - s * 0.5, s, s);
      c.fillStyle = k;
      c.beginPath();
      c.arc(x, y, r * 0.42, 0, Math.PI * 2);
      c.fill();
    } else if (type === "archive") {
      c.fillStyle = P.bg;
      c.beginPath();
      c.arc(x, y, r, 0, Math.PI * 2);
      c.fill();
      c.stroke();
      c.fillStyle = k;
      c.beginPath();
      c.arc(x, y, r * 0.36, 0, Math.PI * 2);
      c.fill();
    } else {
      c.beginPath();
      c.arc(x, y, r, 0, Math.PI * 2);
      c.fill();
      c.globalAlpha = alpha * (hasClips ? 0.72 : 0.4);
      c.beginPath();
      c.arc(x, y, r * 1.6, 0, Math.PI * 2);
      c.stroke();
    }

    if (selected) {
      const rr = r * 2.15;
      c.globalAlpha = 0.9;
      c.strokeStyle = P.ink;
      c.lineWidth = 1.1;
      c.beginPath();
      c.arc(x, y, rr, 0, Math.PI * 2);
      c.stroke();
      [[0, -1], [0, 1], [-1, 0], [1, 0]].forEach(([dx, dy]) => {
        c.beginPath();
        c.moveTo(x + dx * (rr - 2), y + dy * (rr - 2));
        c.lineTo(x + dx * (rr + 4.5), y + dy * (rr + 4.5));
        c.stroke();
      });
    }
    c.restore();
  }

  function drawLabel(c, txt, x, y, alpha, bold, boxes, maxW, r, inkColor) {
    c.save();
    c.font = `${bold ? "600 11.5px" : inkColor ? "500 10.8px" : "10.5px"} ${P.mono}`;
    const tw = c.measureText(txt).width;
    const bw = tw + 8, bh = 15, pad = 3, off = (r || 6) + 10;
    const clampX = (cx) => (maxW ? clamp(cx, tw * 0.5 + 10, maxW - tw * 0.5 - 10) : cx);
    const collides = (cx, cy) => {
      const bx = cx - tw * 0.5 - 4, by = cy - 7.5;
      return boxes.some((b) => bx - pad < b[0] + b[2] && bx + bw + pad > b[0] && by - pad < b[1] + b[3] && by + bh + pad > b[1]);
    };
    const slots = r != null
      ? [
          [clampX(x), y - off],
          [clampX(x), y + off + 2],
          [clampX(x + off + tw * 0.5), y],
          [clampX(x - off - tw * 0.5), y],
          [clampX(x + off + tw * 0.5), y - off * 0.7],
          [clampX(x - off - tw * 0.5), y + off * 0.7]
        ]
      : [[clampX(x), y]];
    let pick = slots[0];
    if (boxes && !bold) {
      pick = slots.find((s) => !collides(s[0], s[1])) || null;
      if (!pick) {
        c.restore();
        return false;
      }
    }
    const [lx, ly] = pick;
    const bx = lx - tw * 0.5 - 4, by = ly - 7.5;
    if (boxes) boxes.push([bx, by, bw, bh]);
    c.globalAlpha = alpha * (P.dark ? 0.84 : 0.92);
    c.fillStyle = P.bg;
    c.fillRect(bx, by, bw, bh);
    c.globalAlpha = alpha;
    c.fillStyle = bold || inkColor ? P.ink : P.soft;
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.fillText(txt, lx, ly);
    c.restore();
    return true;
  }

  function paint3D(c, G, o) {
    drawBg(c, o.w, o.h);
    drawGuides(c, o.mo, G.eb, o.cut, o.yaw, o.pit, o.zm, o.w, o.h);
    const foc = o.hov?.n || o.sel;
    const focNbrs = {};
    if (foc) {
      focNbrs[foc.id] = 1;
      (G.adj[foc.id] || []).forEach((nb) => {
        focNbrs[nb.node.id] = 1;
      });
    }

    const map = {};
    const list = [];
    G.nodes.forEach((n) => {
      if (!o.layers[n.type]) return;
      const a = n._p0, b = n._p1, s = G.sc, t = o.mo;
      const p = proj3(
        a[0] * s + (b[0] - a[0] * s) * t,
        a[1] * s + (b[1] - a[1] * s) * t,
        a[2] * s + (b[2] - a[2] * s) * t,
        o.yaw,
        o.pit,
        o.zm,
        o.w,
        o.h
      );
      const baseR =
        (o.mini ? 0.8 : 1) *
        (n.type === "folio"
          ? 6.4
          : n.type === "concept"
            ? 5.2 + Math.min(3.2, n._deg * 0.45)
            : n.type === "reading"
              ? 4.4
              : 4.1);
      const it = {
        n,
        p,
        x: p.x,
        y: p.y,
        r: clamp(baseR * (0.65 + p.d * 0.55) * Math.pow(o.zm, 0.25), 2.8, 13),
        era: o.cut >= G.eb[1] || n._y <= o.cut + 0.25
      };
      list.push(it);
      map[n.id] = it;
    });

    G.edges.forEach((e) => {
      const a = map[e.source.id];
      const b = map[e.target.id];
      if (!a || !b) return;
      const hi = !!(foc && (e.source === foc || e.target === foc));
      const al = hi ? 0.85 : foc ? 0.07 : a.era && b.era ? (P.dark ? 0.28 : 0.34) : 0.07;
      drawEdge(c, a.p, b.p, e.kind, al * (0.45 + 0.55 * Math.min(a.p.d, b.p.d)), hi);
    });

    list.sort((a, b) => a.p.z - b.p.z);
    const sparse = list.length <= 26;
    const maxDeg = list.reduce((m, it) => Math.max(m, it.n._deg || 1), 1);
    const boxes = [];
    const labelQueue = [];

    list.forEach((it) => {
      const n = it.n;
      const isS = o.sel === n;
      const isH = o.hov?.n === n;
      const isN = !!(foc && focNbrs[n.id]);
      const al = isS || isH ? 1 : foc ? (isN ? 0.92 : 0.18) : it.era ? 0.35 + it.p.d * 0.65 : 0.14;
      drawStar(c, it.x, it.y, it.r, n.type, al, isH, isS, (n.clip_count || 0) > 0);

      let prio = 0;
      let txt = n.label;
      if (isS || isH) {
        prio = 100;
      } else if (foc && isN) {
        prio = 50 + (n.type === "folio" ? 4 : n.type === "concept" ? 2 : 0) + it.p.d;
      } else if (it.era && !foc) {
        if (o.mini) {
          if (n.type === "folio") {
            prio = 30 + it.p.d;
            if (txt.length > 24) txt = txt.slice(0, 23).trim() + "\u2026";
          } else if (n.type === "concept" && (sparse || n._deg >= 3)) {
            prio = 20 + (n._deg / maxDeg) * 5 + it.p.d;
          }
        } else if (n.type === "folio") {
          prio = 40 + it.p.d;
        } else if (n.type === "concept") {
          prio = 25 + (n._deg / maxDeg) * 8 + it.p.d * 3;
        } else if (sparse || (o.zm >= 2.55 && it.p.d > 0.56)) {
          prio = 10 + it.p.d * 3;
        }
      }
      if (prio > 0) {
        labelQueue.push({
          prio,
          txt,
          x: it.x,
          y: it.y,
          r: it.r,
          al: clamp(al * 0.98, n.type === "folio" ? 0.72 : 0.44, 1),
          bold: isS || isH,
          ink: n.type === "folio"
        });
      }
    });

    labelQueue.sort((a, b) => b.prio - a.prio);
    const limit = foc ? 24 : o.mini ? 6 : 15;
    let placed = 0;
    for (let i = 0; i < labelQueue.length; i++) {
      const q = labelQueue[i];
      if (!q.bold && placed >= limit) break;
      if (drawLabel(c, q.txt, q.x, q.y, q.al, q.bold, boxes, o.w, q.r, q.ink)) placed++;
    }
    return list;
  }

  /* =========================================================================
     Full /egregore/ Interactive App (#egregore-app)
     ========================================================================= */
  function initApp(root) {
    const $ = (id) => document.getElementById(id);
    const s3 = $("egregore-stage-3d");
    const s2 = $("egregore-stage-2d");
    const cv = $("egregore-canvas");
    const tip = $("egregore-tooltip");
    const insp = $("egregore-inspector");
    const eraIn = $("egregore-era");
    const eraOut = $("egregore-era-label");
    const rstBtn = $("egregore-reset");
    const srchIn = $("egregore-search");
    const res2 = $("egregore-2d-results");
    const mBtns = Array.from(root.querySelectorAll("[data-egregore-mode]"));
    const lBtns = Array.from(root.querySelectorAll("[data-egregore-layout]"));
    const lEls = Array.from(root.querySelectorAll("[data-egregore-layer]"));
    if (!cv) return;

    const ctx = cv.getContext("2d");
    const layers = { folio: true, concept: true, reading: true, archive: false };
    let G = null, mode = "3d", lay = "sphere", mo = 0, m0 = 0, m1 = 0, mT = 0, cut = 9999;
    let yaw = -2.62, pit = 0.52, zm = 1.96, vy = 0, vp = 0, fly = null, hov = null, sel = null;
    let drag = false, mv = 0, x0 = 0, y0 = 0, pinch = 0, list = [], cw = 640, ch = 500, c2d = "";
    cv.setAttribute("tabindex", "0");

    const syncLayers = () =>
      lEls.forEach((el) => {
        const on = !!layers[el.getAttribute("data-egregore-layer")];
        if (el.tagName === "INPUT") el.checked = on;
        el.setAttribute("aria-pressed", String(on));
        el.classList.toggle("is-active", on);
      });

    const syncLayout = () =>
      lBtns.forEach((b) => {
        const on = b.getAttribute("data-egregore-layout") === lay;
        b.setAttribute("aria-pressed", String(on));
        b.classList.toggle("is-active", on);
      });

    const resize = () => {
      [cw, ch] = fitCanvas(cv, cv.parentElement || s3 || root, 260, 360);
    };

    const updEra = () => {
      if (!eraOut || !G) return;
      const [lo, hi] = G.eb;
      if (cut >= hi) {
        eraOut.textContent = lo === hi ? String(hi) : `${lo}\u2013${hi}`;
      } else {
        const y = Math.floor(cut);
        const q = clamp(Math.round((cut - y) * 4) + 1, 1, 4);
        eraOut.textContent = `\u2264 ${y} Q${q}`;
      }
    };

    function setMode(next, push) {
      mode = next === "2d" ? "2d" : "3d";
      root.classList.toggle("is-mode-2d", mode === "2d");
      if (s3) s3.hidden = mode !== "3d";
      if (s2) s2.hidden = mode !== "2d";
      mBtns.forEach((b) => {
        const on = b.getAttribute("data-egregore-mode") === mode;
        b.setAttribute("aria-selected", String(on));
        b.classList.toggle("is-active", on);
      });
      if (push && history.replaceState) {
        history.replaceState(null, "", mode === "2d" ? "#2d" : location.pathname + location.search);
      }
      if (mode === "3d") {
        resize();
        frame(performance.now());
      } else if (G) {
        render2D();
      }
    }

    function flyTo(n) {
      if (!n || !G) return;
      if (!layers[n.type]) {
        layers[n.type] = true;
        syncLayers();
      }
      sel = n;
      const a = n._p0, b = n._p1, s = G.sc;
      const px = a[0] * s + (b[0] - a[0] * s) * mo;
      const py = a[1] * s + (b[1] - a[1] * s) * mo;
      const pz = a[2] * s + (b[2] - a[2] * s) * mo;
      const dy = ((Math.atan2(-px, pz) - yaw + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
      const tp = clamp(Math.atan2(py, Math.hypot(px, pz)), -1.1, 1.1);
      if (REDUCED) {
        yaw += dy;
        pit = tp;
        zm = Math.max(zm, 2.1);
        fly = null;
      } else {
        fly = { y0: yaw, p0: pit, z0: zm, dy, tp, tz: Math.max(zm, 2.15), t0: performance.now(), dur: 520 };
      }
      renderInsp();
    }

    function renderInsp() {
      if (!insp || !G) return;
      if (!sel) {
        const cnt = { folio: 0, concept: 0, reading: 0 };
        G.nodes.forEach((n) => {
          if (cnt[n.type] != null) cnt[n.type]++;
        });
        const picks = G.nodes
          .filter((n) => layers[n.type])
          .sort(
            (a, b) =>
              b._deg - a._deg ||
              (b.type === "folio") - (a.type === "folio") ||
              (a.type === "folio" && b.type === "folio" ? cmpFolio(a, b) : a.label.localeCompare(b.label))
          )
          .slice(0, 5);
        insp.innerHTML =
          `<div class="eg-hd">${badge("concept", "Astrolabe")}</div>` +
          `<h3 class="eg-t">The Living Egregore</h3>` +
          `<p class="eg-p">Interactive star-chart of essays, recurring concepts, and cited works across notebooks and years.</p>` +
          `<dl class="eg-stats">` +
            `<div><dt>Folios</dt><dd>${cnt.folio}</dd></div>` +
            `<div><dt>Concepts</dt><dd>${cnt.concept}</dd></div>` +
            `<div><dt>Readings</dt><dd>${cnt.reading}</dd></div>` +
            `<div><dt>Links</dt><dd>${G.edges.length}</dd></div>` +
          `</dl>` +
          `<div class="eg-leg">${TYPES.map((t) => `<span>${dot(t)}${LABEL[t]}</span>`).join("")}</div>` +
          (picks.length
            ? `<div class="eg-sec"><div class="eg-lbl">Quick focus</div><div class="eg-chips">` +
              picks
                .map((n) => `<button type="button" class="eg-chip" data-fly="${esc(n.id)}">${dot(n.type)}${esc(n.label)}</button>`)
                .join("") +
              `</div></div>`
            : "") +
          `<p class="eg-hint">Drag to orbit &middot; Scroll to zoom &middot; Click a star to inspect &middot; Double-click to open.</p>`;
        return;
      }

      const n = sel;
      const nbrs = [...(G.adj[n.id] || [])].sort(cmpNbr);
      const meta = [
        n.folio && `Folio ${n.folio}`,
        n.type === "folio" && n.source_span && `Ink: ${n.source_span}`,
        n.type === "concept" && n.source_span && `Span: ${n.source_span}`,
        n.type === "archive" && (n.source_span || n.composed_date),
        n.type === "folio" && n.composed_date && `Composed: ${n.composed_date}`,
        n.type === "reading" && n.creator && `${n.creator}${n.year ? ` (${n.year})` : ""}`,
        n.clip_count && `${n.clip_count} clip${n.clip_count === 1 ? "" : "s"}`,
        n.type === "reading" && n.status === "archived" && "Archived snapshot"
      ].filter(Boolean);
      const acts = [
        n.route && `<a class="eg-btn eg-bp" href="${esc(n.route)}">${n.type === "reading" ? "In library \u2192" : "Open page \u2192"}</a>`,
        n.url && `<a class="eg-btn" href="${esc(n.url)}" target="_blank" rel="noopener">Source \u2197</a>`,
        n.archive_url && `<a class="eg-btn eg-bs" href="${esc(n.archive_url)}" target="_blank" rel="noopener">Wayback \u2197</a>`
      ]
        .filter(Boolean)
        .join("");

      const isClipThumb = !!(n.thumb && n.thumb.indexOf("/clips/") !== -1);
      insp.innerHTML =
        `<div class="eg-hd">` +
          badge(n.type, (LABEL[n.type] || n.type) + (n.media ? " \u00b7 " + n.media : "")) +
          `<button type="button" class="eg-x" data-clr aria-label="Clear selection">&times;</button>` +
        `</div>` +
        `<h3 class="eg-t">${esc(n.label)}</h3>` +
        (meta.length ? `<div class="eg-meta">${meta.map(esc).join(" &middot; ")}</div>` : "") +
        (n.thumb ? `<figure class="eg-thumb${isClipThumb ? " eg-thumb--clip" : ""}"><img src="${esc(n.thumb)}" alt="${esc(n.label)}" loading="lazy" /></figure>` : "") +
        (n.summary ? `<p class="eg-p">${esc(n.summary)}</p>` : "") +
        (nbrs.length
          ? `<div class="eg-sec"><div class="eg-lbl">Connected (${nbrs.length})</div><div class="eg-chips">` +
            nbrs
              .map(
                (nb) =>
                  `<button type="button" class="eg-chip" data-fly="${esc(nb.node.id)}" title="${esc(EDGE_LBL[nb.kind] || nb.kind)}">` +
                  `${dot(nb.node.type)}${esc(nb.node.label)}</button>`
              )
              .join("") +
            `</div></div>`
          : "") +
        (acts ? `<div class="eg-acts">${acts}</div>` : "");
    }

    insp?.addEventListener("click", (e) => {
      const b = e.target.closest("[data-fly]");
      if (b && G?.byId[b.getAttribute("data-fly")]) flyTo(G.byId[b.getAttribute("data-fly")]);
      else if (e.target.closest("[data-clr]")) {
        sel = null;
        renderInsp();
      }
    });

    function setTip(it) {
      if (!tip) return;
      if (!it || drag) {
        tip.hidden = true;
        return;
      }
      const n = it.n;
      const sub =
        n.type === "reading"
          ? `${n.creator || ""}${n.year ? (n.creator ? " \u00b7 " : "") + n.year : ""}`
          : n.source_span || `${n._deg} link${n._deg === 1 ? "" : "s"}`;
      tip.innerHTML =
        badge(n.type, LABEL[n.type] || n.type) +
        `<strong>${esc(n.label)}</strong>` +
        (sub ? `<span class="eg-ts">${esc(sub)}</span>` : "");
      tip.hidden = false;
      const pr = (tip.offsetParent || cv.parentElement || s3).getBoundingClientRect();
      const cr = cv.getBoundingClientRect();
      const tw = tip.offsetWidth || 160;
      const th = tip.offsetHeight || 46;
      let lx = cr.left - pr.left + it.x + 14;
      let ly = cr.top - pr.top + it.y - 14;
      if (lx + tw > pr.width - 8) lx = cr.left - pr.left + it.x - tw - 14;
      if (ly + th > pr.height - 8) ly = pr.height - th - 8;
      tip.style.left = Math.max(8, Math.round(lx)) + "px";
      tip.style.top = Math.max(8, Math.round(ly)) + "px";
    }

    function hit(mx, my) {
      let best = null, bd = Infinity;
      for (let i = list.length - 1; i >= 0; i--) {
        const d = Math.hypot(mx - list[i].x, my - list[i].y);
        if (d <= Math.max(15, list[i].r + 9) && d < bd) {
          bd = d;
          best = list[i];
        }
      }
      return best;
    }

    function frame(now) {
      if (!G || s3?.hidden) return;
      if (mo !== m1) {
        const mt = REDUCED ? 1 : clamp((now - mT) / 620, 0, 1);
        mo = m0 + (m1 - m0) * (mt < 0.5 ? 4 * mt * mt * mt : 1 - Math.pow(-2 * mt + 2, 3) / 2);
        if (mt >= 1) mo = m1;
      }
      if (fly) {
        const ft = clamp((now - fly.t0) / fly.dur, 0, 1);
        const fe = 1 - Math.pow(1 - ft, 3);
        yaw = fly.y0 + fly.dy * fe;
        pit = fly.p0 + (fly.tp - fly.p0) * fe;
        zm = fly.z0 + (fly.tz - fly.z0) * fe;
        if (ft >= 1) fly = null;
      } else if (!drag) {
        yaw += vy;
        pit = clamp(pit + vp, -1.25, 1.25);
        vy *= 0.91;
        vp *= 0.91;
        if (Math.abs(vy) < 1e-4) vy = 0;
        if (Math.abs(vp) < 1e-4) vp = 0;
        if (!REDUCED && !hov && !document.hidden) yaw += 0.0014;
      }
      list = paint3D(ctx, G, { w: cw, h: ch, yaw, pit, zm, mo, cut, layers, hov, sel });
    }
    const loop = (t) => {
      frame(t);
      requestAnimationFrame(loop);
    };

    const xy = (e) => {
      const r = cv.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    };

    cv.addEventListener("pointerdown", (e) => {
      if (e.button && e.pointerType === "mouse") return;
      try { cv.setPointerCapture(e.pointerId); } catch {}
      drag = true;
      mv = 0;
      fly = null;
      vy = vp = 0;
      x0 = e.clientX;
      y0 = e.clientY;
      cv.style.cursor = "grabbing";
      if (tip) tip.hidden = true;
    });

    cv.addEventListener("pointermove", (e) => {
      if (drag) {
        const dx = e.clientX - x0, dy = e.clientY - y0;
        mv += Math.hypot(dx, dy);
        x0 = e.clientX;
        y0 = e.clientY;
        yaw += dx * 0.0065;
        pit = clamp(pit + dy * 0.0065, -1.25, 1.25);
        vy = dx * 0.0032;
        vp = dy * 0.0032;
        return;
      }
      hov = hit(...xy(e));
      cv.style.cursor = hov ? "pointer" : "grab";
      setTip(hov);
    });

    cv.addEventListener("pointerup", (e) => {
      if (!drag) return;
      drag = false;
      const h = hit(...xy(e));
      cv.style.cursor = h ? "pointer" : "grab";
      if (mv < 6) {
        if (h) flyTo(h.n);
        else {
          sel = null;
          renderInsp();
        }
      }
    });

    cv.addEventListener("pointerleave", () => {
      if (!drag) {
        hov = null;
        setTip(null);
      }
    });

    cv.addEventListener("dblclick", (e) => {
      const h = hit(...xy(e));
      if (!h) return;
      if (h.n.route) location.href = h.n.route;
      else if (h.n.url) open(h.n.url, "_blank", "noopener");
    });

    cv.addEventListener("wheel", (e) => {
      e.preventDefault();
      fly = null;
      zm = clamp(zm * Math.exp(-e.deltaY * 0.0012), 0.75, 3.8);
    }, { passive: false });

    cv.addEventListener("touchstart", (e) => {
      if (e.touches.length === 2) {
        drag = false;
        pinch = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
      }
    }, { passive: true });

    cv.addEventListener("touchmove", (e) => {
      if (e.touches.length === 2 && pinch > 0) {
        e.preventDefault();
        const d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
        zm = clamp(zm * (d / pinch), 0.75, 3.8);
        pinch = d;
      }
    }, { passive: false });

    cv.addEventListener("keydown", (e) => {
      const k = e.key;
      if (k === "ArrowLeft") { yaw -= 0.14; e.preventDefault(); }
      else if (k === "ArrowRight") { yaw += 0.14; e.preventDefault(); }
      else if (k === "ArrowUp") { pit = clamp(pit - 0.1, -1.25, 1.25); e.preventDefault(); }
      else if (k === "ArrowDown") { pit = clamp(pit + 0.1, -1.25, 1.25); e.preventDefault(); }
      else if (k === "+" || k === "=") zm = clamp(zm * 1.12, 0.75, 3.8);
      else if (k === "-") zm = clamp(zm / 1.12, 0.75, 3.8);
      else if (k === "r" || k === "R") resetView();
      else if (k === "Enter" && sel?.route) location.href = sel.route;
    });

    function resetView() {
      fly = null;
      vy = vp = 0;
      yaw = -2.62;
      pit = 0.52;
      zm = 1.96;
      sel = hov = null;
      setTip(null);
      if (G && eraIn) {
        cut = G.eb[1];
        eraIn.value = String(cut);
        updEra();
      }
      renderInsp();
    }

    mBtns.forEach((b, idx) => {
      b.addEventListener("click", () => setMode(b.getAttribute("data-egregore-mode"), true));
      b.addEventListener("keydown", (e) => {
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault();
          const nb = mBtns[(idx + 1) % mBtns.length];
          nb.focus();
          setMode(nb.getAttribute("data-egregore-mode"), true);
        }
      });
    });

    lBtns.forEach((b) =>
      b.addEventListener("click", () => {
        const nx = b.getAttribute("data-egregore-layout") === "strata" ? "strata" : "sphere";
        if (nx === lay) return;
        lay = nx;
        m0 = mo;
        m1 = lay === "strata" ? 1 : 0;
        mT = performance.now();
        syncLayout();
      })
    );

    lEls.forEach((el) =>
      el.addEventListener(el.tagName === "INPUT" ? "change" : "click", () => {
        const t = el.getAttribute("data-egregore-layer");
        layers[t] = el.tagName === "INPUT" ? el.checked : !layers[t];
        syncLayers();
      })
    );

    eraIn?.addEventListener("input", () => {
      cut = parseFloat(eraIn.value);
      updEra();
    });
    rstBtn?.addEventListener("click", resetView);

    /* 2D Explorer */
    function render2D() {
      if (!res2 || !G) return;
      const q = (srchIn?.value || "").trim().toLowerCase();
      const cs = G.nodes
        .filter((n) => n.type === "concept")
        .sort((a, b) => b._deg - a._deg || a.label.localeCompare(b.label));
      const matched = G.nodes.filter(
        (n) =>
          (!q || n._q.includes(q)) &&
          (!c2d ||
            (n.type === "concept" && n.slug === c2d) ||
            (n.concepts || []).includes(c2d) ||
            (G.adj[n.id] || []).some((nb) => nb.node.slug === c2d))
      );

      const grp = { concept: [], folio: [], reading: [], archive: [] };
      matched.forEach((n) => grp[n.type]?.push(n));
      grp.folio.sort(cmpFolio);
      grp.reading.sort((a, b) => a.label.localeCompare(b.label));
      grp.archive.sort((a, b) => (b.composed_date || "").localeCompare(a.composed_date || "") || b._y - a._y);

      const card = (n, bTxt, meta, href, ext) =>
        `<article class="eg-card eg-c-${esc(n.type)}">` +
          `<div class="eg-hd">${badge(n.type, bTxt)}<button type="button" class="eg-loc" data-loc="${esc(n.id)}">3D \u2197</button></div>` +
          `<h4><a href="${esc(href)}"${ext ? ' target="_blank" rel="noopener"' : ""}>${esc(n.label)}</a></h4>` +
          (meta ? `<div class="eg-meta">${meta}</div>` : "") +
          (n.summary ? `<p>${esc(n.summary)}</p>` : "") +
        `</article>`;

      const sec = (title, arr, fn) =>
        arr.length ? `<section class="eg-2g"><h3>${title} <span>${arr.length}</span></h3><div class="eg-2grid">${arr.map(fn).join("")}</div></section>` : "";

      const chipsHtml =
        `<button type="button" class="eg-chip${!c2d ? " is-active" : ""}" data-2c="">All (${G.nodes.length})</button>` +
        cs
          .map(
            (c) =>
              `<button type="button" class="eg-chip${c2d === c.slug ? " is-active" : ""}" data-2c="${esc(c.slug)}">` +
              `${dot("concept")}${esc(c.label)} <span>${c._deg}</span></button>`
          )
          .join("");

      res2.innerHTML =
        `<div class="eg-2bar"><div class="eg-chips" role="group" aria-label="Filter by concept">${chipsHtml}</div>` +
        `<div class="eg-cnt">${matched.length} match${matched.length === 1 ? "" : "es"}` +
        (q || c2d ? ' &middot; <button type="button" class="eg-clr" data-2x>Clear</button>' : "") +
        `</div></div>` +
        (!matched.length
          ? `<p class="eg-empty">No matching nodes across titles, concepts, or transcriptions.</p>`
          : sec("Concepts", grp.concept, (n) =>
              card(n, "Concept", `${n._deg} links${n.clip_count ? ` &middot; ${n.clip_count} clips` : ""}`, n.route || "/egregore/", false)
            ) +
            sec("Field Journal Folios", grp.folio, (n) =>
              card(
                n,
                n.folio ? `Folio ${n.folio}` : "Folio",
                [n.source_span && `Ink: ${esc(n.source_span)}`, n.composed_date && `Composed: ${esc(n.composed_date)}`]
                  .filter(Boolean)
                  .join(" &middot; "),
                n.route || "/journal/",
                false
              )
            ) +
            sec("Further Readings", grp.reading, (n) =>
              card(
                n,
                n.media || "Reading",
                [
                  esc(n.creator || ""),
                  n.year && esc(n.year),
                  n.archive_url && `<a href="${esc(n.archive_url)}" target="_blank" rel="noopener">Wayback</a>`
                ]
                  .filter(Boolean)
                  .join(" &middot; "),
                n.url || n.route || "/egregore/library/",
                !!n.url
              )
            ) +
            sec("Pre-AI Archive", grp.archive, (n) =>
              card(n, "Archive", esc(n.composed_date || Math.floor(n._y)), n.route || "/archive/", false)
            ));
    }

    srchIn?.addEventListener("input", render2D);
    res2?.addEventListener("click", (e) => {
      const cb = e.target.closest("[data-2c]");
      if (cb) {
        const s = cb.getAttribute("data-2c");
        c2d = c2d === s ? "" : s;
        render2D();
        return;
      }
      if (e.target.closest("[data-2x]")) {
        c2d = "";
        if (srchIn) srchIn.value = "";
        render2D();
        return;
      }
      const loc = e.target.closest("[data-loc]");
      if (loc && G?.byId[loc.getAttribute("data-loc")]) {
        setMode("3d", true);
        flyTo(G.byId[loc.getAttribute("data-loc")]);
      }
    });

    addEventListener("hashchange", () => {
      if (location.hash === "#2d") setMode("2d", false);
      else if (location.hash.startsWith("#focus=") && G) {
        const n = G.byId[decodeURIComponent(location.hash.slice(7))];
        if (n) {
          setMode("3d", false);
          flyTo(n);
        }
      }
    });

    if ("ResizeObserver" in window) {
      new ResizeObserver(() => {
        if (mode === "3d") {
          resize();
          frame(performance.now());
        }
      }).observe(cv.parentElement || s3 || root);
    } else {
      addEventListener("resize", resize);
    }

    themeHooks.push(() => frame(performance.now()));
    syncLayers();
    syncLayout();

    loadGraph(root.getAttribute("data-graph-url") || "/egregore/graph.json")
      .then((d) => {
        G = d;
        cut = G.eb[1];
        if (eraIn) {
          eraIn.min = String(G.eb[0]);
          eraIn.max = String(G.eb[1]);
          eraIn.step = "0.25";
          eraIn.value = String(cut);
          eraIn.disabled = G.eb[0] >= G.eb[1];
        }
        updEra();
        renderInsp();
        render2D();
        resize();
        if (location.hash === "#2d") setMode("2d", false);
        else {
          setMode("3d", false);
          if (location.hash.startsWith("#focus=")) {
            const n = G.byId[decodeURIComponent(location.hash.slice(7))];
            if (n) flyTo(n);
          }
        }
        requestAnimationFrame(loop);
      })
      .catch(() => {
        if (insp) insp.innerHTML = `<p class="eg-p">Constellation data unavailable. Switch to 2D Explorer.</p>`;
      });
  }

  /* =========================================================================
     Compact Mini Constellation ([data-egregore-mini])
     ========================================================================= */
  function initMini(el) {
    const fid = (el.getAttribute("data-focus-id") || "").trim();
    loadGraph(el.getAttribute("data-graph-url") || "/egregore/graph.json")
      .then((G) => {
        const foc = fid ? G.byId[fid] || G.nodes.find((n) => n.slug === fid) : null;
        el.innerHTML =
          `<div class="eg-ms"><canvas class="eg-mc" aria-label="${esc(
            foc ? `Local constellation around ${foc.label}` : "Mini Egregore 3D constellation preview"
          )}"></canvas><span class="eg-mh" aria-live="polite"></span></div><div class="eg-mb"></div>`;
        const st = el.querySelector(".eg-ms");
        const cv = el.querySelector(".eg-mc");
        const hud = el.querySelector(".eg-mh");
        const bar = el.querySelector(".eg-mb");
        const ctx = cv.getContext("2d");
        let w = 320, h = 210, hov = null, items = [], yaw = -2.62, vis = true;
        const size = () => {
          [w, h] = fitCanvas(cv, st, 220, 170);
        };

        if (foc) {
          const nbrs = [...(G.adj[foc.id] || [])].sort(cmpNbr);
          const defHud = `${nbrs.length} direct connection${nbrs.length === 1 ? "" : "s"}`;
          hud.textContent = defHud;
          bar.innerHTML =
            `<div class="eg-chips">` +
            nbrs
              .slice(0, 6)
              .map((nb) => {
                const href = nb.node.route || nb.node.url || "/egregore/";
                const ext = !nb.node.route && nb.node.url ? ' target="_blank" rel="noopener"' : "";
                return `<a class="eg-chip" href="${esc(href)}"${ext}>${dot(nb.node.type)}${esc(nb.node.label)}</a>`;
              })
              .join("") +
            `</div><a class="eg-mcta" href="/egregore/#focus=${encodeURIComponent(foc.id)}">3D \u2192</a>`;

          const drawLocal = () => {
            drawBg(ctx, w, h);
            const cx = w * 0.5, cy = h * 0.5;
            const rx = Math.min(w * 0.36, 170), ry = Math.min(h * 0.34, 82);
            ctx.save();
            ctx.strokeStyle = P.rule;
            ctx.globalAlpha = P.dark ? 0.28 : 0.36;
            ctx.setLineDash([3, 4]);
            ctx.beginPath();
            ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
            ctx.stroke();
            ctx.restore();

            items = [
              { n: foc, x: cx, y: cy, r: 7, ctr: true },
              ...nbrs.map((nb, i) => {
                const a = -Math.PI * 0.5 + (i / Math.max(1, nbrs.length)) * Math.PI * 2;
                const alt = nbrs.length > 6 && i % 2 ? 0.84 : 1;
                return { n: nb.node, kind: nb.kind, x: cx + Math.cos(a) * rx * alt, y: cy + Math.sin(a) * ry * alt, r: 5.2 };
              })
            ];
            items.slice(1).forEach((it) => drawEdge(ctx, items[0], it, it.kind, hov === it ? 0.9 : 0.42, hov === it));
            const boxes = [];
            items.forEach((it) => {
              const hi = hov === it;
              drawStar(ctx, it.x, it.y, it.r, it.n.type, 1, hi, it.ctr, (it.n.clip_count || 0) > 0);
              drawLabel(ctx, it.n.label, it.x, it.y + (it.y < cy ? -it.r - 10 : it.r + 12), hi || it.ctr ? 1 : 0.86, hi || it.ctr, boxes, w);
            });
          };

          cv.addEventListener("pointermove", (e) => {
            const r = cv.getBoundingClientRect();
            const mx = e.clientX - r.left, my = e.clientY - r.top;
            hov = items.find((it) => Math.hypot(mx - it.x, my - it.y) <= 18) || null;
            cv.style.cursor = hov ? "pointer" : "default";
            hud.textContent = hov ? `${LABEL[hov.n.type]} \u00b7 ${hov.n.label}` : defHud;
            drawLocal();
          });
          cv.addEventListener("pointerleave", () => {
            hov = null;
            hud.textContent = defHud;
            drawLocal();
          });
          cv.addEventListener("click", () => {
            if (!hov) return;
            if (hov.ctr) location.href = `/egregore/#focus=${encodeURIComponent(foc.id)}`;
            else if (hov.n.route) location.href = hov.n.route;
            else if (hov.n.url) open(hov.n.url, "_blank", "noopener");
          });
          size();
          drawLocal();
          themeHooks.push(drawLocal);
          if ("ResizeObserver" in window) new ResizeObserver(() => { size(); drawLocal(); }).observe(st);
        } else {
          const cnt = { folio: 0, concept: 0, reading: 0 };
          G.nodes.forEach((n) => { if (cnt[n.type] != null) cnt[n.type]++; });
          hud.textContent = "Live 3D Astrolabe";
          bar.innerHTML =
            `<span class="eg-meta">${cnt.folio} folio${cnt.folio === 1 ? "" : "s"} &middot; ${cnt.concept} concepts &middot; ${cnt.reading} readings</span>` +
            `<a class="eg-mcta" href="/egregore/">Explore \u2192</a>`;
          const lay = { folio: true, concept: true, reading: true, archive: false };
          const drawMini = () => {
            if (!vis) return;
            if (!REDUCED && !hov && !document.hidden) yaw += 0.004;
            items = paint3D(ctx, G, { w, h, yaw, pit: 0.46, zm: 1.92, mo: 0, cut: G.eb[1], layers: lay, hov, sel: null, mini: true });
          };
          const tick = () => {
            drawMini();
            requestAnimationFrame(tick);
          };
          cv.style.cursor = "pointer";
          cv.addEventListener("pointermove", (e) => {
            const r = cv.getBoundingClientRect();
            const mx = e.clientX - r.left, my = e.clientY - r.top;
            hov = null;
            for (let i = items.length - 1; i >= 0; i--) {
              if (Math.hypot(mx - items[i].x, my - items[i].y) <= 16) { hov = items[i]; break; }
            }
            hud.textContent = hov ? `${LABEL[hov.n.type]} \u00b7 ${hov.n.label}` : "Click to enter 3D Astrolabe";
            if (REDUCED) drawMini();
          });
          cv.addEventListener("pointerleave", () => {
            hov = null;
            hud.textContent = "Live 3D Astrolabe";
            if (REDUCED) drawMini();
          });
          cv.addEventListener("click", () => {
            location.href = hov ? `/egregore/#focus=${encodeURIComponent(hov.n.id)}` : "/egregore/";
          });
          if ("IntersectionObserver" in window) {
            new IntersectionObserver((es) => { vis = es[0].isIntersecting; }, { threshold: 0.05 }).observe(st);
          }
          size();
          drawMini();
          themeHooks.push(drawMini);
          if ("ResizeObserver" in window) new ResizeObserver(() => { size(); drawMini(); }).observe(st);
          if (!REDUCED) requestAnimationFrame(tick);
        }
      })
      .catch(() => {
        el.innerHTML = `<div class="eg-mb"><a class="eg-mcta" href="/egregore/">Explore Egregore \u2192</a></div>`;
      });
  }

  function boot() {
    readPalette();
    if ("MutationObserver" in window) {
      new MutationObserver(() => {
        readPalette();
        themeHooks.forEach((fn) => { try { fn(); } catch {} });
      }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }
    const app = document.getElementById("egregore-app");
    if (app) initApp(app);
    document.querySelectorAll("[data-egregore-mini]").forEach(initMini);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
