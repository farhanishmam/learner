/* Learner General front end: the chat tutor. One reading column that talks back (the tutor writes like a study page,
   the learner answers in compact bubbles), a Route rail and a docked "Your learning" panel (Map / Plan / Deck / Notes)
   at >= 1280px, slide-overs below. Builds its DOM from the session JSON (harness/general/view.py's block contract) and
   finishes it with the shared renderers in app.js (window.LearnerUI: KaTeX, highlight.js, Mermaid, ConceptGraph,
   RecallDeck). Three data sources behind one interface: DemoSource (static/demo.json, canned replies; ?demo=1),
   LiveSource (the /api/sessions endpoints in DESIGN.md, polled while session.pending is set) and StaticSource (a saved
   copy from harness/general/exports.py: the session embedded as JSON, read-only, no network).
   Sets window.__lgReady when the first screen is up (used by the screenshot scripts). */
(function () {
  "use strict";
  var UI = window.LearnerUI || { renderMath: function () {}, highlight: function () {}, renderMermaid: function () { return Promise.resolve(); } };
  var doc = document, root = doc.documentElement;
  var reduceMotion = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  var WIDE = window.matchMedia ? matchMedia("(min-width: 1280px)") : { matches: false, addEventListener: function () {} };

  // =========================================================================== util
  function $(id) { return doc.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function h(tag, attrs, kids) {
    var e = doc.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k === "html") e.innerHTML = v;
      else if (k.slice(0, 2) === "on" && typeof v === "function") e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : v);
    });
    (kids || []).forEach(function (c) { if (c == null) return; e.appendChild(typeof c === "string" ? doc.createTextNode(c) : c); });
    return e;
  }
  var SVGNS = "http://www.w3.org/2000/svg";
  function sv(tag, attrs, parent) { var e = doc.createElementNS(SVGNS, tag); for (var k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; }
  var ICONS = {
    arrow: '<path d="M4 10h11M11 5l5 5-5 5" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    check: '<path d="M4.5 10.5l3.5 3.5 7.5-8" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    cross: '<path d="M5.5 5.5l9 9M14.5 5.5l-9 9" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/>',
    reset: '<path d="M4.5 9.5a5.5 5.5 0 1 1 1.6 4.4" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linecap="round"/><path d="M4 5v4.5h4.5" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    expand: '<path d="M12 4h4v4M8 16H4v-4M16 4l-5 5M4 16l5-5" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    cards: '<rect x="3.5" y="5.5" width="10" height="11" rx="1.6" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M7 3.5h8a1.5 1.5 0 0 1 1.5 1.5v10" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>',
    map: '<circle cx="5" cy="6" r="2.2" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="15" cy="5" r="2.2" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="11" cy="15" r="2.2" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M7 6.6l5.9-1M6.3 7.9l3.6 5.3M14.2 7.1l-2.3 5.9" stroke="currentColor" stroke-width="1.3" fill="none"/>',
    star: '<path d="M10 2.8l2.2 4.6 5 .6-3.7 3.4 1 5-4.5-2.5-4.5 2.5 1-5L2.8 8l5-.6z" fill="currentColor"/>',
    stop: '<rect x="5.5" y="5.5" width="9" height="9" rx="1.5" fill="currentColor"/>',
    chev: '<path d="M7 8l3 3 3-3" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    trash: '<path d="M5 6.5h10M8.5 6.5V5h3v1.5M6.5 6.5l.6 9h5.8l.6-9" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    panel: '<rect x="3" y="4" width="14" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M12 4v12" stroke="currentColor" stroke-width="1.5"/>',
    pin: '<path d="M7.6 3.5h4.8l-.7 4.3 2.8 2.9H5.5l2.8-2.9z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M10 10.7v5.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>',
    pinned: '<path d="M7.6 3.5h4.8l-.7 4.3 2.8 2.9H5.5l2.8-2.9z" fill="currentColor" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M10 10.7v5.8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>',
    pencil: '<path d="M4.2 15.8l.7-3.3 7.9-7.9a1.6 1.6 0 0 1 2.3 0l.3.3a1.6 1.6 0 0 1 0 2.3l-7.9 7.9z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>',
    doc: '<path d="M6 3.5h5.5L15 7v9.5H6z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M11.5 3.5V7H15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>',
    notes: '<path d="M5 5h10M5 8.5h10M5 12h6.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M13.5 12.5l1.5 1.5 2.5-3" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    link: '<path d="M8.5 11.5l3-3M7.4 9.3L5.8 10.9a2.5 2.5 0 0 0 3.5 3.5l1.6-1.6M12.6 10.7l1.6-1.6a2.5 2.5 0 0 0-3.5-3.5L9.1 7.2" stroke="currentColor" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
  };
  function icon(name, size) {
    var sz = size || 14, span = h("span", { class: "ic", "aria-hidden": "true" });
    span.innerHTML = '<svg viewBox="0 0 20 20" width="' + sz + '" height="' + sz + '" focusable="false">' + (ICONS[name] || "") + "</svg>";
    return span;
  }
  // inline Markdown for the few fields the server leaves unrendered (plan goals, map notes): $maths$, **bold**, *em*, `code`
  function mdInline(text) {
    var maths = [];
    var t = String(text == null ? "" : text).replace(/\\\$/g, "\u0001")          // \$ is a literal dollar, never maths
      .replace(/\$([^$\n]+)\$/g, function (_, m) { maths.push(m); return "\u0000" + (maths.length - 1) + "\u0000"; });
    t = esc(t).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return t.replace(/\u0000(\d+)\u0000/g, function (_, i) { return '<span class="katex-src" data-display="0">' + esc(maths[+i].replace(/\u0001/g, "\\$")) + "</span>"; })
      .replace(/\u0001/g, "$");
  }
  function stripTags(html) { var d = doc.createElement("div"); d.innerHTML = html || ""; return d.textContent || ""; }
  // UI.renderMath skips what it already rendered and retires .katex-src -> .katex-done itself, so incremental turns, re-rendered
  // panes and RecallDeck's cloned cards never render maths twice. Only a source KaTeX rejected keeps its class: retire it here.
  function finish(node) {
    try { UI.renderMath(node); UI.highlight(node); } catch (e) { if (window.console) console.warn(e); }
    Array.prototype.forEach.call(node.querySelectorAll(".katex-src.katex-error"), function (e) { e.classList.remove("katex-src"); e.classList.add("katex-done"); });
    markWide(node);
  }
  // display maths wider than the column scrolls sideways; a fade on the clipped edge says so. An SVG diagram whose smallest
  // text would be under ~11px at the column's width keeps that size and scrolls sideways too (the Mermaid rule in app.js)
  var SVG_MIN_PX = 11;
  function fitSvgText(scope) {
    Array.prototype.forEach.call((scope || doc).querySelectorAll(".lg-figure .svg-scroll"), function (wrap) {
      var svg = wrap.querySelector(":scope > svg"), vb = svg && svg.viewBox && svg.viewBox.baseVal;
      if (!svg || !vb || !vb.width) return;
      svg.style.width = svg.style.maxWidth = svg.style.flex = "";
      var shown = svg.getBoundingClientRect().width, small = Infinity;
      if (!shown) return;
      Array.prototype.forEach.call(svg.querySelectorAll("text"), function (t) { var f = parseFloat(getComputedStyle(t).fontSize); if (f > 0) small = Math.min(small, f); });
      var wide = small < Infinity && small * shown / vb.width < SVG_MIN_PX / 1.08;   // "about 11px", as for Mermaid (app.js)
      if (wide) { svg.style.width = Math.ceil(vb.width * SVG_MIN_PX / small) + "px"; svg.style.maxWidth = "none"; svg.style.flex = "none"; }
      if (UI.markScroll) UI.markScroll(wrap, wide);
    });
  }
  function markWide(scope) {
    fitSvgText(scope);
    Array.prototype.forEach.call((scope || doc).querySelectorAll(".katex-display"), function (k) {
      var over = k.scrollWidth > k.clientWidth + 2;
      k.classList.toggle("kx-scroll", over);
      if (over && !k._lgScroll) {
        k._lgScroll = true; k.setAttribute("tabindex", "0"); k.setAttribute("role", "group"); k.setAttribute("aria-label", "Equation, scrolls sideways");
        k.addEventListener("scroll", function () { k.classList.toggle("kx-start", k.scrollLeft > 4); k.classList.toggle("kx-end", k.scrollLeft + k.clientWidth >= k.scrollWidth - 4); }, { passive: true });
      }
    });
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : (many || one + "s")); }
  function titleCase(id) { var t = String(id || "").replace(/[-_]+/g, " "); return t.charAt(0).toUpperCase() + t.slice(1); }
  function relTime(ts, now) {
    var d = Math.max(0, now - ts);
    if (d < 60) return "just now";
    if (d < 3600) return Math.round(d / 60) + " min ago";
    if (d < 86400) return Math.round(d / 3600) + " h ago";
    if (d < 172800) return "yesterday";
    if (d < 86400 * 14) return Math.round(d / 86400) + " days ago";
    return new Date(ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function smoothScroll(y) { window.scrollTo({ top: Math.max(0, y), behavior: reduceMotion ? "auto" : "smooth" }); }
  function jumpTo(y) { window.scrollTo({ top: Math.max(0, y), behavior: "auto" }); }
  function topOf(el) { return el.getBoundingClientRect().top + window.scrollY - 84; }
  function keyed(k, v) { var o = {}; o[k] = v; return o; }
  var STAGE_LABEL = { interview: "Interview", plan: "Plan ready", teach: "Learning", done: "Finished" };

  // Mermaid from the tutor may hard-code colours (classDef fill:#e8f0fe) that stay light in dark mode. Strip every colour
  // from classDef / style lines (Mermaid cannot parse var() there) and paint those classes with theme tokens instead,
  // from a stylesheet scoped to the figure, so a theme flip (app.js re-renders the SVG) re-resolves them.
  var COLOR_PROP = /(^|[\s,;])(fill|stroke|color|background(-color)?)\s*:\s*[^,;]+/g;
  function themeMermaid(src) {
    var classes = [];
    var out = String(src || "").split("\n").map(function (line) {
      var m = /^(\s*)(classDef|style)\s+(\S+)\s*(.*)$/.exec(line);
      if (!m) return line;
      var props = m[4].replace(COLOR_PROP, "$1").split(/[,;]/).map(function (x) { return x.trim(); }).filter(Boolean);
      if (m[2] === "classDef") { classes.push(m[3]); if (!props.length) props = ["stroke-width:1.5px"]; }
      else if (!props.length) return "";
      return m[1] + m[2] + " " + m[3] + " " + props.join(",") + ";";
    }).join("\n");
    return { src: out, classes: classes.filter(function (c) { return /^[A-Za-z_][\w-]*$/.test(c) && c !== "default"; }) };
  }

  // =========================================================================== sources
  // One interface for both: boot() listSessions() getSession(id) createSession(topic) send(id, payload) stop(id)
  // remove(id) now() label() — every call returns a Promise; sessions are the rendered shape of view.render_session.
  function api(path, body) {
    var opts = body === undefined ? { headers: { Accept: "application/json" } } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) };
    return fetch(path, opts).then(function (r) {
      return r.text().then(function (t) {
        var j = {};
        try { j = t ? JSON.parse(t) : {}; } catch (e) { j = { error: (t || r.statusText).slice(0, 200) }; }
        if (!r.ok) { var err = new Error(j.error || r.status + " " + r.statusText); err.status = r.status; throw err; }
        return j;
      });
    });
  }

  function LiveSource() {
    var enc = encodeURIComponent;
    return {
      mode: "live", pollMs: 1500, catalog: [], groups: [], info: {},
      boot: function () {
        var self = this;
        return api("/api/health").then(function (j) {
          self.info = j || {}; self.catalog = j.catalog || []; self.groups = j.groups || [];
          if (j.demo_only) { var e = new Error("demo_only"); e.demoOnly = true; e.reason = j.reason || ""; throw e; }
          return j;
        });
      },
      listSessions: function () { return api("/api/sessions").then(function (j) { return j.sessions || []; }); },
      getSession: function (id) { return api("/api/sessions/" + enc(id)).then(function (j) { return j.session; }); },
      createSession: function (topic) { return api("/api/sessions", { topic: topic }).then(function (j) { return j.session; }); },
      send: function (id, payload) { return api("/api/sessions/" + enc(id) + "/messages", payload).then(function (j) { return j.session; }); },
      stop: function (id) { return api("/api/sessions/" + enc(id) + "/stop", {}).then(function (j) { return j.session; }); },
      remove: function (id) { return api("/api/sessions/" + enc(id) + "/delete", {}); },
      restore: function (id) { return api("/api/sessions/" + enc(id) + "/restore", {}).then(function (j) { return j.sessions || []; }); },
      pin: function (id, on) { return api("/api/sessions/" + enc(id) + "/pin", { pinned: !!on }).then(function (j) { return j.sessions || []; }); },
      rename: function (id, title) { return api("/api/sessions/" + enc(id) + "/rename", { title: title }).then(function (j) { return j.sessions || []; }); },
      exportUrl: function (id, fmt) { return "/api/sessions/" + enc(id) + "/export?format=" + fmt; },     // an attachment (exports.py)
      library: function (id) { return api("/api/sessions/" + enc(id) + "/library", {}); },   // map + cheat sheet -> the Research library (library.py)
      link: function (id) { return location.origin + location.pathname + "#s=" + enc(id); },
      now: function () { return Date.now() / 1000; },
      label: function () { var i = this.info || {}, m = i.model && i.model !== "(default)" ? i.model : i.tier; return [i.adapter, m].filter(Boolean).join(" · "); },   // "claude · frontier" when the CLI picks the model
      researchUrl: function () { return (this.info && this.info.research_url) || ""; },
      projectsUrl: function () { return (this.info && this.info.projects_url) || ""; }
    };
  }

  // The scripted demo: plays static/demo.json forward. A learner turn gets the next scripted tutor turn only when it is
  // the turn the script expects (the interview answers, "start", the right check answer); otherwise a canned reply.
  // A wrong check answer gets a remediation turn and a retry, never the next chunk's praise; "advance" (move on anyway)
  // gets chunk 2 without the praise. A turn that moves on to a scripted chunk lands at once, as a chunk the live server
  // wrote ahead does (session.next says it is ready); other replies land ~1.5 s later, exactly as a live turn arrives by
  // polling. "simulate an error" makes the next turn fail once (to show Retry).
  function DemoSource(url, screen) {
    var data, base, script, st = null, seq = 0, t0 = Date.now(), now0 = 0;
    var REPLY_MS = 1500;
    function now() { return now0 + (Date.now() - t0) / 1000; }
    function cutFor(scr) {
      var i, m;
      if (scr === "interview" || scr === "plan") {
        for (i = 0; i < script.length; i++) { m = script[i]; if (m.role === "tutor" && m.stage === scr) return i; }
      }
      return script.length - 1;
    }
    function fresh(cut) { st = { messages: script.slice(0, cut + 1).map(clone), pos: cut, pending: null, error: null, remediated: false, retryRight: false, noPraise: false, failedOnce: false, profileEdit: null }; }
    function nextScripted() { for (var i = st.pos + 1; i < script.length; i++) if (script[i].role === "tutor") return i; return -1; }
    function questionsIn(messages) { var qs = []; messages.forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "question") qs.push(b); }); }); return qs; }
    function checksIn(messages) { var cs = {}; messages.forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "check") cs[b.id] = b; }); }); return cs; }
    function derive() {
      var msgs = st.messages, last = null, teachIds = [];
      msgs.forEach(function (m) { if (m.role === "tutor") { last = m; if (m.chunk && teachIds.indexOf(m.chunk) < 0) teachIds.push(m.chunk); } });
      var planBlock = null;
      msgs.forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "plan") planBlock = b; }); });
      var cur = teachIds[teachIds.length - 1];
      var chunks = (planBlock ? planBlock.chunks : []).map(function (c) {
        var i = teachIds.indexOf(c.id);
        return { id: c.id, title: c.title, minutes: c.minutes, status: c.id === cur ? "current" : i >= 0 ? "done" : "upcoming" };
      });
      var stage = last ? last.stage || (last.chunk ? "teach" : "interview") : "interview";
      var profile = null, qs = questionsIn(msgs), qid = {};
      qs.forEach(function (q) { qid[q.id] = 1; });
      msgs.forEach(function (m) {
        if (m.role !== "learner" || !m.answers) return;
        if (!Object.keys(m.answers).some(function (k) { return qid[k]; })) return;
        if (!m.local) { profile = clone(base.profile); return; }
        var p = profile ? clone(profile) : {};
        var fromAnswers = profileFrom(m.answers, qs);
        Object.keys(fromAnswers).forEach(function (k) { p[k] = fromAnswers[k]; });
        profile = p;
      });
      var map = cumulativeMap(msgs, base.map);
      var recall = [];
      msgs.forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "recall") recall = recall.concat(b.cards || []); }); });
      var done = chunks.filter(function (c) { return c.status === "done"; }).length;
      return {
        id: base.id, topic: base.topic, title: base.title, created: base.created, updated: now(), stage: stage,
        adapter: "demo", model: "scripted", profile: profile, plan: { chunks: chunks }, map: map, recall: recall,
        glossary: stage === "teach" ? base.glossary : [], messages: msgs.slice(), done: done, total: chunks.length,
        pending: st.pending ? { started: st.pending.started, phase: phaseNow() } : null, error: st.error,
        next: nextOf(stage, chunks)
      };
    }
    // session.next as the live server reports it: chunk 1 at the plan, the first chunk after the current one while teaching,
    // the wrap-up after the last; "ready" when the script has that turn (it plays at once, like a chunk written ahead)
    function nextOf(stage, chunks) {
      var at = -1, c = null, i;
      if (!chunks.length || (stage !== "plan" && stage !== "teach")) return null;
      for (i = 0; i < chunks.length; i++) if (chunks[i].status === "current") at = i;
      if (stage === "plan") c = chunks[0];
      else for (i = at + 1; i < chunks.length && !c; i++) if (chunks[i].status !== "done") c = chunks[i];
      if (stage === "teach" && at < 0 && !c) return null;
      if (!c) return { kind: "wrapup", chunk: null, n: null, of: chunks.length, title: null, ready: false, writing: false };
      var k = nextScripted();
      return { kind: "teach", chunk: c.id, n: chunks.indexOf(c) + 1, of: chunks.length, title: c.title, ready: k >= 0 && script[k].chunk === c.id, writing: false };
    }
    function phaseNow() {
      var p = st.pending, el = Date.now() - p.t;
      return p.phases[Math.min(p.phases.length - 1, Math.floor(el / (REPLY_MS / p.phases.length)))];
    }
    function chunkNo(cid) { var n = 0, pb = null; script.forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "plan") pb = b; }); }); if (pb) pb.chunks.forEach(function (c, i) { if (c.id === cid) n = i + 1; }); return n; }
    function phasesFor(reply, payload) {
      if (reply._phases) return reply._phases;
      if (reply.stage === "interview") return ["Reading up on the topic…", "Writing a few questions for you…"];
      if (reply.stage === "plan") return ["Reading your answers…", "Planning your route…"];
      if (reply.chunk) {
        var n = chunkNo(reply.chunk);
        return payload && payload.answers ? ["Checking your answer…", "Writing chunk " + n + "…", "Drawing the widget…"] : ["Writing chunk " + n + "…", "Drawing a diagram…"];
      }
      return ["Thinking it over…"];
    }
    function learnerMsg(payload) {
      var text = payload.text || "";
      return { id: "u" + (++seq), role: "learner", ts: now(), text: text, text_html: "<p>" + mdInline(text) + "</p>", answers: payload.answers || undefined, advance: payload.advance ? true : undefined, local: true };
    }
    function k(tex, display) { return display ? '<div class="katex-src" data-display="1">' + esc(tex) + "</div>" : '<span class="katex-src" data-display="0">' + esc(tex) + "</span>"; }
    function remediation1(pick) {
      var md = "<p>Not quite, and it is the classic slip, so it is worth a second look. "
        + (pick === "a" ? "You divided by the <em>clear</em> days (60). That answers a different question: of the clear days, how many were rainy?" : "You divided by <em>all</em> 100 days, which skips the zoom entirely.")
        + "</p><p>The question fixes the frame first: <strong>rainy days</strong>. Count those before anything else: " + k("24 + 3 = 27") + ". Only then ask how many of them were clear: 3.</p>"
        + '<aside class="callout callout-pitfall"><div class="callout-title">Pitfall<span class="t">Which world are you zoomed into?</span></div>'
        + "<p>The bar in " + k("P(A \\mid B)") + " reads “inside B”. The denominator is always the size of B’s world:</p>"
        + k("P(\\text{clear} \\mid \\text{rain}) = \\tfrac{3}{27} \\qquad P(\\text{rain} \\mid \\text{clear}) = \\tfrac{3}{60}", true)
        + "<p>Same three days on top, different worlds underneath.</p></aside>"
        + "<p>Try one more on the same tree before we move on.</p>";
      return { role: "tutor", stage: "teach", chunk: "c1", blocks: [
        { type: "markdown", html: md },
        { type: "check", id: "k1r", mode: "single", prompt_html: "<p>Same tree: of the <strong>cloudy</strong> days, what share were dry?</p>", answer: "a",
          options: [{ value: "a", label_html: k("16/40") }, { value: "b", label_html: k("16/100") }, { value: "c", label_html: k("16/73") }],
          explain_html: "<p>Zoom in on the 40 cloudy days, then count the dry ones: 16. So " + k("P(\\text{dry} \\mid \\text{cloudy}) = 16/40 = 0.4") + ". The 73 is every dry day, cloudy or clear: that would be the other frame.</p>" }
      ], quick_replies: ["Explain it differently", "Show me the tree again"], _phases: ["Reading your answer…", "Finding another way in…"] };
    }
    function remediation2() {
      return { role: "tutor", stage: "teach", chunk: "c1", blocks: [{ type: "markdown", html:
        "<p>Still not it, and that is fine: this frame-switching takes a few goes for almost everyone. The answer is " + k("16/40") + ": zoom in on the 40 cloudy days, then count the 16 dry ones.</p>"
        + '<aside class="callout callout-intuition"><div class="callout-title">Intuition<span class="t">Say the frame out loud</span></div><p>Before you divide, finish the sentence “out of all the ___ days…”. Whatever fills the blank is your denominator.</p></aside>'
        + "<p>Conditional probability stays at <em>learning</em> on your map. It comes straight back in chunk 3, so you will get more practice. Ready for the next chunk?</p>" }],
        quick_replies: ["Continue to chunk 2", "One more practice question"], _phases: ["Reading your answer…", "Writing a worked answer…"] };
    }
    // the scripted chunk 2 opens with praise for chunk 1's check; rewrite it when the learner got there another way
    function adaptChunk2(reply) {
      var md = reply.blocks[0];
      if (st.noPraise) {
        md.html = md.html.replace(/^\s*<p>Exactly right[\s\S]*?<\/p>\s*/, "<p>Let’s carry on. Conditional probability is not ticked off yet; it comes back in chunk 3.</p>\n");
        reply.blocks.forEach(function (b) { if (b.type === "map") { b.mastered = []; b.note = "Three new ideas from the test example. *Conditional probability* stays at learning for now."; } });
      } else if (st.retryRight) {
        md.html = md.html.replace(/^\s*<p>Exactly right[\s\S]*?<\/p>/, "<p>That’s it: 16 of the 40 cloudy days were dry. You fixed the frame before counting. <strong>Conditional probability: mastered.</strong></p>");
      }
      return reply;
    }
    function canned(payload) {
      var t = (payload.text || "").toLowerCase(), a = payload.answers || {}, stage = derive().stage;
      var md, qr = ["Continue", "Explain it differently"], phases = ["Thinking about your question…"];
      if (/simulate (an )?error/.test(t)) {
        phases = ["Trying again…"];
        md = "<p>That turn failed on purpose, so you could see what an error looks like: the message stays, and <em>Retry</em> sends it again. Back to the base-rate trap whenever you are ready.</p>";
        qr = ["I see it — continue", "Show me with 10% prevalence"];
      } else if (a.k2 !== undefined) {
        phases = ["Reading your answer…", "Comparing it with the key idea…"];
        md = "<p>That is the idea. The disease is <strong>rare</strong>, so the healthy group is ninety-nine times bigger, and a small false-positive rate applied to a huge group produces more alarms than a high hit rate applied to a tiny one.</p>"
           + '<aside class="callout callout-intuition"><div class="callout-title">Remember<span class="t">Ask “out of how many?” first</span></div><p>Before trusting any test result, ask how common the thing is in the first place. That number, the <em>base rate</em>, is the frame everything else is read in.</p></aside>'
           + "<p>Next up is chunk 3, where the same picture turns into a one-line formula.</p>";
        qr = ["Continue to chunk 3", "Give me one more example first"];
      } else if (Object.keys(a).some(function (x) { return /^(goal|level|time|tools)$/.test(x); }) && stage !== "interview") {
        phases = ["Updating your profile…"];
        md = "<p>Noted. I have updated your profile, and the next chunk will follow it. You can change it again any time in <em>Notes</em>.</p>";
      } else if (stage === "interview") {
        phases = ["Reading your message…"];
        md = "<p>Thanks, that helps. The cards above are the fastest way to tell me what you need. Answer what you can and skip the rest.</p>";
        qr = [];
      } else if (stage === "plan") {
        phases = ["Reworking the route…"];
        md = "<p>In the live app your tutor reworks the route here. The demo keeps the scripted one, so press <em>Start</em> when you are ready.</p>";
        qr = ["Looks good — start"];
      } else if (/practice question/.test(t)) {
        phases = ["Writing a practice question…"];
        md = "<p>Here is one more. Of the 60 clear days, 3 were rainy. What is " + k("P(\\text{rain} \\mid \\text{clear})") + "? Say the frame out loud first: out of all the <em>clear</em> days…</p><p>It is " + k("3/60 = 0.05") + ". The clear days are the world; the 3 rainy ones are the share inside it.</p>";
        qr = ["Continue to chunk 2"];
      } else if (/different/.test(t)) {
        phases = ["Finding another angle…"];
        md = '<aside class="callout callout-analogy"><div class="callout-title">Analogy<span class="t">The smoke alarm</span></div><p>A smoke alarm that goes off for 90% of real fires but also for 9% of burnt toast will wake you up mostly for toast, because toast happens far more often than fires. The alarm is not bad; fires are just rare.</p></aside>'
           + "<p>Same shape as the test: the rare thing (fire, disease) loses to the common thing (toast, healthy people) once you count the false alarms.</p>";
      } else if (/tree again/.test(t)) {
        md = "<p>The tree is just above: 100 days split by sky (40 cloudy, 60 clear), then by rain. Every conditional probability picks one branch as its world and counts inside it.</p>";
        qr = ["Continue", "One more practice question"];
      } else if (/10\s*%|prevalence/.test(t)) {
        phases = ["Re-running the numbers…"];
        md = "<p>With <strong>10%</strong> prevalence, 100 of the 1,000 people are sick: 90 true positives, and " + k("0.09 \\times 900 = 81") + " false positives.</p>"
           + k("P(\\text{sick} \\mid +) = \\frac{90}{90 + 81} \\approx 53\\%", true)
           + "<p>Same test, very different answer: moving the base rate from 1% to 10% takes a positive result from <em>probably nothing</em> to <em>a coin flip</em>. Try it on the sliders above.</p>";
      } else if (/real|life|matter/.test(t)) {
        phases = ["Looking for real cases…"];
        md = "<p>Three places this exact trap shows up:</p><ul><li><strong>Screening.</strong> Mammograms and PSA tests on people with no symptoms, where the condition is rare, so most positives are false alarms that need a second test.</li><li><strong>Spam filters.</strong> A filter is judged by how often a flagged email is really spam, which depends on how much spam you get.</li><li><strong>Security screening.</strong> Rare threats plus a small false-alarm rate means almost every alarm is innocent.</li></ul>";
      } else if (payload.advance || /continue|next|start|see it/.test(t)) {     // moving on past what the script has
        phases = ["Writing the next chunk…"];
        md = '<aside class="callout callout-note"><div class="callout-title">Demo<span class="t">The script ends here</span></div><p>In the live app this is where the next chunk would arrive. The demo only scripts the first two; run <code>uv run harness general</code> to keep going with a real tutor.</p></aside>';
        qr = ["Explain it differently", "Why does this matter in real life?"];
      } else {
        md = "<p>Good question. This is the demo, so the tutor cannot read it: in the live app it goes to the tutor together with the chunk you are on, and the answer lands right here.</p>";
      }
      return { role: "tutor", stage: stage === "interview" ? "interview" : stage === "plan" ? "plan" : "teach", blocks: [{ type: "markdown", html: md }], quick_replies: qr, _phases: phases };
    }
    function expects(i, payload) {          // is `payload` the learner turn the script has before tutor turn i?
      var prev = script[i - 1] || {}, a = payload.answers || {}, t = (payload.text || "").toLowerCase();
      if (prev.answers && prev.answers.goal !== undefined) return Object.keys(a).some(function (x) { return /^(goal|level|probe|tools|time)$/.test(x); });
      if (prev.answers && prev.answers.k1 !== undefined) return a.k1 === "b" || (a.k1r !== undefined && a.k1r === "a") || (st.remediated && /continue|chunk 2|move on|next/.test(t));
      if (prev.text) return /start|looks good|begin|let'?s go|go ahead/.test(t);
      return true;
    }
    function deliver(reply) { reply.id = reply.id || "t" + (++seq); reply.ts = now(); delete reply._phases; st.messages.push(reply); }
    function begin(reply, payload, fail) {
      st.pending = { t: Date.now(), started: now(), reply: reply, fail: !!fail, phases: fail ? ["Writing your answer…", "Waiting for the model…"] : phasesFor(reply || {}, payload) };
    }
    return {
      mode: "demo", pollMs: 300, catalog: [], groups: [],
      boot: function () {
        var self = this;
        return fetch(url).then(function (r) { if (!r.ok) throw new Error("demo.json: " + r.status); return r.json(); }).then(function (j) {
          data = j; base = j.session; script = base.messages; self.catalog = j.catalog || []; self.groups = j.groups || [];
          var newest = 0; (j.sessions || []).forEach(function (x) { newest = Math.max(newest, x.updated || 0); });
          now0 = (newest || Date.now() / 1000) + 240;
          fresh(cutFor(screen));
          return { ok: true, app: "learner-general", demo: true };
        });
      },
      listSessions: function () {
        var d = derive();
        return Promise.resolve((data.sessions || []).map(function (x) {
          return x.id === base.id ? { id: x.id, title: x.title, stage: d.stage, done: d.done, total: d.total || x.total, updated: d.updated, pinned: !!x.pinned } : x;
        }));
      },
      getSession: function (id) {
        if (id !== base.id) return Promise.reject(new Error("Only the Bayes' theorem session is scripted in this demo."));
        if (st.pending && Date.now() - st.pending.t >= REPLY_MS) {
          var p = st.pending; st.pending = null;
          if (p.fail) st.error = { message: "The model did not answer within 60 s (simulated in the demo)." };
          else deliver(p.reply);
        }
        return Promise.resolve(derive());
      },
      createSession: function () {
        fresh(0);
        var i = nextScripted(), reply = clone(script[i]); st.pos = i;
        begin(reply, null);
        return Promise.resolve(derive());
      },
      send: function (id, payload) {
        if (id !== base.id) return Promise.reject(new Error("Only the Bayes' theorem session is scripted in this demo."));
        if (st.pending) return Promise.reject(new Error("Your tutor is still writing."));
        var last = st.messages[st.messages.length - 1];
        if (last && last.role === "learner" && last.local) st.messages.pop();      // a re-send after Stop / an error replaces the unanswered turn
        st.error = null;
        st.messages.push(learnerMsg(payload));
        var a = payload.answers || {}, reply = null, t = (payload.text || "").toLowerCase();
        if (/simulate (an )?error/.test(t) && !st.failedOnce) { st.failedOnce = true; begin(null, payload, true); return Promise.resolve(derive()); }
        var i = nextScripted(), nx = derive().next, adv = !!payload.advance, scripted = false;
        var right = a.k1 === "b" || a.k1r === "a", wrong = (a.k1 !== undefined && a.k1 !== "b") || (a.k1r !== undefined && a.k1r !== "a");
        if (adv && i >= 0 && nx && script[i].chunk === nx.chunk) {
          // "advance": moving on past a wrong answer or an unanswered check, to the chunk the script has next
          if (!right && script[i].chunk === "c2") st.noPraise = true;   // chunk 2 opens with praise for chunk 1's check
          scripted = true;
        }
        else if (adv) reply = canned({ advance: true });    // no scripted turn to move on to: "the script ends here"
        else if (a.k1 !== undefined && a.k1 !== "b") reply = remediation1(a.k1);
        else if (wrong) { st.remediated = true; st.noPraise = true; reply = remediation2(); }
        else if (i >= 0 && expects(i, payload)) scripted = true;
        else reply = canned(payload);
        if (scripted) {
          if (a.k1r === "a") st.retryRight = true;
          reply = clone(script[i]); st.pos = i;
          if (reply.chunk === "c2") reply = adaptChunk2(reply);
        }
        // a scripted turn that moves on to a chunk lands at once, the way the live app serves a chunk it wrote ahead;
        // everything else (the plan, remediation, canned replies) takes ~1.5 s, as a live turn does
        if (scripted && reply.chunk) deliver(reply); else begin(reply, payload);
        return Promise.resolve(derive());
      },
      stop: function () { st.pending = null; return Promise.resolve(derive()); },
      remove: function () { return Promise.reject(new Error("Deleting is switched off in the demo.")); },
      // pin / rename work in memory (gone on reload); no restore, no export, no link: those need the server
      pin: function (id, on) { (data.sessions || []).forEach(function (x) { if (x.id === id) x.pinned = !!on; }); return this.listSessions(); },
      rename: function (id, title) { (data.sessions || []).forEach(function (x) { if (x.id === id) x.title = title; }); if (id === base.id) base.title = title; return this.listSessions(); },
      now: now,
      label: function () { return "Demo · replies are scripted"; },
      researchUrl: function () { return ""; },
      projectsUrl: function () { return ""; }
    };
  }

  // A saved copy (harness/general/exports.py): the session is embedded in the file as JSON; read-only, no network at all.
  function StaticSource(data) {
    function no() { return Promise.reject(new Error("This is a saved copy, so it is read-only. Open the session in Learner General to keep learning.")); }
    return {
      mode: "static", pollMs: 3600000, catalog: data.catalog || [], groups: data.groups || [], saved: data.saved || 0,
      boot: function () { return Promise.resolve({ ok: true, app: "learner-general", copy: true }); },
      listSessions: function () { return Promise.resolve([]); },
      getSession: function () { return Promise.resolve(clone(data.session)); },
      createSession: no, send: no, stop: no, remove: no, pin: no, rename: no,
      now: function () { return Date.now() / 1000; },
      label: function () { return "Saved copy"; },
      researchUrl: function () { return ""; },
      projectsUrl: function () { return ""; }
    };
  }

  // =========================================================================== derive
  var CG_REVERSED = { "depends-on": 1, "uses": 1, "example-of": 1, "generalizes": 1 };
  var CG_UNDIRECTED = { "contrasts-with": 1, "equivalent-to": 1 };

  // The map as it stood after each `map` block: present = every node added so far; mastered as recorded so far; a node
  // not mastered yet is "learning" once teaching has started (unless the session's own map still calls it upcoming).
  function mapTimeline(messages, finalMap) {
    var fin = {}, out = {}, present = {}, mastered = {}, teach = false, any = false;
    (finalMap.nodes || []).forEach(function (n) { fin[n.id] = n; });
    messages.forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "map" && (b.added || b.mastered)) any = true; }); });
    var order = (finalMap.nodes || []).map(function (n) { return n.id; });
    function snapshot(added, mast) {
      var ids = any ? Object.keys(present).filter(function (id) { return fin[id]; }) : Object.keys(fin);
      ids.sort(function (a, b) { return order.indexOf(a) - order.indexOf(b); });
      var nodes = ids.map(function (id) {
        var f = fin[id], status = !any ? f.status : mastered[id] ? "mastered" : teach && f.status !== "upcoming" ? "learning" : "upcoming";
        return { id: id, label: f.label, kind: f.kind, status: status, summary: f.summary, summary_html: f.summary_html, isNew: added.indexOf(id) >= 0 || mast.indexOf(id) >= 0 };
      });
      var have = {}; ids.forEach(function (id) { have[id] = 1; });
      return { nodes: nodes, edges: (finalMap.edges || []).filter(function (e) { return have[e.source] && have[e.target]; }) };
    }
    messages.forEach(function (m) {
      if (m.role === "tutor" && (m.stage === "teach" || m.chunk)) teach = true;
      (m.blocks || []).forEach(function (b, j) {
        if (b.type !== "map") return;
        var add = b.added || [], mast = b.mastered || [];
        add.forEach(function (id) { present[id] = 1; });
        mast.forEach(function (id) { present[id] = 1; mastered[id] = 1; });
        out[m.id + ":" + j] = snapshot(add, mast);
      });
    });
    out.final = snapshot([], []);
    return out;
  }
  function cumulativeMap(messages, finalMap) { var f = mapTimeline(messages, finalMap).final; f.nodes.forEach(function (n) { delete n.isNew; }); return f; }

  function profileFrom(answers, qs) {
    var p = {};
    qs.forEach(function (q) {
      var v = answers[q.id]; if (v === undefined || v === null) return;
      p[q.id] = v;
      if (q.mode === "tools" || q.mode === "multi" || q.mode === "text") return;
      var o = (q.options || []).filter(function (x) { return x.value === v; })[0];
      p[q.id + "_label"] = o ? o.label : String(v);
    });
    return p;
  }

  // the route as the page shows it: session.plan statuses + the plan block's goal / tools
  function routeOf(s) {
    var byId = {}, block = null;
    (s.messages || []).forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "plan") block = b; }); });
    ((block && block.chunks) || []).forEach(function (c) { byId[c.id] = c; });
    var chunks = ((s.plan && s.plan.chunks) || []).length ? s.plan.chunks : ((block && block.chunks) || []);
    return chunks.map(function (c, i) {
      var b = byId[c.id] || {};
      return { id: c.id, n: i + 1, title: c.title || b.title, goal: c.goal || b.goal, minutes: c.minutes || b.minutes || 0, tools: c.tools || b.tools || [], status: c.status || "upcoming" };
    });
  }
  function chunkIndex(s) { var o = {}; routeOf(s).forEach(function (c) { o[c.id] = c; }); return o; }

  // where each map node came from: added in which chunk, mastered how (a passed check, prior knowledge, a chunk)
  function provenance(s) {
    var out = {}, msgs = s.messages || [], checkChunk = {};
    msgs.forEach(function (m) { if (m.role === "tutor") (m.blocks || []).forEach(function (b) { if (b.type === "check") checkChunk[b.id] = m.chunk || null; }); });
    msgs.forEach(function (m, i) {
      if (m.role !== "tutor") return;
      var prev = msgs[i - 1], via = null;
      if (prev && prev.role === "learner" && prev.answers) Object.keys(prev.answers).forEach(function (k) { if (checkChunk[k] !== undefined) via = checkChunk[k] || via; });
      (m.blocks || []).forEach(function (b) {
        if (b.type !== "map") return;
        (b.added || []).forEach(function (id) { if (!out[id]) out[id] = { added: m.chunk || null, stage: m.stage }; });
        (b.mastered || []).forEach(function (id) { out[id] = out[id] || { added: m.chunk || null, stage: m.stage }; out[id].mastered = { chunk: m.chunk || null, via: via, prior: !m.chunk && m.stage !== "teach" }; });
      });
    });
    return out;
  }

  // =========================================================================== app state shared by the renderers
  var App = {
    src: null, session: null, sessions: [], catalog: {}, groups: [], rendered: {}, refreshers: [], frames: [],
    lastPayload: null, pollT: null, tickT: null, aheadT: null, aheadFor: null, aheadGen: 0, sending: false, sends: 0, view: "start", draft: null, chunkHeads: {}, deckSeen: -1, mapSeen: "",
    dockPref: lsGet("lg:dock") !== "0"
  };
  function toolLabel(k) { return (App.catalog[k] && App.catalog[k].label) || titleCase(k); }
  // a send in flight counts as pending: a reply can now arrive inside the POST's answer, and a double click must not move on twice
  function isPending() { return !!(App.sending || (App.session && App.session.pending)); }
  // session.next (what the server writes ahead: the next chunk or the wrap-up), when tutor turn `m` is on the chunk being
  // learnt now; null for an older chunk's turn, outside teaching, or when the server says nothing (demo before it, a saved copy)
  function nextAfter(m) {
    var s = App.session, nx = s && s.next, cur = null;
    if (!nx || s.stage !== "teach" || !m) return null;
    routeOf(s).forEach(function (c) { if (c.status === "current") cur = c; });
    return cur && m.chunk === cur.id ? nx : null;
  }
  function nextNames(nx) {
    var wrap = nx.kind === "wrapup", c = nx.n ? "chunk " + nx.n : "the next chunk";
    return {
      chip: wrap ? "Wrap up" : nx.n ? "Next: chunk " + nx.n : "Next chunk",
      cont: wrap ? "Wrap up" : "Continue to " + c,
      move: wrap ? "Move on to the wrap-up" : "Move on to " + c,
      ready: wrap ? "Your wrap-up is ready." : (nx.n ? "Chunk " + nx.n : "The next chunk") + " is ready."
    };
  }
  // the actions of tutor turn `m` are live while nothing answered it, or while its answer got no reply (Stop / error)
  function actionsLive(m) {
    var ms = (App.session && App.session.messages) || [], at = ms.indexOf(m), k;
    if (at < 0) { for (k = 0; k < ms.length; k++) if (ms[k].id && ms[k].id === m.id) { at = k; break; } }
    if (at < 0) return false;
    if (isPending() || App.readOnly) return false;
    for (k = at + 1; k < ms.length; k++) if (ms[k].role === "learner") break;
    if (k >= ms.length) return true;                       // nothing answered it yet
    for (var j = k + 1; j < ms.length; j++) if (ms[j].role === "tutor") return false;
    return true;                                           // answered, but the reply never came
  }

  // =========================================================================== blocks
  var Blocks = {};

  Blocks.markdown = function (b) {
    var d = h("div", { class: "md prose" }); d.innerHTML = b.html || "<p>" + mdInline(b.md) + "</p>"; return d;
  };

  Blocks.diagram = function (b) {
    var fig = h("figure", { class: "figure lg-figure" });
    var box = h("div", { class: "diagram" + (b.engine === "svg" ? " diagram-svg" : "") });
    if (b.engine === "svg") box.appendChild(h("div", { class: "svg-scroll", html: b.svg || "" }));   // the scroller fitSvgText may switch on
    else {
      var t = themeMermaid(b.source), pre = h("pre", { class: "mermaid" });
      pre.textContent = t.src; box.appendChild(pre);
      if (t.classes.length) {
        var sel = function (c, el) { return ".lg-figure .diagram pre.mermaid g.node." + c + " " + el; };
        box.appendChild(h("style", { text: t.classes.map(function (c) {
          return sel(c, "> :is(rect,polygon,circle,ellipse,path)") + "{fill:var(--lg-mm-fill)!important;stroke:var(--lg-mm-stroke)!important}" + sel(c, ".nodeLabel") + "{color:var(--lg-mm-text)!important}";
        }).join("") }));
      }
    }
    fig.appendChild(box);
    if (b.caption_html || b.caption) fig.appendChild(h("figcaption", { html: b.caption_html || mdInline(b.caption) }));
    return fig;
  };

  // ---- widget: sandboxed iframe, theme tokens injected (and re-injected on a theme flip), auto height, reset, full screen
  var TOKENS = ["--bg", "--surface", "--surface-2", "--text", "--text-2", "--muted", "--border", "--border-2", "--accent", "--accent-soft",
                "--c-ok", "--c-pitfall", "--c-history", "--c-warn", "--c-intuition", "--c-analogy", "--sans", "--serif", "--mono"];
  function tokenCss() {
    var cs = getComputedStyle(root);
    return ":root{" + TOKENS.map(function (t) { return t + ":" + cs.getPropertyValue(t).trim(); }).join(";") + ";color-scheme:" + (root.dataset.theme === "dark" ? "dark" : "light") + "}body{background:transparent;color:var(--text)}";
  }
  // The bridge also answers the host's ping with the frame's nonce: after every load the host pings, and a document that
  // does not answer (the widget navigated itself to some other page) is replaced by a note until Reset. The nonce lives only
  // in the bridge's closure and its <script> removes itself before the widget's code runs, so the widget cannot read the
  // nonce and hand it to a page it navigates to.
  function bridge(nonce) {
    return "(function(N){var P=parent;try{document.currentScript.remove();}catch(x){}addEventListener('message',function(e){if(e.source!==P)return;var d=e.data||{};if(d.type==='learner-theme'){var s=document.getElementById('learner-tokens');if(s)s.textContent=d.css;}"
      + "if(d.type==='learner-ping')P.postMessage({type:'learner-widget-pong',nonce:N},'*');});"
      + "function r(){var h=Math.ceil(document.documentElement.getBoundingClientRect().height);P.postMessage({type:'learner-widget-height',height:h},'*');}"
      + "addEventListener('load',r);addEventListener('DOMContentLoaded',function(){r();if(window.ResizeObserver)new ResizeObserver(r).observe(document.body);});})("
      + JSON.stringify(nonce || "").replace(/</g, "\\u003c") + ");";
  }
  // The widget is model-written code. Besides the sandbox (scripts only, no same-origin) a CSP, first in the head so it governs
  // everything after it, shuts fetches, loads and nested frames. CSP cannot stop a document navigating itself, though: a
  // widget that sets `location` (or a link it is clicked through) can reach another host. The server strips
  // <meta http-equiv=refresh> and the ping above replaces any page that is not the widget, but the request has gone out by then.
  var META_REFRESH = /<meta\b[^>]*http-equiv\s*=\s*['"]?\s*refresh[^>]*>/gi;
  var WIDGET_CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; "
    + "connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'";
  function widgetDoc(html, nonce) {
    return '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="' + WIDGET_CSP + '"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style id="learner-tokens">' + tokenCss()
      + "</style><script>" + bridge(nonce) + "<\/script></head><body>" + String(html || "").replace(META_REFRESH, "") + "</body></html>";
  }
  var LEFT_DOC = '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'"><style>'
    + "body{margin:0;display:grid;place-items:center;height:100vh;font:14px system-ui,sans-serif;color:#666;text-align:center;padding:0 16px}</style></head>"
    + "<body><p>This widget tried to open another page, so it was stopped. Press <b>Reset</b> to run it again.</p></body></html>";
  function guardLoad(f) {
    var g = f._lg; if (!g || g.blocked) return;
    clearTimeout(g.wait);
    try { f.contentWindow.postMessage({ type: "learner-ping" }, "*"); } catch (e) {}
    g.wait = setTimeout(function () { if (f._lg === g) { g.blocked = true; f.srcdoc = LEFT_DOC; } }, 1500);
  }
  function mountFrame(frame, b) {
    frame.setAttribute("sandbox", "allow-scripts");
    frame.setAttribute("title", b.title || "Interactive visualization");
    if (frame._lg) clearTimeout(frame._lg.wait);
    frame._lg = { nonce: Math.random().toString(36).slice(2) + Date.now().toString(36), wait: null, blocked: false };
    if (!frame._lgWatched) { frame._lgWatched = true; frame.addEventListener("load", function () { guardLoad(frame); }); }
    frame.srcdoc = widgetDoc(b.html, frame._lg.nonce);
    if (App.frames.indexOf(frame) < 0) App.frames.push(frame);
  }
  window.addEventListener("message", function (e) {
    var d = e.data || {};
    if (d.type === "learner-widget-pong") {
      if (e.origin !== "null") return;                     // a sandboxed srcdoc frame has an opaque origin
      App.frames.forEach(function (f) { if (f.contentWindow === e.source && f._lg && d.nonce === f._lg.nonce) { clearTimeout(f._lg.wait); f._lg.wait = null; } });
      return;
    }
    if (d.type !== "learner-widget-height" || typeof d.height !== "number") return;
    App.frames.forEach(function (f) {
      if (f.contentWindow === e.source && !f.hasAttribute("data-fixed")) f.style.height = Math.max(80, Math.min(1400, d.height + 2)) + "px";
    });
  });
  function retheme() {
    var css = tokenCss();
    App.frames = App.frames.filter(function (f) { return f.isConnected; });
    App.frames.forEach(function (f) { try { f.contentWindow.postMessage({ type: "learner-theme", css: css }, "*"); } catch (e) {} });
  }
  Blocks.widget = function (b) {
    var fig = h("figure", { class: "wgt" });
    var frame = h("iframe", { class: "wgt-frame" });
    frame.style.height = (b.height || 360) + "px";
    var reset = h("button", { class: "btn wgt-btn", type: "button", "aria-label": "Reset the widget", onclick: function () { mountFrame(frame, b); } }, [icon("reset", 13), h("span", { text: "Reset" })]);
    var full = h("button", { class: "btn wgt-btn", type: "button", "aria-label": "Open the widget full screen", onclick: function () { Full.open(b, full); } }, [icon("expand", 13), h("span", { text: "Full screen" })]);
    fig.appendChild(h("div", { class: "wgt-head" }, [h("span", { class: "wgt-kind", text: "Try it" }), h("span", { class: "wgt-title", text: b.title || "Interactive" }), h("span", { class: "wgt-tools" }, [reset, full])]));
    fig.appendChild(h("div", { class: "wgt-body" }, [frame]));
    if (b.caption_html || b.caption) fig.appendChild(h("figcaption", { class: "wgt-cap", html: b.caption_html || mdInline(b.caption) }));
    mountFrame(frame, b);
    return fig;
  };

  // ---- check: single = instant right/wrong + explanation, then an explicit Continue / go-over-it; text = "Check my
  // answer" (goes to the tutor). The learner's answer is shown inside the card, never repeated as a bubble.
  Blocks.check = function (b, ctx) {
    var again = !!b.again;                                  // the server re-asks a check left open by a free question
    var moved = !again && ctx.answersFor(b.id) === undefined && ctx.askedAgain(b.id);   // ... and this is the copy it left behind
    var card = h("section", { class: "qcheck" + (again ? " qc-again" : "") + (moved ? " qc-moved" : ""), "aria-label": again ? "Quick check, asked again" : "Quick check" });
    card.appendChild(h("div", { class: "qc-head" }, [h("span", { class: "qc-eyebrow", text: again ? "Back to the question you left open" : "Quick check" }),h("span", { class: "qc-sub", text: moved ? "Asked again below" : b.mode === "text" ? "In your own words" : "Pick one" })]));
    var body = h("div", { class: "qc-body" });
    body.appendChild(h("div", { class: "qc-prompt prose", html: b.prompt_html || mdInline(b.prompt) }));
    card.appendChild(body);
    if (moved) {                                            // answer it where it was asked again, not here
      (b.options || []).length && body.appendChild(h("ul", { class: "qc-moved-opts" }, b.options.map(function (o) { return h("li", { html: o.label_html || mdInline(o.label) }); })));
      return card;
    }
    if (b.mode === "text") { checkText(b, body, ctx); return card; }
    var list = h("div", { class: "qc-opts", role: "group", "aria-label": "Answers" }), btns = [];
    var result = h("div", { class: "qc-result", "aria-live": "polite" });
    var actions = h("div", { class: "qc-actions" });
    var local = null;                                       // picked here, not sent yet
    (b.options || []).forEach(function (o, i) {
      var bt = h("button", { class: "qc-opt", type: "button", "data-value": o.value }, [
        h("span", { class: "qc-letter", text: String.fromCharCode(65 + i) }), h("span", { class: "qc-label", html: o.label_html || mdInline(o.label) }), h("span", { class: "qc-tag" }), h("span", { class: "qc-mark" })]);
      bt.addEventListener("click", function () { if (local == null && ctx.answersFor(b.id) === undefined) { local = o.value; paint(); } });
      btns.push(bt); list.appendChild(bt);
    });
    body.appendChild(list); body.appendChild(result); body.appendChild(actions);
    var shown = null;
    function paint() {
      var v = ctx.answersFor(b.id); if (v === undefined) v = local;
      if (v == null) return;
      var right = v === b.answer;
      if (shown !== v) {
        shown = v;
        btns.forEach(function (bt) {
          var val = bt.getAttribute("data-value"), mark = bt.querySelector(".qc-mark"), tag = bt.querySelector(".qc-tag");
          bt.disabled = true; bt.setAttribute("aria-disabled", "true");
          bt.classList.toggle("chosen", val === v);
          mark.textContent = ""; tag.textContent = "";
          if (val === b.answer) { bt.classList.add("is-answer"); mark.appendChild(icon("check", 14)); tag.textContent = val === v ? "Your answer" : "Right answer"; }
          if (val === v && !right) { bt.classList.add("wrong"); mark.appendChild(icon("cross", 14)); tag.textContent = "Your answer"; }
          if (val !== v && val !== b.answer) bt.classList.add("faded");
        });
        card.classList.add(right ? "is-right" : "is-wrong");
        if (local != null && window.LearnerUI && LearnerUI.sound) LearnerUI.sound.play(right ? "right" : "wrong");   // answered just now, not a replay
        result.textContent = "";
        result.appendChild(h("div", { class: "qc-verdict" }, [icon(right ? "check" : "cross", 15), h("span", { text: right ? "Right." : "Not quite." })]));
        result.appendChild(h("div", { class: "qc-explain prose", html: b.explain_html || mdInline(b.explain) }));
        finish(result);
      }
      // the next step stays explicit: read the explanation, then decide (and it comes back after a Stop). Once the server
      // has the answer, the turn decides; until then (picked here, the send in flight or failed) the pick does
      var live = ctx.answersFor(b.id) !== undefined ? ctx.actionsLive() : !isPending() && !App.readOnly;
      actions.textContent = "";
      if (!live) { actions.hidden = true; return; }
      actions.hidden = false;
      var opt = (b.options || []).filter(function (o) { return o.value === v; })[0];
      var label = opt ? (opt.label || stripTags(opt.label_html)) : String(v);
      var nx = nextAfter(ctx.msg), say = nx && nextNames(nx);
      function act(text, primary, payload) {
        var bt = h("button", { class: "btn lg-btn" + (primary ? " primary" : ""), type: "button" }, [h("span", { text: text }), primary ? icon("arrow", 13) : null]);
        bt.addEventListener("click", function () {
          Array.prototype.forEach.call(actions.querySelectorAll("button"), function (x) { x.disabled = true; });   // one click moves on once
          // not sent (or failed): draw the buttons again, unless the card left with its session (404, another one opened)
          App.send(payload).then(function (ok) { if (ok) local = null; else if (App.session && card.isConnected) paint(); });
        });
        actions.appendChild(bt);
      }
      var answer = { answers: keyed(b.id, v), text: label };
      if (nx && right) {                                    // on the chunk being learnt: say where the answer leads
        act(say.cont, true, answer);
        actions.appendChild(h("span", { class: "qc-note", text: nx.ready ? say.ready : "Your answer goes to the tutor, who moves you on." }));
      } else if (nx) {                                      // wrong: moving on is the learner's call; going over it stays one click away
        act(say.move, true, { answers: answer.answers, text: label, advance: true });
        act("Go over it again", false, answer);
        actions.appendChild(h("span", { class: "qc-note", text: "Or have your tutor go over it again first." }));
      } else {
        act(right ? "Continue" : "Tell the tutor, go over it again", true, answer);
        actions.appendChild(h("span", { class: "qc-note", text: right ? "Your answer goes to the tutor, who moves you on." : "Your tutor explains it another way before moving on." }));
      }
    }
    paint();
    ctx.refresh(paint);
    return card;
  };
  function checkText(b, body, ctx) {
    var form = null, shownAnswer = null;
    function paint() {
      var v = ctx.answersFor(b.id);
      if (v === undefined) { if (!form) build(); return; }
      if (shownAnswer === v) return;
      shownAnswer = v;
      if (form) { form.remove(); form = null; }
      body.appendChild(h("div", { class: "qc-yours" }, [h("div", { class: "qc-lbl", text: "Your answer" }), h("p", { text: String(v) })]));
      var key = h("div", { class: "qc-key" }, [h("div", { class: "qc-lbl key", text: "What to look for" }), h("div", { class: "prose", html: b.explain_html || mdInline(b.explain) })]);
      body.appendChild(key); finish(key);
    }
    function build() {
      var ta = h("textarea", { class: "qc-text", rows: "3", placeholder: "Write one sentence. There is no penalty for being wrong.", "aria-label": "Your answer to the quick check" });
      var go = h("button", { class: "btn primary lg-btn", type: "button", disabled: true }, [h("span", { text: "Check my answer" }), icon("arrow", 13)]);
      ta.addEventListener("input", function () { go.disabled = !ta.value.trim() || isPending(); });
      ta.addEventListener("keydown", function (e) { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); if (!go.disabled) go.click(); } });
      go.addEventListener("click", function () { var t = ta.value.trim(); if (!t || isPending()) return; App.send({ answers: keyed(b.id, t), text: t }); });
      form = h("div", { class: "qc-form" }, [ta, h("div", { class: "qc-actions" }, [go, h("span", { class: "qc-note" }, ["The tutor reads it and tells you what is missing. ", h("kbd", { text: "Ctrl" }), "+", h("kbd", { text: "Enter" }), " sends."])])]);
      body.appendChild(form);
    }
    paint();
    ctx.refresh(paint);
  }

  // ---- steps: a worked example revealed one step at a time
  Blocks.steps = function (b) {
    var steps = b.steps || [], shown = 1;
    var title = (b.title || "Worked example").replace(/^worked example\s*[:·—-]\s*/i, "");
    title = title.charAt(0).toUpperCase() + title.slice(1);
    var card = h("section", { class: "wsteps", "aria-label": b.title || "Worked example" });
    var count = h("span", { class: "ws-count", "aria-live": "polite" });
    card.appendChild(h("div", { class: "ws-head" }, [h("div", {}, [h("div", { class: "ws-eyebrow", text: "Worked example" }), h("h4", { class: "ws-title", html: mdInline(title) })]), count]));
    var ol = h("ol", { class: "steps ws-list" });
    steps.forEach(function (st) { ol.appendChild(h("li", { html: st.html || "<p>" + mdInline(st.md) + "</p>" })); });
    card.appendChild(ol);
    var next = h("button", { class: "btn primary lg-btn", type: "button" }, [h("span", { text: "Next step" }), icon("arrow", 13)]);
    var all = h("button", { class: "btn lg-btn", type: "button", text: "Show all" });
    var again = h("button", { class: "btn lg-btn", type: "button", text: "Start over" });
    var hint = h("span", { class: "ws-hint", text: "Try the next step in your head first." });
    card.appendChild(h("div", { class: "ws-actions" }, [next, all, again, hint]));
    function paint() {
      Array.prototype.forEach.call(ol.children, function (li, i) { li.hidden = i >= shown; li.classList.toggle("ws-latest", i === shown - 1 && shown > 1); });
      count.textContent = "Step " + shown + " of " + steps.length;
      var complete = shown >= steps.length;
      next.hidden = complete; all.hidden = complete; again.hidden = !complete || steps.length < 2; hint.hidden = complete;
      card.classList.toggle("complete", complete);
    }
    next.addEventListener("click", function () { shown = Math.min(steps.length, shown + 1); paint(); if (shown >= steps.length) again.focus(); });
    all.addEventListener("click", function () { shown = steps.length; paint(); again.focus(); });
    again.addEventListener("click", function () { shown = 1; paint(); next.focus(); });
    paint();
    return card;
  };

  // ---- plan: the route card (statuses live on the session)
  function routeList(chunks, opts) {
    opts = opts || {};
    var ol = h("ol", { class: "route-list" });
    chunks.forEach(function (c, i) {
      var tools = h("div", { class: "route-tools" });
      (c.tools || []).forEach(function (t) { tools.appendChild(h("span", { class: "chip", text: toolLabel(t) })); });
      var badge = c.status === "done" ? h("span", { class: "route-state done" }, [icon("check", 12), h("span", { text: "Done" })])
        : c.status === "current" ? h("span", { class: "route-state here", text: "You are here" }) : null;
      ol.appendChild(h("li", { class: "route-item", "data-status": c.status, "data-chunk": c.id }, [
        h("span", { class: "route-num", "aria-hidden": "true" }, [c.status === "done" ? icon("check", 13) : h("span", { text: String(i + 1) })]),
        h("div", { class: "route-main" }, [
          h("div", { class: "route-title-row" }, [h("span", { class: "route-title", text: c.title }), badge]),
          c.goal ? h("div", { class: "route-goal", html: mdInline(c.goal) }) : null,
          tools.childNodes.length && !opts.noTools ? tools : null]),
        h("span", { class: "route-min", text: (c.minutes || "–") + " min" })]));
    });
    return ol;
  }
  Blocks.plan = function (b, ctx) {
    var card = h("section", { class: "route", "aria-label": "Your route" });
    var sig = null;
    function paint() {
      var byId = chunkIndex(App.session);
      var chunks = (b.chunks || []).map(function (c) { var s = byId[c.id] || {}; return { id: c.id, title: c.title || s.title, goal: c.goal || s.goal, minutes: c.minutes || s.minutes, tools: c.tools || s.tools || [], status: s.status || "upcoming" }; });
      var live = ctx.actionsLive(), nx = App.session.next;
      var ready1 = !!(live && nx && nx.ready && nx.kind === "teach" && (nx.n === 1 || (chunks.length && nx.chunk === chunks[0].id)));   // chunk 1 is written already
      var next = JSON.stringify(chunks.map(function (c) { return c.status; })) + live + ready1;
      if (next === sig) return; sig = next;
      var total = 0, done = 0;
      chunks.forEach(function (c) { total += c.minutes || 0; if (c.status === "done") done++; });
      card.textContent = "";
      card.appendChild(h("div", { class: "route-head" }, [
        h("div", {}, [h("div", { class: "route-eyebrow", text: "Your route" }), h("h3", { class: "route-h", text: plural(chunks.length, "chunk") + " · about " + total + " minutes" })]),
        done ? h("span", { class: "route-progress", text: done + " of " + chunks.length + " done" }) : null]));
      card.appendChild(routeList(chunks));
      if (live) {
        var start = h("button", { class: "btn primary lg-btn big", type: "button" }, [h("span", { text: "Start" }), icon("arrow", 13)]);
        start.addEventListener("click", function () { App.send({ text: "Looks good — start" }); });
        var adj = h("button", { class: "btn lg-btn big", type: "button", text: "Adjust" });
        adj.addEventListener("click", function () { Composer.prime("Make it shorter, skip a chunk, more maths…", "Adjusting the plan"); });
        card.appendChild(h("div", { class: "route-actions" }, [start, adj, h("span", { class: "route-note", text: (ready1 ? "Chunk 1 is ready. " : "") + "You can change course at any point by just saying so." })]));
      }
      finish(card);
    }
    paint();
    ctx.refresh(paint);
    return card;
  };

  // ---- map: a slim marker row; expands to a static snapshot of the map as it stood after this block
  var mmCtx = null;
  function textW(t, font) { if (!mmCtx) mmCtx = doc.createElement("canvas").getContext("2d"); mmCtx.font = font; return mmCtx.measureText(t).width; }
  function miniLayout(nodes, edges) {
    var by = {}, succ = {}, pred = {}, depth = {};
    nodes.forEach(function (n) { by[n.id] = n; succ[n.id] = []; pred[n.id] = []; depth[n.id] = 0; });
    edges.forEach(function (e) {
      if (CG_UNDIRECTED[e.kind] || !by[e.source] || !by[e.target]) return;
      var a = CG_REVERSED[e.kind] ? e.target : e.source, b = CG_REVERSED[e.kind] ? e.source : e.target;
      succ[a].push(b);
    });
    var state = {}, post = [];
    function dfs(u) { state[u] = 1; succ[u] = succ[u].filter(function (v) { if (state[v] === 1) return false; if (!state[v]) dfs(v); return true; }); state[u] = 2; post.push(u); }
    nodes.forEach(function (n) { if (!state[n.id]) dfs(n.id); });
    post.reverse().forEach(function (u) { succ[u].forEach(function (v) { pred[v].push(u); depth[v] = Math.max(depth[v], depth[u] + 1); }); });
    nodes.forEach(function (n) { if (!pred[n.id].length && succ[n.id].length) { var m = Infinity; succ[n.id].forEach(function (v) { m = Math.min(m, depth[v]); }); depth[n.id] = Math.max(0, m - 1); } });
    var cols = [];
    nodes.forEach(function (n) { (cols[depth[n.id]] = cols[depth[n.id]] || []).push(n); });
    cols = cols.filter(Boolean);
    var FONT = "600 12px " + (getComputedStyle(doc.body).getPropertyValue("--sans") || "sans-serif");
    var H = 25, GAPY = 9, GAPX = 38, x = 0, maxRows = 0;
    cols.forEach(function (c) { maxRows = Math.max(maxRows, c.length); });
    var totalH = maxRows * H + (maxRows - 1) * GAPY;
    function bary(n) { var p = pred[n.id].filter(function (id) { return by[id].y != null; }); if (!p.length) return n.row || 0; var t = 0; p.forEach(function (id) { t += by[id].y; }); return t / p.length; }
    cols.forEach(function (c, ci) {
      if (ci > 0) c.sort(function (a, b) { return bary(a) - bary(b); });
      var w = 0;
      c.forEach(function (n) { n.w = Math.round(textW(n.label, FONT)) + (n.status === "mastered" ? 36 : 24); w = Math.max(w, n.w); });
      var ch = c.length * H + (c.length - 1) * GAPY, y0 = (totalH - ch) / 2;
      c.forEach(function (n, ri) { n.h = H; n.x = x + (w - n.w) / 2; n.y = y0 + ri * (H + GAPY); n.col = ci; n.row = ri; });
      x += w + GAPX;
    });
    return { W: Math.max(1, x - GAPX), H: totalH, by: by };
  }
  function miniMap(snap) {
    var fresh = snap.nodes.filter(function (n) { return n.isNew; }).length, seed = fresh >= snap.nodes.length - 1;
    var nodes = snap.nodes.map(function (n) { return { id: n.id, label: n.label, kind: n.kind, status: n.status, isNew: n.isNew && !seed }; });
    var lay = miniLayout(nodes, snap.edges), P = 12;
    var W = lay.W + 2 * P, Hh = lay.H + 2 * P;
    var svg = sv("svg", { viewBox: "0 0 " + W + " " + Hh, class: "mm-svg", role: "img", "aria-label": "Snapshot of the knowledge map: " + nodes.map(function (n) { return n.label + " (" + n.status + ")"; }).join(", ") });
    svg.style.width = W + "px";
    var gE = sv("g", { class: "mm-edges" }, svg), gN = sv("g", { class: "mm-nodes" }, svg);
    snap.edges.forEach(function (e) {
      var a = lay.by[e.source], b = lay.by[e.target]; if (!a || !b) return;
      if (CG_REVERSED[e.kind]) { var t = a; a = b; b = t; }
      var d;
      if (a.col === b.col) { var xr = Math.max(a.x + a.w, b.x + b.w) + P, ya = a.y + a.h / 2 + P, yb = b.y + b.h / 2 + P; d = "M" + (a.x + a.w + P) + "," + ya + " C" + (xr + 18) + "," + ya + " " + (xr + 18) + "," + yb + " " + (b.x + b.w + P) + "," + yb; }
      else {
        if (a.col > b.col) { var tt = a; a = b; b = tt; }
        var x0 = a.x + a.w + P, y0 = a.y + a.h / 2 + P, x1 = b.x + P, y1 = b.y + b.h / 2 + P, k = Math.max(16, (x1 - x0) * 0.5);
        d = "M" + x0 + "," + y0 + " C" + (x0 + k) + "," + y0 + " " + (x1 - k) + "," + y1 + " " + x1 + "," + y1;
      }
      sv("path", { d: d, class: "mm-edge" + (CG_UNDIRECTED[e.kind] ? " undirected" : "") }, gE);
    });
    nodes.forEach(function (n) {
      var g = sv("g", { class: "mm-node " + n.status + (n.isNew ? " is-new" : ""), transform: "translate(" + (n.x + P) + "," + (n.y + P) + ")" }, gN);
      if (n.isNew) sv("rect", { class: "mm-ring", x: -4, y: -4, width: n.w + 8, height: n.h + 8, rx: (n.h + 8) / 2 }, g);
      sv("rect", { class: "mm-box", x: 0, y: 0, width: n.w, height: n.h, rx: n.h / 2 }, g);
      var tx = n.w / 2;
      if (n.status === "mastered") {
        sv("circle", { class: "mm-tick-bg", cx: 12.5, cy: n.h / 2, r: 6.5 }, g);
        sv("path", { class: "mm-tick", d: "M9.5 " + (n.h / 2) + " l2.2 2.2 4-4.4" }, g);
        tx = 12 + (n.w - 12) / 2 + 1;
      }
      var t = sv("text", { x: tx, y: n.h / 2 + 4, "text-anchor": "middle" }, g); t.textContent = n.label;
    });
    return svg;
  }
  function statusLegend(counts, cls) {
    return h("span", { class: "st-legend " + (cls || "") }, ["mastered", "learning", "upcoming"].map(function (k) {
      return h("span", { class: "st-key", "data-status": k }, [h("b", { text: String(counts[k] || 0) }), " " + k]);
    }));
  }
  function countStatus(nodes) { var c = { mastered: 0, learning: 0, upcoming: 0 }; nodes.forEach(function (n) { c[n.status] = (c[n.status] || 0) + 1; }); return c; }
  function scrollHint(scroller, hint) {
    function upd() {
      var over = scroller.scrollWidth > scroller.clientWidth + 2;
      scroller.classList.toggle("x-scroll", over);
      scroller.classList.toggle("x-start", scroller.scrollLeft > 4);
      scroller.classList.toggle("x-end", scroller.scrollLeft + scroller.clientWidth >= scroller.scrollWidth - 4);
      if (hint) hint.hidden = !over || scroller.scrollLeft + scroller.clientWidth >= scroller.scrollWidth - 4;
    }
    scroller.addEventListener("scroll", upd, { passive: true });
    window.addEventListener("resize", upd);
    requestAnimationFrame(upd);
    return upd;
  }
  Blocks.map = function (b, ctx) {
    var snap = ctx.mapSnapshot(b) || { nodes: [], edges: [] };
    var added = (b.added || []).length, mast = (b.mastered || []).length, stats = [];
    if (added) stats.push("+" + plural(added, "idea"));
    if (mast) stats.push(mast + " mastered");
    if (!stats.length) stats.push(plural(snap.nodes.length, "idea"));
    var ids = (b.mastered || []).concat(b.added || []);
    var sec = h("section", { class: "mapmark", "aria-label": "Knowledge map update" });
    var snapId = "snap-" + Math.random().toString(36).slice(2, 8);
    var toggle = h("button", { class: "mapmark-toggle", type: "button", "aria-expanded": "false", "aria-controls": snapId }, [h("span", { text: "Snapshot" }), icon("chev", 13)]);
    var open = h("button", { class: "mapmark-open", type: "button" }, [h("span", { text: "Open map" }), icon("arrow", 12)]);
    open.addEventListener("click", function () { Panel.open("map", { flash: ids, select: ids[0], from: open }); });
    sec.appendChild(h("div", { class: "mapmark-row" }, [
      h("span", { class: "marker-ic mapmark-ic" }, [icon("map", 15)]),
      h("span", { class: "mapmark-text" }, [
        h("span", { class: "mapmark-line" }, [h("b", { text: "Knowledge map" }), h("span", { class: "mapmark-stats", text: " · " + stats.join(" · ") })]),
        b.note ? h("span", { class: "mapmark-note", html: mdInline(b.note) }) : null]),
      toggle, open]));
    var box = h("div", { class: "mapmark-snap", id: snapId, hidden: true });
    var built = false;
    toggle.addEventListener("click", function () {
      var on = toggle.getAttribute("aria-expanded") !== "true";
      toggle.setAttribute("aria-expanded", on ? "true" : "false");
      box.hidden = !on;
      if (on && !built) {
        built = true;
        var hint = h("span", { class: "scroll-hint", "aria-hidden": "true" }, ["scroll ", icon("arrow", 11)]);
        var canvas = h("div", { class: "mapmark-canvas", tabindex: "0", role: "group", "aria-label": "Map snapshot, scrolls sideways when wide" }, [miniMap(snap)]);
        box.appendChild(h("div", { class: "mapmark-canvas-wrap" }, [canvas, hint]));
        box.appendChild(h("div", { class: "mapmark-foot" }, [h("span", { class: "mapmark-foot-lbl", text: "After this turn:" }), statusLegend(countStatus(snap.nodes)), snap.nodes.some(function (n) { return n.isNew; }) && snap.nodes.length > ids.length + 1 ? h("span", { class: "st-key halo", text: "halo = new here" }) : null]));
        scrollHint(canvas, hint);
      }
    });
    sec.appendChild(box);
    finish(sec);
    return sec;
  };

  // ---- recall: a slim marker row; opens the deck
  Blocks.recall = function (b) {
    var n = (b.cards || []).length;
    var row = h("button", { class: "marker", type: "button" }, [
      h("span", { class: "marker-ic" }, [icon("cards", 15)]),
      h("span", { class: "marker-text" }, [h("b", { text: plural(n, "flashcard") + " added" }), h("span", { text: " to your deck" })]),
      h("span", { class: "marker-go" }, [h("span", { text: "Practise" }), icon("arrow", 12)])]);
    row.addEventListener("click", function () { Panel.open("deck", { from: row }); });
    return row;
  };

  // ---- question: the interview stack (all question blocks of one turn, answered one at a time, sent together)
  function InterviewStack(qs, onChange) {
    var idx = 0, maxSeen = 0, answers = {}, other = {}, uid = "q" + Math.random().toString(36).slice(2, 7);
    qs.forEach(function (q) { if (q.mode === "tools" || q.mode === "multi") answers[q.id] = (q.options || []).filter(function (o) { return o.recommended; }).map(function (o) { return o.value; }); });
    var el = h("section", { class: "istack", "aria-label": "A few questions before we plan" });
    var dots = h("div", { class: "is-dots" }), counter = h("span", { class: "is-count" });
    var head = h("div", { class: "is-head" }, [h("span", { class: "is-eyebrow", text: "Before we plan" }), h("span", { class: "is-head-r" }, [counter, dots])]);
    var draftLine = h("div", { class: "is-draft", "aria-live": "polite" });
    var bodyWrap = h("div", { class: "is-body" });
    var back = h("button", { class: "btn lg-btn", type: "button", text: "Back" });
    var skip = h("button", { class: "btn lg-btn ghost", type: "button", text: "Skip" });
    var next = h("button", { class: "btn primary lg-btn", type: "button" });
    var foot = h("div", { class: "is-foot" }, [back, h("span", { class: "spacer" }), skip, next]);
    var card = h("div", { class: "is-card" }, [head, draftLine, bodyWrap, foot]);
    el.appendChild(card);

    function valid(q) {
      var v = answers[q.id];
      if (q.mode === "text") return !!q.optional || !!(v && String(v).trim());
      if (q.mode === "tools" || q.mode === "multi") return !!q.optional || (v && v.length > 0);
      if (v === "__other") return !!(other[q.id] && other[q.id].trim());
      return v != null;
    }
    function optLabel(q, v) { var o = (q.options || []).filter(function (x) { return x.value === v; })[0]; return o ? o.label : String(v); }
    function display(q) {
      var v = answers[q.id];
      if (v == null || v === "" || (Array.isArray(v) && !v.length)) return null;
      if (q.mode === "text") return "“" + String(v).trim() + "”";
      if (Array.isArray(v)) return v.map(function (x) { return optLabel(q, x); }).join(", ");
      if (v === "__other") return (other[q.id] || "").trim() || null;
      return optLabel(q, v);
    }
    function draft() {
      var d = { current: qs[idx] && qs[idx].id, rows: [] };
      qs.forEach(function (q, i) {
        var v = answers[q.id], val = display(q);
        if (q.mode === "tools" || q.mode === "multi") val = (v && v.length) ? (i <= maxSeen ? v.map(function (x) { return optLabel(q, x); }) : null) : null;
        d.rows.push({ id: q.id, label: titleCase(q.id), value: val, seen: i <= maxSeen, current: i === idx, mode: q.mode });
      });
      return d;
    }
    function paintDraft(d) {
      var bits = d.rows.filter(function (r) { return r.value && r.id !== "probe"; }).map(function (r) { return Array.isArray(r.value) ? plural(r.value.length, "tool") : r.value; });
      draftLine.textContent = "";
      if (!bits.length) { draftLine.hidden = true; return; }
      draftLine.hidden = false;
      draftLine.appendChild(h("span", { class: "is-draft-lbl", text: "Your profile so far" }));
      draftLine.appendChild(h("span", { class: "is-draft-val", text: bits.join(" · ") }));
    }
    function emit() { var d = draft(); paintDraft(d); if (onChange) onChange(d); }
    function paintHead() {
      counter.textContent = "Question " + (idx + 1) + " of " + qs.length;
      dots.textContent = "";
      qs.forEach(function (q, i) {
        var d = h("button", { class: "is-dot" + (i === idx ? " on" : i < idx || (i <= maxSeen && valid(q)) ? " done" : ""), type: "button", "aria-label": "Question " + (i + 1) + (i === idx ? " (current)" : ""), "aria-current": i === idx ? "step" : null, disabled: i > maxSeen });
        d.addEventListener("click", function () { if (i <= maxSeen) go(i); });
        dots.appendChild(d);
      });
    }
    function paintFoot() {
      var q = qs[idx], last = idx === qs.length - 1;
      back.disabled = idx === 0;
      skip.hidden = !q.optional;
      next.textContent = "";
      next.appendChild(h("span", { text: last ? "Send answers" : "Next" }));
      next.appendChild(icon("arrow", 13));
      next.classList.toggle("send", last);
      var ok = valid(q) && !isPending();
      next.disabled = !ok;
    }
    function render(focus) {
      var q = qs[idx];
      bodyWrap.textContent = "";
      var prompt = h("h3", { class: "is-prompt", id: uid + "-p" + idx, html: q.prompt_html || mdInline(q.prompt) });
      bodyWrap.appendChild(h("div", { class: "is-qhead" }, [prompt, q.optional ? h("span", { class: "badge", text: "optional" }) : null]));
      var field = (MODES[q.mode] || MODES.single)(q);
      bodyWrap.appendChild(field);
      finish(bodyWrap);
      paintHead(); paintFoot(); emit();
      if (focus) { var f = field.querySelector("input:checked, input, textarea, button"); if (f) f.focus({ preventScroll: true }); }
      if (!reduceMotion) { bodyWrap.classList.remove("in"); void bodyWrap.offsetWidth; bodyWrap.classList.add("in"); }
    }
    function changed() { paintHead(); paintFoot(); emit(); }
    var MODES = {
      single: function (q) {
        var grid = h("div", { class: "depth-cards is-options", role: "radiogroup", "aria-labelledby": uid + "-p" + idx });
        var opts = (q.options || []).slice();
        if (q.allow_other) opts.push({ value: "__other", label: "Something else…", hint: "Say it in your own words" });
        var otherBox = h("input", { class: "is-other", type: "text", placeholder: "What do you have in mind?", "aria-label": "Something else", value: other[q.id] || "" });
        otherBox.hidden = answers[q.id] !== "__other";
        otherBox.addEventListener("input", function () { other[q.id] = otherBox.value; changed(); });
        opts.forEach(function (o) {
          var inp = h("input", { type: "radio", name: uid + q.id, value: o.value });
          inp.checked = answers[q.id] === o.value;
          inp.addEventListener("change", function () { answers[q.id] = o.value; otherBox.hidden = o.value !== "__other"; if (o.value === "__other") otherBox.focus(); changed(); });
          grid.appendChild(h("label", { class: "depth-card is-opt" + (o.value === "__other" ? " is-opt-other" : "") }, [inp,
            h("span", { class: "dc-body" }, [h("span", { class: "dc-head" }, [h("span", { class: "dc-name", text: o.label })]), o.hint ? h("span", { class: "dc-blurb", text: o.hint }) : null])]));
        });
        return h("div", {}, [grid, otherBox]);
      },
      scale: function (q) {
        var n = (q.options || []).length;
        var row = h("div", { class: "is-scale", role: "radiogroup", "aria-labelledby": uid + "-p" + idx });
        row.style.setProperty("--n", n);
        (q.options || []).forEach(function (o, i) {
          var inp = h("input", { type: "radio", name: uid + q.id, value: o.value });
          inp.checked = answers[q.id] === o.value;
          inp.addEventListener("change", function () { answers[q.id] = o.value; changed(); });
          var bars = h("span", { class: "is-bars", "aria-hidden": "true" });
          for (var k = 0; k < n; k++) bars.appendChild(h("i", { class: k <= i ? "on" : "" }));
          row.appendChild(h("label", { class: "is-step" }, [inp, h("span", { class: "is-step-body" }, [bars, h("span", { class: "is-step-name", text: o.label }), o.hint ? h("span", { class: "is-step-hint", text: o.hint }) : null])]));
        });
        return row;
      },
      text: function (q) {
        var ta = h("textarea", { class: "is-text", rows: "3", placeholder: q.placeholder || "", "aria-labelledby": uid + "-p" + idx });
        ta.value = answers[q.id] || "";
        ta.addEventListener("input", function () { answers[q.id] = ta.value; changed(); });
        return ta;
      },
      tools: function (q) {
        var groups = q.groups || App.groups || [];
        var wrap = h("div", { class: "is-tools" });
        var count = h("span", { class: "is-tools-count", "aria-live": "polite" });
        function recount() { count.textContent = (answers[q.id] || []).length + " selected"; }
        wrap.appendChild(h("div", { class: "is-tools-key" }, [h("span", { class: "star" }, [icon("star", 11)]), h("span", { text: "Suggested for you and already ticked. Change anything; tap ⓘ to see what a tool does." }), h("span", { class: "spacer" }), count]));
        var byGroup = {};
        (q.options || []).forEach(function (o) { (byGroup[o.group || "other"] = byGroup[o.group || "other"] || []).push(o); });
        var order = groups.map(function (g) { return g.key; });
        Object.keys(byGroup).forEach(function (k) { if (order.indexOf(k) < 0) { order.push(k); groups = groups.concat([{ key: k, label: titleCase(k) }]); } });
        var openInfo = null;
        groups.forEach(function (g) {
          var list = byGroup[g.key]; if (!list) return;
          var chips = h("div", { class: "is-tchips" });
          var hintId = uid + "-h-" + g.key;
          var hintRow = h("div", { class: "is-thint", id: hintId, role: "note", hidden: true });
          list.forEach(function (o) {
            var inp = h("input", { type: "checkbox", value: o.value });
            inp.checked = (answers[q.id] || []).indexOf(o.value) >= 0;
            inp.addEventListener("change", function () {
              var cur = (answers[q.id] || []).filter(function (v) { return v !== o.value; });
              if (inp.checked) cur.push(o.value);
              answers[q.id] = cur; recount(); changed();
            });
            var face = h("span", { class: "tchip-face" }, [h("span", { class: "tchip-box", "aria-hidden": "true" }, [icon("check", 11)]), h("span", { class: "tchip-text", text: o.label })]);
            if (o.recommended) face.appendChild(h("span", { class: "star", "aria-hidden": "true" }, [icon("star", 10)]));
            var lab = h("label", { class: "tchip" + (o.recommended ? " rec" : "") }, [inp, face]);
            if (o.recommended) lab.appendChild(h("span", { class: "sr-only", text: " (suggested for you)" }));
            var info = null;
            if (o.hint) {
              // tap-to-toggle: the hint opens in a row under this group, so it works on touch and never covers the question
              info = h("button", { class: "tinfo", type: "button", "aria-expanded": "false", "aria-controls": hintId, "aria-label": "What is " + o.label + "?" , text: "i" });
              info.addEventListener("click", function () {
                var on = info.getAttribute("aria-expanded") !== "true";
                if (openInfo && openInfo !== info) { openInfo.setAttribute("aria-expanded", "false"); var r = $(openInfo.getAttribute("aria-controls")); if (r) r.hidden = true; }
                info.setAttribute("aria-expanded", on ? "true" : "false");
                openInfo = on ? info : null;
                hintRow.textContent = "";
                if (on) { hintRow.appendChild(h("b", { text: o.label + ". " })); hintRow.appendChild(doc.createTextNode(o.hint)); }
                hintRow.hidden = !on;
              });
            }
            chips.appendChild(h("span", { class: "tchip-wrap" }, [lab, info]));
          });
          wrap.appendChild(h("div", { class: "is-tgroup", role: "group", "aria-label": g.label }, [h("div", { class: "is-tgroup-lbl", text: g.label }), h("div", { class: "is-tgroup-main" }, [chips, hintRow])]));
        });
        recount();
        return wrap;
      }
    };
    MODES.multi = MODES.tools;
    function go(i) { idx = Math.max(0, Math.min(qs.length - 1, i)); maxSeen = Math.max(maxSeen, idx); render(true); if (!isVisible(card)) smoothScroll(topOf(card)); }
    function isVisible(e) { var r = e.getBoundingClientRect(); return r.top >= 50 && r.top < window.innerHeight * 0.5; }
    back.addEventListener("click", function () { go(idx - 1); });
    skip.addEventListener("click", function () { answers[qs[idx].id] = null; if (idx === qs.length - 1) send(); else go(idx + 1); });
    next.addEventListener("click", function () { if (next.disabled) return; if (idx === qs.length - 1) send(); else go(idx + 1); });
    el.addEventListener("keydown", function (e) {
      if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
      var t = e.target;
      if (t.tagName === "TEXTAREA" && !(e.metaKey || e.ctrlKey)) return;
      if (t.tagName === "BUTTON") return;
      e.preventDefault(); next.click();
    });
    function send() {
      if (isPending()) return;
      var out = {}, parts = [];
      qs.forEach(function (q) {
        var v = answers[q.id], d = display(q);
        if (v == null || v === "" || (Array.isArray(v) && !v.length)) return;
        out[q.id] = v === "__other" ? (other[q.id] || "").trim() : q.mode === "text" ? String(v).trim() : v;
        parts.push("**" + titleCase(q.id) + "** " + d);
      });
      App.send({ answers: out, text: parts.join(" · ") }, { focusPending: true });
    }
    App.refreshers.push(function () { if (el.isConnected) paintFoot(); });
    render(false);
    return el;
  }

  // =========================================================================== conversation
  var Convo = {
    log: null, tail: null, hero: null,
    reset: function () { this.log.textContent = ""; this.tail.textContent = ""; clearInterval(App.tickT); App.rendered = {}; App.refreshers = []; App.chunkHeads = {}; },
    ctxFor: function (s, i, timeline) {
      var msgs = s.messages, m = msgs[i];
      return {
        msg: m,
        answersFor: function (qid) {
          var ms = App.session.messages, at = ms.indexOf(m); if (at < 0) at = i;
          for (var k = at + 1; k < ms.length; k++) { var x = ms[k]; if (x.role === "learner" && x.answers && x.answers[qid] !== undefined) return x.answers[qid]; }
          return undefined;
        },
        askedAgain: function (qid) {                       // a later tutor turn re-asks this check (`again`)
          var ms = App.session.messages, at = ms.indexOf(m); if (at < 0) at = i;
          for (var k = at + 1; k < ms.length; k++) if (ms[k].role === "tutor" && (ms[k].blocks || []).some(function (x) { return x.type === "check" && x.again === qid; })) return true;
          return false;
        },
        actionsLive: function () { return actionsLive(m); },
        refresh: function (fn) { App.refreshers.push(fn); },
        mapSnapshot: function (b) { var j = (m.blocks || []).indexOf(b); return timeline[m.id + ":" + j]; }
      };
    },
    renderMessage: function (s, m, i, timeline) {
      if (m.role === "learner") return this.learner(s, m, i);
      var ctx = this.ctxFor(s, i, timeline);
      var turn = h("div", { class: "turn tutor", "data-id": m.id || "" });
      var qs = (m.blocks || []).filter(function (b) { return b.type === "question"; }), stackDone = false;
      (m.blocks || []).forEach(function (b) {
        if (b.type === "question") {
          if (stackDone) return; stackDone = true;
          var wrap = h("div", { class: "block block-question" });
          turn.appendChild(wrap);
          var paintStack = function () {
            var answered = ctx.answersFor(qs[0].id) !== undefined || qs.some(function (q) { return ctx.answersFor(q.id) !== undefined; });
            if (answered) { if (wrap.firstChild) { wrap.textContent = ""; App.draft = null; } wrap.hidden = true; return; }
            wrap.hidden = false;
            if (!wrap.firstChild) wrap.appendChild(InterviewStack(qs, function (d) { App.draft = d; Panel.draftChanged(); }));
          };
          paintStack();
          ctx.refresh(paintStack);
          return;
        }
        var fn = Blocks[b.type]; if (!fn) return;
        var node = fn(b, ctx);
        if (node) turn.appendChild(h("div", { class: "block block-" + b.type }, [node]));
      });
      if (m.chunk && !App.chunkHeads[m.chunk]) { App.chunkHeads[m.chunk] = true; this.chunkHead(s, turn, m.chunk); }
      return turn;
    },
    // the chunk's section header (title from session.plan, never parsed from the tutor's heading); it replaces the
    // tutor's own "### n · …" heading, so any feedback paragraph above it stays above it
    chunkHead: function (s, turn, cid) {
      var chunks = routeOf(s), c = null;
      chunks.forEach(function (x) { if (x.id === cid) c = x; });
      if (!c) return;
      var head = h("header", { class: "chunk-head", id: "chunk-" + cid }, [
        h("div", { class: "eyebrow chunk-eyebrow" }, [h("span", { text: "Chunk " + c.n + " of " + chunks.length }), h("span", { class: "dot", text: "·", "aria-hidden": "true" }), h("span", { class: "chunk-min", text: "~" + (c.minutes || "?") + " min" })]),
        h("h2", { class: "chunk-title", text: c.title })]);
      var hd = turn.querySelector(".md h3, .md h2");
      if (hd && /^\s*\d+\s*[·.:)\-—]/.test(hd.textContent)) hd.parentNode.replaceChild(head, hd);
      else turn.insertBefore(head, turn.firstChild);
    },
    learner: function (s, m, i) {
      var msgs = s.messages;
      if (i === 0 && (m.text || "").trim().toLowerCase() === String(s.topic || s.title || "").trim().toLowerCase()) {
        return h("div", { class: "turn learner sr-only", "data-id": m.id || "", text: "You asked to learn: " + m.text });
      }
      var bubble = h("div", { class: "bubble" });
      if (m.answers) {
        var qs = [], checks = [], fromTurn = -1;
        for (var k = i - 1; k >= 0 && !qs.length && !checks.length; k--) {
          (msgs[k].blocks || []).forEach(function (b) {
            if (b.type === "question" && m.answers[b.id] !== undefined) qs.push(b);
            if (b.type === "check" && m.answers[b.id] !== undefined) checks.push(b);
          });
          if (qs.length || checks.length) fromTurn = k;
        }
        if (checks.length && !qs.length) {
          // the check card shows the answer; keep it in the transcript for screen readers only
          return h("div", { class: "turn learner sr-only", "data-id": m.id || "", text: "You answered the quick check: " + (m.text || "") });
        }
        if (qs.length) {
          var update = fromTurn !== i - 1;
          bubble.classList.add("bubble-answers");
          bubble.appendChild(h("div", { class: "ba-title", text: update ? "Profile update" : "Your answers" }));
          var dl = h("dl", { class: "ba-list" });
          qs.forEach(function (q) {
            var v = m.answers[q.id]; if (v == null) return;
            var dd = h("dd");
            if (Array.isArray(v)) { var c = h("span", { class: "ba-chips" }); v.forEach(function (x) { var o = (q.options || []).filter(function (y) { return y.value === x; })[0]; c.appendChild(h("span", { class: "chip", text: o ? o.label : x })); }); dd.appendChild(c); }
            else { var o = (q.options || []).filter(function (y) { return y.value === v; })[0]; dd.textContent = o ? o.label : q.mode === "text" ? "“" + v + "”" : v; }
            dl.appendChild(h("dt", { text: titleCase(q.id) })); dl.appendChild(dd);
          });
          bubble.appendChild(dl);
          if (!update) {
            // what was asked stays one click away (and the Notes edit flow can point back at it)
            var all = [];
            (msgs[fromTurn].blocks || []).forEach(function (b) { if (b.type === "question") all.push(b); });
            var det = h("details", { class: "ba-qs" }, [h("summary", { text: plural(Object.keys(m.answers).length, "question") + " answered · see the questions" })]);
            var ol = h("ol");
            all.forEach(function (q) {
              var v = m.answers[q.id], ans;
              if (v == null) ans = "Skipped";
              else if (Array.isArray(v)) ans = v.map(function (x) { var o = (q.options || []).filter(function (y) { return y.value === x; })[0]; return o ? o.label : x; }).join(", ");
              else { var o2 = (q.options || []).filter(function (y) { return y.value === v; })[0]; ans = o2 ? o2.label : "“" + v + "”"; }
              ol.appendChild(h("li", {}, [h("span", { class: "ba-q", html: q.prompt_html || mdInline(q.prompt) }), h("span", { class: "ba-a", text: ans })]));
            });
            det.appendChild(ol);
            bubble.appendChild(det);
          }
        } else bubble.innerHTML = m.text_html || "<p>" + mdInline(m.text) + "</p>";
      } else bubble.innerHTML = m.text_html || "<p>" + mdInline(m.text) + "</p>";
      return h("div", { class: "turn learner", "data-id": m.id || "" }, [h("span", { class: "sr-only", text: "You said: " }), bubble]);
    },
    renderHero: function (s) {
      var p = s.profile, sig = JSON.stringify([s.title, s.topic, p, (s.plan && s.plan.chunks || []).length]);
      if (this.hero._sig === sig) return; this.hero._sig = sig;
      this.hero.textContent = "";
      this.hero.appendChild(h("div", { class: "eyebrow hero-eyebrow", text: "You are learning" }));
      this.hero.appendChild(h("h1", { class: "hero-title", text: s.title || s.topic }));
      if (p && (p.goal_label || p.level_label)) {
        var dl = h("dl", { class: "byline" });
        [["Goal", p.goal_label], ["Level", p.level_label], ["Time", p.time_label]].forEach(function (r) { if (r[1]) dl.appendChild(h("div", {}, [h("dt", { text: r[0] }), h("dd", { text: r[1] })])); });
        if (p.tools && p.tools.length) dl.appendChild(h("div", { class: "wide" }, [h("dt", { text: "Learning with" }), h("dd", { text: p.tools.map(toolLabel).join(", ") })]));
        this.hero.appendChild(dl);
      } else {
        this.hero.appendChild(h("p", { class: "hero-lead", text: "Your tutor asks a few questions first, so the lessons fit you." }));
      }
    },
    apply: function (s, first) {
      var self = this, timeline = mapTimeline(s.messages, s.map || { nodes: [], edges: [] });
      var added = [], firstNewTutor = null, newLearner = false, newMap = null;
      var seen = {};
      s.messages.forEach(function (m, i) {
        var key = m.id || "i" + i; seen[key] = 1;
        if (App.rendered[key]) return;
        var node = self.renderMessage(s, m, i, timeline);
        App.rendered[key] = node;
        self.log.appendChild(node); added.push(node);
        if (m.role === "tutor" && !firstNewTutor) firstNewTutor = node;
        if (m.role === "learner") newLearner = true;
        if (!first && m.role === "tutor") (m.blocks || []).forEach(function (b) { if (b.type === "map") newMap = b; });
        if (!first && !reduceMotion) node.classList.add("enter");
      });
      // a turn the server dropped (a stopped / replaced learner turn) leaves the transcript too
      Object.keys(App.rendered).forEach(function (k) { if (!seen[k]) { var n = App.rendered[k]; if (n && n.parentNode) n.parentNode.removeChild(n); delete App.rendered[k]; } });
      added.forEach(finish);
      App.refreshers.forEach(function (f) { try { f(); } catch (e) { if (window.console) console.error(e); } });
      this.renderTail(s);
      var mer = Promise.resolve();
      added.forEach(function (n) { if (n.querySelector("pre.mermaid")) mer = mer.then(function () { return UI.renderMermaid(n); }); });
      return { first: firstNewTutor, learner: newLearner, ready: mer, newMap: newMap };
    },
    // the status row (pending / error) is updated in place, so a poll never steals focus from it
    renderTail: function (s) {
      var t = this.tail, status = $("tail-status"), stubs = $("tail-stubs");
      if (!status) { status = h("div", { id: "tail-status" }); stubs = h("div", { id: "tail-stubs" }); t.appendChild(status); t.appendChild(stubs); }
      var row = $("pending-row");
      if (s.pending) {
        if (row) {
          row.querySelector(".pend-phase").textContent = s.pending.phase || "Thinking…";
          row._started = s.pending.started;
        } else {
          clearInterval(App.tickT);
          status.textContent = "";
          var el = h("span", { class: "pend-time" }), stop = h("button", { class: "btn pend-stop", type: "button" }, [icon("stop", 11), h("span", { text: "Stop" })]);
          stop.addEventListener("click", function () { App.stop(); });
          row = h("div", { class: "pending", id: "pending-row", role: "status", tabindex: "-1" }, [h("span", { class: "pend-spin", "aria-hidden": "true" }), h("span", { class: "pend-phase", text: s.pending.phase || "Thinking…" }), el, h("span", { class: "spacer" }), stop]);
          row._started = s.pending.started;
          status.appendChild(row);
          var tick = function () { if (!el.isConnected) { clearInterval(App.tickT); return; } var now = App.src.now(), sec = Math.max(0, Math.round(now - (row._started || now))); el.textContent = sec ? sec + " s" : ""; };
          tick(); App.tickT = setInterval(tick, 1000);
        }
      } else {
        clearInterval(App.tickT);
        status.textContent = "";
        if (s.error) {
          var retry = h("button", { class: "btn err-retry", type: "button" }, [icon("reset", 12), h("span", { text: "Retry" })]);
          retry.addEventListener("click", function () { App.retry(); });
          status.appendChild(h("div", { class: "err-row", role: "alert" }, [h("span", { class: "err-text" }, [h("b", { text: "Your tutor could not finish that turn. " }), h("span", { text: String(s.error.message || s.error) })]), h("span", { class: "spacer" }), retry]));
        }
      }
      var sig = JSON.stringify([routeOf(s).map(function (c) { return c.status; }), s.stage, s.pending && s.pending.phase, s.next || null]);
      if (stubs._sig !== sig) { stubs._sig = sig; stubs.textContent = ""; Stubs.render(s, stubs); }
    }
  };

  // ---- the chunks not written yet, as dashed stubs after the latest turn: how much is left, and what comes next
  var Stubs = {
    render: function (s, into) {
      if (!(s.stage === "teach" || s.stage === "done")) return;
      var chunks = routeOf(s).filter(function (c) { return c.status === "upcoming"; });
      if (!chunks.length) return;
      var list = h("ol", { class: "stubs", "aria-label": "Still to write" }), nx = App.readOnly ? null : s.next;   // a saved copy writes nothing ahead
      chunks.forEach(function (c, i) {
        var writing = i === 0 && s.pending && /chunk\s*\d/i.test(s.pending.phase || "") && String(s.pending.phase).indexOf(String(c.n)) >= 0;
        var ahead = nx && nx.chunk === c.id ? (nx.ready ? "ready" : nx.writing ? "writing" : null) : null;   // written in the background
        var state = writing ? "now" : ahead || (i === 0 ? "next" : "later");
        var label = { now: "Writing now", ready: "Ready", writing: "Writing ahead", next: "Up next", later: "Still to write" }[state];
        list.appendChild(h("li", { class: "stub" + (state === "ready" ? " is-ready" : ""), id: "stub-" + c.id }, [
          h("div", { class: "stub-eyebrow" }, [h("span", { text: "Chunk " + c.n }), h("span", { class: "dot", "aria-hidden": "true", text: "·" }), h("span", { class: "stub-state", "data-state": state }, [state === "ready" ? icon("check", 11) : null, label]), h("span", { class: "dot", "aria-hidden": "true", text: "·" }), h("span", { text: "~" + (c.minutes || "?") + " min" })]),
          h("div", { class: "stub-title", text: c.title }),
          c.goal ? h("div", { class: "stub-goal", html: mdInline(c.goal) }) : null]));
      });
      into.appendChild(list);
      finish(list);
    }
  };

  // =========================================================================== panel: docked at >= 1280px, a slide-over below
  var Panel = {
    tab: lsGet("lg:tab") || "map", sig: {}, auto: true, cg: null, mapNews: null, provObs: null,
    el: function () { return $("learning"); },
    docked: function () { return WIDE.matches && App.view === "convo" && App.dockPref; },
    visible: function () { return this.docked() || Drawer.stack.indexOf(this.el()) >= 0; },
    // keep the element in the right mode for the viewport (called on resize, open, view changes)
    sync: function () {
      var el = this.el(), dock = this.docked();
      doc.body.classList.toggle("dock-on", dock);
      el.classList.toggle("docked", dock);
      if (dock) {
        if (Drawer.stack.indexOf(el) >= 0) Drawer.close(el, true);
        el.hidden = false; el.removeAttribute("aria-modal"); el.setAttribute("role", "complementary");
      } else if (Drawer.stack.indexOf(el) < 0) { el.hidden = true; el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "true"); }
      var btn = $("open-learning");
      btn.setAttribute("aria-expanded", this.visible() ? "true" : "false");
      $("learning-hide").setAttribute("aria-label", dock ? "Hide the panel" : "Close (Esc)");
      $("learning-hide").title = dock ? "Hide the panel" : "Close (Esc)";
      if (this.visible()) this.render(this.tab, {});
      updateBadges();
    },
    open: function (tab, opts) {
      opts = opts || {};
      if (tab) { this.tab = tab; this.auto = false; }
      if (WIDE.matches && App.view === "convo") { if (!App.dockPref) { App.dockPref = true; lsSet("lg:dock", "1"); } this.sync(); }
      else Drawer.open(this.el(), opts.from || $("open-learning"));
      this.select(this.tab, opts);
    },
    hide: function () {
      if (this.docked()) { App.dockPref = false; lsSet("lg:dock", "0"); this.sync(); $("open-learning").focus(); }
      else Drawer.close(this.el());
    },
    toggle: function () { if (this.visible()) this.hide(); else this.open(null, { from: $("open-learning") }); },
    select: function (tab, opts) {
      if (this.tab !== tab) { var body = this.el().querySelector(".lp-body"); if (body) body.scrollTop = 0; }
      this.tab = tab; lsSet("lg:tab", tab);
      doc.querySelectorAll(".lp-tab").forEach(function (b) { var on = b.getAttribute("data-tab") === tab; b.setAttribute("aria-selected", on ? "true" : "false"); b.tabIndex = on ? 0 : -1; });
      doc.querySelectorAll(".lp-pane").forEach(function (p) { p.hidden = p.id !== "pane-" + tab; });
      this.render(tab, opts || {});
      updateBadges();
    },
    // during the interview the panel shows the profile filling in; once the route exists, the map
    autoTab: function (s) {
      if (!this.auto) return;
      var want = s.stage === "interview" ? "notes" : "map";
      if (this.tab !== want) { this.tab = want; if (this.visible()) this.select(want, {}); }
    },
    draftChanged: function () { if (this.visible() && this.tab === "notes") this.render("notes", {}); },
    refresh: function () { if (this.visible()) this.render(this.tab, {}); updateBadges(); },
    render: function (tab, opts) {
      var s = App.session; if (!s) return;
      var pane = $("pane-" + tab), sig;
      doc.querySelectorAll(".lp-pane").forEach(function (p) { p.hidden = p.id !== "pane-" + tab; });
      doc.querySelectorAll(".lp-tab").forEach(function (b) { var on = b.getAttribute("data-tab") === tab; b.setAttribute("aria-selected", on ? "true" : "false"); b.tabIndex = on ? 0 : -1; });
      if (tab === "map") sig = JSON.stringify((s.map.nodes || []).map(function (n) { return n.id + n.status; })) + (s.map.edges || []).length + "|" + JSON.stringify(this.mapNews) + "|" + routeOf(s).map(function (c) { return c.status; }).join();
      else if (tab === "deck") sig = (s.recall || []).map(function (c) { return c.id; }).join() + "|" + JSON.stringify(s.profile && s.profile.tools);
      else if (tab === "plan") sig = JSON.stringify(routeOf(s));
      else sig = JSON.stringify([s.profile, (s.glossary || []).length, s.profile ? null : App.draft, s.stage]);
      sig = s.id + "|" + sig;
      if (this.sig[tab] !== sig) { this.sig[tab] = sig; pane.textContent = ""; this["pane_" + tab](pane, s); }
      if (tab === "deck") App.deckSeen = (s.recall || []).length;
      if (tab === "map") {
        App.mapSeen = mapSig(s);
        if (opts.flash && opts.flash.length) flashNodes(pane, opts.flash);
        if (opts.select && this.cg && this.cg.select) { var self = this; setTimeout(function () { self.cg.select(opts.select); self.showOnMap([opts.select]); }, 60); }
      }
    },
    showOnMap: function (ids) { var v = this.mapView; if (v && v.cg === this.cg && v.svg.isConnected) { v.focus = ids; keepLegible(v, ids); } },
    pane_map: function (pane, s) {
      var nodes = (s.map && s.map.nodes) || [];
      if (this.cg && this.cg.destroy) this.cg.destroy();         // the old map's document / window listeners and timers go with its pane
      this.cg = null; this.mapView = null;
      if (!nodes.length) { pane.appendChild(emptyState("map", "Your knowledge map starts once the route is planned.", "It grows as you learn: every idea on your route, how they connect, and what you have mastered.")); return; }
      var c = countStatus(nodes);
      pane.appendChild(h("div", { class: "lp-intro" }, [
        h("h3", { class: "lp-h", text: plural(nodes.length, "idea") + " on your route" }),
        h("div", { class: "lp-meter", "aria-hidden": "true" }, ["mastered", "learning", "upcoming"].map(function (k) { var i = h("i", { class: k }); i.style.flexGrow = c[k] || 0; return i; })),
        statusLegend(c, "lp-legend")]));
      if (this.mapNews) {
        var news = this.mapNews, self = this;
        var dismiss = h("button", { class: "lp-banner-x", type: "button", "aria-label": "Dismiss" }, [icon("cross", 12)]);
        dismiss.addEventListener("click", function () { self.mapNews = null; self.sig.map = ""; self.render("map", {}); });
        var show = h("button", { class: "lp-banner-show", type: "button", text: "Show me" });
        show.addEventListener("click", function () { flashNodes(pane, news.ids); if (self.cg && news.ids[0]) { self.cg.select(news.ids[0]); self.showOnMap(news.ids); } });
        pane.appendChild(h("div", { class: "lp-banner", role: "status" }, [h("span", { class: "lp-banner-dot", "aria-hidden": "true" }), h("span", { class: "lp-banner-text" }, [h("b", { text: "Map updated" }), " · " + news.text]), show, dismiss]));
      }
      var box = h("div", { class: "cgraph lp-cgraph" });
      var tools = h("div", { class: "cgraph-tools" }, [
        h("button", { class: "btn", type: "button", "data-cg": "fit", "aria-label": "Fit the whole map in view", text: "fit" }),
        h("button", { class: "btn", type: "button", "data-cg": "zoom-in", "aria-label": "Zoom in", text: "+" }),
        h("button", { class: "btn", type: "button", "data-cg": "zoom-out", "aria-label": "Zoom out", text: "−" }),
        h("button", { class: "btn", type: "button", "data-cg": "labels", "aria-pressed": "false", "aria-label": "Show every relation label (they show on hover or selection)", text: "labels" })]);
      box.appendChild(h("div", { class: "cgraph-toolbar" }, [h("span", { class: "cgraph-hint lg-cg-hint", text: "Click an idea to read it · drag to pan" }), tools]));
      var svg = sv("svg", { class: "cgraph-svg", role: "application", "aria-label": "Interactive knowledge map: " + nodes.length + " ideas. Tab to an idea, Enter to read it." });
      var hint = h("span", { class: "scroll-hint", "aria-hidden": "true", hidden: true }, ["scroll ", icon("arrow", 11)]);
      var scroller = h("div", { class: "cg-scroll" }, [svg]);
      var side = h("aside", { class: "cgraph-panel", "aria-live": "polite" });
      side.appendChild(h("div", { class: "cgp-kind", text: "Every idea, by status" }));
      [["learning", "Learning now"], ["upcoming", "Coming up"], ["mastered", "Mastered"]].forEach(function (st) {
        var list = nodes.filter(function (n) { return n.status === st[0]; }); if (!list.length) return;
        var ul = h("ul", { class: "lp-index" });
        list.forEach(function (n) { ul.appendChild(h("li", { "data-status": st[0] }, [h("a", { href: "#", "data-cg-node": n.id, text: n.label })])); });
        side.appendChild(h("h4", {}, [st[1] + " ", h("span", { class: "lp-index-n", text: String(list.length) })]));
        side.appendChild(ul);
      });
      box.appendChild(h("div", { class: "cgraph-body" }, [h("div", { class: "cg-stage" }, [scroller, hint]), side]));
      var data = { nodes: nodes.map(function (n) { return { id: n.id, label: n.label, kind: n.kind, status: n.status, summary: n.summary_html || "<p>" + mdInline(n.summary) + "</p>" }; }),
                   edges: ((s.map && s.map.edges) || []).map(function (e) { return { id: e.id, source: e.source, target: e.target, kind: e.kind, relation: e.relation, summary: e.summary_html || "<p>" + mdInline(e.summary) + "</p>" }; }) };
      var script = doc.createElement("script"); script.type = "application/json"; script.className = "cgraph-data"; script.textContent = JSON.stringify(data);
      box.appendChild(script);
      pane.appendChild(box);
      var kinds = {}; nodes.forEach(function (n) { kinds[n.kind] = 1; });
      var kl = h("p", { class: "lp-kinds" }, [h("span", { class: "lp-kinds-lbl", text: "Stripe = kind:" })]);
      Object.keys(kinds).forEach(function (k) { kl.appendChild(h("span", { class: "cg-key", "data-kind": k, text: k })); });
      pane.appendChild(kl);
      try {
        if (UI.ConceptGraph) {
          this.cg = UI.ConceptGraph(box, { minScale: MAP_MIN, maxH: MAP_MAX_H });   // laid out to fit the pane's width at legible size
          svg.classList.add("labels-off");
          var view = this.mapView = { box: box, svg: svg, scroller: scroller, hint: hint, cg: this.cg, focus: mapFocus(s) };
          if (this.cg) this.cg.refit = function () { keepLegible(view, view.focus); };
          keepLegible(view, view.focus);
          watchDetail(box, s);
        }
      } catch (e) { if (window.console) console.error("map:", e); }
    },
    pane_plan: function (pane, s) {
      var chunks = routeOf(s);
      if (!chunks.length) { pane.appendChild(emptyState("plan", "No route yet.", "After the interview your tutor proposes a route: a few numbered chunks with a goal and a time for each.")); return; }
      var total = 0, left = 0, done = 0;
      chunks.forEach(function (c) { total += c.minutes || 0; if (c.status === "done") done++; else left += c.minutes || 0; });
      pane.appendChild(h("div", { class: "lp-intro" }, [h("h3", { class: "lp-h", text: done + " of " + plural(chunks.length, "chunk") + " done" }),
        h("p", { class: "lp-sub plain", text: done === chunks.length ? "All done, about " + total + " minutes in all." : "About " + left + " of " + total + " minutes to go. Ask to reorder, shorten or go deeper at any time." })]));
      var list = routeList(chunks);
      list.classList.add("route-panel");
      list.querySelectorAll(".route-item").forEach(function (li, i) {
        var c = chunks[i], target = c.status === "upcoming" ? "stub-" + c.id : "chunk-" + c.id;
        var a = h("button", { class: "route-jump", type: "button" }, [h("span", { text: c.status === "current" ? "Read it" : c.status === "done" ? "Revisit" : "Preview in the page" }), icon("arrow", 11)]);
        a.addEventListener("click", function () { jumpToId(target); });
        li.querySelector(".route-main").appendChild(a);
      });
      pane.appendChild(list);
      finish(pane);
    },
    pane_deck: function (pane, s) {
      var cards = s.recall || [];
      if (!cards.length) {
        if (s.profile && (s.profile.tools || []).indexOf("recall") < 0) {     // they did not pick flashcards: say so, and how to turn them on
          var off = emptyState("cards", "Flashcards are off.", "You did not pick " + toolLabel("recall") + " as a learning tool, so your tutor is not adding cards. To turn them on, open Notes, switch on " + toolLabel("recall") + " under Learning tools and press Tell my tutor.");
          var go = h("button", { class: "btn lg-btn lp-empty-go", type: "button" }, [h("span", { text: "Open Notes" }), icon("arrow", 12)]);
          go.addEventListener("click", function () { Panel.auto = false; Panel.select("notes", {}); var t = $("tab-notes"); if (t) t.focus(); });
          off.appendChild(go); pane.appendChild(off); return;
        }
        pane.appendChild(emptyState("cards", "Your deck is empty.", "Your tutor adds a few flashcards after each chunk. Practise them here, one at a time, then export to Anki.")); return;
      }
      pane.appendChild(h("div", { class: "lp-intro" }, [h("h3", { class: "lp-h", text: plural(cards.length, "card") + " so far" }),
        h("p", { class: "lp-sub plain", text: "Say the answer before you reveal it. Cards you miss come back sooner." })]));
      var ex = deckExports(cards, s.title || "Learner");
      var box = h("div", { class: "recall", id: "lg-deck", "data-cards": cards.length });
      box.innerHTML = '<div class="recall-bar"><div class="recall-meter" role="img" aria-label="How much of this deck you have got right often enough to stop drilling"><span class="recall-fill"></span></div>'
        + '<div class="recall-counts">' + cards.length + ' cards</div>'
        + '<div class="recall-export"><span>Export</span><a class="btn" href="' + ex.anki + '" download="' + ex.slug + '-anki.txt" title="A tab-separated file for Anki (File → Import)">Anki</a><a class="btn" href="' + ex.csv + '" download="' + ex.slug + '.csv" title="One row per card">CSV</a></div>'
        + '<div class="recall-tools"><button class="btn" type="button" data-recall="browse" aria-pressed="true">Browse deck</button><button class="btn" type="button" data-recall="reset">Reset</button></div></div>'
        + '<div class="recall-stage" tabindex="-1" hidden></div><ol class="recall-list"></ol>';
      var ol = box.querySelector(".recall-list");
      cards.forEach(function (c) {
        ol.appendChild(h("li", { class: "recall-card", id: "rc-" + c.id, "data-kind": c.kind }, [
          h("div", { class: "rc-head" }, [h("span", { class: "rc-kind", text: titleCase(c.kind) })]),
          h("div", { class: "rc-prompt", html: c.prompt_html || "<p>" + mdInline(c.prompt) + "</p>" }),
          h("details", { class: "reveal" }, [h("summary", { text: "Show answer" }), h("div", { class: "reveal-body", html: c.answer_html || "<p>" + mdInline(c.answer) + "</p>" })])]));
      });
      pane.appendChild(box);
      finish(box);
      try { if (UI.RecallDeck) UI.RecallDeck(box, { key: "learner-general:deck:" + s.id }); }      // Leitner progress, one record per session
      catch (e) { if (window.console) console.error("deck:", e); }
    },
    pane_notes: function (pane, s) {
      pane.appendChild(s.profile ? profileEditor(s) : profileDraft(s));
      var g = s.glossary || [];
      var sec = h("section", { class: "lp-section glossary" }, [h("h3", { class: "lp-h2", text: "Glossary" })]);
      if (!g.length) sec.appendChild(h("p", { class: "lp-empty-line", text: "Terms show up here as the tutor introduces them." }));
      else {
        var dl = h("dl");
        g.forEach(function (x) { dl.appendChild(h("dt", { text: x.term })); dl.appendChild(h("dd", { html: x.definition_html || mdInline(x.definition) })); });
        sec.appendChild(dl);
      }
      pane.appendChild(sec);
      finish(pane);
    }
  };
  function mapSig(s) { return ((s.map && s.map.nodes) || []).map(function (n) { return n.id + n.status; }).join(); }
  function emptyState(ic, title, text) { return h("div", { class: "lp-empty" }, [h("span", { class: "lp-empty-ic" }, [icon(ic, 22)]), h("p", { class: "lp-empty-t", text: title }), h("p", { class: "lp-empty-s", text: text })]); }
  // fit-to-pane never shrinks node text below ~12px. ConceptGraph lays the map out to fit the pane's width at that size
  // (cut top->bottom when it must), so the pane grows taller (the panel scrolls) rather than wider; a map still wider than
  // the pane scrolls sideways (with a hint), opening scrolled so no node is cut at an edge, and a map taller than MAP_MAX_H is
  // shown at that size around its focus (drag to pan, "fit" for the whole map). Either way the view opens on the focus —
  // what is being learnt now, else the map's first layer — never on empty canvas.
  var MAP_MIN = 0.96, MAP_MAX_H = 1600;
  function keepLegible(v, ids) {
    var svg = v.svg, g = svg.querySelector(".cg-nodes");
    if (!g) return;
    svg.style.width = svg.style.height = svg.style.flex = "";   // measure the pane's own size, not the last one we set
    var cw = v.scroller.clientWidth || svg.clientWidth, ch = svg.clientHeight;
    if (!cw) return;
    var bb = v.cg && v.cg.extent ? v.cg.extent() : g.getBBox(), MIN = MAP_MIN, PAD = 52;              // ConceptGraph's fit pads 26 user units a side
    var needW = Math.ceil(MIN * (bb.width + PAD)), needH = Math.ceil(MIN * (bb.height + PAD));   // a few px over the pane: fit() shrinks a hair instead of a 2px scroll
    var w = needW > cw * 1.04 ? needW : cw, hgt = Math.max(300, Math.min(MAP_MAX_H, needH)), tall = needH > MAP_MAX_H;
    if (w !== cw || hgt !== ch) { svg.style.width = w + "px"; svg.style.height = hgt + "px"; svg.style.flex = "none"; }
    var focusIds = ids && ids.length ? ids : v.cg && v.cg.firstLayer ? v.cg.firstLayer() : [];
    if (v.cg && v.cg.focus && tall) v.cg.focus(focusIds, Math.min(MIN, w / (bb.width + PAD)));
    else if (v.cg && v.cg.fit) v.cg.fit();
    var sr = v.scroller.getBoundingClientRect(), x0 = Infinity, x1 = -Infinity;
    focusIds.forEach(function (id) {
      var n = svg.querySelector('.cg-node[data-id="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]'); if (!n) return;
      var r = n.getBoundingClientRect(); x0 = Math.min(x0, r.left); x1 = Math.max(x1, r.right);
    });
    var sc = v.scroller, maxS = sc.scrollWidth - sc.clientWidth, want = sc.scrollLeft;
    if (x0 < x1) want = Math.max(0, Math.min(maxS, (x0 + x1) / 2 - sr.left + sc.scrollLeft - sc.clientWidth / 2));
    if (maxS > 1) {                                             // open on whole nodes: no idea cut in half at either edge
      var spans = Array.prototype.map.call(svg.querySelectorAll(".cg-node"), function (n) {
        var r = n.getBoundingClientRect(); return [r.left - sr.left + sc.scrollLeft, r.right - sr.left + sc.scrollLeft];
      });
      var cands = [want, 0, maxS], best = want, bestScore = Infinity;
      spans.forEach(function (p) { cands.push(p[0] - 8, p[1] + 8 - sc.clientWidth); });
      cands.forEach(function (c) {
        c = Math.max(0, Math.min(maxS, c));
        var cut = 0; spans.forEach(function (p) { if ((p[0] < c - 1 && p[1] > c + 1) || (p[0] < c + sc.clientWidth - 1 && p[1] > c + sc.clientWidth + 1)) cut++; });
        var score = cut * 1e5 + Math.abs(c - want);
        if (score < bestScore) { bestScore = score; best = c; }
      });
      want = best;
    }
    sc.scrollLeft = want;
    if (!v.hintUpd) v.hintUpd = scrollHint(v.scroller, v.hint); else v.hintUpd();
  }
  // what the learner is learning now: the ideas the current chunk added that are not mastered yet
  function mapFocus(s) {
    var cur = routeOf(s).filter(function (c) { return c.status === "current"; })[0]; if (!cur) return [];
    var prov = provenance(s);
    return ((s.map && s.map.nodes) || []).filter(function (n) { return n.status === "learning" && prov[n.id] && prov[n.id].added === cur.id; }).map(function (n) { return n.id; });
  }
  // a node's detail gets a status line with where it came from: "✓ Mastered · passed the check in chunk 1"
  function watchDetail(box, s) {
    var panel = box.querySelector(".cgraph-panel"); if (!panel || !window.MutationObserver) return;
    var prov = provenance(s), chunks = chunkIndex(s), byId = {};
    (s.map.nodes || []).forEach(function (n) { byId[n.id] = n; });
    if (Panel.provObs) Panel.provObs.disconnect();
    var obs = new MutationObserver(function () {
      if (!panel.querySelector(".cgp-title") || panel.querySelector(".lg-prov")) return;
      var sel = box.querySelector(".cg-node.selected"); if (!sel) return;
      var id = sel.getAttribute("data-id"), n = byId[id], p = prov[id] || {}; if (!n) return;
      var line = h("div", { class: "lg-prov", "data-status": n.status });
      function jump(cid, text) {
        var c = chunks[cid]; if (!c) return null;
        var b = h("button", { class: "lg-prov-link", type: "button" }, [h("span", { text: text + " chunk " + c.n }), icon("arrow", 11)]);
        b.addEventListener("click", function () { jumpToId((c.status === "upcoming" ? "stub-" : "chunk-") + cid); });
        return b;
      }
      if (n.status === "mastered") {
        line.appendChild(h("b", {}, [icon("check", 12), " Mastered"]));
        var m = p.mastered || {};
        if (m.via) { line.appendChild(doc.createTextNode(" · ")); line.appendChild(jump(m.via, "passed the check in") || doc.createTextNode("passed a check")); }
        else if (m.prior || !m.chunk) line.appendChild(doc.createTextNode(" · you knew this already"));
        else { line.appendChild(doc.createTextNode(" · ")); line.appendChild(jump(m.chunk, "in") || doc.createTextNode("")); }
      } else if (n.status === "learning") {
        line.appendChild(h("b", { text: "Learning" }));
        if (p.added) { line.appendChild(doc.createTextNode(" · ")); line.appendChild(jump(p.added, "introduced in") || doc.createTextNode("")); }
        else line.appendChild(doc.createTextNode(" · on your route"));
      } else {
        line.appendChild(h("b", { text: "Coming up" }));
        line.appendChild(doc.createTextNode(" · on your route, not taught yet"));
      }
      var kind = panel.querySelector(".cgp-kind");
      if (kind && kind.nextSibling) panel.insertBefore(line, kind.nextSibling); else panel.insertBefore(line, panel.firstChild);
    });
    obs.observe(panel, { childList: true });
    Panel.provObs = obs;
  }
  function flashNodes(pane, ids) {
    setTimeout(function () {
      (ids || []).forEach(function (id) {
        var g = pane.querySelector('.cg-node[data-id="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]');
        if (!g) return; g.classList.remove("flash"); void g.getBBox(); g.classList.add("flash");
        setTimeout(function () { g.classList.remove("flash"); }, 2600);
      });
    }, 120);
  }
  function jumpToId(id) {
    var t = $(id);
    if (!Panel.docked()) Drawer.closeAll(true);
    if (!t) { toast("That part has not been written yet."); return; }
    setTimeout(function () {
      smoothScroll(topOf(t));
      t.classList.remove("hl"); void t.offsetWidth; t.classList.add("hl");
      if (!t.hasAttribute("tabindex")) t.setAttribute("tabindex", "-1");
      t.focus({ preventScroll: true });
    }, 60);
  }
  var deckUrls = {};
  function deckExports(cards, title, slot) {
    slot = slot || "pane";
    (deckUrls[slot] || []).forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} }); deckUrls[slot] = [];
    var slug = String(title).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || (App.session && App.session.id) || "deck";   // a title with no ASCII letters: the id
    // The file says #html:true, so a field is HTML: the server's rendered (escaped) HTML with the maths turned from KaTeX
    // spans into MathJax delimiters, as Learner Research's recall.py does; never the raw Markdown, where `a < b` or a tag
    // the model wrote would be read as markup by Anki.
    function anki(html, md) {
      var t = html ? String(html).replace(/<(span|div) class="katex-src" data-display="([01])">([\s\S]*?)<\/\1>/g, function (_, tg, d, src) { return d === "1" ? "\\[" + src + "\\]" : "\\(" + src + "\\)"; })
                   : esc(md).replace(/\n/g, "<br>");
      return t.replace(/\s*\n\s*/g, " ").replace(/\t/g, " ").trim();
    }
    var deck = String(title || "").replace(/\s+/g, " ").trim() || "Deck";
    var a = "#separator:tab\n#html:true\n#guid column:1\n#tags column:4\n#deck:Learner General::" + deck + "\n#notetype:Basic\n"
      + cards.map(function (c) { return ["lg-" + slug + "::" + c.id, anki(c.prompt_html, c.prompt), anki(c.answer_html, c.answer), "learner-general " + (c.kind || "")].join("\t"); }).join("\n") + "\n";
    function q(v) { return '"' + String(v || "").replace(/"/g, '""') + '"'; }
    var csv = "prompt,answer,kind\n" + cards.map(function (c) { return [q(c.prompt || stripTags(c.prompt_html)), q(c.answer || stripTags(c.answer_html)), q(c.kind)].join(","); }).join("\n") + "\n";
    var u1 = URL.createObjectURL(new Blob([a], { type: "text/plain" })), u2 = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    deckUrls[slot] = [u1, u2];
    return { anki: u1, csv: u2, slug: slug };
  }
  function interviewQuestions(s) {
    var by = {}; (s.messages || []).forEach(function (m) { (m.blocks || []).forEach(function (b) { if (b.type === "question") by[b.id] = b; }); }); return by;
  }
  // during the interview: the profile drafting itself as the cards are answered
  function profileDraft(s) {
    var sec = h("section", { class: "lp-section profile" }, [h("h3", { class: "lp-h2" }, [h("span", { text: "About you" }), App.draft ? h("span", { class: "badge accent-badge", text: "Drafting" }) : null])]);
    var d = App.draft;
    if (!d) { sec.appendChild(h("p", { class: "lp-empty-line", text: "Filled in from your interview answers. You can change it here at any time." })); return sec; }
    sec.appendChild(h("p", { class: "lp-sub plain draft-lead", text: "Your tutor plans the route from this. It fills in as you answer." }));
    var dl = h("dl", { class: "pf-draft" });
    d.rows.forEach(function (r) {
      var dd = h("dd", { class: r.value ? "" : "empty" });
      if (Array.isArray(r.value)) { var c = h("span", { class: "pf-chips" }); r.value.forEach(function (x) { c.appendChild(h("span", { class: "chip accent", text: x })); }); dd.appendChild(c); }
      else dd.textContent = r.value || (r.current ? "Answering now…" : r.seen ? "Skipped" : "—");
      dl.appendChild(h("div", { class: "pf-drow" + (r.current ? " current" : "") + (r.value ? " filled" : "") }, [h("dt", { text: r.id === "probe" ? "In your words" : r.label }), dd]));
    });
    sec.appendChild(dl);
    return sec;
  }
  // after the interview: the profile from the server, editable. A change is sent as a learner turn that re-answers the
  // interview questions ({answers:{goal, level, time, tools}, text}), the one documented way to tell the tutor; the
  // pane then shows whatever session.profile the server returns.
  function profileEditor(s) {
    var p = s.profile, sec = h("section", { class: "lp-section profile" }, [h("h3", { class: "lp-h2", text: "About you" })]);
    var qs = interviewQuestions(s), draft = clone(p), save = h("button", { class: "btn primary lg-btn", type: "button", text: "Tell my tutor", disabled: true });
    var keys = ["goal", "level", "time", "tools"];
    function dirty() { save.disabled = isPending() || keys.every(function (k) { return JSON.stringify(draft[k]) === JSON.stringify(p[k]); }); }
    function selectRow(key, label) {
      var q = qs[key], dd, id = "pf-" + key;
      if (q && q.options && q.options.length) {
        dd = h("select", { class: "pf-select", id: id });
        q.options.forEach(function (o) { var op = h("option", { value: o.value, text: o.label }); if (o.value === p[key]) op.selected = true; dd.appendChild(op); });
        if (p[key] && !q.options.some(function (o) { return o.value === p[key]; })) dd.insertBefore(h("option", { value: p[key], text: p[key + "_label"] || p[key], selected: true }), dd.firstChild);
        dd.addEventListener("change", function () { draft[key] = dd.value; draft[key + "_label"] = dd.options[dd.selectedIndex].text; dirty(); });
        return h("div", { class: "pf-row" }, [h("label", { class: "pf-lbl", for: id, text: label }), dd]);
      }
      return h("div", { class: "pf-row" }, [h("span", { class: "pf-lbl", text: label }), h("span", { text: p[key + "_label"] || p[key] || "—" })]);
    }
    if (p.goal !== undefined) sec.appendChild(selectRow("goal", "Goal"));
    if (p.level !== undefined) sec.appendChild(selectRow("level", "Level"));
    if (p.time !== undefined) sec.appendChild(selectRow("time", "Time"));
    var cat = (qs.tools && qs.tools.options) || App.src.catalog || [];
    if (cat.length) {
      var chips = h("div", { class: "pf-tools", role: "group", "aria-label": "Learning tools" });
      cat.forEach(function (o) {
        var on = (draft.tools || []).indexOf(o.value) >= 0;
        var b = h("button", { class: "pf-tool", type: "button", "aria-pressed": on ? "true" : "false", title: o.hint || "", text: o.label });
        b.addEventListener("click", function () {
          var cur = (draft.tools || []).filter(function (v) { return v !== o.value; });
          if (b.getAttribute("aria-pressed") !== "true") cur.push(o.value);
          draft.tools = cur; b.setAttribute("aria-pressed", cur.indexOf(o.value) >= 0 ? "true" : "false"); dirty();
        });
        chips.appendChild(b);
      });
      sec.appendChild(h("div", { class: "pf-row pf-row-tools" }, [h("span", { class: "pf-lbl", text: "Learning tools" }), chips]));
    }
    if (p.notes) sec.appendChild(h("blockquote", { class: "pf-note" }, [h("span", { class: "pf-note-lbl", text: "Your tutor's note" }), h("span", { text: p.notes })]));
    save.addEventListener("click", function () {
      var answers = {}, parts = [];
      keys.forEach(function (k) {
        if (JSON.stringify(draft[k]) === JSON.stringify(p[k]) || draft[k] === undefined) return;
        answers[k] = draft[k];
        if (k === "tools") {
          var add = (draft.tools || []).filter(function (t) { return (p.tools || []).indexOf(t) < 0; }).map(toolLabel), drop = (p.tools || []).filter(function (t) { return (draft.tools || []).indexOf(t) < 0; }).map(toolLabel);
          parts.push("**Tools** " + [add.length ? "add " + add.join(", ") : "", drop.length ? "drop " + drop.join(", ") : ""].filter(Boolean).join("; "));
        } else parts.push("**" + titleCase(k) + "** " + (draft[k + "_label"] || draft[k]));
      });
      if (!Object.keys(answers).length) return;
      save.disabled = true;
      App.send({ answers: answers, text: "Please update my profile: " + parts.join(" · ") });
      if (!Panel.docked()) Drawer.closeAll();
    });
    sec.appendChild(h("div", { class: "pf-actions" }, [save, h("span", { class: "pf-hint", text: "Sent to your tutor as a message; it applies from the next turn." })]));
    return sec;
  }

  // =========================================================================== rail: the route at >= 1280px
  var Rail = {
    render: function (s) {
      var steps = $("rail-steps"), left = $("rail-left");
      steps.textContent = ""; left.textContent = "";
      if (!s) return;
      $("rail-topic").textContent = s.title || s.topic;
      var chunks = routeOf(s), st = s.stage;
      function step(label, status, meta, onClick, extra) {
        var inner = [h("span", { class: "rs-tick" + (extra ? "" : " dotted"), "aria-hidden": "true" }, [status === "done" ? icon("check", 11) : extra ? h("span", { text: extra }) : null]), h("span", { class: "rs-label", text: label }), meta ? h("span", { class: "rs-min", text: meta }) : null];
        var el = onClick ? h("button", { class: "rs-item", type: "button", "data-status": status, "aria-current": status === "current" ? "step" : null }, inner) : h("span", { class: "rs-item", "data-status": status, "aria-current": status === "current" ? "step" : null }, inner);
        if (onClick) el.addEventListener("click", onClick);
        el.appendChild(h("span", { class: "sr-only", text: status === "done" ? " (done)" : status === "current" ? " (you are here)" : " (coming up)" }));
        return h("li", {}, [el]);
      }
      steps.appendChild(step("Getting to know you", st === "interview" ? "current" : "done", null, function () { var q = Convo.log.querySelector(".block-question:not([hidden]), .bubble-answers"); if (q) smoothScroll(topOf(q)); else jumpTo(0); }));
      steps.appendChild(step("Your route", st === "interview" ? "upcoming" : st === "plan" ? "current" : "done", chunks.length ? sumMin(chunks) + "′" : null, function () { var r = Convo.log.querySelector(".route"); if (r) smoothScroll(topOf(r)); else Panel.open("plan"); }));
      if (chunks.length) {
        steps.appendChild(h("li", { class: "rs-group", text: "Chunks" }));
        chunks.forEach(function (c) {
          steps.appendChild(step(c.title, c.status, c.minutes + "′", function () { jumpToId((c.status === "upcoming" ? "stub-" : "chunk-") + c.id); }, String(c.n)));
        });
        var done = chunks.filter(function (c) { return c.status === "done"; }).length, rest = 0;
        chunks.forEach(function (c) { if (c.status !== "done") rest += c.minutes || 0; });
        var bar = h("span", { class: "rl-bar", "aria-hidden": "true" }, [h("i")]);
        bar.firstChild.style.width = Math.round(100 * done / chunks.length) + "%";
        left.appendChild(h("div", { class: "rl-row" }, [h("span", { text: done + " of " + chunks.length + " chunks" }), h("span", { text: "~" + rest + " min left" })]));
        left.appendChild(bar);
      } else {
        left.appendChild(h("p", { class: "rl-note", text: "Your route appears here once the interview is done." }));
      }
      var others = orderedSessions().filter(function (x) { return x.id !== s.id; }).slice(0, 3), ul = $("rail-sessions");
      ul.textContent = "";
      others.forEach(function (x) { ul.appendChild(sessionItem(x, true)); });
      $("rail-others").hidden = !others.length;
    }
  };
  function sumMin(chunks) { var t = 0; chunks.forEach(function (c) { t += c.minutes || 0; }); return t; }

  // =========================================================================== chrome: drawers, full screen, composer, progress, toasts
  var Drawer = {
    stack: [],
    open: function (el, trigger) {
      if (this.stack.indexOf(el) >= 0) { el.focus({ preventScroll: true }); return; }
      this.closeAll(true);
      el.hidden = false; $("scrim").hidden = false;
      el._trigger = trigger || doc.activeElement;
      if (trigger && trigger.setAttribute) trigger.setAttribute("aria-expanded", "true");
      this.stack.push(el);
      requestAnimationFrame(function () { el.classList.add("open"); $("scrim").classList.add("open"); });
      setInert(true);
      var first = el.querySelector(".drawer-head .btn, [role=tab][aria-selected=true], button");
      (first || el).focus({ preventScroll: true });
      doc.body.classList.add("has-overlay");
    },
    close: function (el, quiet) {
      var i = this.stack.indexOf(el); if (i < 0) return;
      this.stack.splice(i, 1);
      el.classList.remove("open"); $("scrim").classList.remove("open");
      if (el._trigger && el._trigger.setAttribute && el._trigger.hasAttribute("aria-expanded")) el._trigger.setAttribute("aria-expanded", "false");
      var hide = function () { if (!el.classList.contains("open") && !el.classList.contains("docked")) el.hidden = true; if (!Drawer.stack.length) $("scrim").hidden = true; };
      if (reduceMotion || quiet) hide(); else setTimeout(hide, 220);
      if (!this.stack.length) { doc.body.classList.remove("has-overlay"); setInert(false); }
      if (!quiet && el._trigger && el._trigger.focus && el._trigger.isConnected) el._trigger.focus({ preventScroll: true });
      if (el.id === "learning") updateBadges();
    },
    closeAll: function (quiet) { var self = this; this.stack.slice().forEach(function (el) { self.close(el, quiet); }); },
    top: function () { return this.stack[this.stack.length - 1]; }
  };
  // while a slide-over or the full-screen widget is open, the page behind it is inert (no focus, no clicks)
  function setInert(on) {
    ["topbar", "main", "composer-dock", "rail"].forEach(function (id) { var e = $(id); if (!e) return; if (on) e.setAttribute("inert", ""); else e.removeAttribute("inert"); });
    if (!on && !$("wfull").hidden) setInert(true);
  }

  var Full = {
    b: null, trigger: null,
    open: function (b, trigger) {
      this.b = b; this.trigger = trigger;
      $("wfull-title").textContent = b.title || "Interactive";
      var body = $("wfull-body"); body.textContent = "";
      var f = h("iframe", { class: "wfull-frame", "data-fixed": "" }); body.appendChild(f); mountFrame(f, b);
      $("wfull").hidden = false; doc.body.classList.add("has-overlay"); setInert(true);
      $("wfull-close").focus();
    },
    close: function () {
      if ($("wfull").hidden) return;
      $("wfull").hidden = true; $("wfull-body").textContent = "";
      if (!Drawer.stack.length) { doc.body.classList.remove("has-overlay"); setInert(false); }
      if (this.trigger) this.trigger.focus({ preventScroll: true });
    }
  };

  var GO_AHEAD = /^\s*(continue|next|move on|keep going|carry on|on to|go on)\b/i;
  var Composer = {
    input: null, mode: null,
    init: function () {
      var self = this, form = $("composer"), ta = $("composer-input");
      this.input = ta;
      ta.addEventListener("input", function () { self.grow(); self.sync(); });
      ta.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); self.submit(); }
        if (e.key === "Escape" && ta.value === "" && self.mode) { self.unprime(); }
      });
      form.addEventListener("submit", function (e) { e.preventDefault(); self.submit(); });
      this.unprime(); this.sync();
    },
    grow: function () { var ta = this.input; ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 180) + "px"; },
    sync: function () { $("composer-send").disabled = !this.input.value.trim() || isPending(); },
    submit: function () {
      var t = this.input.value.trim();
      if (!t || isPending()) return;
      this.input.value = ""; this.grow(); this.unprime();
      App.send({ text: t });
    },
    prime: function (placeholder, mode) {
      this.mode = mode; this.input.placeholder = placeholder;
      $("composer-mode").textContent = mode || ""; $("composer-mode").classList.toggle("on", !!mode);
      this.input.focus();
    },
    unprime: function () { this.mode = null; this.input.placeholder = window.innerWidth < 520 ? "Ask your tutor anything…" : "Ask anything, or say “explain it differently”…"; $("composer-mode").textContent = ""; $("composer-mode").classList.remove("on"); },
    // where am I: one line under the box that survives a phone keyboard
    context: function (s) {
      var el = $("composer-ctx"); if (!s) { el.textContent = ""; return; }
      var cur = null; routeOf(s).forEach(function (c) { if (c.status === "current") cur = c; });
      var text = s.stage === "interview" ? "Answering the interview" : s.stage === "plan" ? "Reviewing your route" : s.stage === "done" ? "Finished · ask anything" : cur ? "Writing in Chunk " + cur.n + " · " + cur.title : "Learning";
      el.textContent = text;
      el.title = text;
    },
    // quick replies always offer a way forward: after a Stop (or a failed turn) "Send it again" leads them
    quick: function (s) {
      var box = $("quick-replies"); box.textContent = "";
      if (!s || s.pending) return;
      var ms = s.messages, last = ms[ms.length - 1], tutor = null;
      for (var i = ms.length - 1; i >= 0; i--) if (ms[i].role === "tutor") { tutor = ms[i]; break; }
      var list = [];
      if (last && last.role === "learner" && !s.error) list.push({ text: "Send it again", retry: true });
      // the way on: the next chunk (or the wrap-up), which the server writes ahead; the model's own plain go-ahead chips
      // ("Continue", "Next chunk") would be a second, slower way to the same place, so they step aside
      var nx = s.stage === "teach" && s.next && !App.readOnly ? s.next : null;
      if (nx) { var say = nextNames(nx); list.push({ text: say.chip, next: nx, send: say.cont }); }
      ((tutor && tutor.quick_replies) || []).forEach(function (q) {
        if (nx && GO_AHEAD.test(q) && String(q).trim().split(/\s+/).length <= 6) return;
        list.push({ text: q });
      });
      list.forEach(function (q) {
        var kids = q.retry ? [icon("reset", 12), h("span", { text: q.text })]
          : q.next ? [q.next.ready ? h("span", { class: "qr-ready" }, [icon("check", 11)]) : null, h("span", { text: q.text }), icon("arrow", 12), q.next.ready ? h("span", { class: "sr-only", text: " (ready: opens at once)" }) : null]
          : [q.text];
        var b = h("button", { class: "qr" + (q.retry ? " qr-retry" : "") + (q.next ? " qr-next" : ""), type: "button", title: q.next && q.next.ready ? "Ready: opens at once" : null }, kids);
        b.addEventListener("click", function () { if (q.retry) App.retry(); else if (q.next) App.send({ text: q.send, advance: true }); else App.send({ text: q.text }); });
        box.appendChild(b);
      });
    }
  };

  // the plan's progress: a hairline at the top of the reading column, one segment per chunk, sized by minutes
  function progress(s) {
    var bar = $("convo-progress"), inner = $("cp-inner"), where = $("where");
    if (!s) { bar.hidden = true; where.hidden = true; return; }
    var chunks = routeOf(s), cur = null;
    chunks.forEach(function (c) { if (c.status === "current") cur = c; });
    var done = chunks.filter(function (c) { return c.status === "done"; }).length;
    $("where-title").textContent = s.title || s.topic;
    $("where-step").textContent = s.stage === "interview" ? "Getting to know you" : s.stage === "plan" ? "Your route is ready"
      : s.stage === "done" ? "Finished" : cur ? "Chunk " + cur.n + " of " + chunks.length : done + " of " + chunks.length + " done";
    where.hidden = false;
    inner.textContent = "";
    if (!chunks.length) { bar.hidden = true; return; }
    bar.hidden = false;
    chunks.forEach(function (c) {
      var seg = h("span", { class: "cp-seg", "data-status": c.status, title: c.n + ". " + c.title + " · " + (c.minutes || "?") + " min" + (c.status === "done" ? " · done" : c.status === "current" ? " · you are here" : "") });
      seg.style.flexGrow = c.minutes || 1;
      inner.appendChild(seg);
    });
    bar.setAttribute("aria-label", "Plan progress: " + done + " of " + chunks.length + " chunks done" + (cur ? ", now on chunk " + cur.n + ", " + cur.title : "") + ". Open the plan.");
  }
  function updateBadges() {
    var s = App.session, b = $("learn-count"), dn = $("deck-n"), dnew = $("deck-new");
    if (!s) { b.hidden = true; dn.textContent = ""; dnew.hidden = true; return; }
    var n = (s.recall || []).length;
    dn.textContent = n ? String(n) : "";
    if (App.deckSeen < 0) App.deckSeen = n;
    var fresh = n - App.deckSeen, deckOpen = Panel.visible() && Panel.tab === "deck";
    if (deckOpen) { App.deckSeen = n; fresh = 0; }
    dnew.hidden = fresh <= 0; dnew.textContent = "+" + fresh;
    dn.hidden = fresh > 0;
    if (!App.mapSeen) App.mapSeen = mapSig(s);
    var mapOpen = Panel.visible() && Panel.tab === "map";
    if (mapOpen) App.mapSeen = mapSig(s);
    var anyNew = fresh > 0 || mapSig(s) !== App.mapSeen;
    b.hidden = !anyNew || Panel.visible();
  }

  var toastT = null;
  // toast(msg) or toast(msg, {label, fn}): an action (Undo) keeps it up longer; returns the action's button
  function toast(msg, action) {
    var t = $("toast"), btn = null; t.textContent = msg; t.hidden = false;
    var hide = function () {
      clearTimeout(toastT); t.classList.remove("show");
      if (t.contains(doc.activeElement)) focusHome();                 // never strand keyboard focus on a vanishing button
      setTimeout(function () { if (!t.classList.contains("show")) t.hidden = true; }, 200);
    };
    if (action) {
      btn = h("button", { class: "toast-act", type: "button", text: action.label });
      btn.addEventListener("click", function () { hide(); action.fn(); });
      t.appendChild(btn);
    }
    requestAnimationFrame(function () { t.classList.add("show"); });
    clearTimeout(toastT); toastT = setTimeout(hide, action ? 8000 : 3400);
    return btn;
  }

  // where focus goes when the thing holding it disappears: the composer in a lesson, else the start box, else the body
  function focusHome() {
    var c = App.view === "convo" && Composer.input, s = $("start-input");
    var el = c && c.offsetParent !== null ? c : (s && s.offsetParent !== null ? s : null);
    if (el) el.focus({ preventScroll: true }); else if (doc.activeElement && doc.activeElement.blur) doc.activeElement.blur();
  }

  // =========================================================================== sessions list (drawer, rail, start screen)
  function sessionItem(x, compact) {
    var pct = x.total ? Math.round(100 * (x.done || 0) / x.total) : 0;
    var meta = [STAGE_LABEL[x.stage] || titleCase(x.stage)];
    if (x.total && !compact) meta.push((x.done || 0) + " of " + x.total + " chunks");
    meta.push(relTime(x.updated || 0, App.src.now()));
    var metaEl = h("span", { class: "sess-meta" });
    meta.forEach(function (m, i) {                                       // each part keeps to one line ("23 h ago" never splits)
      if (i) metaEl.appendChild(doc.createTextNode(" · "));
      metaEl.appendChild(h("span", { class: "sess-meta-part", text: m }));
    });
    var bar = h("span", { class: "sess-bar", "aria-hidden": "true" }, [h("i")]);
    bar.firstChild.style.width = pct + "%";
    if (x.stage === "done") bar.classList.add("done");
    var cur = App.session && App.session.id === x.id;
    var btn = h("button", { class: "sess" + (cur ? " current" : ""), type: "button", "aria-current": cur ? "true" : null }, [
      h("span", { class: "sess-title", text: x.title }), metaEl, bar,
      x.pinned ? h("span", { class: "sr-only", text: " (pinned)" }) : null]);
    btn.addEventListener("click", function () { Drawer.closeAll(true); App.open(x.id); });
    var li = h("li", { class: (compact ? "compact" : "") + (x.pinned ? " pinned" : ""), "data-sid": x.id }, [btn]);
    if (!compact) {
      // one fixed label + aria-pressed (a label that also flipped to "Unpin" would be read as "Unpin …, pressed")
      var pin = h("button", { class: "sess-act sess-pin", type: "button", "aria-pressed": x.pinned ? "true" : "false", "aria-label": "Pin “" + x.title + "”", title: x.pinned ? "Unpin" : "Pin to the top" }, [icon(x.pinned ? "pinned" : "pin", 14)]);
      pin.addEventListener("click", function () { App.pin(x.id, !x.pinned); });
      var ren = h("button", { class: "sess-act sess-ren", type: "button", "aria-label": "Rename “" + x.title + "”", title: "Rename" }, [icon("pencil", 14)]);
      ren.addEventListener("click", function () { renameInline(li, btn, x); });
      var acts = h("span", { class: "sess-acts" }, [ren, pin]);         // rename first: pin and delete keep their places at rest
      var del = h("button", { class: "sess-del", type: "button", "aria-label": "Delete “" + x.title + "”" }, [icon("trash", 14)]);
      del.addEventListener("click", function () {
        if (del.getAttribute("data-armed") !== "1") { del.setAttribute("data-armed", "1"); del.textContent = "Delete?"; setTimeout(function () { if (del.isConnected && del.getAttribute("data-armed") === "1") { del.removeAttribute("data-armed"); del.textContent = ""; del.appendChild(icon("trash", 14)); } }, 3500); return; }
        App.remove(x.id);
      });
      acts.appendChild(del);
      li.appendChild(acts);
    }
    return li;
  }
  // rename in place: the row becomes a one-line field (Enter or leaving it saves, Esc cancels; 1-80 characters)
  function renameInline(li, btn, x) {
    var input = h("input", { class: "sess-rename", type: "text", maxlength: "80", "aria-label": "New name for “" + x.title + "”", autocomplete: "off" });
    input.value = x.title;
    var form = h("form", { class: "sess-edit" }, [input, h("span", { class: "sess-edit-hint", "aria-hidden": "true", text: "Enter saves · Esc cancels" })]);
    var done = false;
    function end(save) {
      if (done) return; done = true;
      var title = input.value.replace(/\s+/g, " ").trim();
      if (!save || !title || title === x.title) { renderSessionLists(); focusSession(x.id, "ren"); return; }
      App.rename(x.id, title);
    }
    form.addEventListener("submit", function (e) { e.preventDefault(); end(true); });
    input.addEventListener("keydown", function (e) { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); end(false); } });
    input.addEventListener("blur", function () { end(true); });
    li.replaceChild(form, btn); li.classList.add("editing");
    input.focus(); input.select();
  }
  function focusSession(id, which) {
    var all = doc.querySelectorAll('li[data-sid="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"] .sess-' + which);
    for (var i = 0; i < all.length; i++) if (all[i].offsetParent !== null) { all[i].focus({ preventScroll: true }); return; }
  }
  function orderedSessions() { return App.sessions.filter(function (x) { return x.pinned; }).concat(App.sessions.filter(function (x) { return !x.pinned; })); }
  function renderSessionLists() {
    var l1 = $("sess-list"), l2 = $("recent-list");
    l1.textContent = ""; l2.textContent = "";
    var pinned = App.sessions.filter(function (x) { return x.pinned; }), rest = App.sessions.filter(function (x) { return !x.pinned; });
    [l1, l2].forEach(function (ul) {
      if (pinned.length) ul.appendChild(h("li", { class: "sess-group", "aria-hidden": "true", text: "Pinned" }));
      pinned.forEach(function (x) { ul.appendChild(sessionItem(x)); });
      if (pinned.length && rest.length) ul.appendChild(h("li", { class: "sess-group", "aria-hidden": "true", text: "Recent" }));
      rest.forEach(function (x) { ul.appendChild(sessionItem(x)); });
    });
    $("start-recent").hidden = !App.sessions.length;
    $("drawer-foot").textContent = App.src && App.src.mode === "demo" ? "Demo mode: only Bayes' theorem is scripted; the others show what a library of sessions looks like." : "";
    if (App.session) Rail.render(App.session);
  }

  // =========================================================================== app
  var SUGGEST = [["Maths", "Bayes' theorem"], ["Biology", "How vaccines train the immune system"], ["Programming", "Rust ownership and borrowing"],
                 ["Music", "Why chords sound happy or sad"], ["Physics", "How black holes form"], ["History", "Why the Roman Republic fell"]];
  App.boot = function () {
    var q = new URLSearchParams(location.search), demo = q.get("demo") === "1" || q.get("demo") === "true", screen = q.get("screen") || "teach";
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    var embedded = $("lg-session"), saved = null;
    if (embedded) { try { saved = JSON.parse(embedded.textContent); } catch (e) { saved = null; } }
    App.readOnly = !!saved;
    if (saved) { demo = false; doc.body.classList.add("lg-static"); }
    App.demo = demo;
    App.src = saved ? StaticSource(saved) : demo ? DemoSource("/static/demo.json", screen) : LiveSource();
    Convo.log = $("log"); Convo.tail = $("tail"); Convo.hero = $("convo-hero");
    Composer.init(); bindChrome();
    if (window.innerWidth < 520) $("start-input").placeholder = "Any topic, e.g. Bayes' theorem";
    $("start-mode").textContent = demo ? "Demo · scripted replies, nothing is sent anywhere" : "";
    App.src.boot().then(function () {
      (App.src.catalog || []).forEach(function (c) { App.catalog[c.value || c.key] = c; });
      App.groups = App.src.groups || [];
      $("src-label").textContent = App.src.label();
      researchLink();
      return App.src.listSessions().then(function (list) { App.sessions = list || []; });
    }).then(function () {
      renderSessionLists();
      var hs = /(?:^|[#&])s=([^&]+)/.exec(location.hash);
      if (saved) return App.open(saved.session && saved.session.id, true);
      if (demo && screen !== "start") return App.open(App.sessions[0] && App.sessions[0].id, true);
      if (!demo && hs) return App.open(decodeURIComponent(hs[1]), true);
      App.showStart();
    }).then(function () {
      // a session link pasted into this tab (or Back / Forward between two) opens that session; the app's own address
      // updates use replaceState, which fires no hashchange, and an in-page anchor (#fn-…) has no s= and is ignored
      if (!demo && !saved) window.addEventListener("hashchange", function () {
        var m = /(?:^|[#&])s=([^&]+)/.exec(location.hash), id = m && decodeURIComponent(m[1]);
        if (id && (!App.session || App.session.id !== id)) { Drawer.closeAll(true); App.open(id); }
      });
    }).catch(function (e) {
      if (e && e.demoOnly) $("src-label").textContent = App.src.label();       // which adapter / model could not be used
      researchLink();
      App.showStart();
      App.offline(e);
    }).then(function () { window.__lgReady = true; });
  };
  // live mode with no tutor behind it: say so on the start screen, with the way to the demo
  App.offline = function (e) {
    var off = $("start-offline");
    off.hidden = false; off.textContent = "";
    var demoHref = "?demo=1";
    off.appendChild(h("b", { text: e && e.demoOnly ? "The tutor is not switched on yet." : "The tutor is not reachable right now." }));
    off.appendChild(doc.createTextNode(e && e.demoOnly
      ? " This server only plays the scripted demo, so starting a topic here would not reach a tutor." + (e.reason ? " " + String(e.reason).replace(/\s+/g, " ").trim().replace(/([^.!?])$/, "$1.") : "") + " "
      : " The page could not reach its server (" + ((e && e.message) || "no answer") + "). Start it with "));
    if (!(e && e.demoOnly)) { off.appendChild(h("code", { text: "uv run harness general" })); off.appendChild(doc.createTextNode(", or ")); }
    off.appendChild(h("a", { href: demoHref, text: "Try the scripted demo" }));
    off.appendChild(doc.createTextNode(e && e.demoOnly ? ": a full Bayes' theorem session, interview to chunk 2." : "."));
    App.liveDown = true;
    $("start-go").disabled = true; $("start-input").disabled = true;
    doc.querySelectorAll("#suggestions .sugg").forEach(function (b) { b.disabled = true; });
  };
  function researchLink() {
    var url = (App.src && App.src.researchUrl && App.src.researchUrl()) || "";
    var meta = doc.querySelector('meta[name="learner-research-url"]');
    if (!url && meta && meta.content) url = meta.content;
    switcherLinks("research", url, "Learner Research: papers and books turned into study pages", "Learner Research runs as its own server: start it with uv run harness serve.", "uv run harness serve");
    switcherLinks("projects", (App.src && App.src.projectsUrl && App.src.projectsUrl()) || "", "Learner Projects: your research project board", "Learner Projects runs as its own server: start it with uv run harness projects.", "uv run harness projects");
  }
  function switcherLinks(app, url, title, hint, cmd) {
    doc.querySelectorAll("[data-app='" + app + "']").forEach(function (a) {
      if (url) { a.setAttribute("href", url); a.removeAttribute("aria-disabled"); a.title = title; a.onclick = null; }
      else {
        a.setAttribute("href", "#"); a.title = title.split(":")[0] + " runs as its own server: " + cmd;
        a.onclick = function (e) { e.preventDefault(); toast(hint); };
      }
    });
  }
  App.showStart = function () {
    if (App.readOnly && App.session) { Drawer.closeAll(true); jumpTo(0); return; }      // a saved copy has no start screen
    App.view = "start"; App.session = null; stopPolling(); stopAhead(); SaveMenu.sync();
    $("start").hidden = false; $("convo").hidden = true; $("composer-dock").hidden = true;
    doc.body.classList.add("on-start"); doc.body.classList.remove("on-convo");
    document.title = "Learner General";
    progress(null); Composer.context(null); updateBadges(); renderSessionLists(); Panel.sync();
    if (!App.demo && location.hash) history.replaceState(null, "", location.pathname + location.search);
    var sugg = $("suggestions");
    if (!sugg.childNodes.length) SUGGEST.forEach(function (t) {
      var b = h("button", { class: "qr sugg", type: "button" }, [h("span", { class: "sugg-dom", text: t[0] }), h("span", { class: "sugg-t", text: t[1] })]);
      b.disabled = !!App.liveDown;
      b.addEventListener("click", function () { $("start-input").value = t[1]; App.create(t[1]); });
      sugg.appendChild(b);
    });
    jumpTo(0);
  };
  App.open = function (id, initial) {
    if (!id) return App.showStart();
    return App.src.getSession(id).then(function (s) {
      App.showConvo();
      App.apply(s, true);
      if (s.pending) startPolling();
    }).catch(function (e) { toast(e.message); if (initial) App.showStart(); });
  };
  App.showConvo = function () {
    App.view = "convo";
    $("start").hidden = true; $("convo").hidden = false; $("composer-dock").hidden = false;
    doc.body.classList.remove("on-start"); doc.body.classList.add("on-convo");
    Panel.sync(); SaveMenu.sync();
  };
  App.create = function (topic) {
    topic = (topic || "").trim(); if (!topic || App.liveDown) return;
    $("start-go").disabled = true;
    App.src.createSession(topic).then(function (s) {
      $("start-go").disabled = false;
      if (App.src.mode === "demo" && topic.toLowerCase() !== String(s.topic).toLowerCase()) toast("The demo plays its scripted session on Bayes' theorem.");
      App.showConvo(); App.apply(s, true); startPolling();
      App.src.listSessions().then(function (l) { App.sessions = l; renderSessionLists(); });
    }).catch(function (e) { $("start-go").disabled = false; toast(e.message); });
  };
  // a button's label without its screen-reader-only extras (the Next chip gains " (ready: opens at once)" when it turns ready)
  function visibleLabel(el) {
    var out = "";
    Array.prototype.forEach.call(el.childNodes, function (n) {
      if (n.nodeType === 3) out += n.nodeValue;
      else if (n.nodeType === 1 && !(n.classList && n.classList.contains("sr-only"))) out += visibleLabel(n);
    });
    return out.trim();
  }
  App.apply = function (s, first) {
    var changedSession = !App.session || App.session.id !== s.id;
    if (changedSession) {
      Convo.reset(); stopAhead(); Panel.sig = {}; Panel.mapNews = null; Panel.auto = true; App.deckSeen = -1; App.mapSeen = ""; App.draft = null; App.lastPayload = null;
      if (Convo.hero) Convo.hero._sig = null;
    }
    var hadFocus = doc.activeElement;
    // the check card's actions, the quick replies and the plan card rebuild their buttons in place (when the chunk written
    // ahead turns ready, say): remember which one had the keyboard, to hand focus to its twin after the repaint
    var focusBox = hadFocus && hadFocus.tagName === "BUTTON" && hadFocus.closest ? hadFocus.closest(".qc-actions, #quick-replies, .route") : null;
    var focusText = focusBox ? visibleLabel(hadFocus) : "";
    App.session = s;
    document.title = (s.title || s.topic) + " · Learner General";
    if (App.src.mode === "live") { var want = "#s=" + encodeURIComponent(s.id); if (location.hash !== want) history.replaceState(null, "", want); }
    Convo.renderHero(s);
    savedMark(s); SaveMenu.sync();
    var res = Convo.apply(s, first || changedSession);
    if (res.newMap) {
      var a = (res.newMap.added || []).length, m = (res.newMap.mastered || []).length, bits = [];
      if (a) bits.push("+" + plural(a, "idea")); if (m) bits.push(m + " mastered");
      Panel.mapNews = { text: bits.join(" · ") || "changed", ids: (res.newMap.mastered || []).concat(res.newMap.added || []) };
    }
    Composer.quick(s); Composer.sync(); Composer.context(s);
    progress(s); Rail.render(s);
    if (focusBox && !res.first && !hadFocus.isConnected && focusBox.isConnected) {
      var twin = Array.prototype.filter.call(focusBox.querySelectorAll("button"), function (x) { return !x.disabled && visibleLabel(x) === focusText; })[0];
      if (twin) twin.focus({ preventScroll: true });
    }
    watchAhead();
    doc.body.classList.toggle("stack-on", !!Convo.log.querySelector(".block-question:not([hidden]) .istack"));
    Panel.autoTab(s);
    Panel.refresh();
    if (res.newMap && Panel.visible() && Panel.tab === "map") flashNodes($("pane-map"), Panel.mapNews.ids);
    App.sessions = App.sessions.map(function (x) { return x.id === s.id ? { id: x.id, title: x.title || s.title, stage: s.stage, done: routeOf(s).filter(function (c) { return c.status === "done"; }).length, total: routeOf(s).length || x.total, updated: s.updated || x.updated, pinned: !!x.pinned } : x; });
    // focus: a learner who sent from a control that is now gone lands on the pending row, then on the new turn
    if (App.focusPending && s.pending && $("pending-row")) { $("pending-row").focus({ preventScroll: true }); App.focusPending = false; }
    else if (res.first && !first && (!hadFocus || hadFocus === doc.body || !hadFocus.isConnected || hadFocus.id === "pending-row")) {
      res.first.setAttribute("tabindex", "-1"); res.first.focus({ preventScroll: true });
    }
    // scrolling: a fresh session opens at its latest tutor turn; a new tutor turn scrolls its top into view; a learner turn shows the pending row
    res.ready.then(function () {
      markWide(Convo.log);
      if (first || changedSession) {
        var turns = Convo.log.querySelectorAll(".turn.tutor"), last = turns[turns.length - 1];
        if (last && turns.length > 1 && !App.readOnly) jumpTo(topOf(last)); else jumpTo(0);      // a saved copy opens at its top
      } else if (res.first) smoothScroll(topOf(res.first));
      else if ((res.learner || s.pending) && $("pending-row")) {
        var pr = $("pending-row").getBoundingClientRect();
        if (pr.bottom > window.innerHeight - (parseFloat(getComputedStyle(root).getPropertyValue("--dock-h")) || 120)) smoothScroll(window.scrollY + pr.bottom - window.innerHeight + 220);
      }
    });
    return res;
  };
  // resolves true once the server has the turn (its answer applied), false when nothing was sent or the send failed.
  // App.sending holds from the click until then: a written-ahead chunk lands inside the POST's answer, so a second
  // click must not move on twice
  App.send = function (payload, opts) {
    var s = App.session; if (!s || s.pending || App.sending) return Promise.resolve(false);
    if (App.readOnly) { toast("This is a saved copy, so it is read-only. Open the session in Learner General to keep learning."); return Promise.resolve(false); }
    App.lastPayload = payload;
    App.focusPending = !!(opts && opts.focusPending);
    App.sending = true; App.sends++; stopPolling(); stopAhead(); Composer.sync();
    $("quick-replies").textContent = "";
    return App.src.send(s.id, payload).then(function (ns) {
      App.sending = false;
      // the learner opened another session (or the start screen) meanwhile: leave them there, just free its buttons
      if (!App.session || App.session.id !== s.id) { App.refreshAll(); return true; }
      App.apply(ns);
      if (ns.pending) startPolling();                         // a chunk written ahead came back already merged: nothing to poll
      else App.src.listSessions().then(function (l) { App.sessions = l; renderSessionLists(); });
      return true;
    })
      .catch(function (e) {
        App.sending = false;
        App.focusPending = false;
        if (e.status === 404) { sessionGone(s.id); return false; }
        toast(e.message);
        if (e.status !== 409) { App.refreshAll(); return false; }
        // busy: a turn is running for this session (another tab) -> show it and poll it, so the composer follows the server
        App.src.getSession(s.id).then(function (ns) { if (App.session && App.session.id === ns.id) { App.apply(ns); startPolling(); } })
          .catch(function () { App.refreshAll(); });
        return false;
      });
  };
  // the session was deleted elsewhere (another tab, a wiped work dir): stop asking for it and go back to the start screen
  function sessionGone(id) {
    stopPolling();
    App.sessions = App.sessions.filter(function (x) { return x.id !== id; });
    if (App.session && App.session.id === id) { Drawer.closeAll(true); App.showStart(); }
    else renderSessionLists();
    toast("That session no longer exists.");
  }
  App.refreshAll = function () { if (App.session) App.apply(App.session); };
  App.retry = function () {
    var p = App.lastPayload;
    if (!p && App.session) {
      var ms = App.session.messages;
      for (var i = ms.length - 1; i >= 0; i--) if (ms[i].role === "learner") { p = { text: ms[i].text || "" }; if (ms[i].answers) p.answers = ms[i].answers; if (ms[i].advance) p.advance = true; break; }
    }
    if (p) App.send(p);
  };
  App.stop = function () {
    var s = App.session; if (!s) return;
    App.src.stop(s.id).then(function (ns) { stopPolling(); App.apply(ns); toast("Stopped. Your last message is still there: send it again, or ask something else."); Composer.input.focus({ preventScroll: true }); })
      .catch(function (e) { toast(e.message); });
  };
  App.remove = function (id) {
    var was = App.sessions.filter(function (x) { return x.id === id; })[0], open = !!(App.session && App.session.id === id);
    App.src.remove(id).then(function () {
      App.sessions = App.sessions.filter(function (x) { return x.id !== id; });
      renderSessionLists();
      if (open) { Drawer.closeAll(true); App.showStart(); }
      var undo = toast("Deleted “" + ((was && was.title) || "the session") + "”.", App.src.restore ? { label: "Undo", fn: function () { App.restore(id, open); } } : null);
      // its button left with its row (or the open lesson closed): Undo takes the focus, and hands it on when the toast goes
      if (undo && (open || !doc.activeElement || doc.activeElement === doc.body)) undo.focus({ preventScroll: true });
    }).catch(function (e) { toast(e.message); });
  };
  // the delete moved the folder to data/general/trash/; this moves the latest copy back
  App.restore = function (id, reopen) {
    App.src.restore(id).then(function (list) {
      App.sessions = list; renderSessionLists(); toast("Restored.");
      if (reopen) App.open(id);
    }).catch(function (e) { toast(e.message); });
  };
  App.pin = function (id, on) {
    App.src.pin(id, on).then(function (list) { App.sessions = list; renderSessionLists(); focusSession(id, "pin"); toast(on ? "Pinned to the top." : "Unpinned."); })
      .catch(function (e) { toast(e.message); });
  };
  App.rename = function (id, title) {
    App.src.rename(id, title).then(function (list) {
      App.sessions = list; renderSessionLists(); focusSession(id, "ren");
      if (App.session && App.session.id === id) App.src.getSession(id).then(function (s) { if (App.session && App.session.id === id) App.apply(s); });
    }).catch(function (e) { toast(e.message); renderSessionLists(); });
  };

  // the quiet "Saved" line in the session header: the server writes the session to disk on every turn, so nothing is lost;
  // the time of the last turn shows on hover. A saved copy says when it was saved; the demo says it keeps nothing.
  function savedMark(s) {
    var hero = Convo.hero; if (!hero) return;
    var el = hero.querySelector(".lg-saved");
    if (!el) { el = h("p", { class: "lg-saved" }); hero.appendChild(el); }
    var last = 0; (s.messages || []).forEach(function (m) { if (m.ts) last = Math.max(last, m.ts); });
    last = last || s.updated || 0;
    function when(ts) { return ts ? new Date(ts * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : ""; }
    var mode = App.readOnly ? "copy" : App.src.mode, sig = mode + last + s.id;
    if (el._sig === sig) return; el._sig = sig;
    el.textContent = ""; el.setAttribute("data-mode", mode);
    if (mode === "copy") {
      el.appendChild(icon("doc", 13));
      el.appendChild(h("span", { text: "Saved copy · " + when(App.src.saved) + " · read-only, works offline" }));
      el.title = "A copy of this session saved from Learner General · last turn " + when(last);
    } else if (mode === "demo") {
      el.appendChild(h("span", { text: "Demo · nothing is saved" }));
      el.title = "";
    } else {
      el.appendChild(icon("check", 13));
      el.appendChild(h("span", { text: "Saved" }));
      el.appendChild(h("span", { class: "lg-saved-when", text: " · last turn " + when(last) }));
      el.title = "Saved on this computer after every turn · last turn " + when(last);
    }
  }

  // =========================================================================== save menu: lesson (HTML), notes (Markdown), deck, library, link
  function copyText(text, done) {
    function fallback() {
      var ta = h("textarea", { class: "sr-only", "aria-hidden": "true" }); ta.value = text; doc.body.appendChild(ta); ta.select();
      var ok = false; try { ok = doc.execCommand("copy"); } catch (e) {}
      ta.remove(); if (ok) done(); else toast("Copy this link: " + text);
    }
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
  }
  // Save -> library: the knowledge map and the cheat sheet as a page in the Research library (POST .../library, library.py),
  // listed under Topics on its home. Again = brought up to date; `s.library` says when it was last saved.
  var CHEAT_RE = /^:::\s*[A-Za-z][\w-]*\s+cheat ?sheet\s*$/im;
  function hasCheatSheet(s) {
    return (s.messages || []).some(function (m) { return m.role === "tutor" && (m.blocks || []).some(function (b) { return b.type === "markdown" && CHEAT_RE.test(b.md || ""); }); });
  }
  function libraryItem(s, src) {
    var nodes = ((s.map && s.map.nodes) || []).length, cheat = hasCheatSheet(s), lib = s.library, sub;
    if (!src.library) sub = "Needs the server: the demo cannot write to your library.";
    else if (!nodes && !cheat) sub = "Nothing yet: the map starts with the plan.";
    else if (lib && lib.saved) sub = "Saved " + relTime(lib.saved, src.now()) + (cheat && !lib.cheat_sheet ? " · now with the cheat sheet" : " · bring it up to date");
    else sub = cheat ? "A page in Research → Topics: the map and cheat sheet" : "A page in Research → Topics: the map now, the cheat sheet after the wrap-up";
    var off = !src.library || (!nodes && !cheat);
    return { ic: "map", label: lib && lib.saved ? "Update map & cheat sheet in library" : "Save map & cheat sheet to library", sub: sub, off: off,
      act: !off && function () { saveToLibrary(s.id, src); } };
  }
  function saveToLibrary(id, src) {
    toast("Saving to your library…");
    src.library(id).then(function (j) {
      if (App.session && App.session.id === id) App.session.library = j.library;
      var cheat = j.library && j.library.cheat_sheet;
      toast("Saved to your library: the map" + (cheat ? " and the cheat sheet." : ". The cheat sheet joins it after the wrap-up."),
        j.url ? { label: "Open", fn: function () { window.open(j.url, "_blank", "noopener"); } } : null);
    }, function (e) { toast("Could not save to your library: " + (e && e.message || e)); });
  }
  var SaveMenu = {
    open: false,
    btn: function () { return $("save-btn"); }, menu: function () { return $("save-menu"); },
    sync: function () {
      var w = $("save-wrap"); if (!w) return;
      w.hidden = !(App.view === "convo" && App.session && !App.readOnly);
      if (w.hidden) this.close(true);
    },
    items: function () {
      var s = App.session, src = App.src, live = !!src.exportUrl, cards = s.recall || [];
      var why = "Needs the server: start it with uv run harness general.";
      var ex = cards.length ? deckExports(cards, s.title || "Learner", "menu") : null, none = "No flashcards yet: they arrive after each chunk.";
      return [
        { ic: "doc", label: "Download the lesson (HTML)", sub: live ? "One file that opens offline: turns, map, deck and notes" : why, href: live && src.exportUrl(s.id, "html"), off: !live, note: "Saving the lesson as one HTML file…" },
        { ic: "notes", label: "Download notes (Markdown)", sub: live ? "Study notes for Obsidian or any editor" : why, href: live && src.exportUrl(s.id, "md"), off: !live, note: "Saving your notes…" },
        { sep: true },
        { ic: "cards", label: "Flashcards for Anki", sub: ex ? plural(cards.length, "card") + " · in Anki: File → Import" : none, href: ex && ex.anki, download: ex && ex.slug + "-anki.txt", off: !ex },
        { ic: "cards", label: "Flashcards as CSV", sub: ex ? "One row per card" : none, href: ex && ex.csv, download: ex && ex.slug + ".csv", off: !ex },
        { sep: true },
        libraryItem(s, src),
        { sep: true },
        { ic: "link", label: "Copy link to this session", sub: src.link ? "Reopens it here while Learner General runs" : "The demo has no server, so a link could not reopen it", off: !src.link,
          act: src.link && function () { copyText(src.link(s.id), function () { toast("Link copied."); }); } }
      ];
    },
    build: function () {
      var m = this.menu(), self = this; m.textContent = "";
      this.items().forEach(function (it) {
        if (it.sep) { m.appendChild(h("div", { class: "save-sep", role: "separator" })); return; }
        var kids = [icon(it.ic, 15), h("span", { class: "save-txt" }, [h("span", { class: "save-lbl", text: it.label }), h("span", { class: "save-sub", text: it.sub })])];
        var el = it.href && !it.off ? h("a", { class: "save-item", role: "menuitem", tabindex: "-1", href: it.href, download: it.download || "" }, kids)
          : h("button", { class: "save-item", type: "button", role: "menuitem", tabindex: "-1", "aria-disabled": it.off ? "true" : null }, kids);
        el.addEventListener("click", function (e) {
          if (it.off) { e.preventDefault(); return; }
          if (it.act) it.act(); else if (it.note) toast(it.note);
          self.close();
        });
        m.appendChild(el);
      });
    },
    list: function () { return Array.prototype.slice.call(this.menu().querySelectorAll(".save-item")); },
    show: function (last) {
      if (!App.session) return;
      this.build(); this.menu().hidden = false; this.open = true; this.btn().setAttribute("aria-expanded", "true");
      var l = this.list(); if (l.length) l[last ? l.length - 1 : 0].focus();
    },
    close: function (quiet) {
      if (!this.open) return;
      this.open = false; this.menu().hidden = true; this.btn().setAttribute("aria-expanded", "false");
      if (!quiet) this.btn().focus();
    },
    bind: function () {
      var self = this, btn = this.btn(), menu = this.menu(); if (!btn) return;
      btn.addEventListener("click", function () { if (self.open) self.close(); else self.show(); });
      btn.addEventListener("keydown", function (e) {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); self.show(e.key === "ArrowUp"); }
      });
      menu.addEventListener("keydown", function (e) {
        var l = self.list(), i = l.indexOf(doc.activeElement);
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); l[(i + (e.key === "ArrowDown" ? 1 : l.length - 1)) % l.length].focus(); }
        else if (e.key === "Home" || e.key === "End") { e.preventDefault(); l[e.key === "Home" ? 0 : l.length - 1].focus(); }
        else if (e.key === "Tab") self.close(true);
        else if (e.key === " " && doc.activeElement && doc.activeElement.tagName === "A") { e.preventDefault(); doc.activeElement.click(); }
      });
      doc.addEventListener("pointerdown", function (e) { if (self.open && !$("save-wrap").contains(e.target)) self.close(true); });
    }
  };
  function startPolling() {
    stopPolling();
    var back = App.src.pollMs;                                // network trouble backs off (to 30 s); a 404 stops for good
    var sends = App.sends;                                    // taken when armed: a send after this makes every look stale
    App.pollT = setTimeout(function tick() {
      var s = App.session; if (!s) return;
      App.src.getSession(s.id).then(function (ns) {
        if (!App.session || App.session.id !== ns.id) return;
        if (sends !== App.sends) return;                      // a send overtook this look (its answer may be newer): it polls afresh
        back = App.src.pollMs;
        App.apply(ns);
        if (ns.pending) App.pollT = setTimeout(tick, App.src.pollMs);
        else App.src.listSessions().then(function (l) { App.sessions = l; renderSessionLists(); });
      }).catch(function (e) {
        if (!App.session || App.session.id !== s.id || sends !== App.sends) return;
        if (e.status === 404) return sessionGone(s.id);
        if (back === App.src.pollMs) toast(e.message);          // once per outage, not every retry
        back = Math.min(30000, back * 2);
        App.pollT = setTimeout(tick, back);
      });
    }, App.src.pollMs);
  }
  function stopPolling() { clearTimeout(App.pollT); }
  // while the next chunk is being written ahead (live only; nothing pending, no send in flight), look again every 4 s so
  // "Writing ahead" turns into "Ready" by itself. Its own timer, not App.pollT; a failed look just stops quietly, and an
  // answer that comes back after a send started (or the session changed) is dropped, never applied over the newer turn
  var AHEAD_MS = 4000;
  function watchAhead() {
    var s = App.session;
    var want = !!(s && App.src && App.src.mode === "live" && !App.readOnly && !s.pending && !App.sending && s.next && s.next.writing);
    if (!want) { stopAhead(); return; }
    if (App.aheadT && App.aheadFor === s.id) return;
    stopAhead();
    var id = s.id, gen = App.aheadGen;
    App.aheadFor = id;
    App.aheadT = setTimeout(function () {
      App.aheadT = null;
      App.src.getSession(id).then(function (ns) {
        var cur = App.session;
        if (gen !== App.aheadGen || App.sending || !cur || cur.id !== id || cur.pending || ns.id !== id) return;
        // still being written and nothing else moved: look again later without repainting, so the buttons the learner is
        // about to press (and the keyboard focus on one) are not rebuilt every 4 s
        if (!ns.pending && ns.stage === cur.stage && !ns.error === !cur.error && (ns.messages || []).length === (cur.messages || []).length
            && JSON.stringify(ns.next || null) === JSON.stringify(cur.next || null)) { watchAhead(); return; }
        App.apply(ns);                                      // apply looks again (watchAhead) while it is still being written
        if (ns.pending) startPolling();                     // a turn started elsewhere (another tab): follow it like any turn
      }).catch(function () {});
    }, AHEAD_MS);
  }
  function stopAhead() { clearTimeout(App.aheadT); App.aheadT = null; App.aheadFor = null; App.aheadGen++; }

  function bindChrome() {
    $("open-sessions").addEventListener("click", function () { renderSessionLists(); Drawer.open($("sessions-drawer"), $("open-sessions")); });
    $("rail-all").addEventListener("click", function () { renderSessionLists(); Drawer.open($("sessions-drawer"), $("rail-all")); });
    $("open-learning").addEventListener("click", function () { if (!App.session) { toast("Open or start a session first."); return; } Panel.toggle(); });
    $("learning-hide").addEventListener("click", function () { Panel.hide(); });
    $("where").addEventListener("click", function () { if (App.session) Panel.open("plan", { from: $("where") }); });
    $("convo-progress").addEventListener("click", function () { if (App.session) Panel.open("plan", { from: $("convo-progress") }); });
    $("scrim").addEventListener("click", function () { Drawer.closeAll(); });
    $("sessions-drawer").querySelector("[data-close]").addEventListener("click", function () { Drawer.close($("sessions-drawer")); });
    doc.querySelectorAll("[data-act='new-topic']").forEach(function (b) { b.addEventListener("click", function () { Drawer.closeAll(true); App.showStart(); setTimeout(function () { $("start-input").focus(); }, 30); }); });
    $("brand-link").addEventListener("click", function (e) { e.preventDefault(); Drawer.closeAll(true); App.showStart(); });
    doc.querySelectorAll(".lp-tab").forEach(function (b) { b.addEventListener("click", function () { Panel.auto = false; Panel.select(b.getAttribute("data-tab")); }); });
    $("learning").querySelector(".lp-tabs").addEventListener("keydown", function (e) {
      if (["ArrowRight", "ArrowLeft", "Home", "End"].indexOf(e.key) < 0) return;
      e.preventDefault();
      var tabs = Array.prototype.slice.call(doc.querySelectorAll(".lp-tab")), i = tabs.indexOf(doc.activeElement);
      var j = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length;
      tabs[j].focus(); Panel.auto = false; Panel.select(tabs[j].getAttribute("data-tab"));
    });
    $("wfull-close").addEventListener("click", function () { Full.close(); });
    SaveMenu.bind();
    $("wfull-reset").addEventListener("click", function () { var f = $("wfull-body").querySelector("iframe"); if (f && Full.b) mountFrame(f, Full.b); });
    var si = $("start-input");
    $("start-form").addEventListener("submit", function (e) { e.preventDefault(); App.create(si.value); });
    si.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); App.create(si.value); } });
    si.addEventListener("input", function () { si.style.height = "auto"; si.style.height = Math.min(si.scrollHeight, 160) + "px"; });
    doc.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (SaveMenu.open) { e.preventDefault(); SaveMenu.close(); return; }
        if (!$("wfull").hidden) { e.preventDefault(); Full.close(); return; }
        var t = Drawer.top(); if (t) { e.preventDefault(); Drawer.close(t); }
        return;
      }
      if (e.key === "Tab") {                                      // keep Tab inside an open overlay
        var box = !$("wfull").hidden ? $("wfull") : Drawer.top(); if (!box) return;
        var f = Array.prototype.filter.call(box.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])"), function (x) { return !x.disabled && x.offsetParent !== null; });
        if (!f.length) return;
        if (e.shiftKey && (doc.activeElement === f[0] || doc.activeElement === box)) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && (doc.activeElement === f[f.length - 1] || !box.contains(doc.activeElement))) { e.preventDefault(); f[0].focus(); }
      }
    });
    // theme flips: re-inject the widget tokens (app.js re-renders Mermaid itself)
    new MutationObserver(function () { retheme(); }).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    // the column needs to clear the pinned composer
    var dock = $("composer-dock");
    var fit = function () { root.style.setProperty("--dock-h", (dock.hidden ? 0 : dock.offsetHeight) + "px"); };
    if (window.ResizeObserver) new ResizeObserver(fit).observe(dock); fit();
    var onWide = function () { Panel.sync(); if (App.session) Rail.render(App.session); };
    if (WIDE.addEventListener) WIDE.addEventListener("change", onWide); else if (WIDE.addListener) WIDE.addListener(onWide);
    var rt = null;
    window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(function () { markWide(doc); }, 150); });
  }

  App.Panel = Panel; App.Drawer = Drawer;
  window.LearnerGeneral = App;          // for debugging and the screenshot scripts
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", App.boot); else App.boot();
})();
