/* Learner harness page script: theme, KaTeX, highlight.js, Mermaid, TOC scroll-spy,
   progress bar, reveal/hide all, per-viewer state in localStorage, keyboard nav, the home page's upload panel,
   highlight-and-ask (a question about a selected term, answered in a corner panel by the configured harness).
   Sets window.__learnerReady + window.__learnerStats when rendering is done (used by `harness check --browser`). */
(function () {
  "use strict";
  var root = document.documentElement;
  var PAGE_KEY = "learner:" + location.pathname;
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function state() { try { return JSON.parse(lsGet(PAGE_KEY) || "{}"); } catch (e) { return {}; } }
  function saveState(patch) { var s = state(); Object.keys(patch).forEach(function (k) { s[k] = patch[k]; }); lsSet(PAGE_KEY, JSON.stringify(s)); }

  // ---------- theme ----------
  function isDark() { return root.dataset.theme === "dark"; }   // light by default; dark only via the toggle
  function applyHljsTheme() {
    var dark = isDark();
    var l = document.getElementById("hljs-light"), d = document.getElementById("hljs-dark");
    if (l) l.disabled = dark;
    if (d) d.disabled = !dark;
  }
  function setTheme(next) {
    root.dataset.theme = next;
    lsSet("learner-theme", next);
    applyHljsTheme();
    return renderMermaid();
  }
  window.__learnerSetTheme = setTheme;

  // ---------- sound: soft synthesised feedback (Web Audio, no files, works offline) ----------
  // A short low-passed "tick" when a control is pressed, a rising two-note chime for a right answer, a soft low tone for
  // a wrong one. The AudioContext is created on the first user gesture (autoplay policy); nothing plays on load, for
  // typing, or while the tab is hidden. On by default; the speaker button ([data-action=sound]) remembers 'learner-sound'.
  // A mouse ticks on pointerdown; a finger or a pen ticks on pointerup, because a touch pointerdown is not a user
  // activation (the context would start suspended and the tick would land late, or never on iOS). A tick that finds the
  // context still suspended outside a user activation is dropped rather than played late.
  var sound = (function () {
    var KEY = "learner-sound", VOL = 0.6, ctx = null, lastTick = 0;
    var PRESS = "button, [role=button], [role=tab], [role=switch], .btn, .qr, .chip, .tchip, .depth-card, .is-step, .qc-opt, .segmented label, .switch, summary, .sess, .dropzone";
    function enabled() { return lsGet(KEY) !== "off"; }
    function context() {
      if (ctx) return ctx;
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      try { ctx = new AC(); } catch (e) { ctx = null; }
      return ctx;
    }
    function unlock() { if (ctx && ctx.state === "suspended") { try { ctx.resume(); } catch (e) {} } }
    // one enveloped voice: oscillator -> low-pass -> gain (4 ms attack, exponential decay) -> out
    function voice(c, t0, f0, f1, dur, vol, type, cutoff) {
      var o = c.createOscillator(), lp = c.createBiquadFilter(), g = c.createGain();
      o.type = type; o.frequency.setValueAtTime(f0, t0);
      if (f1 && f1 !== f0) o.frequency.exponentialRampToValueAtTime(f1, t0 + dur);
      lp.type = "lowpass"; lp.frequency.value = cutoff; lp.Q.value = 0.5;
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(vol * VOL, t0 + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      o.connect(lp); lp.connect(g); g.connect(c.destination);
      o.start(t0); o.stop(t0 + dur + 0.03);
    }
    function play(kind) {
      if (!enabled() || document.hidden) return;
      var c = context();
      if (!c) return;
      unlock();
      var ua = navigator.userActivation;
      if (kind === "tick" && c.state !== "running" && !(ua && ua.isActive)) return;
      var t = c.currentTime + 0.004;
      if (kind === "tick") {
        var now = Date.now();
        if (now - lastTick < 45) return;                       // a burst of presses stays one soft tick
        lastTick = now;
        voice(c, t, 1500, 700, 0.03, 0.09, "triangle", 2200);
      } else if (kind === "right") {
        voice(c, t, 659.25, 0, 0.22, 0.07, "sine", 3000);      // E5 then B5: a gentle rising fifth
        voice(c, t + 0.09, 987.77, 0, 0.32, 0.06, "sine", 3200);
      } else if (kind === "wrong") {
        voice(c, t, 233, 196, 0.26, 0.08, "sine", 900);         // a soft low fall, not a buzzer
      }
    }
    function sync() {
      var on = enabled();
      document.querySelectorAll("[data-action='sound']").forEach(function (b) {
        b.setAttribute("aria-pressed", on ? "true" : "false");
        b.title = on ? "Sound effects on (click to mute)" : "Sound effects off (click to turn on)";
      });
    }
    function set(on) { lsSet(KEY, on ? "on" : "off"); sync(); if (on) play("tick"); }
    function pressable(t) {
      var el = t && t.closest ? t.closest(PRESS) : null;
      if (!el || el.disabled || el.getAttribute("aria-disabled") === "true" || el.closest("[inert]")) return null;
      return el;
    }
    function setup() {
      sync();
      // one delegated listener, so controls added later (Learner General builds its DOM after load) tick too
      function press(e) {
        if (e.button !== 0 || !e.isPrimary) return;
        var el = pressable(e.target);
        if (el && el.getAttribute("data-action") !== "sound") play("tick");
      }
      document.addEventListener("pointerdown", function (e) { if (e.pointerType === "mouse") press(e); }, true);
      document.addEventListener("pointerup", function (e) { if (e.pointerType && e.pointerType !== "mouse") press(e); }, true);
      document.addEventListener("keydown", function (e) {
        if (e.repeat || (e.key !== "Enter" && e.key !== " ")) return;
        var t = e.target;
        if (!t || /^(TEXTAREA|SELECT)$/.test(t.tagName) || (t.tagName === "INPUT" && !/^(radio|checkbox|button|submit)$/.test(t.type)) || t.isContentEditable) return;
        if (pressable(t) && t.getAttribute("data-action") !== "sound") play("tick");
      }, true);
      ["pointerup", "touchend", "click"].forEach(function (ev) { document.addEventListener(ev, unlock, { capture: true, passive: true }); });
      document.querySelectorAll("[data-action='sound']").forEach(function (b) {
        b.addEventListener("click", function () { set(!enabled()); });
      });
      window.addEventListener("storage", function (e) { if (e.key === KEY) sync(); });
    }
    return { play: play, enabled: enabled, set: set, setup: setup };
  })();

  // ---------- KaTeX ----------
  var stats = { katexErrors: 0, mermaidErrors: 0, katex: 0, mermaid: 0, graph: null, recall: null };
  function renderMath(root) {
    if (typeof katex === "undefined") return;
    var nodes = (root || document).querySelectorAll(".katex-src");
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i], tex = el.textContent;
      if (el.querySelector(".katex")) continue;          // already rendered (a re-rendered pane, a cloned recall card): never twice
      try {
        katex.render(tex, el, { displayMode: el.dataset.display === "1", throwOnError: true, strict: "ignore", trust: false });
        el.classList.remove("katex-src"); el.classList.add("katex-done");      // retire the source marker once rendered
        if (el.dataset.display !== "1") glueMath(el);
        stats.katex++;
      } catch (e) {
        el.classList.add("katex-error");
        el.textContent = tex;
        el.title = e.message;
        stats.katexErrors++;
      }
    }
  }

  // Inline maths followed by punctuation ("$v$," / "$x$.") must not leave the comma or full stop alone at the start of the
  // next line: the rendered span and the punctuation right after it go into one no-wrap span (.kx-glue), and the formula's
  // last box goes into a no-wrap span of its own (.kx-tail; Chromium takes the break after an inline box from the box's
  // parent). Breaks *between* the formula's earlier boxes stay allowed, so a long formula still wraps as before.
  var GLUE_RE = /^[,.;:!?)\]}’”…%]+/;
  function glueMath(el) {
    var next = el.nextSibling;
    if (!next || next.nodeType !== 3 || !el.parentNode || (el.parentNode.classList && el.parentNode.classList.contains("kx-glue"))) return;
    var m = GLUE_RE.exec(next.nodeValue);
    if (!m) return;
    var wrap = document.createElement("span");
    wrap.className = "kx-glue";
    el.parentNode.insertBefore(wrap, el);
    wrap.appendChild(el);
    if (m[0].length < next.nodeValue.length) next.splitText(m[0].length);
    wrap.appendChild(next);
    var html = el.querySelector(".katex-html"), bases = html ? html.querySelectorAll(":scope > .base") : [];
    if (bases.length) {
      var tail = document.createElement("span"), last = bases[bases.length - 1];
      tail.className = "kx-tail";
      html.insertBefore(tail, last);
      tail.appendChild(last);
    }
  }

  // ---------- highlight.js + copy buttons ----------
  function highlight(root) {
    var blocks = (root || document).querySelectorAll("pre code");
    for (var i = 0; i < blocks.length; i++) {
      var code = blocks[i];
      if (typeof hljs !== "undefined") { try { hljs.highlightElement(code); } catch (e) {} }
      var pre = code.parentElement;
      if (pre.querySelector(".copy-btn")) continue;
      var btn = document.createElement("button");
      btn.className = "copy-btn"; btn.type = "button"; btn.textContent = "copy";
      btn.addEventListener("click", (function (c, b) { return function () {
        try { navigator.clipboard.writeText(c.textContent); b.textContent = "copied"; setTimeout(function () { b.textContent = "copy"; }, 1200); } catch (e) {}
      }; })(code, btn));
      pre.appendChild(btn);
    }
  }

  // ---------- Mermaid ----------
  var mermaidSeq = 0, MERMAID_MIN_PX = 11;
  // n (a Mermaid <pre>, or any scroller directly inside a .diagram) scrolls sideways (wide = true) or not: .mm-scroll on n,
  // .mm-wide on its .diagram box (the "scroll" line),
  // .mm-start / .mm-end follow the scroll position so the fade sits only on an edge that still hides something
  function markScroll(n, wide) {
    var box = n.parentElement && n.parentElement.classList.contains("diagram") ? n.parentElement : null;
    n.classList.toggle("mm-scroll", wide);
    if (box) box.classList.toggle("mm-wide", wide);
    if (!wide) { n.classList.remove("mm-start", "mm-end"); n.removeAttribute("tabindex"); return; }
    n.scrollLeft = 0;
    n.setAttribute("tabindex", "0");                          // keyboard users can scroll it too
    function upd() {
      n.classList.toggle("mm-start", n.scrollLeft > 4);
      var end = n.scrollLeft + n.clientWidth >= n.scrollWidth - 4;
      n.classList.toggle("mm-end", end);
      if (box) box.classList.toggle("mm-seen", end);
    }
    if (!n._mmScroll) { n._mmScroll = true; n.addEventListener("scroll", upd, { passive: true }); }
    upd();
  }
  // Mermaid's per-section palettes (timeline / journey / mindmap sections = cScale*, pie slices = pie*, git branches =
  // git*) default to hues; here every one is a neutral grey with the theme's text on it (>= 4.5:1), alternating in steps.
  function mermaidMono(dark) {
    var fills = dark ? ["#1d1d20", "#2a2a2e", "#232326", "#323236"] : ["#f2f2f1", "#e4e4e3", "#ebebea", "#d9d9d8"];
    var pies = dark ? ["#f2f2f2", "#a8a8a8", "#66666a", "#cfcfcf", "#858589", "#4a4a4e"] : ["#111111", "#5c5c5c", "#9c9c9c", "#3a3a3a", "#7c7c7c", "#bdbdbd"];
    var text = dark ? "#f2f2f2" : "#111111", line = dark ? "#a8a8a8" : "#555555", v = {};
    for (var i = 0; i < 12; i++) {
      v["cScale" + i] = fills[i % fills.length]; v["cScaleLabel" + i] = text; v["cScaleInv" + i] = line;
      v["cScalePeer" + i] = line; v["pie" + (i + 1)] = pies[i % pies.length];
    }
    for (var j = 0; j < 8; j++) { v["git" + j] = pies[j % pies.length]; v["gitBranchLabel" + j] = dark ? "#0c0c0d" : "#ffffff"; }
    v.pieStrokeColor = dark ? "#0c0c0d" : "#ffffff"; v.pieOuterStrokeColor = line; v.pieTitleTextColor = text;
    v.pieSectionTextColor = dark ? "#0c0c0d" : "#ffffff"; v.pieLegendTextColor = text;
    return v;
  }
  function renderMermaid(scope) {
    if (typeof mermaid === "undefined") return Promise.resolve();
    var dark = isDark(), base = dark ? { primaryColor: "#1d1d20", primaryBorderColor: "#e6e6e6", primaryTextColor: "#f2f2f2", lineColor: "#a8a8a8", secondaryColor: "#18181a", tertiaryColor: "#0c0c0d" }
                                     : { primaryColor: "#f2f2f1", primaryBorderColor: "#111111", primaryTextColor: "#111111", lineColor: "#555555", secondaryColor: "#f7f7f6", tertiaryColor: "#ffffff" };
    var mono = mermaidMono(dark);
    for (var k in mono) base[k] = mono[k];
    mermaid.initialize({
      startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "neutral",
      fontFamily: "-apple-system, BlinkMacSystemFont, Inter, Segoe UI, Roboto, sans-serif",
      themeVariables: base
    });
    var nodes = Array.prototype.slice.call((scope || document).querySelectorAll("pre.mermaid"));
    stats.mermaidErrors = 0; stats.mermaid = 0;
    var chain = Promise.resolve();
    nodes.forEach(function (n) {
      if (!n.dataset.src) n.dataset.src = n.textContent;
      var src = n.dataset.src;
      chain = chain.then(function () {
        return mermaid.parse(src, { suppressErrors: true }).then(function (ok) {
          if (!ok) throw new Error("parse failed");
          return mermaid.render("mmd-" + (++mermaidSeq), src);
        }).then(function (res) {
          n.innerHTML = res.svg; n.classList.remove("mermaid-error"); stats.mermaid++;
          var svg = n.querySelector("svg"), vb = svg && svg.viewBox && svg.viewBox.baseVal;
          if (svg && vb && vb.width) {           // Mermaid caps at intrinsic width; scale small diagrams up to readable size,
            // but never so far that labels outgrow the body text (~1.15x) or a diagram grows past ~560px tall (natively
            // taller ones stay native): a narrow top-down chain stays a column instead of becoming a tower
            var avail = (n.parentElement && n.parentElement.clientWidth) || 700;
            var lbl = svg.querySelector(".nodeLabel, .label, text"), lpx = (lbl && parseFloat(getComputedStyle(lbl).fontSize)) || 16;
            var bpx = parseFloat(getComputedStyle(document.body).fontSize) || 18;
            var k = Math.max(1, Math.min(2.2, 880 / vb.width, 560 / (vb.height || 1), 1.15 * bpx / lpx));
            svg.style.maxWidth = "100%"; svg.style.height = "auto";
            svg.style.width = Math.min(avail, vb.width * k) + "px";
            // a diagram wider than its column is never shrunk until its labels drop below ~11px (a phone, a wide LR
            // flowchart): it keeps that size and scrolls sideways in its own box, with a fade + "scroll" line as the hint
            var shown = svg.getBoundingClientRect().width, minW = Math.ceil(vb.width * MERMAID_MIN_PX / lpx);
            var wide = shown > 0 && minW > shown * 1.08;                  // "about 11px": down to ~10.2px it still just shrinks
            if (wide) { svg.style.setProperty("max-width", "none", "important"); svg.style.width = minW + "px"; }
            markScroll(n, wide);
          }
        }).catch(function (e) {
          n.textContent = src; n.classList.add("mermaid-error"); n.title = String(e && e.message || e); stats.mermaidErrors++;
        });
      });
    });
    return chain;
  }

  // ---------- TOC scroll-spy + progress ----------
  function setupSpy() {
    var links = Array.prototype.slice.call(document.querySelectorAll(".toc a[href^='#']"));
    if (!links.length) return;
    var targets = links.map(function (a) { return document.getElementById(decodeURIComponent(a.getAttribute("href").slice(1))); }).filter(Boolean);
    function update() {
      var y = window.scrollY + 90, current = targets[0];
      for (var i = 0; i < targets.length; i++) { if (targets[i].offsetTop <= y) current = targets[i]; }
      links.forEach(function (a) { a.classList.toggle("active", current && a.getAttribute("href") === "#" + current.id); });
      var active = document.querySelector(".toc a.active");
      if (active && active.scrollIntoViewIfNeeded) active.scrollIntoViewIfNeeded(false);
      var doc = document.documentElement;
      var max = doc.scrollHeight - window.innerHeight;
      var bar = document.querySelector(".progress");
      if (bar) bar.style.width = (max > 0 ? Math.min(100, 100 * window.scrollY / max) : 0) + "%";
    }
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  }

  // ---------- reveal / persist ----------
  function setupReveal() {
    var s = state();
    var details = document.querySelectorAll("details.reveal[data-key]");
    Array.prototype.forEach.call(details, function (d) {
      if (s["open:" + d.dataset.key]) d.open = true;
      d.addEventListener("toggle", function () { var p = {}; p["open:" + d.dataset.key] = d.open; saveState(p); });
    });
    document.querySelectorAll("[data-action='reveal-all']").forEach(function (b) {
      b.addEventListener("click", function () { document.querySelectorAll("details.reveal").forEach(function (d) { d.open = true; }); });
    });
    document.querySelectorAll("[data-action='hide-all']").forEach(function (b) {
      b.addEventListener("click", function () { document.querySelectorAll("details.reveal").forEach(function (d) { d.open = false; }); });
    });
    document.querySelectorAll(".done-toggle input").forEach(function (cb) {
      var key = "done:" + cb.dataset.key, card = cb.closest(".exercise");
      cb.checked = !!s[key];
      if (card) card.classList.toggle("is-done", cb.checked);
      cb.addEventListener("change", function () { var p = {}; p[key] = cb.checked; saveState(p); if (card) card.classList.toggle("is-done", cb.checked); });
    });
    document.querySelectorAll("[data-action='theme']").forEach(function (b) {
      b.addEventListener("click", function () { setTheme(isDark() ? "light" : "dark"); });
    });
    var rail = document.getElementById("toc-rail");
    document.querySelectorAll("[data-action='contents']").forEach(function (b) {
      b.addEventListener("click", function () { if (rail) rail.classList.toggle("open"); });
    });
    if (rail) rail.addEventListener("click", function (e) { if (e.target.tagName === "A") rail.classList.remove("open"); });
  }

  // ---------- tabs ----------
  function setupTabs() {
    document.querySelectorAll(".tabs").forEach(function (box) {
      var tabs = box.querySelectorAll(".tab"), panels = box.querySelectorAll(".tabpanel");
      function select(i) {
        tabs.forEach(function (t, j) { t.setAttribute("aria-selected", i === j ? "true" : "false"); });
        panels.forEach(function (p, j) { p.hidden = i !== j; });
        if (box.id) { var p = {}; p["tab:" + box.id] = i; saveState(p); }
      }
      tabs.forEach(function (t, i) { t.addEventListener("click", function () { select(i); }); });
      var saved = box.id ? state()["tab:" + box.id] : null;
      select(typeof saved === "number" && saved < tabs.length ? saved : 0);
    });
  }

  // ---------- keyboard nav ----------
  function setupKeys() {
    var heads = Array.prototype.slice.call(document.querySelectorAll(".content h2[id], .content section[id] > h2, .section-block[id]"));
    document.addEventListener("keydown", function (e) {
      if (e.target && /INPUT|TEXTAREA/.test(e.target.tagName)) return;
      if (e.key !== "j" && e.key !== "k") return;
      var y = window.scrollY + 10, idx = -1;
      for (var i = 0; i < heads.length; i++) { if (heads[i].getBoundingClientRect().top + window.scrollY <= y + 2) idx = i; }
      var next = e.key === "j" ? Math.min(heads.length - 1, idx + 1) : Math.max(0, idx - 1);
      if (heads[next]) heads[next].scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  // ---------- concept graph (interactive map) ----------
  // Data comes pre-rendered from harness/graph.py (<script class="cgraph-data">). Layout is a small layered
  // (Sugiyama-style) pass: orient edges "earlier idea -> later idea", drop cycle-closing edges, longest-path columns, a bend
  // point per layer a long edge skips, barycentre sweeps + adjacent swaps (the order with the fewest crossings wins), then
  // each node placed as near its neighbours as spacing allows. No physics, so the picture is deterministic and
  // screenshots are stable.
  var CG_REVERSED = { "depends-on": 1, "uses": 1, "example-of": 1, "generalizes": 1 };   // drawn source->target, but the target is the earlier idea
  var CG_UNDIRECTED = { "contrasts-with": 1, "equivalent-to": 1 };
  var SVG_NS = "http://www.w3.org/2000/svg", cgSeq = 0, cgCtx = null;
  function cgTextWidth(text, font) {
    if (!cgCtx) cgCtx = document.createElement("canvas").getContext("2d");
    if (cgCtx.font !== font) cgCtx.font = font;
    return cgCtx.measureText(text).width;
  }
  function cgWrap(label, font, maxW) {
    var words = String(label).split(/\s+/), lines = [], cur = "";
    for (var i = 0; i < words.length; i++) {
      var t = cur ? cur + " " + words[i] : words[i];
      if (cur && cgTextWidth(t, font) > maxW) { lines.push(cur); cur = words[i]; } else cur = t;
    }
    if (cur) lines.push(cur);
    if (lines.length > 3) { lines = lines.slice(0, 3); lines[2] = lines[2].replace(/\s*\S*$/, "") + "…"; }
    return lines;
  }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function svgEl(name, attrs, parent) { var e = document.createElementNS(SVG_NS, name); for (var k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; }
  function r1(x) { return Math.round(x * 10) / 10; }

  // opts.minScale (Learner General): the map must fit the pane's width at this zoom or more, so node text never shrinks
  // below ~12px. When neither natural orientation does, the layers are re-cut top->bottom with at most what fits across
  // (a long, narrow map the pane scrolls through) instead. opts.maxH: the tallest the host lets the map grow.
  function cgLayout(nodes, edges, cw, ch, opts) {
    opts = opts || {};
    var byId = {}, succ = {}, pred = {}, depth = {}, i, k;
    nodes.forEach(function (n) { byId[n.id] = n; succ[n.id] = []; pred[n.id] = []; depth[n.id] = 0; });
    edges.forEach(function (e) {
      if (CG_UNDIRECTED[e.kind]) return;
      var a = e.source, b = e.target;
      if (CG_REVERSED[e.kind]) { a = e.target; b = e.source; }
      if (a !== b && succ[a].indexOf(b) < 0) succ[a].push(b);
    });
    var state = {}, post = [];                                   // DFS: drop back edges so the rest is a DAG
    function dfs(u) { state[u] = 1; succ[u] = succ[u].filter(function (v) { if (state[v] === 1) return false; if (!state[v]) dfs(v); return true; }); state[u] = 2; post.push(u); }
    nodes.forEach(function (n) { if (!state[n.id]) dfs(n.id); });
    post.reverse().forEach(function (u) { succ[u].forEach(function (v) { pred[v].push(u); depth[v] = Math.max(depth[v], depth[u] + 1); }); });
    nodes.forEach(function (n) {                                 // a pure source sits right before its first successor, not at layer 0
      if (!pred[n.id].length && succ[n.id].length) { var m = Infinity; succ[n.id].forEach(function (v) { m = Math.min(m, depth[v]); }); depth[n.id] = Math.max(0, m - 1); }
    });
    var maxD = 0; nodes.forEach(function (n) { maxD = Math.max(maxD, depth[n.id]); });
    if (maxD === 0 && nodes.length > 3) {                        // nothing directed at all: fall back to a grid
      var perRow = Math.ceil(Math.sqrt(nodes.length));
      nodes.forEach(function (n, j) { depth[n.id] = j % perRow; });
      maxD = perRow - 1;
    }

    // ---- orientation: whichever of left->right / top->bottom fills the pane better (larger fit scale)
    var GAP_MAIN_LR = 104, GAP_MAIN_TB = 72, GAP_CROSS = 22, GAP_DUMMY = 10, DUMMY = 4, maxW = 0, maxH = 0;
    nodes.forEach(function (n) { maxW = Math.max(maxW, n.w); maxH = Math.max(maxH, n.h); });
    function stacks(layerOf, nl) {                               // widest layer across, long edges' bend points included
      var sw = [], sh = [], cnt = [], dn = [];
      for (var l = 0; l < nl; l++) { sw.push(0); sh.push(0); cnt.push(0); dn.push(0); }
      nodes.forEach(function (n) { var l = layerOf[n.id]; sw[l] += n.w; sh[l] += n.h; cnt[l]++; });
      edges.forEach(function (e) { var a = layerOf[e.source], b = layerOf[e.target]; for (var q = Math.min(a, b) + 1; q < Math.max(a, b); q++) dn[q]++; });
      for (l = 0; l < nl; l++) {
        var g = GAP_CROSS * Math.max(0, cnt[l] - 1) + (DUMMY + GAP_DUMMY) * dn[l];
        sw[l] += g; sh[l] += g;
      }
      return { W: Math.max.apply(null, sw), H: Math.max.apply(null, sh) };
    }
    var nl = maxD + 1, st = stacks(depth, nl), vertical, gapLR = GAP_MAIN_LR, gapTB = GAP_MAIN_TB, capW = 0;
    var lr = { W: nl * (maxW + gapLR) - gapLR, H: st.H }, tb = { W: st.W, H: nl * (maxH + gapTB) - gapTB };
    if (opts.minScale) {
      var aw = Math.max(120, cw - 56) / opts.minScale, ah = Math.max(200, (opts.maxH || ch) - 52) / opts.minScale;
      if (lr.W > aw && nl > 1 && nl * maxW + (nl - 1) * 56 <= aw) { gapLR = Math.floor((aw - nl * maxW) / (nl - 1)); lr.W = nl * (maxW + gapLR) - gapLR; }
      var okLR = lr.W <= aw, okTB = tb.W <= aw;
      if (okLR && okTB) vertical = nl > 1 && Math.min(aw / tb.W, ah / tb.H) > Math.min(aw / lr.W, ah / lr.H) * 1.05;
      else if (okLR || okTB) vertical = okTB;
      else { vertical = true; capW = aw; gapTB = 56; depth = bestBound(aw); }
    } else {
      var fitLR = Math.min(cw / lr.W, ch / lr.H), fitTB = Math.min(cw / tb.W, ch / tb.H);
      vertical = nl > 1 && fitTB > fitLR * 1.05;
    }
    // width-bounded layering: nodes in topological order, each in the first layer at or after its predecessors that still
    // has room across (leaving room for a couple of long edges' bends); then a pure source moves down next to its successor.
    // Run top-down and bottom-up (successors first, then flipped); the one with the shorter edges in all wins.
    function boundLayers(cap, rev) {
      var P = rev ? succ : pred, S = rev ? pred : succ, key = {}, hgt = {}, lay = {}, use = [];
      function height(u) { if (hgt[u] != null) return hgt[u]; hgt[u] = 0; var m = 0; S[u].forEach(function (v) { m = Math.max(m, height(v) + 1); }); return (hgt[u] = m); }
      function level(u) { if (key[u] != null) return key[u]; key[u] = 0; var m = 0; P[u].forEach(function (v) { m = Math.max(m, level(v) + 1); }); return (key[u] = m); }
      nodes.forEach(function (n) { level(n.id); });
      nodes.forEach(function (n) {                               // a pure source sits right before its first successor
        if (!P[n.id].length && S[n.id].length) { var m = Infinity; S[n.id].forEach(function (v) { m = Math.min(m, key[v]); }); key[n.id] = Math.max(0, m - 1); }
      });
      function add(l, w, gap) { use[l] = (use[l] ? use[l] + gap : 0) + w; }
      function room(l, w) { return !use[l] || use[l] + GAP_CROSS + w <= cap - 2 * (DUMMY + GAP_DUMMY); }
      nodes.map(function (n, j) { return { id: n.id, j: j }; })
        .sort(function (a, b) { return key[a.id] - key[b.id] || height(b.id) - height(a.id) || a.j - b.j; })
        .forEach(function (o) {
          var u = o.id, lb = P[u].length ? 0 : key[u], w = byId[u].w;
          P[u].forEach(function (p) { lb = Math.max(lb, lay[p] + 1); });
          while (!room(lb, w)) lb++;
          lay[u] = lb; add(lb, w, GAP_CROSS);
          P[u].forEach(function (p) { for (var l = lay[p] + 1; l < lb; l++) add(l, DUMMY, GAP_DUMMY); });
        });
      nodes.forEach(function (n) {
        if (P[n.id].length || !S[n.id].length) return;
        var m = Infinity; S[n.id].forEach(function (v) { m = Math.min(m, lay[v]); });
        for (var l = m - 1; l > lay[n.id]; l--) if (room(l, n.w)) { use[lay[n.id]] -= n.w + GAP_CROSS; lay[n.id] = l; add(l, n.w, GAP_CROSS); break; }
      });
      var lo = Infinity, hi = -Infinity; nodes.forEach(function (n) { lo = Math.min(lo, lay[n.id]); hi = Math.max(hi, lay[n.id]); });
      nodes.forEach(function (n) { lay[n.id] = rev ? hi - lay[n.id] : lay[n.id] - lo; });
      return lay;
    }
    function spanOf(lay) { var t = 0, top = 0; edges.forEach(function (e) { t += Math.abs(lay[e.source] - lay[e.target]); }); nodes.forEach(function (n) { top = Math.max(top, lay[n.id]); }); return t * 100 + top; }
    function bestBound(cap) { var a = boundLayers(cap, false), b = boundLayers(cap, true); return spanOf(b) < spanOf(a) ? b : a; }

    // ---- layers + a bend point ("dummy") per layer an edge skips, so ordering sees long edges too
    nl = 0; nodes.forEach(function (n) { n.layer = depth[n.id]; nl = Math.max(nl, n.layer + 1); });
    var layers = []; for (i = 0; i < nl; i++) layers.push([]);
    nodes.forEach(function (n) { layers[n.layer].push(n.id); });
    var up = {}, down = {}, isD = {}, dseq = 0, posOf = {};
    nodes.forEach(function (n) { up[n.id] = []; down[n.id] = []; });
    edges.forEach(function (e) {
      var la = byId[e.source].layer, lb = byId[e.target].layer;
      e.chain = null;
      if (la === lb) return;
      var lo = la < lb ? e.source : e.target, hi = la < lb ? e.target : e.source, prev = lo, chain = [];
      for (var l = Math.min(la, lb) + 1; l < Math.max(la, lb); l++) {
        var d = "\u0001" + (dseq++); isD[d] = 1; up[d] = [prev]; down[d] = []; down[prev].push(d); layers[l].push(d); chain.push(d); prev = d;
      }
      down[prev].push(hi); up[hi].push(prev);
      e.chain = la < lb ? chain : chain.reverse();
    });
    function index() { layers.forEach(function (c) { c.forEach(function (id, j) { posOf[id] = j; }); }); }
    function crossBetween(l) {                                  // crossings between layer l and l+1
      var segs = [], n = 0;
      layers[l].forEach(function (id) { down[id].forEach(function (v) { segs.push([posOf[id], posOf[v]]); }); });
      for (var a = 0; a < segs.length; a++) for (var b = a + 1; b < segs.length; b++) if ((segs[a][0] - segs[b][0]) * (segs[a][1] - segs[b][1]) < 0) n++;
      return n;
    }
    function crossings() { index(); var n = 0; for (var l = 0; l + 1 < nl; l++) n += crossBetween(l); return n; }
    function pairCross(a, b) {                                 // crossings among a's and b's edges with a left of b
      var n = 0;
      [up, down].forEach(function (nb) { nb[a].forEach(function (x) { nb[b].forEach(function (y) { if (posOf[x] > posOf[y]) n++; }); }); });
      return n;
    }
    function sweep(l, nb) {                                     // barycentre order of layer l against its neighbours nb
      var c = layers[l], slots = new Array(c.length), mov = [];
      c.forEach(function (id, j) {
        var t = 0, m = nb[id].length;
        nb[id].forEach(function (x) { t += posOf[x]; });
        if (m) mov.push({ id: id, key: t / m, j: j }); else slots[j] = id;      // no neighbours there: keeps its slot
      });
      mov.sort(function (a, b) { return a.key - b.key || a.j - b.j; });
      for (var j = 0, q = 0; j < c.length; j++) if (slots[j] == null) slots[j] = mov[q++].id;
      layers[l] = slots; slots.forEach(function (id, j) { posOf[id] = j; });
    }
    function transpose() {
      for (var pass = 0, better = true; better && pass < 6; pass++) {
        better = false;
        layers.forEach(function (c) {
          for (var j = 0; j + 1 < c.length; j++) {
            if (pairCross(c[j + 1], c[j]) < pairCross(c[j], c[j + 1])) {
              var t = c[j]; c[j] = c[j + 1]; c[j + 1] = t; posOf[c[j]] = j; posOf[c[j + 1]] = j + 1; better = true;
            }
          }
        });
      }
    }
    var best = layers.map(function (c) { return c.slice(); }), bestN = crossings();
    for (var it = 0; it < 16 && bestN > 0; it++) {
      if (it % 2 === 0) for (k = 1; k < nl; k++) sweep(k, up); else for (k = nl - 2; k >= 0; k--) sweep(k, down);
      transpose();
      var cn = crossings();
      if (cn < bestN) { bestN = cn; best = layers.map(function (c) { return c.slice(); }); }
    }
    layers = best; index();

    // ---- coordinates across the layers: each item as close to the mean of its neighbours as order + spacing allow
    // (weighted least squares, solved exactly per layer by pool-adjacent-violators), inside a bounded width
    function cs(id) { return isD[id] ? DUMMY : vertical ? byId[id].w : byId[id].h; }
    function sep(a, b) { return (cs(a) + cs(b)) / 2 + (isD[a] || isD[b] ? GAP_DUMMY : GAP_CROSS); }
    var X = {}, packedW = 0;
    function pack() {
      packedW = 0;
      layers.forEach(function (c) {
        var x = 0;
        c.forEach(function (id, j) { if (j) x += sep(c[j - 1], id); X[id] = x; });
        var w = c.length ? x + (cs(c[0]) + cs(c[c.length - 1])) / 2 : 0;
        c.forEach(function (id) { X[id] += cs(c[0]) / 2 - w / 2; });
        packedW = Math.max(packedW, w);
      });
    }
    pack();
    if (opts.minScale && packedW > aw) { GAP_CROSS = 14; GAP_DUMMY = 6; DUMMY = 4; pack(); }   // tighter spacing before a sideways scroll
    var room = capW || (opts.minScale ? aw : 0), bw = Math.max(packedW, room ? Math.min(room, Math.max(packedW * 1.12, capW)) : packedW), B0 = -bw / 2, B1 = bw / 2;
    function place(c, nbs) {
      if (!c.length) return;
      var O = [0], blocks = [];
      for (var j = 1; j < c.length; j++) O.push(O[j - 1] + sep(c[j - 1], c[j]));
      c.forEach(function (id, j) {
        var t = 0, m = 0;
        nbs.forEach(function (nb) { nb[id].forEach(function (x) { var q = isD[x] && !isD[id] ? 0.25 : 1; t += q * X[x]; m += q; }); });   // a node follows nodes more than bends
        var want = m ? t / m : X[id], w = (m ? m : 0.2) * (isD[id] ? 3 : 1);   // bends weigh more: long edges stay straight
        blocks.push({ s: w * (want - O[j]), w: w, a: j, b: j });
        while (blocks.length > 1) {
          var p = blocks[blocks.length - 2], q = blocks[blocks.length - 1];
          if (p.s / p.w <= q.s / q.w) break;
          blocks.splice(-2, 2, { s: p.s + q.s, w: p.w + q.w, a: p.a, b: q.b });
        }
      });
      var last = c.length - 1, lo0 = B0 + cs(c[0]) / 2, hi0 = B1 - cs(c[last]) / 2 - O[last];
      blocks.forEach(function (bl) { for (var j = bl.a; j <= bl.b; j++) X[c[j]] = Math.min(Math.max(bl.s / bl.w, lo0), Math.max(lo0, hi0)) + O[j]; });
    }
    for (it = 0; it < 12; it++) {
      if (it % 2 === 0) for (k = 1; k < nl; k++) place(layers[k], [up]); else for (k = nl - 2; k >= 0; k--) place(layers[k], [down]);
    }
    for (it = 0; it < 2; it++) for (k = 0; k < nl; k++) place(layers[k], [up, down]);

    // ---- main axis + normalise to the origin
    var mainStep = vertical ? maxH + gapTB : maxW + gapLR, x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, P = {};
    layers.forEach(function (c, l) {
      var main = l * mainStep + (vertical ? maxH : maxW) / 2;
      c.forEach(function (id) { P[id] = vertical ? { x: X[id], y: main } : { x: main, y: X[id] }; });
    });
    Object.keys(P).forEach(function (id) {                       // bend points count: a long edge never runs outside the map
      var p = P[id], hw = isD[id] ? DUMMY : byId[id].w / 2, hh = isD[id] ? DUMMY : byId[id].h / 2;
      x0 = Math.min(x0, p.x - hw); x1 = Math.max(x1, p.x + hw); y0 = Math.min(y0, p.y - hh); y1 = Math.max(y1, p.y + hh);
    });
    Object.keys(P).forEach(function (id) { P[id].x -= x0; P[id].y -= y0; });
    nodes.forEach(function (n) { n.x = P[n.id].x; n.y = P[n.id].y; });
    layers.forEach(function (c) { var r = 0; c.forEach(function (id) { if (!isD[id]) byId[id].row = r++; }); });
    edges.forEach(function (e) { e.pts = e.chain && e.chain.length ? e.chain.map(function (d) { return { x: P[d].x, y: P[d].y }; }) : null; delete e.chain; });
    return { vertical: vertical, bounded: !!capW, W: x1 - x0, H: y1 - y0, crossings: bestN };
  }

  // opts (hosts that size the map themselves, Learner General): minScale = the smallest zoom the opening view may use, so
  // the layout fits the pane's width at that zoom (narrower label wrap, then a top->bottom cut); maxH = how tall it may grow
  function ConceptGraph(box, opts) {
    opts = opts || {};
    var dataEl = box.querySelector("script.cgraph-data"), svg = box.querySelector("svg.cgraph-svg"), panel = box.querySelector(".cgraph-panel");
    if (!dataEl || !svg || !panel) return;
    var data; try { data = JSON.parse(dataEl.textContent); } catch (e) { return; }
    if (!data.nodes || !data.nodes.length) return;
    var body = box.querySelector(".cgraph-body"), baseH = svg.clientHeight || 470, paneW = svg.clientWidth || 640;
    // label wrap: 150px, or narrower when two nodes side by side would not fit a narrow pane at minScale
    var WRAP = opts.minScale ? Math.max(96, Math.min(150, Math.floor(((Math.max(120, paneW - 52) / opts.minScale) - 22) / 2) - 32)) : 150;
    var FONT = "600 12.5px " + (getComputedStyle(document.body).getPropertyValue("--sans") || "sans-serif");
    var LFONT = "500 10.5px " + (getComputedStyle(document.body).getPropertyValue("--sans") || "sans-serif");
    var byId = {}, edgeById = {}, adj = {};
    var nodes = data.nodes.map(function (n) {
      var o = { id: n.id, label: n.label, kind: n.kind, status: n.status, summary: n.summary, href: n.href, source_anchor: n.source_anchor };
      byId[o.id] = o; adj[o.id] = []; return o;
    });
    function measure(wrap) {                                     // false when some label no longer fits three lines
      var whole = true;
      nodes.forEach(function (o) {
        var lines = cgWrap(o.label, FONT, wrap), w = 0;
        if (/…$/.test(lines[lines.length - 1]) && !/…$/.test(o.label)) whole = false;
        lines.forEach(function (l) { w = Math.max(w, cgTextWidth(l, FONT)); });
        o.lines = lines; o.w = Math.max(88, Math.round(w) + 32); o.h = 16 * lines.length + 16;
      });
      return whole;
    }
    measure(WRAP);
    var edges = data.edges.filter(function (e) { return byId[e.source] && byId[e.target] && e.source !== e.target; });
    var pairs = {};
    edges.forEach(function (e) { var k = e.source < e.target ? e.source + "|" + e.target : e.target + "|" + e.source; pairs[k] = (pairs[k] || 0) + 1; });
    edges.forEach(function (e) { var k = e.source < e.target ? e.source + "|" + e.target : e.target + "|" + e.source; e.bow = pairs[k] > 1 ? (e.source < e.target ? 1 : -1) : 0; edgeById[e.id] = e; adj[e.source].push(e); adj[e.target].push(e); });
    var lay = cgLayout(nodes, edges, paneW, baseH, opts);
    if (lay.bounded) {                                           // a narrower label wrap may let the natural layering fit after all
      for (var wi = 0, wraps = [120, 104, 92, 80]; wi < wraps.length && lay.bounded; wi++) {
        if (wraps[wi] >= WRAP) continue;
        if (measure(wraps[wi])) lay = cgLayout(nodes, edges, paneW, baseH, opts);
      }
      if (lay.bounded) { measure(WRAP); lay = cgLayout(nodes, edges, paneW, baseH, opts); }
    }
    var needH = Math.min(660, Math.max(baseH, Math.ceil((lay.H + 56) * Math.min(1, paneW / (lay.W + 56)))));
    if (body && needH > baseH) body.style.setProperty("--cg-h", needH + "px");      // taller map -> taller pane (up to a limit), never smaller text

    // ---- build the SVG once; afterwards only transforms / path data change
    svg.textContent = "";
    var uid = "cg" + (++cgSeq), defs = svgEl("defs", {}, svg);
    ["", "lit", "sel"].forEach(function (st) {
      var m = svgEl("marker", { id: uid + "-arrow" + (st && "-" + st), viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 8, markerHeight: 8, orient: "auto-start-reverse" }, defs);
      svgEl("path", { d: "M0,0 L10,5 L0,10 z", "class": "cg-arrow" + (st && " cg-arrow-" + st) }, m);
    });
    var gEdges = svgEl("g", { "class": "cg-edges" }, svg), gNodes = svgEl("g", { "class": "cg-nodes" }, svg);
    edges.forEach(function (e) {
      e.g = svgEl("g", { "class": "cg-edge-g" + (CG_UNDIRECTED[e.kind] ? " undirected" : ""), "data-id": e.id }, gEdges);
      e.path = svgEl("path", { "class": "cg-edge" }, e.g);
      if (!CG_UNDIRECTED[e.kind]) e.path.setAttribute("marker-end", "url(#" + uid + "-arrow)");
      e.hit = svgEl("path", { "class": "cg-edge-hit" }, e.g);
      var tw = Math.round(cgTextWidth(e.relation, LFONT)) + 10;
      e.lbl = svgEl("g", { "class": "cg-elabel" }, e.g);
      svgEl("rect", { x: -tw / 2, y: -8, width: tw, height: 15, rx: 3, ry: 3 }, e.lbl);
      svgEl("text", { "text-anchor": "middle", y: 3.5 }, e.lbl).textContent = e.relation;
      svgEl("title", {}, e.g).textContent = byId[e.source].label + " → " + byId[e.target].label + ": " + e.relation;
    });
    nodes.forEach(function (n) {
      n.g = svgEl("g", { "class": "cg-node", "data-id": n.id, "data-kind": n.kind, tabindex: 0, role: "button", "aria-label": n.label + " (" + n.kind + (n.status ? ", " + n.status : "") + ")" }, gNodes);
      if (n.status) n.g.setAttribute("data-status", n.status);           // Learner General: mastered | learning | upcoming
      svgEl("rect", { x: -n.w / 2, y: -n.h / 2, width: n.w, height: n.h, rx: 7, ry: 7 }, n.g);
      svgEl("rect", { "class": "cg-stripe", x: -n.w / 2 + 5, y: -n.h / 2 + 7, width: 3, height: n.h - 14, rx: 1.5 }, n.g);
      var t = svgEl("text", { "text-anchor": "middle", y: -n.h / 2 + 20 }, n.g);
      n.lines.forEach(function (l, i) { svgEl("tspan", { x: 3, dy: i ? 16 : 0 }, t).textContent = l; });
      svgEl("title", {}, n.g).textContent = n.label;
      if (n.status === "mastered") {                             // a ✓ on the corner (style.css .cg-tick): mastered is never colour alone
        var tick = svgEl("g", { "class": "cg-tick", transform: "translate(" + r1(n.w / 2 - 3) + "," + r1(-n.h / 2 + 3) + ")" }, n.g);
        svgEl("circle", { r: 7.5, cx: 0, cy: 0 }, tick);
        svgEl("path", { d: "M-3.4 0.2 l2.3 2.3 4.4-4.6" }, tick);
      }
      placeNode(n);
    });
    edges.forEach(routeEdge);
    if (edges.length > 12) {                                     // dense map: labels would collide — show them on hover / selection only
      svg.classList.add("labels-off");
      box.querySelectorAll("[data-cg='labels']").forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
    }

    function placeNode(n) { n.g.setAttribute("transform", "translate(" + r1(n.x) + "," + r1(n.y) + ")"); }
    function port(n, ux, uy) {                                    // point on n's box in direction (ux,uy)
      var sx = Math.abs(ux) > 1e-6 ? (n.w / 2) / Math.abs(ux) : Infinity, sy = Math.abs(uy) > 1e-6 ? (n.h / 2) / Math.abs(uy) : Infinity, s = Math.min(sx, sy);
      return { x: n.x + ux * s, y: n.y + uy * s };
    }
    function routeEdge(e) {
      var a = byId[e.source], b = byId[e.target], dx = b.x - a.x, dy = b.y - a.y, p0, p3, c1, c2;
      var span = Math.abs((a.layer || 0) - (b.layer || 0));
      var clear = lay.vertical ? Math.max(a.w, b.w) * 0.7 + 14 : Math.max(a.h, b.h) * 0.7 + 14;      // enough to clear a skipped node's box
      var hop = span >= 2 ? ((a.layer + b.layer) % 2 ? 1 : -1) * (clear + 12 * (span - 2)) : 0;   // long hops bow around the layers they skip
      var bow = e.bow * 16 + hop;
      if (e.pts && e.pts.length) {                                // a long edge: through its bend points, one S-curve per layer
        var P = e.pts, f = P[0], l = P[P.length - 1], pts, seg = [], mid;
        if (lay.vertical) { p0 = { x: a.x, y: a.y + (f.y > a.y ? 1 : -1) * a.h / 2 }; p3 = { x: b.x, y: b.y + (l.y > b.y ? 1 : -1) * b.h / 2 }; }
        else { p0 = { x: a.x + (f.x > a.x ? 1 : -1) * a.w / 2, y: a.y }; p3 = { x: b.x + (l.x > b.x ? 1 : -1) * b.w / 2, y: b.y }; }
        pts = [p0].concat(P, [p3]);
        var nP = pts.length, ghost = function (e0, e1) {          // mirror point: the curve leaves / enters a box square to its side
          return lay.vertical ? { x: e0.x, y: 2 * e0.y - e1.y } : { x: 2 * e0.x - e1.x, y: e0.y };
        };
        var ext = [ghost(pts[0], pts[1])].concat(pts, [ghost(pts[nP - 1], pts[nP - 2])]);
        for (var q = 1; q < ext.length - 2; q++) {                 // Catmull-Rom through the bend points, as cubic Béziers
          var s0 = ext[q], s1 = ext[q + 1], sa = ext[q - 1], sb = ext[q + 2];
          seg.push([s0, { x: s0.x + (s1.x - sa.x) / 6, y: s0.y + (s1.y - sa.y) / 6 }, { x: s1.x - (sb.x - s0.x) / 6, y: s1.y - (sb.y - s0.y) / 6 }, s1]);
        }
        var dd = "M" + r1(p0.x) + "," + r1(p0.y) + seg.map(function (z) { return " C" + r1(z[1].x) + "," + r1(z[1].y) + " " + r1(z[2].x) + "," + r1(z[2].y) + " " + r1(z[3].x) + "," + r1(z[3].y); }).join("");
        e.path.setAttribute("d", dd); e.hit.setAttribute("d", dd);
        mid = seg[Math.floor((seg.length - 1) / 2)];          // label mid-segment, in a gap between layers (a bend sits beside nodes)
        e.lbl.setAttribute("transform", "translate(" + r1((mid[0].x + 3 * mid[1].x + 3 * mid[2].x + mid[3].x) / 8) + "," + r1((mid[0].y + 3 * mid[1].y + 3 * mid[2].y + mid[3].y) / 8) + ")");
        return;
      }
      if (!lay.vertical && Math.abs(dx) > (a.w + b.w) / 2 + 20 && Math.abs(dx) >= Math.abs(dy) * 0.5) {   // left->right S-curve between facing sides
        var sg = dx > 0 ? 1 : -1, k = Math.max(28, Math.abs(dx) * 0.4);
        p0 = { x: a.x + sg * a.w / 2, y: a.y }; p3 = { x: b.x - sg * b.w / 2, y: b.y };
        c1 = { x: p0.x + sg * k, y: p0.y + bow }; c2 = { x: p3.x - sg * k, y: p3.y + bow };
      } else if (lay.vertical && Math.abs(dy) > (a.h + b.h) / 2 + 16 && Math.abs(dy) >= Math.abs(dx) * 0.5) {   // top->bottom S-curve
        var sv = dy > 0 ? 1 : -1, kv = Math.max(24, Math.abs(dy) * 0.4);
        p0 = { x: a.x, y: a.y + sv * a.h / 2 }; p3 = { x: b.x, y: b.y - sv * b.h / 2 };
        c1 = { x: p0.x + bow, y: p0.y + sv * kv }; c2 = { x: p3.x + bow, y: p3.y - sv * kv };
      } else {                                                    // same layer / nearby: border to border, bowed when not adjacent
        var len = Math.sqrt(dx * dx + dy * dy) || 1, ux = dx / len, uy = dy / len;
        p0 = port(a, ux, uy); p3 = port(b, -ux, -uy);
        var off = (e.bow || (Math.abs((a.row || 0) - (b.row || 0)) > 1 ? 1 : 0)) * 28;
        c1 = { x: p0.x + (p3.x - p0.x) / 3 - uy * off, y: p0.y + (p3.y - p0.y) / 3 + ux * off };
        c2 = { x: p0.x + 2 * (p3.x - p0.x) / 3 - uy * off, y: p0.y + 2 * (p3.y - p0.y) / 3 + ux * off };
      }
      var d = "M" + r1(p0.x) + "," + r1(p0.y) + " C" + r1(c1.x) + "," + r1(c1.y) + " " + r1(c2.x) + "," + r1(c2.y) + " " + r1(p3.x) + "," + r1(p3.y);
      e.path.setAttribute("d", d); e.hit.setAttribute("d", d);
      e.lbl.setAttribute("transform", "translate(" + r1((p0.x + 3 * c1.x + 3 * c2.x + p3.x) / 8) + "," + r1((p0.y + 3 * c1.y + 3 * c2.y + p3.y) / 8) + ")");
    }

    // ---- view: pan / zoom through the viewBox (1 unit = 1 css px at zoom 1; fit never upscales)
    var vb = { x: 0, y: 0, w: 1, h: 1 };
    function setVB() { svg.setAttribute("viewBox", r1(vb.x) + " " + r1(vb.y) + " " + r1(vb.w) + " " + r1(vb.h)); }
    function bounds(list) {                                       // the whole map (list === nodes) includes long edges' bend points
      var b = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
      list.forEach(function (n) { b.x0 = Math.min(b.x0, n.x - n.w / 2); b.x1 = Math.max(b.x1, n.x + n.w / 2); b.y0 = Math.min(b.y0, n.y - n.h / 2); b.y1 = Math.max(b.y1, n.y + n.h / 2); });
      if (list === nodes) edges.forEach(function (e) { (e.pts || []).forEach(function (p) { b.x0 = Math.min(b.x0, p.x - 6); b.x1 = Math.max(b.x1, p.x + 6); b.y0 = Math.min(b.y0, p.y - 6); b.y1 = Math.max(b.y1, p.y + 6); }); });
      return b;
    }
    function fit() {
      var pad = 26, B = bounds(nodes), minX = B.x0, minY = B.y0;
      var cw = svg.clientWidth || 800, ch = svg.clientHeight || 440, bw = B.x1 - minX, bh = B.y1 - minY;
      var s = Math.max((bw + 2 * pad) / cw, (bh + 2 * pad) / ch, 1);
      vb = { w: cw * s, h: ch * s, x: minX + bw / 2 - cw * s / 2, y: minY + bh / 2 - ch * s / 2 };
      setVB();
    }
    function firstLayer() {
      var first = Infinity; nodes.forEach(function (n) { first = Math.min(first, n.layer || 0); });
      return nodes.filter(function (n) { return (n.layer || 0) === first; }).map(function (n) { return n.id; });
    }
    // focus(): show these nodes (none: the first layer) at zoom `scale` (1 = 1 css px per unit), kept inside the map's
    // bounds; an axis the whole map fits on is centred instead. For hosts whose map is larger than its pane (Learner General).
    function focus(ids, scale) {
      var pad = 26, cw = svg.clientWidth || 800, ch = svg.clientHeight || 440, k = scale || 1;
      var pick = (ids && ids.length ? ids : firstLayer()).map(function (id) { return byId[id]; }).filter(Boolean);
      if (!pick.length) pick = nodes;
      var B = bounds(nodes), P = bounds(pick), w = cw / k, h = ch / k;
      function axis(lo, hi, plo, phi, span) {
        if (hi - lo + 2 * pad <= span) return (lo + hi) / 2 - span / 2;
        return Math.max(lo - pad, Math.min(hi + pad - span, (plo + phi) / 2 - span / 2));
      }
      vb = { w: w, h: h, x: axis(B.x0, B.x1, P.x0, P.x1, w), y: axis(B.y0, B.y1, P.y0, P.y1, h) };
      setVB();
    }
    function zoomAt(f, cx, cy) {
      var cw = svg.clientWidth || 800, k = 1 / f, w = Math.min(cw * 4, Math.max(cw * 0.3, vb.w * k)); k = w / vb.w;
      vb.x = cx - (cx - vb.x) * k; vb.y = cy - (cy - vb.y) * k; vb.w *= k; vb.h *= k; setVB();
    }
    function toLocal(ev) { var p = svg.createSVGPoint(); p.x = ev.clientX; p.y = ev.clientY; var m = svg.getScreenCTM(); return m ? p.matrixTransform(m.inverse()) : { x: 0, y: 0 }; }
    fit();

    // ---- selection + detail panel
    var defaultPanel = panel.innerHTML, selected = null;
    function paint() {
      var litN = {}, litE = {}, e;
      if (selected && selected.type === "node") { litN[selected.id] = 1; adj[selected.id].forEach(function (x) { litE[x.id] = 1; litN[x.source] = 1; litN[x.target] = 1; }); }
      if (selected && selected.type === "edge") { e = edgeById[selected.id]; litE[e.id] = 1; litN[e.source] = 1; litN[e.target] = 1; }
      nodes.forEach(function (n) {
        n.g.classList.toggle("selected", !!selected && selected.type === "node" && selected.id === n.id);
        n.g.classList.toggle("lit", !!selected && !!litN[n.id]); n.g.classList.toggle("dim", !!selected && !litN[n.id]);
      });
      edges.forEach(function (x) {
        var sel = !!selected && selected.type === "edge" && selected.id === x.id, lit = !!selected && !!litE[x.id];
        x.g.classList.toggle("selected", sel); x.g.classList.toggle("lit", lit && !sel); x.g.classList.toggle("dim", !!selected && !lit);
        if (!CG_UNDIRECTED[x.kind]) x.path.setAttribute("marker-end", "url(#" + uid + "-arrow" + (sel ? "-sel" : lit ? "-lit" : "") + ")");
      });
    }
    function relLine(e, from) {
      var mine = e.source === from, other = byId[mine ? e.target : e.source], arrow = CG_UNDIRECTED[e.kind] ? "↔" : mine ? "→" : "←";
      var text = mine ? esc(e.relation) + " <b>" + esc(other.label) + "</b>" : "<b>" + esc(other.label) + "</b> " + esc(e.relation) + " this";
      return '<li><button type="button" class="cgp-rel" data-edge="' + esc(e.id) + '"><span class="arr">' + arrow + "</span> " + text + "</button></li>";
    }
    function kindLine(text, kind, anchor) { return '<div class="cgp-kind"' + (kind ? ' data-kind="' + esc(kind) + '"' : "") + ">" + text + (anchor ? ' · <span class="src">' + esc(anchor) + "</span>" : "") + "</div>"; }
    var back = '<button type="button" class="cgp-back" data-cg="back">← all concepts</button>';
    function showNode(n) {
      var rels = adj[n.id].map(function (e) { return relLine(e, n.id); }).join("");
      panel.innerHTML = kindLine(esc(n.kind), n.kind, n.source_anchor) + '<h3 class="cgp-title">' + esc(n.label) + '</h3><div class="cgp-body">' + n.summary + "</div>"
        + (n.href ? '<a class="cgp-link" href="' + esc(n.href) + '">Read the full explanation ↓</a>' : "")
        + (rels ? "<h4>Relationships</h4><ul class=\"cgp-rels\">" + rels + "</ul>" : '<p class="cgp-muted">No relationships recorded for this node.</p>') + back;
      renderMath(panel); highlight(panel);
    }
    function showEdge(e) {
      var a = byId[e.source], b = byId[e.target], arrow = CG_UNDIRECTED[e.kind] ? "↔" : "→";
      panel.innerHTML = kindLine("relationship", null, e.source_anchor)
        + '<h3 class="cgp-title cgp-edge-title"><button type="button" class="cgp-node-btn" data-node="' + esc(a.id) + '">' + esc(a.label) + '</button> <span class="arr">' + arrow + '</span> <button type="button" class="cgp-node-btn" data-node="' + esc(b.id) + '">' + esc(b.label) + "</button></h3>"
        + '<p class="cgp-relation"><b>' + esc(a.label) + "</b> <em>" + esc(e.relation) + "</em> <b>" + esc(b.label) + "</b></p>"
        + '<div class="cgp-body">' + e.summary + "</div>" + back;
      renderMath(panel); highlight(panel);
    }
    function selectNode(id) { if (!byId[id]) return; selected = { type: "node", id: id }; paint(); showNode(byId[id]); panel.scrollTop = 0; }
    function selectEdge(id) { if (!edgeById[id]) return; selected = { type: "edge", id: id }; paint(); showEdge(edgeById[id]); panel.scrollTop = 0; }
    function clearSelection() { if (!selected) return; selected = null; paint(); panel.innerHTML = defaultPanel; }

    // ---- pointer: drag node / pan background / click edge; wheel zoom with ctrl or cmd (pinch)
    var drag = null, pan = null, swallowClick = false;   // a drag / pan ends with a synthetic click on whatever is under the pointer — ignore it
    svg.addEventListener("pointerdown", function (ev) {
      if (ev.pointerType === "mouse" && ev.button !== 0) return;
      var g = ev.target.closest ? ev.target.closest(".cg-node") : null, p = toLocal(ev);
      if (g) { var n = byId[g.getAttribute("data-id")]; drag = { n: n, ox: n.x - p.x, oy: n.y - p.y, moved: false, x0: ev.clientX, y0: ev.clientY }; g.classList.add("dragging"); }
      else if (ev.pointerType === "touch" || (ev.target.closest && ev.target.closest(".cg-edge-hit"))) return;   // touch: page scroll wins over panning
      else { pan = { px: p.x, py: p.y, moved: false, x0: ev.clientX, y0: ev.clientY }; svg.classList.add("panning"); }
      try { svg.setPointerCapture(ev.pointerId); } catch (e) {}
      ev.preventDefault();
    });
    svg.addEventListener("pointermove", function (ev) {
      if (!drag && !pan) return;
      var p = toLocal(ev), far = Math.abs(ev.clientX - (drag || pan).x0) + Math.abs(ev.clientY - (drag || pan).y0) > 3;
      if (drag) { drag.n.x = p.x + drag.ox; drag.n.y = p.y + drag.oy; if (far) drag.moved = true; placeNode(drag.n); adj[drag.n.id].forEach(routeEdge); }
      else { vb.x -= p.x - pan.px; vb.y -= p.y - pan.py; if (far) pan.moved = true; setVB(); }
    });
    function endPointer() {
      if (drag) { drag.n.g.classList.remove("dragging"); if (!drag.moved) selectNode(drag.n.id); swallowClick = drag.moved; drag = null; }
      if (pan) { svg.classList.remove("panning"); if (!pan.moved) clearSelection(); swallowClick = pan.moved; pan = null; }
    }
    svg.addEventListener("pointerup", endPointer); svg.addEventListener("pointercancel", endPointer);
    svg.addEventListener("click", function (ev) {
      if (swallowClick) { swallowClick = false; return; }
      var h = ev.target.closest && ev.target.closest(".cg-edge-g"); if (h) selectEdge(h.getAttribute("data-id"));
    });
    svg.addEventListener("wheel", function (ev) { if (!(ev.ctrlKey || ev.metaKey)) return; ev.preventDefault(); var p = toLocal(ev); zoomAt(ev.deltaY < 0 ? 1.15 : 1 / 1.15, p.x, p.y); }, { passive: false });
    svg.addEventListener("keydown", function (ev) {
      var g = ev.target.closest && ev.target.closest(".cg-node");
      if (g && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); selectNode(g.getAttribute("data-id")); }
      if (ev.key === "Escape") clearSelection();
    });
    panel.addEventListener("click", function (ev) {
      var t = ev.target.closest ? ev.target.closest("[data-edge],[data-node],[data-cg-node],[data-cg='back']") : null;
      if (!t) return;
      if (t.hasAttribute("data-edge")) selectEdge(t.getAttribute("data-edge"));
      else if (t.hasAttribute("data-node")) selectNode(t.getAttribute("data-node"));
      else if (t.hasAttribute("data-cg-node")) { ev.preventDefault(); selectNode(t.getAttribute("data-cg-node")); }
      else clearSelection();
    });
    box.querySelectorAll("[data-cg]").forEach(function (b) {
      var act = b.getAttribute("data-cg");
      b.addEventListener("click", function () {
        if (act === "fit") fit();
        else if (act === "zoom-in" || act === "zoom-out") zoomAt(act === "zoom-in" ? 1.3 : 1 / 1.3, vb.x + vb.w / 2, vb.y + vb.h / 2);
        else if (act === "labels") { var on = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", on ? "true" : "false"); svg.classList.toggle("labels-off", !on); }
      });
    });
    function onDocClick(ev) {                                                   // "map" links on cards / sections
      var a = ev.target.closest && ev.target.closest("a[data-cg-node]");
      if (a && !panel.contains(a)) selectNode(a.getAttribute("data-cg-node"));
    }
    var resizeT = null;
    function onResize() { clearTimeout(resizeT); resizeT = setTimeout(function () { if (api.refit) api.refit(); else fit(); }, 150); }
    document.addEventListener("click", onDocClick);
    window.addEventListener("resize", onResize);
    // destroy(): for hosts that rebuild the map (Learner General); a page that never rebuilds never calls it
    function destroy() { clearTimeout(resizeT); document.removeEventListener("click", onDocClick); window.removeEventListener("resize", onResize); }
    // refit: a host that sizes the map itself sets it, and window resizes call it instead of fit()
    // extent(): the whole map's box in user units (nodes + long edges' bend points), for hosts that size the pane to it
    function extent() { var b = bounds(nodes); return { x: b.x0, y: b.y0, width: b.x1 - b.x0, height: b.y1 - b.y0 }; }
    var api = { nodes: nodes.length, edges: edges.length, select: selectNode, destroy: destroy, fit: fit, focus: focus, firstLayer: firstLayer, extent: extent, refit: null,
                layout: { vertical: lay.vertical, bounded: lay.bounded, crossings: lay.crossings, W: Math.round(lay.W), H: Math.round(lay.H) } };
    return api;
  }
  function setupConceptGraphs() {
    document.querySelectorAll(".cgraph").forEach(function (box) {
      try { var g = ConceptGraph(box); if (g) stats.graph = { nodes: g.nodes, edges: g.edges }; }
      catch (e) { stats.graph = { nodes: 0, edges: 0, error: String(e && e.message || e) }; if (window.console) console.error("concept graph:", e); }
    });
  }


  // ---------- active recall (spaced practice deck) ----------
  // The deck is the server-rendered <ol class="recall-list"> (so it prints and works without JS). This turns it into
  // one-card-at-a-time retrieval practice: prompt first, answer only after you commit, then you grade yourself.
  // Scheduling is Leitner boxes in localStorage — per browser, never sent anywhere.
  var RECALL_DAYS = [0, 1, 3, 7, 21];      // box -> days before the card comes back
  var RECALL_RESTING = 3;                  // from this box on, a card is resting (a week or more away)
  var RECALL_RETRY = 2;                    // how often one card may come back inside a single session
  var DAY_MS = 86400000;

  // opts.key: the localStorage key for the Leitner progress (default: one per page path); Learner General scopes it per session
  function RecallDeck(box, opts) {
    var stage = box.querySelector(".recall-stage"), list = box.querySelector(".recall-list");
    var fill = box.querySelector(".recall-fill"), counts = box.querySelector(".recall-counts");
    if (!stage || !list) return null;
    var cards = Array.prototype.slice.call(list.querySelectorAll(".recall-card")).map(function (li) {
      var hint = li.querySelector(":scope > details.reveal.hint"), ans = li.querySelector(":scope > details.reveal:not(.hint)");
      return {
        id: li.id.replace(/^rc-/, ""), kind: li.getAttribute("data-kind") || "why",
        kindLabel: (li.querySelector(".rc-kind") || {}).textContent || "",
        prompt: li.querySelector(".rc-prompt"), where: li.querySelector(".rc-where"),
        hint: hint ? hint.querySelector(".reveal-body") : null,          // an answer may itself contain a :::hidden reveal
        answer: ans ? ans.querySelector(".reveal-body") : null
      };
    }).filter(function (c) { return c.id && c.prompt && c.answer; });
    if (!cards.length) return null;

    var KEY = (opts && opts.key) || (PAGE_KEY + ":recall"), prog = {};
    try { prog = JSON.parse(lsGet(KEY) || "{}") || {}; } catch (e) { prog = {}; }
    var order = cards.slice().sort(function (a, b) { return hash(a.id) - hash(b.id); });   // stable interleave, not source order
    var queue = [], at = 0, shown = false, tries = {}, right = 0, seen = 0, practising = false;

    function hash(s) { var h = 2166136261, i; for (i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = (h * 16777619) >>> 0; } return h; }
    function save() { lsSet(KEY, JSON.stringify(prog)); }
    function buckets() {
      var now = Date.now(), due = [], fresh = [], resting = [], next = Infinity;
      order.forEach(function (c) {
        var p = prog[c.id];
        if (!p) fresh.push(c);
        else if ((p.d || 0) <= now) due.push(c);
        else { resting.push(c); next = Math.min(next, p.d); }
      });
      due.sort(function (a, b) { return (prog[a.id].d || 0) - (prog[b.id].d || 0); });
      return { due: due, fresh: fresh, resting: resting, next: next };
    }
    function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
    function btn(cls, text, onClick) { var b = el("button", "btn " + cls, text); b.type = "button"; b.addEventListener("click", onClick); return b; }
    function updateMeter() {
      var rest = 0;
      cards.forEach(function (c) { if (prog[c.id] && prog[c.id].b >= RECALL_RESTING) rest++; });
      if (fill) fill.style.width = Math.round(100 * rest / cards.length) + "%";
      if (counts) {
        var b = buckets();
        counts.textContent = cards.length + " cards · " + b.due.length + " due · " + b.fresh.length + " new · " + rest + " resting";
        if (!b.due.length && !b.fresh.length && b.next < Infinity) counts.textContent += " · next in " + days(b.next);
      }
      return rest;
    }
    function days(ts) { var d = Math.max(0, Math.round((ts - Date.now()) / DAY_MS)); return d <= 0 ? "under a day" : d === 1 ? "1 day" : d + " days"; }

    // ---- panels
    function ready() {
      practising = false;
      box.setAttribute("data-state", "ready");
      var b = buckets(), rest = updateMeter();
      stage.textContent = "";
      var figs = el("div", "rs-figures");
      [["due", b.due.length, "due now"], ["new", b.fresh.length, "never seen"], ["rest", rest, "resting"]].forEach(function (f) {
        var d = el("div", "rs-fig " + f[0]); d.appendChild(el("b", null, String(f[1]))); d.appendChild(document.createTextNode(f[2])); figs.appendChild(d);
      });
      stage.appendChild(el("p", "rs-lead", b.due.length + b.fresh.length
        ? "Answer each card out loud before you reveal it. The effort of retrieving is what builds the memory — recognising the answer does not."
        : "Nothing is due. Every card is resting" + (b.next < Infinity ? "; the next one comes back in " + days(b.next) + "." : ".")));
      stage.appendChild(figs);
      var act = el("div", "rs-actions");
      act.appendChild(btn("primary", b.due.length + b.fresh.length ? "Start practice" : "Practise anyway", function () { start(true); }));
      act.appendChild(el("span", "spacer"));
      act.appendChild(el("span", "rs-keys", "space reveals · 1 missed · 2 hard · 3 got it"));
      stage.appendChild(act);
    }
    function start(all) {
      var b = buckets();
      queue = b.due.concat(b.fresh);
      if (!queue.length || all === "everything") queue = order.slice();
      at = 0; tries = {}; right = 0; seen = 0; practising = true;
      box.setAttribute("data-state", "practising");
      showCard();
    }
    function showCard() {
      if (at >= queue.length) return finish();
      var c = queue[at];
      shown = false;
      stage.textContent = "";
      stage.setAttribute("data-kind", c.kind);
      var top = el("div", "rs-top");
      top.appendChild(el("span", "rs-kind", c.kindLabel || c.kind));
      top.appendChild(el("span", "rs-count", (at + 1) + " / " + queue.length));
      stage.appendChild(top);
      var prompt = c.prompt.cloneNode(true); prompt.className = "rs-prompt";
      stage.appendChild(prompt);
      var act = el("div", "rs-actions");
      act.appendChild(btn("primary", "Show answer", reveal));
      if (c.hint) act.appendChild(btn("", "Hint", function (e) {
        var h = c.hint.cloneNode(true); h.className = "rs-hint";
        stage.insertBefore(h, act); e.target.disabled = true;
      }));
      act.appendChild(el("span", "spacer"));
      act.appendChild(btn("", "End session", finish));
      stage.appendChild(act);
      stage.focus();                                       // grading with the mouse must not kill the 1/2/3 keys
    }
    function reveal() {
      if (shown) return;
      shown = true;
      var c = queue[at], act = stage.querySelector(".rs-actions");
      var ans = el("div", "rs-answer");
      ans.appendChild(el("div", "rs-lbl", "Answer"));
      ans.appendChild(c.answer.cloneNode(true));
      if (c.where) {
        var w = el("div", "rs-where"); w.appendChild(document.createTextNode("Taught in: "));
        w.appendChild(c.where.cloneNode(true)); ans.appendChild(w);
      }
      stage.insertBefore(ans, act);
      act.textContent = "";
      act.appendChild(btn("grade-again", "1 · Missed", function () { grade(0); }));
      act.appendChild(btn("grade-hard", "2 · Hard", function () { grade(1); }));
      act.appendChild(btn("grade-good", "3 · Got it", function () { grade(2); }));
      act.appendChild(el("span", "spacer"));
      act.appendChild(btn("", "End session", finish));
      stage.focus();
    }
    function grade(g) {
      var c = queue[at], p = prog[c.id] || { b: 0, n: 0, w: 0 }, now = Date.now();
      tries[c.id] = (tries[c.id] || 0) + 1;
      if (tries[c.id] === 1) { seen++; if (g === 2) right++; }
      if (g !== 1) sound.play(g === 2 ? "right" : "wrong");          // "Got it" chimes, "Missed" gets the soft low tone
      p.n = (p.n || 0) + 1;
      if (g === 0) { p.b = 0; p.w = (p.w || 0) + 1; p.d = now; }
      else if (g === 1) { p.b = Math.max(1, p.b || 1); p.d = now + DAY_MS; }
      else { p.b = Math.min(RECALL_DAYS.length - 1, (p.b || 0) + 1); p.d = now + RECALL_DAYS[p.b] * DAY_MS; }
      prog[c.id] = p; save(); updateMeter();
      if (g < 2 && tries[c.id] <= RECALL_RETRY) queue.push(c);      // missed or hard: it comes back before you leave
      at++;
      showCard();
    }
    function finish() {
      practising = false;
      box.setAttribute("data-state", "done");
      var rest = updateMeter(), missed = order.filter(function (c) { return tries[c.id] && prog[c.id] && prog[c.id].b === 0; });
      stage.textContent = "";
      stage.removeAttribute("data-kind");
      stage.appendChild(el("p", "rs-lead", seen
        ? "You attempted " + seen + " card" + (seen === 1 ? "" : "s") + " and got " + right + " right on the first try. What you missed is scheduled to come back first."
        : "Nothing graded this time."));
      var figs = el("div", "rs-figures");
      [["due", seen, "attempted"], ["rest", right, "first-try right"], ["new", missed.length, "coming back"]].forEach(function (f) {
        var d = el("div", "rs-fig " + f[0]); d.appendChild(el("b", null, String(f[1]))); d.appendChild(document.createTextNode(f[2])); figs.appendChild(d);
      });
      stage.appendChild(figs);
      var act = el("div", "rs-actions");
      if (missed.length) act.appendChild(btn("primary", "Practise what you missed", function () { queue = missed.slice(); at = 0; tries = {}; right = 0; seen = 0; practising = true; box.setAttribute("data-state", "practising"); showCard(); }));
      act.appendChild(btn("", "Practise the whole deck", function () { start("everything"); }));
      act.appendChild(el("span", "spacer"));
      act.appendChild(btn("", "Done", ready));
      stage.appendChild(act);
    }

    // ---- chrome
    var browse = box.querySelector("[data-recall='browse']"), reset = box.querySelector("[data-recall='reset']");
    function setBrowse(on) { if (browse) browse.setAttribute("aria-pressed", on ? "true" : "false"); list.hidden = !on; }
    setBrowse(false);
    stage.hidden = false;
    if (browse) browse.addEventListener("click", function () { setBrowse(browse.getAttribute("aria-pressed") !== "true"); });
    box.querySelectorAll("[data-recall='start']").forEach(function (b) { b.addEventListener("click", function () { start(true); }); });
    if (reset) reset.addEventListener("click", function () {
      if (reset.getAttribute("data-armed") !== "1") { reset.setAttribute("data-armed", "1"); reset.textContent = "Reset — sure?"; return; }
      prog = {}; save(); reset.removeAttribute("data-armed"); reset.textContent = "Reset"; ready();
    });
    box.addEventListener("keydown", function (e) {
      if (e.target && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      if (!practising) return;
      if (e.key === " " || e.key === "Enter") { if (!shown) { e.preventDefault(); reveal(); } }
      else if (shown && (e.key === "1" || e.key === "2" || e.key === "3")) { e.preventDefault(); grade(+e.key - 1); }
      else if (!shown && e.key.toLowerCase() === "h") { var h = stage.querySelector(".rs-actions .btn:not(.primary)"); if (h && h.textContent === "Hint") h.click(); }
    });
    ready();
    return { cards: cards.length };
  }

  function setupRecall() {
    document.querySelectorAll(".recall").forEach(function (box) {
      try { var d = RecallDeck(box); if (d) stats.recall = { cards: d.cards }; }
      catch (e) { stats.recall = { cards: 0, error: String((e && e.message) || e) }; if (window.console) console.error("recall deck:", e); }
    });
  }

  // ---------- upload panel (home page; live under `harness serve`) ----------
  // The form itself is server-rendered from harness/prefs.py (so it exists even when the site is opened from disk).
  // This makes it talk to the JSON API in harness/serve.py: upload the file (PDF, EPUB or Markdown), offer the chapters its bookmarks list,
  // queue `harness study` with the chosen depth and blocks, then poll the job's log until the page exists.
  var APPROX_AGENTS = { paper: { quick: 3, standard: 25, deep: 34 }, book: { quick: 5, standard: 40, deep: 57 } };
  function setupUpload() {
    var box = document.getElementById("upload");
    if (!box) return;
    var $ = function (id) { return document.getElementById(id); };
    var drop = $("dropzone"), input = $("pdf-input"), fileRow = $("dz-file"), form = $("upload-form"), submit = $("generate-btn"),
        hint = $("upload-hint"), err = $("upload-error"), bookFields = $("book-fields"), chapterSel = $("chapter-select"),
        pagesIn = $("pages-input"), adapterSel = $("adapter-select"), panel = $("job-panel"), jobs = $("jobs"), jobList = $("job-list");
    var OPTS_KEY = "learner:upload-options";
    var upload = null, typeTouched = false, online = false, adapterName = "", current = null, timer = null, listTimer = null;

    function api(path, opts) {
      return fetch(path, opts).then(function (r) {
        return r.text().then(function (t) {
          var j = {};
          try { j = t ? JSON.parse(t) : {}; } catch (e) { j = { error: (t || r.statusText).slice(0, 200) }; }
          if (!r.ok) throw new Error(j.error || (r.status + " " + r.statusText));
          return j;
        });
      });
    }
    function showError(msg) { err.textContent = msg || ""; err.hidden = !msg; }
    function kind() { var r = form.querySelector("input[name=type]:checked"); return r ? r.value : "paper"; }
    function depth() { var r = form.querySelector("input[name=depth]:checked"); return r ? r.value : "standard"; }
    function fmtSize(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
    function isFinal(s) { return s === "done" || s === "failed" || s === "cancelled"; }
    function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
    function what(j) { return j.type + (j.chapter ? " · ch. " + j.chapter : j.pages ? " · pp. " + j.pages : "") + " · " + j.depth; }
    function mmss(sec) { sec = Math.max(0, Math.round(sec)); var m = Math.floor(sec / 60), s = sec % 60; return m + ":" + (s < 10 ? "0" : "") + s; }
    function ago(ts) {
      var d = Math.round(Date.now() / 1000 - ts);
      return d < 60 ? "just now" : d < 3600 ? Math.round(d / 60) + " min ago" : d < 86400 ? Math.round(d / 3600) + " h ago" : Math.round(d / 86400) + " d ago";
    }

    // (i) icons: CSS shows the tip on hover/focus; this only keeps it inside the viewport (and makes a tap = focus on touch)
    function placeTip(b) {
      b.classList.remove("tip-left", "tip-right", "tip-below");
      var r = b.getBoundingClientRect(), w = Math.min(300, window.innerWidth * 0.82);
      if (r.left + r.width / 2 - w / 2 < 8) b.classList.add("tip-left");
      else if (r.left + r.width / 2 + w / 2 > window.innerWidth - 8) b.classList.add("tip-right");
      if (r.top < 130) b.classList.add("tip-below");
    }
    box.querySelectorAll(".info").forEach(function (b) {
      b.addEventListener("mouseenter", function () { placeTip(b); });
      b.addEventListener("focus", function () { placeTip(b); });
      b.addEventListener("click", function (e) { e.preventDefault(); e.stopPropagation(); if (document.activeElement === b) b.blur(); else b.focus(); });
    });

    // ---- which fields / toggles apply to the chosen type
    function applyType() {
      var k = kind();
      bookFields.hidden = k !== "book";
      box.querySelectorAll(".toggle").forEach(function (t) { t.hidden = (t.dataset.for || "").split(" ").indexOf(k) < 0; });
      refresh();
    }
    function refresh() {
      var k = kind(), ready = !!upload && online, why = "";
      if (!online) why = "Start the server to enable uploads.";
      else if (!upload) why = "Choose a file to begin.";
      else if (k === "book" && !(chapterSel.value || pagesIn.value.trim())) { ready = false; why = "Pick a chapter, or type a page range like 23-70."; }
      submit.disabled = !ready;
      if (ready) {
        var n = APPROX_AGENTS[k][depth()], extra = 0;
        box.querySelectorAll(".toggle:not([hidden]) input[name=block]").forEach(function (cb) { if (cb.checked && (cb.value === "recall" || cb.value === "graphs") && depth() !== "quick") extra++; });
        why = "About " + (n + extra) + " agent calls on this machine" + (adapterName ? " via " + (adapterSel.value || adapterName) : "") + ". The page joins the library when it is done.";
      }
      hint.textContent = why;
    }
    form.querySelectorAll("input[name=type]").forEach(function (r) { r.addEventListener("change", function () { typeTouched = true; applyType(); }); });
    form.querySelectorAll("input[name=depth], input[name=block]").forEach(function (r) { r.addEventListener("change", refresh); });
    chapterSel.addEventListener("change", refresh);
    pagesIn.addEventListener("input", refresh);
    adapterSel.addEventListener("change", refresh);

    function fillChapters(rec) {
      chapterSel.innerHTML = "";
      var chs = (rec && rec.chapters) || [];
      if (!chs.length) {
        chapterSel.appendChild(el("option", null, rec ? "No chapter bookmarks in this file — use a page range" : "Upload the book first")).value = "";
        chapterSel.disabled = true;
        return;
      }
      chapterSel.disabled = false;
      chs.forEach(function (c) {
        var o = el("option", null, (c.number ? c.number + " · " : "") + c.title + "  (p. " + c.page + ")");
        o.value = c.chapter;
        chapterSel.appendChild(o);
      });
    }

    // ---- remembered choices (depth, blocks, harness) — per browser
    function saveOpts() {
      var blocks = {};
      box.querySelectorAll("input[name=block]").forEach(function (cb) { blocks[cb.value] = cb.checked; });
      lsSet(OPTS_KEY, JSON.stringify({ depth: depth(), blocks: blocks, adapter: adapterSel.value }));
    }
    function restoreOpts() {
      var o = null;
      try { o = JSON.parse(lsGet(OPTS_KEY) || "null"); } catch (e) { o = null; }
      if (!o) return;
      if (o.depth) { var r = form.querySelector("input[name=depth][value='" + o.depth + "']"); if (r) r.checked = true; }
      box.querySelectorAll("input[name=block]").forEach(function (cb) { if (o.blocks && typeof o.blocks[cb.value] === "boolean") cb.checked = o.blocks[cb.value]; });
      if (o.adapter && adapterSel.querySelector("option[value='" + o.adapter + "']")) adapterSel.value = o.adapter;
    }

    // ---- the file
    function clearFile() {
      upload = null; fileRow.hidden = true; drop.hidden = false; input.value = ""; fillChapters(null); showError(""); refresh();
    }
    function doUpload(file) {
      showError("");
      if (!file) return;
      if (!/\.(pdf|epub|mobi|fb2|xps|md|markdown|mdown|txt|text)$/i.test(file.name) && file.type !== "application/pdf") { showError("Only PDF, EPUB and Markdown files can be studied."); return; }
      if (!online) { showError("Start the local server first (see above)."); return; }
      drop.classList.add("busy"); hint.textContent = "Uploading " + file.name + "…"; upload = null; submit.disabled = true;
      api("/api/upload?name=" + encodeURIComponent(file.name), { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } })
        .then(function (rec) {
          upload = rec;
          $("dz-name").textContent = rec.name;
          $("dz-meta").textContent = rec.pages + (rec.pages_are && rec.pages_are !== "print" ? " " + rec.pages_are : "") + " pages · " + fmtSize(rec.size) + (rec.title ? " · " + rec.title : "")
            + (rec.chapters.length ? " · " + rec.chapters.length + " chapters " + (rec.kind === "markdown" ? "found" : "bookmarked") : "");
          fileRow.hidden = false; drop.hidden = true;
          fillChapters(rec);
          if (!typeTouched) { var r = form.querySelector("input[name=type][value='" + rec.suggested_type + "']"); if (r) r.checked = true; }
          applyType();
        })
        .catch(function (e) { showError("Upload failed: " + e.message); refresh(); })
        .then(function () { drop.classList.remove("busy"); });
    }
    drop.addEventListener("click", function () { if (!drop.classList.contains("disabled")) input.click(); });
    drop.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); drop.click(); } });
    input.addEventListener("change", function () { doUpload(input.files && input.files[0]); });
    ["dragenter", "dragover"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); if (online) drop.classList.add("over"); }); });
    ["dragleave", "dragend"].forEach(function (ev) { drop.addEventListener(ev, function () { drop.classList.remove("over"); }); });
    drop.addEventListener("drop", function (e) { e.preventDefault(); drop.classList.remove("over"); doUpload(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]); });
    window.addEventListener("dragover", function (e) { e.preventDefault(); });      // a PDF dropped elsewhere must not replace the page
    window.addEventListener("drop", function (e) { e.preventDefault(); });
    $("dz-clear").addEventListener("click", clearFile);

    // ---- the run
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (!upload || submit.disabled) return;
      var hide = [];
      box.querySelectorAll(".toggle:not([hidden]) input[name=block]").forEach(function (cb) { if (!cb.checked) hide.push(cb.value); });
      var body = { upload: upload.upload, type: kind(), depth: depth(), hide: hide, adapter: adapterSel.value || null, resume: $("resume-input").checked };
      if (body.type === "book") { if (pagesIn.value.trim()) body.pages = pagesIn.value.trim(); else body.chapter = chapterSel.value; }
      saveOpts();
      submit.disabled = true; hint.textContent = "Starting…"; showError("");
      api("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        .then(function (job) { watch(job); $("job-logbox").open = true; loadList(); panel.scrollIntoView({ behavior: "smooth", block: "nearest" }); refresh(); })
        .catch(function (e) { showError(e.message); refresh(); });
    });
    $("job-cancel").addEventListener("click", function () {
      if (!current) return;
      api("/api/jobs/" + current.id + "/cancel", { method: "POST" }).then(renderJob).catch(function (e) { showError(e.message); });
    });

    function watch(job) {
      panel.hidden = false;
      renderJob(job);
      if (timer) clearInterval(timer);
      if (isFinal(job.status)) return;
      timer = setInterval(function () {
        api("/api/jobs/" + current.id + "?tail=150").then(function (j) {
          renderJob(j);
          if (isFinal(j.status)) { clearInterval(timer); timer = null; loadList(); refresh(); }
        }).catch(function () {});
      }, 1500);
    }
    function renderJob(j) {
      current = j;
      var st = $("job-status"); st.textContent = j.status; st.className = "badge " + j.status;
      $("job-title").textContent = j.name + " · " + what(j);
      var phase = j.status === "queued" ? (j.queue_position > 1 ? "waiting — " + (j.queue_position - 1) + " run(s) ahead" : "waiting for the previous run to finish")
                : j.phase ? j.phase : (j.status === "running" ? "starting" : "");
      var agents = j.agents_done ? " · " + j.agents_done + " agent call" + (j.agents_done === 1 ? "" : "s") + (j.agents_failed ? " (" + j.agents_failed + " failed)" : "") : "";
      $("job-phase").textContent = phase ? phase + agents + (j.cost_usd ? " · $" + j.cost_usd.toFixed(2) : "") : "";
      $("job-elapsed").textContent = j.started ? mmss((j.finished || Date.now() / 1000) - j.started) : "";
      $("job-cancel").hidden = isFinal(j.status);
      var log = $("job-log"), atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
      log.textContent = j.log || "";
      if (atBottom) log.scrollTop = log.scrollHeight;
      var res = $("job-result"); res.innerHTML = "";
      if (j.page_url) { var a = el("a", "btn primary", "Open the study page →"); a.href = j.page_url; res.appendChild(a); }
      if (j.status === "done") res.appendChild(el("span", null, j.page_url ? "Done. Reload this page to see it in the library." : "Finished, but no page was written — see the log."));
      else if (j.status === "failed" || j.status === "cancelled") res.appendChild(el("span", "err", j.error || "The run did not finish."));
      res.hidden = !res.childNodes.length;
    }
    function loadList() {
      api("/api/jobs").then(function (r) {
        var js = r.jobs || [];
        jobs.hidden = !js.length; jobList.innerHTML = "";
        js.slice(0, 8).forEach(function (j) {
          var li = el("li");
          li.appendChild(el("span", "badge " + j.status, j.status));
          li.appendChild(el("span", "name", j.name));
          li.appendChild(el("span", "what", what(j)));
          li.appendChild(el("span", "when", ago(j.created)));
          if (j.page_url) { var a = el("a", "open", "open page"); a.href = j.page_url; li.appendChild(a); }
          var b = el("button", "link open", isFinal(j.status) ? "log" : "watch"); b.type = "button";
          b.addEventListener("click", function () { api("/api/jobs/" + j.id + "?tail=150").then(function (full) { watch(full); $("job-logbox").open = true; panel.scrollIntoView({ behavior: "smooth", block: "nearest" }); }); });
          li.appendChild(b);
          jobList.appendChild(li);
        });
        var live = js.filter(function (j) { return !isFinal(j.status); });
        if (live.length && !current) api("/api/jobs/" + live[0].id + "?tail=150").then(watch).catch(function () {});
        if (live.length && !listTimer) listTimer = setInterval(loadList, 5000);
        if (!live.length && listTimer) { clearInterval(listTimer); listTimer = null; }
      }).catch(function () {});
    }

    // ---- is the server there?
    function offline() { online = false; $("upload-offline").hidden = false; drop.classList.add("disabled"); restoreOpts(); applyType(); }
    if (location.protocol === "file:") { offline(); return; }
    api("/api/health").then(function (h) {
      online = true; adapterName = h.adapter || "";
      $("upload-offline").hidden = true; drop.classList.remove("disabled");
      adapterSel.innerHTML = "";
      adapterSel.appendChild(el("option", null, "default (" + adapterName + ")")).value = "";
      (h.profiles || []).forEach(function (p) { if (p !== adapterName) adapterSel.appendChild(el("option", null, p)).value = p; });
      restoreOpts(); applyType(); loadList();
    }).catch(offline);
  }

  // ---------- ask about a term (highlight -> question -> answer in the corner; live under `harness serve`) ----------
  // Select a word or a passage on an article page and an "Ask about …" button appears over it. The question goes to
  // POST /api/ask (harness/ask.py), which makes ONE call on the adapter learner.toml names, and the answer shows in a
  // panel docked to the corner. The transcript stays in this browser (localStorage); nothing is written to the page.
  function setupAsk() {
    var article = document.querySelector("main.article");
    if (!article || !document.getElementById("toc-rail")) return;      // article pages only (not the home page, not a book's index)
    var KEY = "learner:ask:" + location.pathname, MAX_TERM = 400, MAX_CONTEXT = 3500, MAX_TURNS = 40;
    var online = null, busy = false, pending = null, term = null, turns = [];
    try { turns = JSON.parse(lsGet(KEY) || "[]"); if (!Array.isArray(turns)) turns = []; } catch (e) { turns = []; }

    function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
    function btn(cls, text, title) { var b = el("button", cls, text); b.type = "button"; if (title) b.title = title; return b; }
    function short(s, n) { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "") + "…" : s; }
    // text as the model should read it: rendered maths back to its $…$ source, copy buttons out
    function textOf(node) {
      var c = node.cloneNode(true), q = c.querySelectorAll ? c : null;
      if (q) {
        q.querySelectorAll(".copy-btn").forEach(function (b) { b.remove(); });
        q.querySelectorAll(".katex-src, .katex-done").forEach(function (k) {
          var ann = k.querySelector("annotation"), tex = ann ? ann.textContent : null;
          if (tex != null) k.textContent = k.dataset.display === "1" ? " $$" + tex + "$$ " : "$" + tex + "$";
        });
      }
      return (c.textContent || "").replace(/\s+/g, " ").trim();
    }

    // ---- DOM: the bubble over the selection, the dock in the corner
    var bubble = btn("ask-bubble", ""); bubble.hidden = true;
    var dock = el("div", "ask-dock");
    var launch = btn("ask-launch", "✦ Ask", "Ask a question about this page — or highlight a term first"); launch.setAttribute("aria-expanded", "false");
    var panel = el("section", "ask-panel"); panel.hidden = true; panel.setAttribute("role", "dialog"); panel.setAttribute("aria-label", "Ask about this page");
    var head = el("header", "ask-head"), modelTag = el("span", "ask-model");
    var clearBtn = btn("btn ask-clear", "Clear", "Forget this chat"), closeBtn = btn("btn ask-close", "×", "Close"); closeBtn.setAttribute("aria-label", "Close");
    head.appendChild(el("span", "ask-title", "Ask")); head.appendChild(modelTag); head.appendChild(clearBtn); head.appendChild(closeBtn);
    var offline = el("div", "ask-offline"); offline.hidden = true;
    var log = el("div", "ask-log"); log.setAttribute("aria-live", "polite");
    var form = el("form", "ask-form"); form.setAttribute("autocomplete", "off");
    var termRow = el("div", "ask-term"); termRow.hidden = true;
    var termText = el("span", "ask-term-text"), termClear = btn("ask-term-clear", "×", "Ask about the page in general instead"); termClear.setAttribute("aria-label", "Drop the highlighted term");
    termRow.appendChild(el("span", "ask-term-lbl", "About")); termRow.appendChild(termText); termRow.appendChild(termClear);
    var input = el("textarea", "ask-input"); input.rows = 2; input.placeholder = "Ask about this page…"; input.setAttribute("aria-label", "Your question");
    var send = el("button", "btn primary ask-send", "Ask"); send.type = "submit";
    form.appendChild(termRow); form.appendChild(input); form.appendChild(send);
    panel.appendChild(head); panel.appendChild(offline); panel.appendChild(log); panel.appendChild(form);
    dock.appendChild(panel); dock.appendChild(launch);
    document.body.appendChild(bubble); document.body.appendChild(dock);

    // ---- the selection
    function selectionInfo() {
      var sel = window.getSelection();
      if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
      var range = sel.getRangeAt(0), node = range.commonAncestorContainer;
      var e = node.nodeType === 1 ? node : node.parentElement;
      if (!e || !article.contains(e) || e.closest(".ask-dock, .ask-bubble, input, textarea, .recall-stage, .cgraph")) return null;
      var text = textOf(range.cloneContents()) || String(sel.toString()).replace(/\s+/g, " ").trim();
      if (!text || text.length > 600) return null;
      var para = e.closest("p, li, dd, dt, td, th, pre, h1, h2, h3, h4, figcaption, summary, .callout-title, .rc-prompt, .one-liner") || e;
      var around = [para.previousElementSibling, para, para.nextElementSibling].filter(Boolean).map(textOf).filter(Boolean).join("\n");
      var unit = e.closest("article[id], .section-block[id], section[id]"), h = unit && unit.querySelector("h2, h3");
      return { term: text.slice(0, MAX_TERM), context: around.slice(0, MAX_CONTEXT), heading: h ? short(h.textContent, 200) : "", anchor: unit ? unit.id : "", rect: range.getBoundingClientRect() };
    }
    function hideBubble() { bubble.hidden = true; pending = null; }
    var selTimer = null;
    function onSelect() {
      clearTimeout(selTimer);
      selTimer = setTimeout(function () {
        var s = selectionInfo();
        if (!s || !s.rect || (!s.rect.width && !s.rect.height)) { hideBubble(); return; }
        pending = s;
        bubble.textContent = s.term.length <= 48 ? "Ask about “" + s.term + "”" : "Ask about this passage";
        bubble.hidden = false;
        var below = s.rect.top < 70, w = bubble.offsetWidth;
        bubble.classList.toggle("below", below);
        var x = Math.max(8 + w / 2, Math.min(window.innerWidth - 8 - w / 2, s.rect.left + s.rect.width / 2));
        bubble.style.left = (x + window.scrollX) + "px";
        bubble.style.top = ((below ? s.rect.bottom + 8 : s.rect.top - 8) + window.scrollY) + "px";
      }, 120);
    }
    document.addEventListener("mouseup", function (e) { if (!dock.contains(e.target) && e.target !== bubble) onSelect(); });
    document.addEventListener("touchend", onSelect);
    document.addEventListener("keyup", function (e) { if (e.key === "Shift" || (e.shiftKey && /^Arrow|^End$|^Home$/.test(e.key))) onSelect(); });
    document.addEventListener("selectionchange", function () { var sel = window.getSelection(); if (!sel || sel.isCollapsed) hideBubble(); });
    bubble.addEventListener("mousedown", function (e) { e.preventDefault(); });          // keep the selection under the click
    bubble.addEventListener("click", function () { if (!pending) return; setTerm(pending); hideBubble(); open(true); });

    // ---- the panel
    function setTerm(s) {
      term = s ? { term: s.term, context: s.context, heading: s.heading, anchor: s.anchor } : null;
      termRow.hidden = !term; termText.textContent = term ? short(term.term, 90) : ""; termText.title = term ? term.term : "";
      input.placeholder = term ? "What does this mean?" : "Ask about this page…";
    }
    function open(focus) {
      panel.hidden = false; launch.hidden = true; launch.setAttribute("aria-expanded", "true");
      if (online === null) connect();
      renderTurns();
      if (focus) input.focus();
    }
    function close() { panel.hidden = true; launch.hidden = false; launch.setAttribute("aria-expanded", "false"); }
    function setOffline(msg) {
      online = false; input.disabled = true; send.disabled = true; offline.hidden = false; offline.innerHTML = "";
      if (msg) { offline.textContent = msg; return; }
      offline.appendChild(document.createTextNode("Questions need the local server. In a terminal run "));
      offline.appendChild(el("code", null, "uv run harness serve"));
      offline.appendChild(document.createTextNode(" and open this page from "));
      var a = el("a", null, "http://127.0.0.1:8765/"); a.href = "http://127.0.0.1:8765/"; offline.appendChild(a);
      offline.appendChild(document.createTextNode(" — the same page, but live."));
    }
    function connect() {
      if (location.protocol === "file:") { setOffline(); return; }
      fetch("/api/health").then(function (r) { return r.ok ? r.json() : Promise.reject(new Error(r.statusText)); }).then(function (h) {
        if (!h || !h.ask) { setOffline("Questions are not enabled on this server (see the terminal that runs it)."); return; }
        online = true; offline.hidden = true; input.disabled = false; send.disabled = busy;
        modelTag.textContent = h.ask.adapter + (h.ask.model && h.ask.model !== "(default)" ? " · " + h.ask.model : "");
        modelTag.title = "Answers come from the " + h.ask.adapter + " harness (learner.toml), tier " + h.ask.tier + ", effort " + h.ask.effort;
      }).catch(function () { setOffline(); });
    }
    function metaLine(t) {
      var bits = [];
      if (t.model && t.model !== "(default)") bits.push(t.model);
      if (t.ms) bits.push((t.ms / 1000).toFixed(1) + "s");
      if (t.cost) bits.push("$" + (t.cost < 0.01 ? t.cost.toFixed(3) : t.cost.toFixed(2)));
      return bits.join(" · ");
    }
    function qNode(t) {
      var q = el("div", "ask-turn q");
      if (t.term) q.appendChild(el("span", "ask-q-term", short(t.term, 90)));
      q.appendChild(el("span", "ask-q-text", t.q));
      return q;
    }
    function aNode(t) {
      var a = el("div", "ask-turn a");
      if (t.html) { a.innerHTML = t.html; renderMath(a); highlight(a); }
      else if (t.error) { a.classList.add("err"); a.textContent = t.error; }
      var meta = metaLine(t);
      if (meta) a.appendChild(el("div", "ask-meta", meta));
      return a;
    }
    function renderTurns() {
      log.innerHTML = "";
      if (!turns.length) { log.appendChild(el("p", "ask-empty", "Highlight a term or a sentence on the page and ask what it means — or ask about the page as a whole. Answers are short and grounded in this page.")); }
      turns.forEach(function (t) { log.appendChild(qNode(t)); log.appendChild(aNode(t)); });
      log.scrollTop = log.scrollHeight;
    }
    function save() { lsSet(KEY, JSON.stringify(turns.slice(-MAX_TURNS).map(function (t) { return { term: t.term, q: t.q, a: t.a, html: t.html, model: t.model, ms: t.ms, cost: t.cost, ts: t.ts }; }))); }
    function submit() {
      var q = input.value.replace(/\s+/g, " ").trim();
      if (!q || busy || online === false) return;
      if (online === null) { connect(); }
      var t = { term: term ? term.term : "", q: q, a: "", html: "", ts: Date.now() };
      var body = { page: location.pathname, title: document.title, term: t.term, question: q,
                   context: term ? term.context : "", heading: term ? term.heading : "", anchor: term ? term.anchor : "",
                   history: turns.filter(function (x) { return x.a; }).slice(-6).map(function (x) { return { term: x.term, q: x.q, a: x.a }; }) };
      var empty = log.querySelector(".ask-empty"); if (empty) empty.remove();
      var qn = qNode(t), an = el("div", "ask-turn a pending", "Thinking…");
      log.appendChild(qn); log.appendChild(an); log.scrollTop = log.scrollHeight;
      input.value = ""; input.style.height = ""; busy = true; send.disabled = true;
      var t0 = Date.now(), tick = setInterval(function () { an.textContent = "Thinking… " + Math.round((Date.now() - t0) / 1000) + "s"; }, 1000);
      fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        .then(function (r) { return r.text().then(function (txt) {
          var j = {}; try { j = txt ? JSON.parse(txt) : {}; } catch (e) { j = { error: (txt || r.statusText).slice(0, 200) }; }
          if (!r.ok) throw new Error(j.error || (r.status + " " + r.statusText));
          return j;
        }); })
        .then(function (res) { t.a = res.answer || ""; t.html = res.answer_html || ""; t.model = res.model; t.ms = res.ms; t.cost = res.cost_usd; turns.push(t); save(); })
        .catch(function (e) { t.error = (e && e.message) || String(e); })
        .then(function () {
          clearInterval(tick); busy = false; send.disabled = online === false;
          var fresh = aNode(t); log.replaceChild(fresh, an);
          if (t.error) {
            var retry = btn("btn ask-retry", "Try again");
            retry.addEventListener("click", function () { qn.remove(); fresh.remove(); input.value = t.q; submit(); });
            fresh.appendChild(retry);
          }
          log.scrollTop = log.scrollHeight;
        });
    }

    form.addEventListener("submit", function (e) { e.preventDefault(); submit(); });
    input.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } });
    input.addEventListener("input", function () { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 160) + "px"; });
    termClear.addEventListener("click", function () { setTerm(null); input.focus(); });
    launch.addEventListener("click", function () { open(true); });
    closeBtn.addEventListener("click", close);
    clearBtn.addEventListener("click", function () { turns = []; save(); renderTurns(); });
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      if (!bubble.hidden) hideBubble();
      else if (!panel.hidden) { close(); launch.focus(); }
    });
    stats.ask = { turns: turns.length };
  }

  function init() {
    applyHljsTheme();
    renderMath();
    highlight();
    setupReveal();
    setupTabs();
    setupSpy();
    setupKeys();
    setupConceptGraphs();
    setupRecall();
    setupUpload();
    setupAsk();
    sound.setup();
    renderMermaid().then(function () {
      window.__learnerStats = stats;
      window.__learnerReady = true;
    });
  }
  // the shared renderers, for Learner General's chat (harness/general/static/general.js), which builds its DOM after load
  window.LearnerUI = { renderMath: renderMath, highlight: highlight, renderMermaid: renderMermaid, setTheme: setTheme, isDark: isDark,
                       ConceptGraph: ConceptGraph, RecallDeck: RecallDeck, markScroll: markScroll, sound: sound };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
