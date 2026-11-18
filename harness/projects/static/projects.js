/* Learner Projects front end: the research project board (harness/projects/DESIGN.md §4). One whiteboard of project
   columns — venue, links and the deadline on top, the action items below, and beside each list a timeline rail that fills
   with ink as the days pass — under a compact header and a horizon strip. No framework and no build step: the DOM is built
   with createElement / textContent (never innerHTML with data; only the fixed icon strings below go through innerHTML), and
   app.js gives the theme toggle, the sound toggle and LearnerUI.sound.
   Two data sources behind one interface: LiveSource (the /api/ endpoints of DESIGN.md §3; every mutation answers with the
   whole board) and DemoSource (static/demo.json with every date shifted by today − anchor, mutations applied in memory;
   /?demo=1). Edits are optimistic: the local board changes at once, the request follows, the server's board replaces the
   local one. Sets window.__pjReady when the first board is on screen (the screenshot scripts wait for it). */
(function () {
  "use strict";
  var doc = document, win = window;
  var reduceMotion = !!(win.matchMedia && win.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var NARROW = win.matchMedia ? win.matchMedia("(max-width: 639px)") : { matches: false };
  var DAY = 86400000, HOUR = 3600000;
  var LS = "learner-projects:";
  var ID = /^[ptsx]-[0-9a-f]{8}$/;

  // =========================================================================== util
  function $(id) { return doc.getElementById(id); }
  function h(tag, attrs, kids) {
    var e = doc.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.slice(0, 2) === "on" && typeof v === "function") e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : String(v));
    });
    (kids || []).forEach(function (c) { if (c == null || c === false) return; e.appendChild(typeof c === "string" ? doc.createTextNode(c) : c); });
    return e;
  }
  var SVGNS = "http://www.w3.org/2000/svg";
  function sv(tag, attrs, parent) { var e = doc.createElementNS(SVGNS, tag); if (attrs) Object.keys(attrs).forEach(function (k) { e.setAttribute(k, String(attrs[k])); }); if (parent) parent.appendChild(e); return e; }
  function svTip(el, text) { var t = doc.createElementNS(SVGNS, "title"); t.textContent = text; el.appendChild(t); return el; }
  function P(d, w) { return '<path d="' + d + '" fill="none" stroke="currentColor" stroke-width="' + (w || 1.6) + '" stroke-linecap="round" stroke-linejoin="round"/>'; }
  function C(cx, cy, r, w) { return '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="none" stroke="currentColor" stroke-width="' + (w || 1.6) + '"/>'; }
  function F(cx, cy, r) { return '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="currentColor"/>'; }
  // generic monochrome glyphs (DESIGN.md §4.5: labels are text, never brand logos)
  var ICONS = {
    plus: P("M10 4.5v11M4.5 10h11", 1.8),
    dots: F(5, 10, 1.45) + F(10, 10, 1.45) + F(15, 10, 1.45),
    leaf: P("M15.6 4.4C9.2 4.1 4.6 7.6 4.6 12.5c0 1.3.4 2.4 1 3.2 6.2.3 10.3-3.4 10-11.3zM5.6 15.7c2.1-3.4 4.6-5.8 7.9-7.7", 1.5),
    branch: C(6.2, 4.8, 1.9, 1.5) + C(6.2, 15.2, 1.9, 1.5) + C(14, 6.6, 1.9, 1.5) + P("M6.2 6.7v6.6M14 8.5c0 3.5-5.3 2.6-7.5 4.9", 1.5),
    doc: P("M6 3.5h5.5L15 7v9.5H6zM11.5 3.5V7H15M8.3 10.5h4.4M8.3 13h4.4", 1.5),
    folder: P("M3.5 6.2c0-.9.7-1.6 1.6-1.6h3l1.6 1.9h5.2c.9 0 1.6.7 1.6 1.6v6.2c0 .9-.7 1.6-1.6 1.6H5.1c-.9 0-1.6-.7-1.6-1.6z", 1.5),
    chart: P("M4.5 15.5v-5M8.2 15.5V5.5M11.8 15.5v-7M15.5 15.5v-9.5", 1.7),
    chat: P("M4 5h12v8.2H9.2L5.8 16v-2.8H4z", 1.5),
    link: P("M8.5 11.5l3-3M7.4 9.3L5.8 10.9a2.5 2.5 0 0 0 3.5 3.5l1.6-1.6M12.6 10.7l1.6-1.6a2.5 2.5 0 0 0-3.5-3.5L9.1 7.2", 1.6),
    check: P("M4.5 10.5l3.5 3.5 7.5-8", 2),
    x: P("M5.5 5.5l9 9M14.5 5.5l-9 9", 1.7),
    trash: P("M5 6.5h10M8.5 6.5V5h3v1.5M6.5 6.5l.6 9h5.8l.6-9", 1.5),
    pencil: P("M4.2 15.8l.7-3.3 7.9-7.9a1.6 1.6 0 0 1 2.3 0l.3.3a1.6 1.6 0 0 1 0 2.3l-7.9 7.9z", 1.5),
    note: P("M5 5.5h10M5 9h10M5 12.5h6", 1.6),
    move: P("M4 10h11M11 6l4 4-4 4", 1.6),
    archive: P("M3.5 5.2h13v3h-13zM4.6 8.2v7.3h10.8V8.2M8.3 11h3.4", 1.5),
    diamond: P("M10 3.8l5 6.2-5 6.2-5-6.2z", 1.5),
    chev: P("M7.5 5l5 5-5 5", 1.8),
    user: C(10, 7, 3, 1.5) + P("M4.5 16.5c.8-3 2.9-4.6 5.5-4.6s4.7 1.6 5.5 4.6", 1.5),
    cal: P("M4.5 5h11c.6 0 1 .4 1 1v9.5c0 .6-.4 1-1 1h-11c-.6 0-1-.4-1-1V6c0-.6.4-1 1-1zM3.5 8.5h13M7 3.2v3M13 3.2v3", 1.5),
    braces: P("M7.5 4c-1.8 0-2 1-2 2.6s-.6 2.9-2 3.4c1.4.5 2 1.8 2 3.4S5.7 16 7.5 16M12.5 4c1.8 0 2 1 2 2.6s.6 2.9 2 3.4c-1.4.5-2 1.8-2 3.4s-.2 2.6-2 2.6", 1.5),
    clock: C(10, 10, 6.5, 1.5) + P("M10 6.5V10l2.4 1.6", 1.5),
    keys: P("M3 5.5h14v9H3zM6 8.5h.01M9 8.5h.01M12 8.5h.01M15 8.5h.01M6.5 11.5h7", 1.5),
    search: C(8.8, 8.8, 5.2, 1.6) + P("M12.7 12.7l4 4", 1.6),
    me: F(10, 7.2, 3.1) + '<path d="M4.4 16.6c.7-3.3 2.9-5 5.6-5s4.9 1.7 5.6 5z" fill="currentColor"/>'
  };
  function icon(name, size) {
    var s = h("span", { class: "ic", "aria-hidden": "true" });
    s.innerHTML = '<svg viewBox="0 0 20 20" width="' + size + '" height="' + size + '" focusable="false">' + (ICONS[name] || "") + "</svg>";
    return s;
  }
  function gripIcon() {
    var s = h("span", { class: "ic", "aria-hidden": "true" });
    s.innerHTML = '<svg viewBox="0 0 10 16" width="10" height="16" focusable="false">' + F(3, 3.5, 1.2) + F(7, 3.5, 1.2) + F(3, 8, 1.2) + F(7, 8, 1.2) + F(3, 12.5, 1.2) + F(7, 12.5, 1.2) + "</svg>";
    return s;
  }
  function checkSvg() {
    var s = sv("svg", { viewBox: "0 0 18 18", "aria-hidden": "true", focusable: "false" });
    sv("path", { d: "M5.2 9.3l2.5 2.5 5-5.4" }, s);
    return s;
  }
  function lsGet(k) { try { return win.localStorage.getItem(LS + k); } catch (e) { return null; } }
  function lsSet(k, v) { try { win.localStorage.setItem(LS + k, v); } catch (e) {} }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : (many || one + "s")); }
  function norm(s) { return String(s == null ? "" : s).toLowerCase(); }
  function short(s, n) { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "") + "…" : s; }
  function hex8() {
    var a = new Uint8Array(4);
    if (win.crypto && win.crypto.getRandomValues) win.crypto.getRandomValues(a); else for (var i = 0; i < 4; i++) a[i] = Math.floor(Math.random() * 256);
    return Array.prototype.map.call(a, function (x) { return (x < 16 ? "0" : "") + x.toString(16); }).join("");
  }
  function nowS() { return Date.now() / 1000; }
  function cap(s) { s = String(s || ""); return s.charAt(0).toUpperCase() + s.slice(1); }
  function isTyping(t) { return !!t && (t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable || (t.tagName === "INPUT" && !/^(checkbox|radio|button|submit)$/.test(t.type))); }
  // the search hit, wrapped in <mark> built from text nodes
  function marked(text, q) {
    text = String(text || "");
    if (!q) return [text];
    var out = [], lo = text.toLowerCase(), i = 0, j;
    while (q && (j = lo.indexOf(q, i)) >= 0) { if (j > i) out.push(text.slice(i, j)); out.push(h("mark", { text: text.slice(j, j + q.length) })); i = j + q.length; }
    if (i < text.length) out.push(text.slice(i));
    return out;
  }

  // =========================================================================== dates and instants
  function pad2(n) { return (n < 10 ? "0" : "") + n; }
  function isoOf(d) { return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()); }
  function todayISO() { return isoOf(new Date()); }
  function ymd(s) { var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || ""); return m ? [+m[1], +m[2], +m[3]] : null; }
  function validISO(s) { var p = ymd(s); if (!p) return false; var d = new Date(Date.UTC(p[0], p[1] - 1, p[2])); return d.getUTCFullYear() === p[0] && d.getUTCMonth() === p[1] - 1 && d.getUTCDate() === p[2]; }
  function dateOf(s) { var p = ymd(s); return p ? new Date(p[0], p[1] - 1, p[2]) : null; }
  function msOfDay(s) { var d = dateOf(s); return d ? d.getTime() : NaN; }              // local midnight
  function dayNum(s) { var p = ymd(s); return p ? Math.round(Date.UTC(p[0], p[1] - 1, p[2]) / DAY) : NaN; }
  function diffDays(a, b) { return dayNum(b) - dayNum(a); }
  function addDays(s, n) { var p = ymd(s); var d = new Date(Date.UTC(p[0], p[1] - 1, p[2] + n)); return d.getUTCFullYear() + "-" + pad2(d.getUTCMonth() + 1) + "-" + pad2(d.getUTCDate()); }
  function isoOfTs(ts) { return isoOf(new Date((ts || 0) * 1000)); }
  var fmtCache = {};
  function fmt(opts, key) { return fmtCache[key] || (fmtCache[key] = new Intl.DateTimeFormat(undefined, opts)); }
  function wdName(d) { return fmt({ weekday: "short" }, "wd").format(d); }
  function monName(d) { return fmt({ month: "short" }, "mon").format(d).replace(/\.$/, ""); }
  // "Fri 14 Nov" (locale names, a fixed calm order); the year only when asked or when it is not this year
  function fmtDayD(d, withYear) { return wdName(d) + " " + d.getDate() + " " + monName(d) + (withYear || d.getFullYear() !== new Date().getFullYear() ? " " + d.getFullYear() : ""); }
  function fmtDay(s, withYear) { var d = dateOf(s); return d ? fmtDayD(d, withYear) : ""; }
  function fmtShort(s) { var d = dateOf(s); return d ? d.getDate() + " " + monName(d) + (d.getFullYear() !== new Date().getFullYear() ? " " + d.getFullYear() : "") : ""; }
  function hhmm(d) { return pad2(d.getHours()) + ":" + pad2(d.getMinutes()); }
  // minutes `zone` is ahead of UTC at the instant ms (Intl does the tz database work)
  function tzOffset(zone, ms) {
    var key = "tz:" + zone;
    var f = fmtCache[key] || (fmtCache[key] = new Intl.DateTimeFormat("en-US", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }));
    var o = {};
    f.formatToParts(new Date(ms)).forEach(function (p) { o[p.type] = p.value; });
    var asUTC = Date.UTC(+o.year, +o.month - 1, +o.day, (+o.hour) % 24, +o.minute, +o.second);
    return Math.round((asUTC - Math.floor(ms / 1000) * 1000) / 60000);
  }
  // the deadline's instant (ms): AoE = UTC-12, UTC, the viewer's own zone, or an IANA zone; no time = the end of that day
  function instantOf(dl) {
    var p = dl && ymd(dl.date);
    if (!p) return NaN;
    var t = /^(\d{2}):(\d{2})$/.exec(dl.time || ""), hh = t ? +t[1] : 23, mm = t ? +t[2] : 59, ss = t ? 0 : 59;
    var tz = dl.tz || "AoE", wall = Date.UTC(p[0], p[1] - 1, p[2], hh, mm, ss);
    if (tz === "AoE") return wall + 12 * HOUR;
    if (tz === "UTC") return wall;
    if (tz === "local") return new Date(p[0], p[1] - 1, p[2], hh, mm, ss).getTime();   // Date resolves a DST edge the same way
    try { return zoneWall(tz, wall); }
    catch (e) { return wall + 12 * HOUR; }
  }
  // the instant whose wall-clock time in `zone` is `wall` (ms, read as UTC), resolved as PEP 495's fold=0 does (zoneinfo,
  // so the .ics export agrees): an ambiguous time (clocks go back) is the earlier instant, a skipped one (clocks go
  // forward) is read with the offset in force before the change
  function zoneWall(zone, wall) {
    var before = tzOffset(zone, wall - DAY) * 60000, after = tzOffset(zone, wall + DAY) * 60000;
    var a = wall - before, b = wall - after;
    if (tzOffset(zone, a) * 60000 === before) return a;
    if (tzOffset(zone, b) * 60000 === after) return b;
    return a;
  }
  function zoneShort(tz, at) {
    if (!tz || tz === "AoE") return "AoE";
    if (tz === "UTC") return "UTC";
    if (tz === "local") return "your time";
    try {
      var parts = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "short" }).formatToParts(new Date(at));
      for (var i = 0; i < parts.length; i++) if (parts[i].type === "timeZoneName") return parts[i].value;
    } catch (e) {}
    return tz;
  }
  function fmtLocal(ms) { var d = new Date(ms); return fmtDayD(d) + ", " + hhmm(d); }
  // the instant to name the deadline's zone at: the deadline's own, except for a wall time the clocks skipped
  // ("02:30" on the night they go forward), which was read with the offset before the change, so it is named by that
  function nameAt(dl, at) {
    var p = ymd(dl.date), t = /^(\d{2}):(\d{2})$/.exec(dl.time || "");
    if (!p || !dl.tz || /^(AoE|UTC|local)$/.test(dl.tz)) return at;
    var wall = Date.UTC(p[0], p[1] - 1, p[2], t ? +t[1] : 23, t ? +t[2] : 59, t ? 0 : 59);
    try { return tzOffset(dl.tz, at) * 60000 === wall - at ? at : at - DAY; } catch (e) { return at; }
  }
  function fmtDeadline(dl) { var at = instantOf(dl); return fmtDay(dl.date) + (dl.time ? ", " + dl.time + " " + zoneShort(dl.tz, nameAt(dl, at)) : ""); }
  function relIn(ms) {
    if (ms <= 0) { var ago = -ms; return ago < DAY ? "passed today" : "passed " + plural(Math.floor(ago / DAY), "day") + " ago"; }
    if (ms < HOUR) return "in under an hour";
    if (ms < 2 * DAY) return "in " + Math.floor(ms / HOUR) + " h";
    return "in " + Math.floor(ms / DAY) + " days";
  }
  // DESIGN.md §4.5: the countdown badge, by the time left to the deadline instant
  function countdown(p, now) {
    if (!p.deadline) return null;
    var at = instantOf(p.deadline), ms = at - now, d = Math.floor(ms / DAY);
    if (!(ms > 0)) return { cls: "passed", text: "Passed", at: at, ms: ms };
    if (ms < HOUR) return { cls: "urgent", text: "Due now", at: at, ms: ms };
    if (ms < 2 * DAY) return { cls: "urgent", text: Math.floor(ms / HOUR) + " h left", at: at, ms: ms };
    if (d <= 7) return { cls: "near", text: d + " days", at: at, ms: ms };
    if (d <= 30) return { cls: "mid", text: d + " days", at: at, ms: ms };
    return { cls: "far", text: "in " + Math.round(ms / (7 * DAY)) + " wk", at: at, ms: ms };
  }
  function cdTitle(p, cd) {
    var dl = p.deadline, at = cd.at, mine = dl.tz === "local" ? "" : " (" + fmtLocal(at) + " your time)";
    var left = cd.ms > 0 ? (cd.ms < 2 * DAY ? Math.floor(cd.ms / HOUR) + " h left" : Math.floor(cd.ms / DAY) + " days, " + Math.floor((cd.ms % DAY) / HOUR) + " h left") : "passed";
    return (dl.label || "Deadline") + ": " + fmtDeadline(dl) + mine + " · " + left;
  }
  // DESIGN.md §4.5: an item's date chip
  function dueInfo(t, today) {
    if (!t.due) return null;
    var n = diffDays(today, t.due);
    if (t.done) return { cls: "is-done", text: fmtShort(t.due), n: n };
    if (n < 0) return { cls: "is-overdue", text: (-n) + "d overdue", n: n };
    if (n === 0) return { cls: "is-today", text: "Today", n: n };
    if (n === 1) return { cls: "is-tomorrow", text: "Tomorrow", n: n };
    if (n <= 7) return { cls: "is-soon", text: wdName(dateOf(t.due)) + " · " + n + "d", n: n };
    return { cls: "is-far", text: fmtShort(t.due), n: n };
  }

  // =========================================================================== people and links
  var HONORIFIC = /^(dr|prof|mr|mrs|ms|mx|sir)\.?$/i;
  function initials(name) {
    var w = String(name || "").trim().split(/\s+/).filter(function (x) { return x && !HONORIFIC.test(x); });
    if (!w.length) w = String(name || "?").trim().split(/\s+/);
    var a = (w[0] || "?").charAt(0), b = w.length > 1 ? w[w.length - 1].charAt(0) : "";
    return (a + b).toUpperCase();
  }
  function hash(s) { var x = 0; s = String(s); for (var i = 0; i < s.length; i++) x = (x * 31 + s.charCodeAt(i)) | 0; return Math.abs(x); }
  function avatar(a) {
    if (!a) return h("span", { class: "pj-av is-none", "aria-hidden": "true" });
    if (a === "me") { var me = App.board && App.board.me; return h("span", { class: "pj-av is-me", "aria-hidden": "true", text: me ? initials(me) : null }, me ? null : [icon("me", 12)]); }
    // four looks picked by a stable hash of the name, each with AA-contrast initials: two solid greys, a ring, a hairline
    return h("span", { class: "pj-av v" + (hash(norm(a)) % 4), "aria-hidden": "true", text: initials(a) });
  }
  function whoLabel(a) { return a === "me" ? "Me" : a; }
  function whoLong(a) { var b = App.board || {}; return a === "me" ? (b.me ? "you (" + b.me + ")" : "you") : a; }
  var LINK_KINDS = [
    [/(^|\.)overleaf\.com$/, "leaf", "Overleaf"], [/(^|\.)github\.com$/, "branch", "GitHub"], [/(^|\.)gitlab\.com$/, "branch", "GitLab"],
    [/(^|\.)arxiv\.org$/, "doc", "arXiv"], [/(^|\.)openreview\.net$/, "doc", "OpenReview"], [/^docs\.google\.com$/, "doc", "Google Docs"],
    [/^drive\.google\.com$/, "folder", "Drive"], [/(^|\.)wandb\.ai$/, "chart", "W&B"], [/(^|\.)notion\.(so|site)$/, "doc", "Notion"],
    [/(^|\.)slack\.com$/, "chat", "Slack"]
  ];
  function hostOf(url) { try { return new URL(url).hostname.toLowerCase().replace(/^www\./, ""); } catch (e) { return ""; } }
  function linkKind(url) {
    var host = hostOf(url);
    for (var i = 0; i < LINK_KINDS.length; i++) if (LINK_KINDS[i][0].test(host)) return { icon: LINK_KINDS[i][1], label: LINK_KINDS[i][2] };
    return { icon: "link", label: host.slice(0, 40) };
  }
  // hrefs only http(s), parsed, no credentials (the server enforces the same)
  function safeHref(url) {
    url = String(url || "").trim();
    if (!/^https?:\/\//i.test(url) || /[\s\\]/.test(url)) return null;
    try { var u = new URL(url); if (!u.hostname || u.username || u.password) return null; return u.href; } catch (e) { return null; }
  }

  // =========================================================================== board operations (pure; the demo's "server" and the optimistic copy)
  function bad(msg) { var e = new Error(msg); e.status = 400; return e; }
  function gone(msg) { var e = new Error(msg); e.status = 404; return e; }
  function txt(v, what, max, req) { var s = v == null ? "" : String(v).trim(); if (req && !s) throw bad(what + " cannot be empty"); if (s.length > max) throw bad(what + " is longer than " + max + " characters"); return s; }
  function findP(b, pid) { for (var i = 0; i < b.projects.length; i++) if (b.projects[i].id === pid) return b.projects[i]; return null; }
  function locate(b, tid) {
    for (var i = 0; i < b.projects.length; i++) { var ts = b.projects[i].tasks; for (var j = 0; j < ts.length; j++) if (ts[j].id === tid) return { p: b.projects[i], i: j, t: ts[j] }; }
    return null;
  }
  var Ops = {
    p: function (b, pid) { var p = findP(b, pid); if (!p) throw gone("no such project"); return p; },
    t: function (b, tid) { var r = locate(b, tid); if (!r) throw gone("no such item"); return r; },
    who: function (b, v) {
      var n = txt(v, "a name", 40);
      if (!n) return "";
      if (n.toLowerCase() === "me") return "me";
      for (var i = 0; i < b.people.length; i++) if (b.people[i].toLowerCase() === n.toLowerCase()) return b.people[i];
      b.people.push(n);
      return n;
    },
    links: function (v) { return (v || []).map(function (l) { var u = String(l.url || "").trim(); if (!safeHref(u)) throw bad("a link must start with http:// or https://"); return { label: String(l.label || "").trim() || linkKind(u).label, url: u }; }); },
    deadline: function (v) { return v ? { label: String(v.label || "").trim(), date: v.date, time: v.time || "", tz: v.tz || "AoE" } : null; },
    stages: function (v) {
      var out = (v || []).map(function (s) { return { id: ID.test(s.id || "") ? s.id : "s-" + hex8(), label: txt(s.label, "a stage label", 60, true), date: s.date }; });
      out.sort(function (a, c) { return a.date < c.date ? -1 : a.date > c.date ? 1 : 0; });
      return out;
    },
    createProject: function (b, body, id, now) {
      var p = { id: id, name: txt(body.name, "the project name", 120, true), venue: txt(body.venue, "the venue", 60), links: Ops.links(body.links), deadline: Ops.deadline(body.deadline),
                stages: Ops.stages(body.stages), start: body.start || todayISO(), archived: false, created: now, updated: now, tasks: [] };
      b.projects.push(p);
      return p;
    },
    patchProject: function (b, pid, body, now) {
      var p = Ops.p(b, pid);
      if ("name" in body) p.name = txt(body.name, "the project name", 120, true);
      if ("venue" in body) p.venue = txt(body.venue, "the venue", 60);
      if ("links" in body) p.links = Ops.links(body.links);
      if ("deadline" in body) p.deadline = Ops.deadline(body.deadline);
      if ("stages" in body) p.stages = Ops.stages(body.stages);
      if ("start" in body) p.start = body.start;
      if ("archived" in body) p.archived = !!body.archived;
      p.updated = now;
    },
    order: function (b, ids) {
      var m = {}, out = [];
      b.projects.forEach(function (p) { m[p.id] = p; });
      ids.forEach(function (i) { if (m[i]) { out.push(m[i]); delete m[i]; } });
      b.projects.forEach(function (p) { if (m[p.id]) out.push(p); });
      b.projects = out;
    },
    deleteProject: function (b, pid) { var p = Ops.p(b, pid), i = b.projects.indexOf(p); b.projects.splice(i, 1); return { item: p, index: i }; },
    createTask: function (b, pid, body, id, now) {
      var p = Ops.p(b, pid);
      var t = { id: id, text: txt(body.text, "the item", 500, true), done: false, done_at: null, assignee: Ops.who(b, body.assignee), due: body.due || null, note: String(body.note || ""), created: now };
      var at = body.index == null ? p.tasks.length : clamp(body.index, 0, p.tasks.length);
      p.tasks.splice(at, 0, t); p.updated = now;
      return t;
    },
    patchTask: function (b, tid, body, now) {
      var r = Ops.t(b, tid), t = r.t;
      if ("text" in body) t.text = txt(body.text, "the item", 500, true);
      if ("done" in body) { if (body.done && !t.done) t.done_at = now; else if (!body.done) t.done_at = null; t.done = !!body.done; }
      if ("assignee" in body) t.assignee = Ops.who(b, body.assignee);
      if ("due" in body) t.due = body.due || null;
      if ("note" in body) t.note = String(body.note || "").trim();
      r.p.updated = now;
    },
    moveTask: function (b, tid, pid, index) {
      var r = Ops.t(b, tid), dst = Ops.p(b, pid);
      r.p.tasks.splice(r.i, 1);
      dst.tasks.splice(clamp(index, 0, dst.tasks.length), 0, r.t);
    },
    deleteTask: function (b, tid) { var r = Ops.t(b, tid); r.p.tasks.splice(r.i, 1); return { item: r.t, project: r.p.id, index: r.i }; },
    settings: function (b, body) {
      if ("me" in body) b.me = txt(body.me, "your name", 40);
      if ("people" in body) {
        var seen = {}, out = [];
        body.people.forEach(function (n) { n = txt(n, "a name", 40, true); var k = n.toLowerCase(); if (k === "me" || seen[k]) return; seen[k] = 1; out.push(n); });
        b.people = out;
      }
    }
  };

  // =========================================================================== data sources
  function api(method, path, body) {
    var opts = { method: method, headers: { "Accept": "application/json" }, cache: "no-store", credentials: "same-origin" };
    if (method === "POST") { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body || {}); }
    return fetch(path, opts).then(function (r) {
      return r.text().then(function (t) {
        var j = {};
        try { j = t ? JSON.parse(t) : {}; } catch (e) { j = { error: (t || r.statusText).slice(0, 200) }; }
        if (!r.ok) { var err = new Error(j.error || (r.status + " " + r.statusText)); err.status = r.status; throw err; }
        return j;
      });
    });
  }
  function LiveSource() {
    return {
      mode: "live",
      health: function () { return api("GET", "/api/health"); },
      load: function () { return api("GET", "/api/board").then(function (j) { if (!j || !j.board) throw new Error("the server sent no board"); return j.board; }); },
      call: function (path, body) { return api("POST", path, body); },
      exportUrl: function (f) { return "/api/export?format=" + f; }
    };
  }
  // the sample board, run in memory: the same routes as the server, the same operations as the optimistic copy
  function DemoSource(raw) {
    var b = clone(raw), n = raw.anchor && validISO(raw.anchor) ? diffDays(raw.anchor, todayISO()) : 0, secs = n * 86400;
    function sd(d) { return d && validISO(d) ? addDays(d, n) : d; }
    delete b.anchor;
    b.trash = []; b.rev = b.rev || 1; b.people = b.people || []; b.me = b.me || "";
    b.projects.forEach(function (p) {
      p.start = sd(p.start); if (p.deadline) p.deadline.date = sd(p.deadline.date);
      (p.stages || []).forEach(function (s) { s.date = sd(s.date); });
      p.created += secs; p.updated += secs;
      p.tasks.forEach(function (t) { t.due = sd(t.due); t.created += secs; if (t.done_at) t.done_at += secs; });
    });
    function pub() { var o = clone(b); delete o.trash; o.trash_count = b.trash.length; return o; }
    function newId(k) { var i; do { i = k + "-" + hex8(); } while (JSON.stringify(b).indexOf(i) >= 0); return i; }
    function trash(kind, r) { var x = { id: newId("x"), kind: kind, item: r.item, project: r.project, index: r.index }; b.trash.push(x); if (b.trash.length > 50) b.trash.shift(); return x.id; }
    function route(path, body) {
      var m, now = nowS(), res = {};
      if (path === "/api/projects") { res.id = newId("p"); Ops.createProject(b, body, res.id, now); }
      else if (path === "/api/projects/order") Ops.order(b, body.ids || []);
      else if ((m = /^\/api\/projects\/(p-[0-9a-f]{8})$/.exec(path))) Ops.patchProject(b, m[1], body, now);
      else if ((m = /^\/api\/projects\/(p-[0-9a-f]{8})\/delete$/.exec(path))) res.trash_id = trash("project", Ops.deleteProject(b, m[1]));
      else if ((m = /^\/api\/projects\/(p-[0-9a-f]{8})\/tasks$/.exec(path))) { res.id = newId("t"); Ops.createTask(b, m[1], body, res.id, now); }
      else if ((m = /^\/api\/tasks\/(t-[0-9a-f]{8})$/.exec(path))) Ops.patchTask(b, m[1], body, now);
      else if ((m = /^\/api\/tasks\/(t-[0-9a-f]{8})\/move$/.exec(path))) Ops.moveTask(b, m[1], body.project, body.index);
      else if ((m = /^\/api\/tasks\/(t-[0-9a-f]{8})\/delete$/.exec(path))) res.trash_id = trash("task", Ops.deleteTask(b, m[1]));
      else if ((m = /^\/api\/trash\/(x-[0-9a-f]{8})\/restore$/.exec(path))) {
        var x = null; b.trash.forEach(function (e) { if (e.id === m[1]) x = e; });
        if (!x) throw gone("nothing to restore");
        if (x.kind === "task") { var dst = findP(b, x.project); if (!dst) { var c = new Error("the project this item was in has been deleted; restore the project first"); c.status = 409; throw c; } dst.tasks.splice(clamp(x.index, 0, dst.tasks.length), 0, x.item); }
        else b.projects.splice(clamp(x.index, 0, b.projects.length), 0, x.item);
        b.trash.splice(b.trash.indexOf(x), 1);
      }
      else if (path === "/api/settings") Ops.settings(b, body);
      else throw gone("not found");
      b.rev++;
      res.board = pub();
      return res;
    }
    return {
      mode: "demo",
      health: function () { return api("GET", "/api/health").catch(function () { return {}; }); },
      load: function () { return Promise.resolve(pub()); },
      call: function (path, body) { try { return Promise.resolve(route(path, clone(body || {}))); } catch (e) { return Promise.reject(e); } },
      exportUrl: null
    };
  }

  // =========================================================================== app state, sync of edits
  var App = {
    src: null, board: null, now: Date.now(), today: todayISO(),
    f: { q: "", who: "all", hideDone: false, archived: false },
    holds: {}, dirty: false, queued: null, inflight: 0, latest: null, mseq: 0, chain: Promise.resolve(), ticks: {},
    cols: {}, order: [], sticky: {}, doneOpen: {}, refocus: null, seq: 0, undo: null, offline: false
  };
  function busy() { for (var k in App.holds) if (App.holds[k]) return true; return false; }
  // an inline editor, popover, dialog, drag, pending tick or a pointer press holds re-renders back; they run when the
  // last one lets go
  function hold(name, on) {
    if (on) { App.holds[name] = true; return; }
    delete App.holds[name];
    if (!busy()) flush();
  }
  function flush() {
    var q = App.queued; App.queued = null;
    if (q && q.at === App.mseq && !App.inflight) { App.board = q.board; App.dirty = true; }   // only if no edit came after it
    if (App.dirty) { App.dirty = false; render(); }
  }
  function setBoard(b) {
    App.board = b;
    if (busy()) { App.dirty = true; return; }
    render();
  }
  // every mutation goes out one at a time, in the order it was made (two quick edits of one item cannot overtake each
  // other on the wire). `body` is an object, or a function giving one (or a promise of one) at send time: the edits that
  // rewrite a whole list (links, people, the column order) build it from a board fetched just then, so they never undo
  // a change another tab made since this one last polled. A null body sends nothing.
  function call(path, body) {
    App.mseq++;
    var p = App.chain.then(function () { return typeof body === "function" ? body() : body; }).then(function (bd) {
      if (bd == null) { var e = new Error("nothing to send"); e.skip = true; throw e; }
      return App.src.call(path, bd);
    });
    App.chain = p.then(function () {}, function () {});
    return p;
  }
  // a board fetched for an edit to build on (the live one in the demo)
  function fresh() { return App.src.load(); }
  // an edit: apply it to a copy at once (optimistic), send it, take the server's board when every pending edit has answered
  function send(path, body, local, opts) {
    opts = opts || {};
    if (local && App.board) {
      var b = clone(App.board);
      try { local(b); } catch (e) { toast(cap(e.message), null, { error: true }); return Promise.reject(e); }
      setBoard(b);
    }
    App.inflight++;
    return call(path, body).then(function (res) {
      App.inflight--; App.mseq++;
      if (opts.before) opts.before(res);
      if (res && res.board && (!App.latest || res.board.rev >= App.latest.rev)) App.latest = res.board;
      if (!App.inflight && App.latest) { var l = App.latest; App.latest = null; App.queued = null; setBoard(l); }
      return res;
    }, function (e) {
      App.inflight--; App.mseq++;
      if (!opts.quiet && !e.skip) toast(cap(e.message || "That did not save."), null, { error: true });
      if (!App.inflight) { App.latest = null; refetch(); }
      throw e;
    });
  }
  // a board fetched while an edit was sent or answered is older than that edit's answer: it is dropped, never shown
  function adoptLoaded(b, at) {
    if (App.inflight || App.mseq !== at) return;
    if (busy()) { App.queued = { board: b, at: at }; App.dirty = true; return; }
    setBoard(b);
  }
  function refetch() {
    if (!App.src) return Promise.resolve();
    var at = App.mseq;
    return App.src.load().then(function (b) { adoptLoaded(b, at); }, function () {});
  }
  function poll() {
    if (!App.src || App.src.mode !== "live" || !App.board || App.inflight || doc.hidden) return;
    var at = App.mseq;
    App.src.load().then(function (b) { if (App.board && b.rev !== App.board.rev) adoptLoaded(b, at); }, function () {});
  }

  // =========================================================================== toast, announcements
  var toastT = null;
  function hideToast() {
    var t = $("toast"); clearTimeout(toastT); t.classList.remove("show");
    if (t.contains(doc.activeElement)) doc.activeElement.blur();
    setTimeout(function () { if (!t.classList.contains("show")) t.hidden = true; }, 200);
  }
  function toast(msg, action, opts) {
    opts = opts || {};
    var t = $("toast"); t.textContent = ""; t.classList.toggle("is-err", !!opts.error);
    t.appendChild(h("span", { class: "toast-msg", text: msg }));
    if (action) {
      var b = h("button", { class: "toast-act", type: "button", text: action.label });
      b.addEventListener("click", function () { hideToast(); action.fn(); });
      t.appendChild(b);
    }
    t.hidden = false;
    requestAnimationFrame(function () { t.classList.add("show"); });
    clearTimeout(toastT); toastT = setTimeout(hideToast, opts.ms || (action ? 6000 : opts.error ? 5200 : 3200));
  }
  function announce(msg) { var l = $("live"); l.textContent = ""; setTimeout(function () { l.textContent = msg; }, 40); }
  function undoable(msg, xid) {
    if (!xid) return;
    App.undo = { xid: xid, until: Date.now() + 6000 };
    toast(msg, { label: "Undo", fn: function () { App.undo = null; restore(xid); } }, { ms: 6000 });
  }
  function restore(xid) {
    return send("/api/trash/" + xid + "/restore", {}).then(function () { announce("Restored."); }, function () {});
  }

  // =========================================================================== the model behind one render
  function projLabel(p) { return p.venue || p.name; }
  function matchTask(t, q) { return norm(t.text).indexOf(q) >= 0 || norm(t.note).indexOf(q) >= 0 || (t.assignee && norm(whoLabel(t.assignee)).indexOf(q) >= 0); }
  function buildModel() {
    var b = App.board, f = App.f, q = norm(f.q.trim()), who = f.who, now = App.now;
    var active = [], archived = [], st = { active: 0, open: 0, yours: 0, next: null, people: {} };
    b.projects.forEach(function (p) {
      if (p.archived) { archived.push(p); return; }
      active.push(p);
      p.tasks.forEach(function (t) {
        if (t.done) return;
        st.open++;
        if (t.assignee === "me") st.yours++; else if (t.assignee) st.people[t.assignee] = (st.people[t.assignee] || 0) + 1;
      });
      if (p.deadline) { var at = instantOf(p.deadline); if (at > now && (!st.next || at < st.next.at)) st.next = { p: p, at: at }; }
    });
    st.active = active.length;
    var cols = [], filtering = !!q || who !== "all";
    b.projects.forEach(function (p) {
      if (p.archived && !f.archived) return;
      var pm = !!q && (norm(p.name).indexOf(q) >= 0 || norm(p.venue).indexOf(q) >= 0);
      var open = [], done = [];
      p.tasks.forEach(function (t) {
        var ok = App.sticky[t.id] || ((who === "all" || t.assignee === who) && (!q || pm || matchTask(t, q)));
        if (ok) (t.done ? done : open).push(t);
      });
      if (filtering && !pm && !open.length && !done.length) return;
      cols.push({ p: p, open: open, done: done, pm: pm });
    });
    return { st: st, active: active, archivedN: archived.length, cols: cols, filtering: filtering, q: q };
  }

  // =========================================================================== render
  function render() {
    if (!App.board) return;
    var ae = doc.activeElement, fk = ae && ae.getAttribute ? ae.getAttribute("data-fk") : null;
    App.now = Date.now(); App.today = todayISO();
    var m = buildModel();
    // a person filter outlives the name: it stays while the name is a collaborator or still has open items (removing
    // someone from the list keeps their items assigned, and the toolbar keeps their chip)
    if (App.f.who !== "all" && App.f.who !== "me" && App.board.people.indexOf(App.f.who) < 0 && !m.st.people[App.f.who]) { App.f.who = "all"; m = buildModel(); }
    if (!m.archivedN && App.f.archived) { App.f.archived = false; m = buildModel(); }
    App.qn = m.q;
    renderSummary(m);
    renderToolbar(m);
    renderBoard(m);
    renderHorizon(m);
    // keep keyboard focus where it was (rows and controls carry a data-fk key that survives a rebuild)
    var lost = !doc.activeElement || doc.activeElement === doc.body || (ae && !doc.contains(ae));
    if (lost) {
      var keys = (fk ? [fk] : []).concat(App.refocus || []);
      for (var i = 0; i < keys.length; i++) {
        var el = doc.querySelector('[data-fk="' + (win.CSS && CSS.escape ? CSS.escape(keys[i]) : keys[i]) + '"]');
        if (el && el.offsetParent !== null) { el.focus({ preventScroll: true }); break; }
      }
    }
    App.refocus = null;
  }

  function renderSummary(m) {
    var s = $("summary"), st = m.st;
    s.textContent = "";
    var none = !App.board.projects.length, ex = $("export-btn");          // the empty board's card says it all, and there is nothing to export
    if (!App.offline) { ex.disabled = none; ex.title = none ? "Nothing to export yet" : "Export the board"; }
    if (none) return;
    function b(x) { return h("b", { text: String(x) }); }
    function sep() { return h("span", { class: "sep", "aria-hidden": "true", text: "·" }); }
    var kids = [b(st.active), " active", sep(), b(st.open), " open " + (st.open === 1 ? "item" : "items"), sep(), b(st.yours), " yours"];
    if (st.next) {
      var link = h("button", { class: "pj-summary-link", type: "button", text: short(projLabel(st.next.p), 32) });
      link.addEventListener("click", function () { focusColumn(st.next.p.id, true); });
      kids.push(sep(), "next deadline: ", link, " " + relIn(st.next.at - App.now));
    }
    kids.forEach(function (k) { s.appendChild(typeof k === "string" ? doc.createTextNode(k) : k); });
  }

  function renderToolbar(m) {
    var bar = $("toolbar"), any = App.board.projects.length > 0;
    bar.hidden = !any;
    if (!any) return;
    var seg = $("people-filter"), cur = App.f.who, st = m.st;
    seg.textContent = "";
    var opts = [["all", "Everyone", null], ["me", "Me", st.yours]];
    var names = App.board.people.filter(function (n) { return st.people[n] || n === cur; });
    Object.keys(st.people).forEach(function (n) { if (names.indexOf(n) < 0) names.push(n); });
    names.forEach(function (n) { opts.push([n, n, st.people[n] || 0]); });
    opts.forEach(function (o) {
      var btn = h("button", { type: "button", "aria-pressed": cur === o[0] ? "true" : "false", "data-fk": "who-filter:" + o[0], title: o[0] === "all" ? "Show everyone's items" : "Show only " + (o[0] === "me" ? "your" : o[1] + "'s") + " items" },
        [h("span", { text: o[1] }), o[2] != null ? h("span", { class: "n", text: String(o[2]) }) : null]);
      btn.addEventListener("click", function () { setFilter({ who: cur === o[0] && o[0] !== "all" ? "all" : o[0] }); });
      seg.appendChild(btn);
    });
    $("hide-done").checked = App.f.hideDone;
    var ab = $("archived-btn");
    ab.hidden = !m.archivedN;
    ab.textContent = "Archived (" + m.archivedN + ")";
    ab.setAttribute("aria-pressed", App.f.archived ? "true" : "false");
    ab.title = App.f.archived ? "Hide archived projects" : "Show archived projects";
    $("search").closest(".pj-search").classList.toggle("has-q", !!App.f.q);
  }
  function setFilter(patch) {
    Object.keys(patch).forEach(function (k) { App.f[k] = patch[k]; });
    App.sticky = {};
    lsSet("filters", JSON.stringify({ hideDone: App.f.hideDone, archived: App.f.archived }));   // view preferences only: a reload starts on everyone's items
    render();
  }

  // ---------------------------------------------------------------- the board
  function renderBoard(m) {
    var board = $("board"), state = $("board-state"), b = App.board;
    var keep = board.scrollLeft;
    var stateKind = !b.projects.length ? "empty" : !m.cols.length ? (m.filtering ? "nomatch" : "archived") : null;
    if (stateKind) { showState(stateKind); board.hidden = true; } else { state.hidden = true; state.textContent = ""; state.removeAttribute("data-kind"); board.hidden = false; }
    var seen = {}, order = [];
    m.cols.forEach(function (c) {
      var rec = App.cols[c.p.id] || (App.cols[c.p.id] = makeColumn(c.p.id));
      fillColumn(rec, c);
      seen[c.p.id] = true; order.push(c.p.id);
    });
    Object.keys(App.cols).forEach(function (id) {
      if (seen[id]) return;
      var rec = App.cols[id]; if (rec.ro) rec.ro.disconnect(); rec.el.remove(); delete App.cols[id];
    });
    // DOM order = board order; move only what is out of place (moving a node blurs it)
    for (var i = 0; i < order.length; i++) { var el = App.cols[order[i]].el; if (board.children[i] !== el) board.insertBefore(el, board.children[i] || null); }
    board.classList.toggle("is-filtered", m.filtering);
    var ghost = App.ghost || (App.ghost = makeGhost());
    if (board.lastElementChild !== ghost) board.appendChild(ghost);
    App.order = order;
    board.scrollLeft = keep;
    order.forEach(function (id) { drawRail(App.cols[id]); });
  }
  function makeGhost() {
    var g = h("button", { class: "pj-newcol", type: "button", "data-fk": "ghost", "aria-label": "New project" }, [
      h("span", { class: "pj-newcol-plus", "aria-hidden": "true" }, [icon("plus", 14)]),
      h("span", { text: "New project" }), h("span", { class: "pj-newcol-sub", text: "A paper, its venue and its deadline" })]);
    g.addEventListener("click", function () { Dialog.open(null, { ret: g }); });
    return g;
  }
  function boardArt() {
    var s = sv("svg", { class: "pj-card-art", viewBox: "0 0 168 84", width: 168, height: 84, "aria-hidden": "true", focusable: "false" });
    function col(x, ink, close) {
      sv("rect", { x: x, y: 4, width: 48, height: 76, rx: 6, class: "art-col" }, s);
      sv("rect", { x: x + 8, y: 11, width: 18, height: 2.5, rx: 1.25, class: "art-line is-dark" }, s);
      sv("rect", { x: x + 8, y: 17, width: 30, height: 3.5, rx: 1.75, class: "art-line is-dark" }, s);
      var X = x + 9, y0 = 30, y1 = 72, yt = y0 + (y1 - y0) * ink;
      sv("line", { x1: X, x2: X, y1: y0, y2: yt, class: "art-ink" }, s);
      sv("line", { x1: X, x2: X, y1: yt, y2: y1, class: close ? "art-dash" : "art-hair" }, s);
      sv("circle", { cx: X, cy: yt, r: 3.6, class: "art-halo" }, s);
      sv("circle", { cx: X, cy: yt, r: 2, class: "art-fill" }, s);
      sv("path", { d: "M" + X + " " + (y1 - 3) + "l3 3-3 3-3-3z", class: "art-fill" }, s);
      [33, 43, 53].forEach(function (y, i) {
        sv("circle", { cx: x + 19, cy: y, r: 2.6, class: "art-ring" }, s);
        sv("rect", { x: x + 25, y: y - 1.5, width: [16, 12, 15][i], height: 3, rx: 1.5, class: "art-line" }, s);
      });
    }
    col(4, .62, true); col(60, .3, false);
    sv("rect", { x: 116, y: 4, width: 48, height: 46, rx: 6, class: "art-col is-ghost" }, s);
    sv("path", { d: "M140 21v12M134 27h12", class: "art-ink" }, s);
    return s;
  }
  function showState(kind) {
    var box = $("board-state");
    if (box.getAttribute("data-kind") === kind && kind !== "nomatch") { box.hidden = false; return; }
    box.textContent = ""; box.setAttribute("data-kind", kind); box.hidden = false;
    var card = h("div", { class: "pj-card" });
    if (kind === "empty") {
      var newBtn = h("button", { class: "btn primary", type: "button", "data-fk": "empty-new" }, [icon("plus", 13), "New project"]);
      newBtn.addEventListener("click", function () { Dialog.open(null, { ret: newBtn }); });
      card.append(boardArt(), h("h2", { text: "Your research board" }),
        h("p", { text: "One column per paper: its venue, links and deadline on top, the action items that get it there below, and a timeline that shows how close the deadline is." }),
        h("div", { class: "pj-card-actions" }, [newBtn, h("a", { class: "btn", href: "./?demo=1", text: "See an example" })]));
    } else if (kind === "archived") {
      var show = h("button", { class: "btn primary", type: "button", "data-fk": "state-primary" }, ["Show archived"]);
      show.addEventListener("click", function () { setFilter({ archived: true }); });
      var nb = h("button", { class: "btn", type: "button" }, [icon("plus", 13), "New project"]);
      nb.addEventListener("click", function () { Dialog.open(null, { ret: nb }); });
      card.append(h("span", { class: "eyebrow", text: "All done" }), h("h2", { text: "Every project is archived" }),
        h("p", { text: "Archived projects keep their items and timelines. Show them, or start the next paper." }), h("div", { class: "pj-card-actions" }, [show, nb]));
    } else if (kind === "nomatch") {
      var clear = h("button", { class: "btn", type: "button", text: "Clear the filters", "data-fk": "state-primary" });
      clear.addEventListener("click", function () { $("search").value = ""; setFilter({ q: "", who: "all" }); $("search").focus(); });
      var what = App.f.q.trim() ? "Nothing matches “" + short(App.f.q.trim(), 40) + "”" + (App.f.who !== "all" ? " for " + whoLabel(App.f.who) : "") + "." : "Nothing is assigned to " + whoLabel(App.f.who) + ".";
      card.append(h("span", { class: "eyebrow", text: "No matches" }), h("h2", { text: "Nothing to show" }), h("p", { text: what + " Search looks at item text, notes, people, project names and venues." }),
        h("div", { class: "pj-card-actions" }, [clear]));
    } else if (kind === "offline") {
      var reload = h("button", { class: "btn primary", type: "button", text: "Reload" });
      reload.addEventListener("click", function () { location.reload(); });
      var disk = location.protocol === "file:";                            // opened from disk: no API, and no demo either
      card.append(h("span", { class: "eyebrow", text: "No server" }), h("h2", { text: "The board needs its server" }),
        disk ? h("p", null, ["This page was opened as a file. Start the board with ", h("code", { text: "uv run harness projects" }), " and open the address it prints."])
             : h("p", null, ["Start it with ", h("code", { text: "uv run harness projects" }), ", then reload."]),
        h("div", { class: "pj-card-actions" }, disk ? [] : [reload, h("a", { class: "btn", href: "./?demo=1", text: "See an example" })]));
    }
    box.appendChild(card);
  }

  // ---------------------------------------------------------------- a column
  function makeColumn(pid) {
    var rec = { pid: pid, p: null, c: null };
    rec.el = h("section", { class: "pj-col", "data-pid": pid, "aria-labelledby": "pj-name-" + pid });
    rec.head = h("header", { class: "pj-head" });
    rec.body = h("div", { class: "pj-body" });
    rec.svg = sv("svg", { class: "pj-rail", "aria-hidden": "true", focusable: "false" });
    rec.list = h("ul", { class: "pj-list" });
    rec.doneBox = h("div", { class: "pj-done" });
    rec.add = makeAdd(rec);
    rec.body.append(rec.svg, rec.list, rec.doneBox, rec.add.el);
    rec.el.append(rec.head, rec.body);
    if (win.ResizeObserver) { rec.ro = new ResizeObserver(function () { drawRail(rec); }); rec.ro.observe(rec.body); }
    return rec;
  }
  function fillColumn(rec, c) {
    var p = c.p;
    rec.p = p; rec.c = c;
    rec.el.classList.toggle("is-archived", !!p.archived);
    rec.head.textContent = "";
    buildHead(rec, c);
    rec.list.textContent = "";
    rec.list.setAttribute("aria-label", "Action items for " + p.name);
    c.open.forEach(function (t) { rec.list.appendChild(itemRow(t, p, rec)); });
    buildDone(rec, c);
    rec.add.sync();
  }
  function buildHead(rec, c) {
    var p = c.p, head = rec.head, cd = countdown(p, App.now);
    var grip = h("button", { class: "pj-grip pj-cgrip", type: "button", tabindex: "-1", "aria-hidden": "true", title: "Drag to move the column" }, [gripIcon()]);
    grip.addEventListener("pointerdown", function (e) { Drag.colDown(e, rec); });
    var row = h("div", { class: "pj-head-row" });
    if (p.venue) row.appendChild(h("span", { class: "pj-venue", text: p.venue, title: p.venue }));
    row.appendChild(h("span", { class: "spacer" }));
    if (p.archived) row.appendChild(h("span", { class: "badge pj-cd is-arch", text: "Archived" }));
    else if (cd) row.appendChild(h("span", { class: "badge pj-cd is-" + cd.cls, text: cd.text, title: cdTitle(p, cd) }));
    var more = h("button", { class: "pj-iconbtn", type: "button", "aria-haspopup": "menu", "aria-expanded": "false", "aria-label": "Project actions for " + p.name, title: "Project actions", "data-fk": "pmenu:" + p.id }, [icon("dots", 16)]);
    more.addEventListener("click", function () { projectMenu(more, rec); });
    row.appendChild(more);
    var name = h("h2", { class: "pj-name", id: "pj-name-" + p.id, tabindex: "0", "data-fk": "name:" + p.id, "aria-describedby": "pj-name-help", title: "Click to rename" }, marked(p.name, c.pm ? App.qn : ""));
    name.addEventListener("click", function () { if (Date.now() - Drag.lastEnd > 300) editName(rec); });
    name.addEventListener("keydown", function (e) {
      if (e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.preventDefault(); kbMoveColumn(rec, e.key === "ArrowLeft" ? -1 : 1); }
      else if (e.key === "Enter" && !e.altKey && !e.metaKey && !e.ctrlKey) { e.preventDefault(); editName(rec); }
    });
    var links = h("div", { class: "pj-links" });
    (p.links || []).forEach(function (l) {
      var href = safeHref(l.url); if (!href) return;
      var k = linkKind(href);
      links.appendChild(h("a", { class: "pj-link", href: href, target: "_blank", rel: "noopener noreferrer", title: (l.label || k.label) + " · " + l.url }, [icon(k.icon, 12), h("span", { class: "pj-link-t", text: l.label || k.label })]));
    });
    var addL = h("button", { class: "pj-link pj-link-add" + ((p.links || []).length ? "" : " is-solo"), type: "button", "aria-label": "Add a link to " + p.name, title: "Add a link (Overleaf, GitHub, …)", "aria-haspopup": "dialog", "aria-expanded": "false" },
      [icon("plus", 11), (p.links || []).length ? null : h("span", { text: "Link" })]);
    addL.addEventListener("click", function () { linkPop(addL, rec); });
    links.appendChild(addL);
    head.append(grip, row, name, links);
    if (p.deadline) {
      head.appendChild(h("div", { class: "pj-dl", title: cd ? cdTitle(p, cd) : null }, [h("span", { class: "pj-dl-lbl", text: p.deadline.label || "Deadline" }), h("span", { class: "dot", "aria-hidden": "true", text: "·" }), h("span", { text: fmtDeadline(p.deadline) })]));
    } else {
      var addD = h("button", { class: "pj-dl-add", type: "button" }, [icon("plus", 11), "Add deadline"]);
      addD.addEventListener("click", function () { Dialog.open(p.id, { focus: "deadline", ret: addD }); });
      head.appendChild(addD);
    }
    if (p.tasks.length) {
      var dn = p.tasks.filter(function (t) { return t.done; }).length, pct = Math.round(100 * dn / p.tasks.length);
      var bar = h("span", { class: "pj-bar", "aria-hidden": "true" }, [h("i")]);
      bar.firstChild.style.width = pct + "%";
      head.appendChild(h("div", { class: "pj-prog" }, [bar, h("span", { class: "pj-prog-t", text: dn + " of " + p.tasks.length + " done" })]));
    }
  }
  function buildDone(rec, c) {
    var box = rec.doneBox, p = c.p;
    box.textContent = "";
    if (!c.done.length || App.f.hideDone) { box.hidden = true; return; }
    box.hidden = false;
    var open = !!App.doneOpen[p.id];
    var btn = h("button", { class: "pj-done-btn", type: "button", "aria-expanded": open ? "true" : "false", "data-fk": "done:" + p.id }, [icon("chev", 12), h("span", { text: c.done.length + " done" })]);
    btn.addEventListener("click", function () {
      App.doneOpen[p.id] = !open;
      lsSet("done-open", JSON.stringify(App.doneOpen));
      render();
    });
    box.appendChild(btn);
    if (open) {
      var ul = h("ul", { class: "pj-list pj-done-list", "aria-label": "Done items for " + p.name });
      c.done.forEach(function (t) { ul.appendChild(itemRow(t, p, rec)); });
      box.appendChild(ul);
    }
  }

  // ---------------------------------------------------------------- an item
  function itemRow(t, p, rec) {
    var real = ID.test(t.id), q = App.qn;
    var li = h("li", { class: "pj-item" + (t.done ? " is-done" : "") + (real ? "" : " is-temp"), "data-id": t.id, "data-fk": t.id, tabindex: "0", "aria-describedby": "pj-item-help" });
    var cb = h("input", { type: "checkbox", tabindex: "-1", "aria-label": (t.done ? "Done: " : "Tick off: ") + t.text });
    cb.checked = !!t.done;
    cb.addEventListener("change", function () { toggleDone(t, cb.checked, li); });
    var check = h("label", { class: "pj-check" }, [cb, checkSvg()]);
    var text = h("div", { class: "pj-text" }, marked(t.text, q));
    text.addEventListener("click", function () { if (Date.now() - Drag.lastEnd > 400) editText(li, t); });
    var main = h("div", { class: "pj-itext" }, [text]);
    var due = dueInfo(t, App.today);
    if (t.assignee || due) {
      var meta = h("div", { class: "pj-meta" });
      if (t.assignee) {
        var who = h("button", { class: "pj-who", type: "button", tabindex: "-1", title: "Assigned to " + whoLong(t.assignee) + " (A to change)", "aria-label": "Assigned to " + whoLong(t.assignee) + ". Change" },
          [avatar(t.assignee), h("span", { class: "pj-who-t" }, marked(whoLabel(t.assignee), q && norm(whoLabel(t.assignee)).indexOf(q) >= 0 ? q : ""))]);
        who.addEventListener("click", function (e) { e.stopPropagation(); openWho(li, t, who); });
        meta.appendChild(who);
      }
      if (due) {
        var dc = h("button", { class: "pj-date " + due.cls, type: "button", tabindex: "-1", title: fmtDay(t.due, true) + (t.done ? "" : " (D to change)"), "aria-label": "Due " + fmtDay(t.due, true) + (due.cls === "is-overdue" ? ", overdue" : "") + ". Change" }, [due.text]);
        dc.addEventListener("click", function (e) { e.stopPropagation(); openDate(li, t, p, dc); });
        meta.appendChild(dc);
      }
      main.appendChild(meta);
    }
    if (t.note) {
      var ex = h("button", { class: "pj-note-ex", type: "button", tabindex: "-1", title: t.note }, [icon("note", 11), h("span", null, marked(t.note.split("\n")[0], q))]);
      ex.addEventListener("click", function (e) { e.stopPropagation(); editNote(li, t); });
      main.appendChild(ex);
    }
    var acts = h("div", { class: "pj-acts" });
    if (!t.done && !t.assignee) {
      var aw = h("button", { class: "pj-act", type: "button", tabindex: "-1", title: "Assign (A)" }, [icon("plus", 9), "who"]);
      aw.addEventListener("click", function (e) { e.stopPropagation(); openWho(li, t, aw); });
      acts.appendChild(aw);
    }
    if (!t.done && !t.due) {
      var ad = h("button", { class: "pj-act", type: "button", tabindex: "-1", title: "Set a date (D)" }, [icon("plus", 9), "date"]);
      ad.addEventListener("click", function (e) { e.stopPropagation(); openDate(li, t, p, ad); });
      acts.appendChild(ad);
    }
    var mb = h("button", { class: "pj-act pj-act-more", type: "button", tabindex: "-1", "aria-label": "More actions", title: "More (M)", "aria-haspopup": "menu", "aria-expanded": "false" }, [icon("dots", 14)]);
    mb.addEventListener("click", function (e) { e.stopPropagation(); itemMenu(li, t, p, mb); });
    acts.appendChild(mb);
    var kids = [check, main, acts];
    if (!t.done) kids.unshift(h("span", { class: "pj-grip pj-igrip", "aria-hidden": "true", title: "Drag to move" }, [gripIcon()]));
    kids.forEach(function (k) { li.appendChild(k); });
    li.addEventListener("keydown", function (e) { rowKeys(e, li, t, p, rec); });
    li.addEventListener("pointerdown", function (e) { Drag.itemDown(e, li, t, rec); });
    li.addEventListener("contextmenu", function (e) { if (Drag.s) e.preventDefault(); });
    li.addEventListener("mouseenter", function () { railLight(rec, t.id, true); });
    li.addEventListener("mouseleave", function () { if (!li.contains(doc.activeElement)) railLight(rec, t.id, false); });
    li.addEventListener("focusin", function () { railLight(rec, t.id, true); });
    li.addEventListener("focusout", function (e) { if (!li.contains(e.relatedTarget)) railLight(rec, t.id, false); });
    return li;
  }
  function rowsOf(rec) { return Array.prototype.slice.call(rec.el.querySelectorAll(".pj-item")); }
  function neighbours(li) {
    var out = [], n = li.nextElementSibling, pv = li.previousElementSibling;
    if (n && n.getAttribute("data-fk")) out.push(n.getAttribute("data-fk"));
    if (pv && pv.getAttribute("data-fk")) out.push(pv.getAttribute("data-fk"));
    var col = li.closest(".pj-col"); if (col) out.push("add:" + col.getAttribute("data-pid"));
    return out;
  }
  function rowKeys(e, li, t, p, rec) {
    if (e.target !== li || e.metaKey || e.ctrlKey) return;
    var k = e.key;
    if (e.altKey) {
      if (k === "ArrowUp" || k === "ArrowDown" || k === "ArrowLeft" || k === "ArrowRight") { e.preventDefault(); kbMoveItem(t, rec, k); }
      return;
    }
    if (k === " " || k === "x" || k === "X") { e.preventDefault(); var pend = App.ticks[t.id]; toggleDone(t, !(pend ? pend.done : t.done), li); }
    else if (k === "Enter" || k === "e" || k === "E") { e.preventDefault(); editText(li, t); }
    else if (k === "Delete" || k === "Backspace") { e.preventDefault(); removeTask(t, li); }
    else if (k === "a" || k === "A") { e.preventDefault(); openWho(li, t); }
    else if (k === "d" || k === "D") { e.preventDefault(); openDate(li, t, p); }
    else if (k === "m" || k === "M" || k === "ContextMenu" || (k === "F10" && e.shiftKey)) { e.preventDefault(); itemMenu(li, t, p); }
    else if (k === "ArrowDown" || k === "ArrowUp" || k === "Home" || k === "End") {
      e.preventDefault();
      var rows = rowsOf(rec), i = rows.indexOf(li);
      var j = k === "Home" ? 0 : k === "End" ? rows.length - 1 : i + (k === "ArrowDown" ? 1 : -1);
      if (j >= 0 && j < rows.length) rows[j].focus();
      else if (j >= rows.length) { var ab = rec.add.el.querySelector(".pj-add-btn"); if (ab && !ab.hidden) ab.focus(); }
    }
  }

  // ---------------------------------------------------------------- item actions
  // ticking off waits 340 ms so the tick and the strike land before the row moves to the done list. One pending tick per
  // item: a second toggle inside that window (a quick double click, Space twice) cancels it instead of racing it, so
  // what is saved is always the last state the learner chose, and a repeat of the same change is ignored.
  function rowEl(tid) { return doc.querySelector('.pj-item[data-id="' + tid + '"]'); }
  function cancelTick(tid) {
    var pend = App.ticks[tid]; if (!pend) return;
    clearTimeout(pend.timer); delete App.ticks[tid];
    var row = rowEl(tid);
    if (row) { row.classList.remove("is-ticking"); var c = row.querySelector("input"); if (c) c.checked = !pend.done; }
    hold("tick:" + tid, false);
  }
  function toggleDone(t, done, li) {
    if (!ID.test(t.id)) return;
    var pend = App.ticks[t.id];
    if (pend) {
      if (pend.done === done) return;                                       // the same change twice
      cancelTick(t.id);
      var cur = locate(App.board, t.id);
      if (!cur || !!cur.t.done === done) { announce((done ? "Done: " : "Not done: ") + t.text); return; }   // back where the server has it
    }
    var go = function () { send("/api/tasks/" + t.id, { done: done }, function (b) { Ops.patchTask(b, t.id, { done: done }, nowS()); }).then(function () {}, function () {}); };
    if (li && li.contains(doc.activeElement)) App.refocus = neighbours(li);
    if (done) {
      sound("right");
      announce("Done: " + t.text);
      if (li && !reduceMotion) {
        li.classList.add("is-ticking");
        var cb = li.querySelector("input"); if (cb) cb.checked = true;
        var keep = App.refocus, tick = { done: true };
        hold("tick:" + t.id, true);                                         // the row stays put (and clickable) meanwhile
        tick.timer = setTimeout(function () {
          if (App.ticks[t.id] !== tick) return;
          delete App.ticks[t.id];
          App.refocus = keep; go();
          hold("tick:" + t.id, false);
        }, 340);
        App.ticks[t.id] = tick;
        return;
      }
    } else announce("Not done: " + t.text);
    go();
  }
  function removeTask(t, li) {
    if (!ID.test(t.id)) return;
    if (li) App.refocus = neighbours(li);
    send("/api/tasks/" + t.id + "/delete", {}, function (b) { Ops.deleteTask(b, t.id); }).then(function (res) {
      undoable("Deleted “" + short(t.text, 40) + "”", res.trash_id);
    }, function () {});
  }
  function patchTask(t, body, msg) {
    if (!ID.test(t.id)) return;
    App.sticky[t.id] = true;
    send("/api/tasks/" + t.id, body, function (b) { Ops.patchTask(b, t.id, body, nowS()); }).then(function () { if (msg) announce(msg); }, function () {});
  }
  function addTask(pid, text, who, due) {
    var tmp = "tmp-" + (++App.seq), body = { text: text };
    if (who) body.assignee = who;
    if (due) body.due = due;
    App.sticky[tmp] = true;
    send("/api/projects/" + pid + "/tasks", body, function (b) { Ops.createTask(b, pid, body, tmp, nowS()); },
      { before: function (res) { if (res && res.id) App.sticky[res.id] = true; } }).then(function () {
      announce("Added: " + text + (who ? ", for " + whoLabel(who) : "") + (due ? ", due " + fmtDay(due) : ""));
    }, function () {});
  }
  function editText(li, t) {
    if (!ID.test(t.id) || li.querySelector(".pj-edit")) return;
    var box = li.querySelector(".pj-text"); if (!box) return;
    var inp = h("input", { class: "pj-edit", type: "text", maxlength: "500", "aria-label": "Edit the item; Enter saves, Escape cancels" });
    inp.value = t.text;
    box.replaceWith(inp);
    hold("edit", true);
    inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length);
    var over = false;
    function finish(how) {
      if (over) return; over = true;
      var v = inp.value.replace(/\s+/g, " ").trim();
      if (how && v && v !== t.text) { box.textContent = v; }
      inp.replaceWith(box);
      li.focus({ preventScroll: true });
      hold("edit", false);
      if (!how || v === t.text) return;
      if (!v) { if (how === "enter") removeTask(t, li); return; }   // empty + Enter deletes (with Undo); empty + blur keeps it
      patchTask(t, { text: v }, "Saved.");
    }
    inp.addEventListener("keydown", function (e) {
      e.stopPropagation();
      if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); finish("enter"); }
      else if (e.key === "Escape") { e.preventDefault(); finish(null); }
    });
    inp.addEventListener("blur", function () { finish("blur"); });
  }
  function editNote(li, t) {
    if (!ID.test(t.id) || li.querySelector(".pj-note-ed")) return;
    var main = li.querySelector(".pj-itext"), ex = li.querySelector(".pj-note-ex");
    var ta = h("textarea", { class: "pj-note-ed", maxlength: "2000", rows: "3", placeholder: "Context, links, what is blocking it…", "aria-label": "Note; Command or Control with Enter saves, Escape cancels" });
    ta.value = t.note || "";
    var hint = h("div", { class: "pj-note-hint", text: (/Mac|iPhone|iPad/.test(navigator.platform || "") ? "⌘" : "Ctrl") + " Enter saves · Esc cancels" });
    if (ex) ex.replaceWith(ta); else main.appendChild(ta);
    main.appendChild(hint);
    hold("edit", true);
    ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length);
    var over = false;
    function finish(save) {
      if (over) return; over = true;
      var v = ta.value.trim();
      if (ex) ta.replaceWith(ex); else ta.remove();
      hint.remove();
      li.focus({ preventScroll: true });
      hold("edit", false);
      if (save && v !== (t.note || "")) patchTask(t, { note: v }, v ? "Note saved." : "Note removed.");
    }
    ta.addEventListener("keydown", function (e) {
      e.stopPropagation();
      if (e.key === "Escape") { e.preventDefault(); finish(false); }
      else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); finish(true); }
    });
    ta.addEventListener("blur", function () { finish(true); });
  }
  function openWho(li, t, trig) {
    if (!ID.test(t.id)) return;
    whoPop(trig || li.querySelector(".pj-who") || li, t.assignee, function (v) {
      if (v === t.assignee) return;
      patchTask(t, { assignee: v }, v ? "Assigned to " + whoLabel(v) + "." : "Unassigned.");
    }, li);
  }
  function openDate(li, t, p, trig) {
    if (!ID.test(t.id)) return;
    datePop(trig || li.querySelector(".pj-date") || li, t.due, p, function (v) {
      if (v === t.due) return;
      patchTask(t, { due: v }, v ? "Due " + fmtDay(v) + "." : "Date cleared.");
    }, li);
  }
  function itemMenu(li, t, p, trig) {
    if (!ID.test(t.id)) return;
    var items = [
      { icon: "pencil", label: "Edit", right: "E", act: function () { editText(li, t); } },
      { icon: "note", label: t.note ? "Edit note" : "Add a note", act: function () { editNote(li, t); } },
      { icon: "user", label: t.assignee ? "Assigned to " + whoLabel(t.assignee) : "Assign…", right: "A", act: function () { openWho(li, t); } },
      { icon: "cal", label: t.due ? "Due " + fmtShort(t.due) : "Set a date…", right: "D", act: function () { openDate(li, t, p); } }
    ];
    var others = App.board.projects.filter(function (x) { return x.id !== p.id && !x.archived; });
    if (others.length) {
      items.push({ sep: true }, { head: "Move to" });
      others.forEach(function (x) {
        items.push({ icon: "move", label: x.name, right: x.venue ? short(x.venue, 14) : null, act: function () {
          var rows = x.tasks.filter(function (z) { return !z.done; }).map(function (z) { return z.id; });
          App.refocus = [t.id];
          moveTask(t, x.id, dropIndex(x, rows, rows.length, t.id), rows.length);
        } });
      });
    }
    items.push({ sep: true }, { icon: "trash", label: "Delete", right: "Del", danger: true, act: function () { removeTask(t, li); } });
    openMenu(trig || li.querySelector(".pj-act-more") || li, items, { label: "Item actions", ret: li, mark: li.querySelector(".pj-acts") });
  }
  // where a drop (or a keyboard move) lands in the destination's full task list, from the visible open rows
  function dropIndex(dst, ids, slot, tid) {
    var rest = dst.tasks.filter(function (x) { return x.id !== tid; });
    var restIds = rest.map(function (x) { return x.id; });
    if (slot < ids.length) { var k = restIds.indexOf(ids[slot]); return k < 0 ? rest.length : k; }
    if (ids.length) { var k2 = restIds.indexOf(ids[ids.length - 1]); return k2 < 0 ? rest.length : k2 + 1; }
    for (var i = 0; i < rest.length; i++) if (rest[i].done) return i;
    return rest.length;
  }
  function moveTask(t, pid, idx, slot) {
    var src = locate(App.board, t.id), dst = findP(App.board, pid);
    if (!src || !dst || (src.p.id === pid && src.i === idx)) return;
    App.sticky[t.id] = true;
    send("/api/tasks/" + t.id + "/move", { project: pid, index: idx }, function (b) { Ops.moveTask(b, t.id, pid, idx); }).then(function () {}, function () {});
    announce("Moved to " + projLabel(dst) + ", position " + (slot + 1));
  }
  function kbMoveItem(t, rec, key) {
    if (t.done || !ID.test(t.id)) return;
    var ids = rowsOf(rec).filter(function (r) { return !r.classList.contains("is-done"); }).map(function (r) { return r.getAttribute("data-id"); });
    var i = ids.indexOf(t.id);
    if (key === "ArrowUp" || key === "ArrowDown") {
      var j = i + (key === "ArrowUp" ? -1 : 1);
      if (i < 0) return;
      if (j < 0 || j >= ids.length) { announce(j < 0 ? "Already first in " + projLabel(rec.p) + "." : "Already last in " + projLabel(rec.p) + "."); return; }
      var others = ids.filter(function (x) { return x !== t.id; });
      moveTask(t, rec.pid, dropIndex(rec.p, others, j, t.id), j);
      return;
    }
    var at = App.order.indexOf(rec.pid) + (key === "ArrowLeft" ? -1 : 1), to = App.cols[App.order[at]];
    if (!to) { announce(key === "ArrowLeft" ? "Already in the first column." : "Already in the last column."); return; }
    var dIds = rowsOf(to).filter(function (r) { return !r.classList.contains("is-done"); }).map(function (r) { return r.getAttribute("data-id"); });
    var slot = Math.min(Math.max(i, 0), dIds.length);
    moveTask(t, to.pid, dropIndex(to.p, dIds, slot, t.id), slot);
  }

  // ---------------------------------------------------------------- project actions
  function patchProject(pid, body, msg) {
    send("/api/projects/" + pid, body, function (b) { Ops.patchProject(b, pid, body, nowS()); }).then(function () { if (msg) announce(msg); }, function () {});
  }
  function editName(rec) {
    var p = rec.p, el = rec.head.querySelector(".pj-name");
    if (!el || !ID.test(p.id)) return;
    var inp = h("input", { class: "pj-name-input", type: "text", maxlength: "120", "aria-label": "Project name; Enter saves, Escape cancels" });
    inp.value = p.name;
    el.replaceWith(inp);
    hold("edit", true);
    inp.focus(); inp.select();
    var over = false;
    function finish(save) {
      if (over) return; over = true;
      var v = inp.value.replace(/\s+/g, " ").trim();
      if (save && v && v !== p.name) el.textContent = v;
      inp.replaceWith(el); el.focus({ preventScroll: true });
      hold("edit", false);
      if (save && v && v !== p.name) patchProject(p.id, { name: v }, "Renamed.");
    }
    inp.addEventListener("keydown", function (e) {
      e.stopPropagation();
      if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); finish(true); }
      else if (e.key === "Escape") { e.preventDefault(); finish(false); }
    });
    inp.addEventListener("blur", function () { finish(true); });
  }
  // where focus goes when the column it was in leaves the board: the + New project column, else the empty / all-archived card
  var AWAY = ["ghost", "state-primary", "empty-new"];
  function removeProject(p) {
    App.refocus = AWAY;
    send("/api/projects/" + p.id + "/delete", {}, function (b) { Ops.deleteProject(b, p.id); }).then(function (res) {
      undoable("Deleted “" + short(p.name, 36) + "”", res.trash_id);
    }, function () {});
  }
  // the full order (every project, archived and filtered-out ones included) after `moved` took its new place among the
  // visible columns: it goes before its new right-hand neighbour (or after its left-hand one); the others keep the order
  // `b` has, so a project created in another tab since the last poll keeps its place too
  function mergeOrder(b, visible, moved) {
    if (!findP(b, moved)) return null;
    var ids = b.projects.map(function (p) { return p.id; }).filter(function (id) { return id !== moved; });
    var i = visible.indexOf(moved), at = -1, j;
    for (j = i + 1; j < visible.length && at < 0; j++) at = ids.indexOf(visible[j]);
    for (j = i - 1; j >= 0 && at < 0; j--) { var k = ids.indexOf(visible[j]); if (k >= 0) at = k + 1; }
    ids.splice(at < 0 ? ids.length : at, 0, moved);
    return ids;
  }
  function reorder(visible, moved, to) {
    var local = mergeOrder(App.board, visible, moved);
    if (!local) return;
    send("/api/projects/order", function () { return fresh().then(function (b) { var ids = mergeOrder(b, visible, moved); return ids && { ids: ids }; }); },
      function (b) { Ops.order(b, local); }).then(function () {}, function () {});
    var p = findP(App.board, moved);
    if (p) announce("Moved " + projLabel(p) + " to column " + (to + 1) + " of " + visible.length);
  }
  function kbMoveColumn(rec, dir) {
    var ids = App.order.slice(), i = ids.indexOf(rec.pid), j = i + dir;
    if (i < 0) return;
    if (j < 0 || j >= ids.length) { announce(j < 0 ? "Already the first column." : "Already the last column."); return; }
    ids.splice(i, 1); ids.splice(j, 0, rec.pid);
    reorder(ids, rec.pid, j);
  }
  // archive (with Undo) or bring back; focus lands on the next sensible thing because the column leaves the board
  function setArchived(p, on) {
    App.refocus = on ? AWAY : ["name:" + p.id];
    patchProject(p.id, { archived: on }, on ? "Archived." : "Back on the board.");
    if (on) toast("Archived “" + short(p.name, 36) + "”", { label: "Undo", fn: function () { App.refocus = ["name:" + p.id]; patchProject(p.id, { archived: false }, "Back on the board."); } });
  }
  function projectMenu(trig, rec) {
    var p = rec.p;
    openMenu(trig, [
      { icon: "pencil", label: "Edit project", act: function () { Dialog.open(p.id, { ret: trig }); } },
      { icon: "diamond", label: "Add a stage", act: function () { Dialog.open(p.id, { focus: "stage", ret: trig }); } },
      { icon: "clock", label: p.deadline ? "Change the deadline" : "Add a deadline", act: function () { Dialog.open(p.id, { focus: "deadline", ret: trig }); } },
      { icon: "archive", label: p.archived ? "Unarchive" : "Archive", act: function () { setArchived(p, !p.archived); } },
      { sep: true },
      { icon: "trash", label: "Delete project…", danger: true, act: function () { confirmDelete(trig, p); } }
    ], { label: "Project actions", align: "right" });
  }
  function confirmDelete(trig, p) {
    Pop.open(trig, { role: "alertdialog", label: "Delete " + p.name, align: "right" }, function (el) {
      var n = p.tasks.length;
      var keep = h("button", { class: "btn", type: "button", text: "Keep", "data-autofocus": "" });
      var del = h("button", { class: "btn is-danger-text is-strong", type: "button", text: "Delete" });
      keep.addEventListener("click", function () { Pop.close(); });
      del.addEventListener("click", function () { Pop.close(true); removeProject(p); });
      el.appendChild(h("div", { class: "pj-confirm" }, [
        h("p", { class: "pj-confirm-t", text: "Delete this project" + (n ? " and its " + plural(n, "item") : "") + "? Undo is available for a while." }),
        h("div", { class: "pj-pop-foot" }, [keep, del])]));
    });
  }

  // ---------------------------------------------------------------- the add row (persists across renders, so its input keeps focus)
  var FULL_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
  var FULL_DAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  function prefixIn(list, w) { w = w.toLowerCase(); if (w.length < 3) return -1; for (var i = 0; i < list.length; i++) if (list[i].indexOf(w) === 0) return i; return -1; }
  function monthDay(mi, d) {
    var y = new Date().getFullYear(), iso = y + "-" + pad2(mi + 1) + "-" + pad2(d);
    if (!validISO(iso)) return null;
    if (iso < todayISO()) iso = (y + 1) + "-" + pad2(mi + 1) + "-" + pad2(d);
    return validISO(iso) ? iso : null;
  }
  // a date token after "!": today, tomorrow, fri, nov 12, 12 nov, 2026-11-12, +3d, +2w
  function dateToken(s) {
    var t = todayISO(), m, end = "(?=[\\s,.;:]|$)";
    if ((m = new RegExp("^\\+(\\d{1,3})([dw])" + end, "i").exec(s))) return { date: addDays(t, +m[1] * (m[2].toLowerCase() === "w" ? 7 : 1)), len: m[0].length };
    if ((m = new RegExp("^(\\d{4}-\\d{2}-\\d{2})" + end).exec(s))) return validISO(m[1]) ? { date: m[1], len: m[0].length } : null;
    if ((m = new RegExp("^([a-z]{3,9})\\.?\\s+(\\d{1,2})(?:st|nd|rd|th)?" + end, "i").exec(s))) { var mi = prefixIn(FULL_MONTHS, m[1]); if (mi >= 0) { var d1 = monthDay(mi, +m[2]); if (d1) return { date: d1, len: m[0].length }; } }
    if ((m = new RegExp("^(\\d{1,2})(?:st|nd|rd|th)?\\s+([a-z]{3,9})\\.?" + end, "i").exec(s))) { var mj = prefixIn(FULL_MONTHS, m[2]); if (mj >= 0) { var d2 = monthDay(mj, +m[1]); if (d2) return { date: d2, len: m[0].length }; } }
    if ((m = new RegExp("^([a-z]+)" + end, "i").exec(s))) {
      var w = m[1].toLowerCase();
      if (w === "today" || w === "tod") return { date: t, len: m[0].length };
      if (w === "tomorrow" || w === "tmr" || w === "tmrw" || w === "tom") return { date: addDays(t, 1), len: m[0].length };
      var wi = prefixIn(FULL_DAYS, w);
      if (wi >= 0) { var cur = dateOf(t).getDay(), diff = (wi - cur + 7) % 7 || 7; return { date: addDays(t, diff), len: m[0].length }; }
    }
    return null;
  }
  // what a "!" token that is not a date was trying to say, when it looks like a date at all ("!nov 31", "!feb 29",
  // "!2026-02-30", "!+3x"); a word that is no weekday or month ("!important") is ordinary text and returns null
  function dateAttempt(s) {
    var m;
    if ((m = /^\+\S*/.exec(s)) || (m = /^\d[\d\-/.]*(?:st|nd|rd|th)?(?:\s+[a-z]{3,9}\.?)?/i.exec(s))) {
      var tail = /\s+([a-z]{3,9})\.?$/i.exec(m[0]);                       // "12 nov" only when the word is a month
      return tail && prefixIn(FULL_MONTHS, tail[1]) < 0 ? m[0].slice(0, tail.index) : m[0];
    }
    if ((m = /^([a-z]+)\.?(\s+\d{1,2}(?:st|nd|rd|th)?)?/i.exec(s))) {
      var w = m[1].toLowerCase();
      if (prefixIn(FULL_MONTHS, w) >= 0) return m[0];
      if (prefixIn(FULL_DAYS, w) >= 0 || (w.length >= 3 && ("today".indexOf(w) === 0 || "tomorrow".indexOf(w) === 0 || w === "tmrw"))) return m[1];
    }
    return null;
  }
  // a name compared as typed: case, dots and repeated spaces do not count ("@dr lee" is "Dr. Lee")
  function bareName(s) { return String(s).toLowerCase().replace(/\./g, "").replace(/\s+/g, " ").trim(); }
  var NAME_END = /^(?:$|['’]s(?![a-z])|[\s,.;:!?)'’])/i;
  // the text with text[a, b) taken out, and the comma / full stop / colon that closed the token with it ("@Me, then" → "then")
  function cut(text, a, b) {
    var left = text.slice(0, a), right = text.slice(b).replace(/^['’]s(?![a-z])/i, "").replace(/^[,.;:](?=\s|$)/, "");
    if (!right.trim()) left = left.replace(/[,;:]\s*$/, "");               // "Review, @Rahim" → "Review"
    return left + " " + right;
  }
  // "@name" and "!date" tokens, previewed live and removed from the text. The first "@" that names someone assigns (an
  // existing name or "me", longest first, ignoring case and dots; else one new word, or an honorific and the word after
  // it, "@Dr. Lee"; "'s" after a name is dropped; "@a@b.com" is left alone). The first "!" that reads as a date dates it;
  // a "!" token that looks like a date but is none ("!nov 31") is reported in `bad`, and the add row will not save it.
  function parseSmart(raw) {
    var text = " " + String(raw || "") + " ", who = null, due = null, bad = [], m, re;
    var names = ["me"].concat((App.board && App.board.people) || []).slice().sort(function (a, b) { return b.length - a.length; });
    re = /\s@/g;
    while (who == null && (m = re.exec(text))) {
      var at = m.index, rest = text.slice(at + 2), hit = null;
      for (var i = 0; i < names.length && !hit; i++) {
        var nb = bareName(names[i]);
        for (var k = 1; k <= Math.min(rest.length, names[i].length + 8) && !hit; k++) {
          if (bareName(rest.slice(0, k)) === nb && rest.charAt(k - 1) !== " " && NAME_END.test(rest.slice(k))) hit = { name: names[i], len: k };
        }
      }
      if (!hit) {                                   // a new name: one word, or an honorific and the word after it ("@Dr. Lee")
        var mm = /^([^\s@!,;:'’()]+)(\s+[^\s@!,;:'’()]+)?/.exec(rest);
        if (mm) {
          var two = HONORIFIC.test(mm[1]) && !!mm[2], tok = (two ? mm[0] : mm[1]).replace(/[.]+$/, "");
          if (tok && !HONORIFIC.test(tok) && NAME_END.test(rest.slice(tok.length))) hit = { name: tok.replace(/\s+/g, " "), len: tok.length };
        }
      }
      if (hit) { who = hit.name.toLowerCase() === "me" ? "me" : hit.name; text = cut(text, at, at + 2 + hit.len); }
    }
    re = /\s!/g;
    while ((m = re.exec(text))) {
      var r2 = text.slice(m.index + 2), d = dateToken(r2);
      if (d) { if (due == null) { due = d.date; text = cut(text, m.index, m.index + 2 + d.len); re.lastIndex = m.index; } continue; }
      var tried = dateAttempt(r2);
      if (tried) bad.push("!" + tried.replace(/\s+/g, " "));
    }
    return { text: text.replace(/\s+/g, " ").trim(), who: who, due: due, bad: bad };
  }
  function defaultWho() { return App.f.who !== "all" ? App.f.who : ""; }
  function makeAdd(rec) {
    var pid = rec.pid;
    var btn = h("button", { class: "pj-add-btn", type: "button", "data-fk": "add:" + pid }, [h("span", { class: "pj-add-plus", "aria-hidden": "true" }, [icon("plus", 10)]), h("span", { text: "Add an action item" })]);
    var inp = h("input", { class: "pj-add-in", type: "text", maxlength: "500", autocomplete: "off", enterkeyhint: "enter", "data-fk": "addin:" + pid,
      placeholder: "What needs doing?  @who  !date", "aria-label": "New action item. Type @name to assign it and !date, like !fri or !nov 12, to give it a date. Enter adds, Escape closes." });
    var prev = h("div", { class: "pj-add-prev", "aria-hidden": "true" });
    var form = h("div", { class: "pj-add-form", hidden: true }, [h("div", { class: "pj-add-line" }, [h("span", { class: "pj-add-plus", "aria-hidden": "true" }, [icon("plus", 10)]), inp]), prev]);
    var el = h("div", { class: "pj-add" }, [btn, form]);
    function preview() {
      prev.textContent = "";
      var r = parseSmart(inp.value), who = r.who != null ? r.who : defaultWho();
      if (who) prev.appendChild(h("span", { class: "pj-who" }, [avatar(who), h("span", { class: "pj-who-t", text: whoLabel(who) })]));
      if (r.due) { var di = dueInfo({ due: r.due, done: false }, todayISO()); prev.appendChild(h("span", { class: "pj-date " + di.cls, title: fmtDay(r.due, true) }, [fmtDay(r.due)])); }
      r.bad.forEach(function (b) { prev.appendChild(h("span", { class: "pj-tok-bad", text: b + " is not a date" })); });
      if (!inp.value.trim()) prev.appendChild(h("span", { class: "pj-add-hint", text: "@name assigns · !fri, !nov 12, !+3d dates it" }));
      else if (!r.text) prev.appendChild(h("span", { class: "pj-add-hint is-ask", text: "Add a few words too" }));
      else if (!r.bad.length) prev.appendChild(h("span", { class: "pj-add-hint" }, [h("kbd", { text: "Enter" }), " adds · ", h("kbd", { text: "Esc" }), " closes"]));
      return r;
    }
    function open() { btn.hidden = true; form.hidden = false; preview(); inp.focus(); }
    function close(focusBtn) { form.hidden = true; btn.hidden = false; inp.value = ""; prev.textContent = ""; if (focusBtn) btn.focus({ preventScroll: true }); }
    function submit() {
      if (!inp.value.trim()) { close(true); return; }
      var r = preview();
      if (r.bad.length) { announce(r.bad[0] + " is not a date. Fix it or remove it."); return; }   // never save a date that was meant but misread
      if (!r.text) { announce("Add a few words too."); return; }
      addTask(pid, r.text, r.who != null ? r.who : defaultWho(), r.due);
      inp.value = "";
      preview();
    }
    btn.addEventListener("click", open);
    btn.addEventListener("keydown", function (e) {                          // ↑ goes back to the last row (↓ from it came here)
      if (e.key !== "ArrowUp" || e.altKey || e.metaKey || e.ctrlKey) return;
      var rows = rowsOf(rec); if (rows.length) { e.preventDefault(); rows[rows.length - 1].focus(); }
    });
    inp.addEventListener("input", preview);
    inp.addEventListener("keydown", function (e) {
      e.stopPropagation();
      if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); submit(); }
      else if (e.key === "Escape") { e.preventDefault(); close(true); }
    });
    inp.addEventListener("blur", function () { setTimeout(function () { if (!form.hidden && doc.activeElement !== inp && !inp.value.trim()) close(false); }, 150); });
    return { el: el, open: open, close: close, isOpen: function () { return !form.hidden; }, sync: function () { if (!form.hidden) preview(); } };
  }
  function newItemHere() {
    var col = doc.activeElement && doc.activeElement.closest ? doc.activeElement.closest(".pj-col") : null;
    var rec = col ? App.cols[col.getAttribute("data-pid")] : App.cols[App.order[0]];
    if (!rec) { Dialog.open(null); return; }
    rec.add.open();
    rec.add.el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: reduceMotion ? "auto" : "smooth" });
  }

  // ---------------------------------------------------------------- the rail (DESIGN.md §4.5: the heart of the design, kept subtle)
  function diamondPath(x, y, r) { return "M" + x + " " + (y - r) + "L" + (x + r) + " " + y + "L" + x + " " + (y + r) + "L" + (x - r) + " " + y + "Z"; }
  // the rail's x: its 2 px line starts flush with the header's text (16 px column padding + the 1 px border)
  var RX = 17, RAIL_W = 36;
  // dots that would sit on top of each other (or of today's dot, a stage or the deadline) are spread apart: each dot
  // stays on its side of every marker (an overdue item never slips below today), 7 px from its neighbours where the
  // room allows, and as close to its own date as it can be
  function dodge(items, marks, lo0, hi0) {
    var cuts = [{ y: -Infinity, e: 0 }].concat(marks.slice().sort(function (a, b) { return a.y - b.y; }), [{ y: Infinity, e: 0 }]);
    for (var g = 0; g < cuts.length - 1; g++) {
      var grp = items.filter(function (it) { return it.y >= cuts[g].y && it.y < cuts[g + 1].y; });
      if (!grp.length) continue;
      var lo = Math.max(lo0, cuts[g].y + cuts[g].e), hi = Math.min(hi0, cuts[g + 1].y - cuts[g + 1].e), n = grp.length, i;
      if (hi < lo) { grp.forEach(function (it) { it.y = (lo + hi) / 2; }); continue; }
      var sp = n > 1 ? Math.min(7, (hi - lo) / (n - 1)) : 0;
      for (i = 0; i < n; i++) grp[i].y = Math.max(grp[i].y, lo, i ? grp[i - 1].y + sp : -Infinity);
      for (i = n - 1; i >= 0; i--) grp[i].y = Math.min(grp[i].y, i < n - 1 ? grp[i + 1].y - sp : hi);
    }
  }
  function drawRail(rec) {
    if (!rec || !rec.p || !rec.body.isConnected) return;
    var p = rec.p, svg = rec.svg, H = rec.body.clientHeight;
    if (H < 20) return;
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    svg.setAttribute("viewBox", "0 0 " + RAIL_W + " " + H);
    svg.setAttribute("width", String(RAIL_W)); svg.setAttribute("height", String(H));
    var X = RX, y0 = 16, y1 = Math.max(y0 + 40, H - 22);
    rec.dots = {}; rec.conn = null;
    if (!p.deadline) { sv("line", { x1: X, x2: X, y1: y0 - 6, y2: y1 + 6, class: "r-plain" }, svg); return; }
    var now = App.now, dl = instantOf(p.deadline), s = msOfDay(p.start) || msOfDay(isoOfTs(p.created)), end = dl;
    (p.stages || []).forEach(function (st) { var m = msOfDay(st.date) + DAY - 1; if (m > end) end = m; });
    if (!(end > s)) s = end - 14 * DAY;
    // the scale bends at today: the days left (what the rail is for) get at least 22 px each, up to 60 % of the rail,
    // and the week just gone at least 14 px a day, up to 18 % (so yesterday's overdue dot and a stage just past stay
    // clear of today's); each never less than its linear share, so the ink still grows every day. The older weeks
    // share the rest.
    var L = y1 - y0, tN = clamp(now, s, end), t1 = Math.max(s, tN - 7 * DAY);
    var share = function (a, b, px, cap) { return Math.max((b - a) / (end - s), Math.min(cap, (b - a) / DAY * px / L)); };
    var F = share(tN, end, 22, 0.6), R = share(t1, tN, 14, 0.18), sum = F + R;
    if (sum > 1) { F /= sum; R /= sum; }
    var P = 1 - F - R;
    var y = function (ms) {
      var t = clamp(ms, s, end), f;
      if (tN <= s || tN >= end) f = (t - s) / (end - s);
      else if (t >= tN) f = P + R + (t - tN) / (end - tN) * F;
      else if (t >= t1) f = P + (t - t1) / (tN - t1) * R;
      else f = (t - s) / (t1 - s) * P;
      return y0 + f * L;
    };
    rec.ry = y;
    var yt = y(now), left = dl - now, ydl = y(dl);
    var lines = sv("g", null, svg);
    if (now < end) {                                                         // what is left: dashed ink in the last week, up to the deadline only
      var close = left > 0 && left <= 7 * DAY;
      if (close) sv("line", { x1: X, x2: X, y1: yt, y2: ydl, class: "r-close" }, lines);
      if (!close || ydl < y1) sv("line", { x1: X, x2: X, y1: close ? ydl : yt, y2: y1, class: "r-rest" }, lines);
    }
    if (now > s) sv("line", { x1: X, x2: X, y1: y0, y2: now >= end ? y1 : yt, class: "r-done" }, lines);
    rec.connLayer = sv("g", null, svg);
    var today = dayNum(App.today), marks = [{ y: ydl, e: 7 }];
    if (now >= s && now < end) marks.push({ y: yt, e: 8.5 });
    (p.stages || []).forEach(function (st) {
      var ys = y(msOfDay(st.date) + DAY / 2), past = dayNum(st.date) < today;
      marks.push({ y: ys, e: 6.5 });
      svTip(sv("path", { d: diamondPath(X, ys, 3.6), class: "r-st" + (past ? " is-past" : "") }, svg), st.label + " · " + fmtDay(st.date));
    });
    var dots = sv("g", null, svg), pts = [];
    (rec.c ? rec.c.open : p.tasks).forEach(function (t) {                     // one dot per visible open row
      if (t.done || !t.due || !validISO(t.due)) return;
      var ms = msOfDay(t.due) + 12 * HOUR;
      pts.push({ t: t, after: ms > end, over: dayNum(t.due) < today, y: ms > end ? y1 + 9 : y(ms) });
    });
    dodge(pts.filter(function (d) { return !d.after; }).sort(function (a, b) { return a.y - b.y; }), marks, y0, y1);
    pts.forEach(function (d) {
      var t = d.t, yd = d.y, el;
      if (d.after) el = sv("path", { d: "M" + (X - 3) + " " + (y1 + 7) + "l3 3 3-3", class: "r-chev" }, dots);
      else el = sv("circle", { cx: X, cy: yd, r: 2.5, class: "r-dot" + (d.over ? " is-over" : "") }, dots);
      var hit = sv("ellipse", { cx: X, cy: yd, rx: 8, ry: 4, class: "r-hit" }, dots);     // wide, but no taller than the 7 px between dots
      svTip(hit, t.text + " · " + (d.over ? (today - dayNum(t.due)) + "d overdue" : fmtDay(t.due)));
      hit.addEventListener("mouseenter", function () { rowLight(rec, t.id, true); railLight(rec, t.id, true); });
      hit.addEventListener("mouseleave", function () { rowLight(rec, t.id, false); railLight(rec, t.id, false); });
      hit.addEventListener("click", function () { var r = rec.el.querySelector('.pj-item[data-id="' + t.id + '"]'); if (r) { r.focus(); r.scrollIntoView({ block: "nearest" }); } });
      rec.dots[t.id] = { el: el, y: yd, over: d.over };
    });
    svTip(sv("path", { d: diamondPath(X, ydl, 4.6), class: "r-dl" }, svg), (p.deadline.label || "Deadline") + " · " + fmtDay(p.deadline.date));
    if (now >= s && now < end) {
      var tg = sv("g", null, svg);
      sv("circle", { cx: X, cy: yt, r: 6.5, class: "r-halo" }, tg);
      sv("circle", { cx: X, cy: yt, r: 3.5, class: "r-today" }, tg);
      svTip(tg, left > 0 ? "Today · " + (left < 2 * DAY ? Math.floor(left / HOUR) + " h" : plural(Math.floor(left / DAY), "day")) + " to the deadline" : "Today · the deadline has passed");
    }
    // a connector that was lit before the redraw stays lit
    var lit = rec.el.querySelector(".pj-item:hover, .pj-item:focus-within");
    if (lit && !Drag.s) railLight(rec, lit.getAttribute("data-id"), true);
  }
  // the "map" between the list and the timeline: the item's dot grows to ink and a dotted leader runs from it, along a
  // lane just right of the rail, to the row's drag grip (shown while the row is lit), so it can never read as a second rail
  function railLight(rec, tid, on) {
    if (!rec || !rec.dots) return;
    if (rec.conn) { rec.conn.remove(); rec.conn = null; }
    Object.keys(rec.dots).forEach(function (k) { rec.dots[k].el.classList.remove("is-lit"); });
    var d = on && rec.dots[tid];
    if (!d || !rec.connLayer || Drag.s) return;
    var row = rec.el.querySelector('.pj-item[data-id="' + tid + '"]');
    if (!row) return;
    var ry = Math.round(row.getBoundingClientRect().top - rec.body.getBoundingClientRect().top + 16), X = RX;
    d.el.classList.add("is-lit");
    var lane = X + 6, dir = ry > d.y ? 1 : -1, stop = ry - dir * 10;          // the grip spans the row's y ± 8
    if ((stop - d.y) * dir < 4) return;                                      // the dot is level with its row: nothing to join
    var r = Math.min(3, Math.abs(stop - d.y) / 2);
    var path = "M" + (X + 4.5) + " " + d.y + " H" + (lane - r) + " Q" + lane + " " + d.y + " " + lane + " " + (d.y + dir * r) + " V" + stop;
    rec.conn = sv("path", { d: path, class: "r-conn" + (d.over ? " is-over" : "") }, rec.connLayer);
  }
  function rowLight(rec, tid, on) {
    var row = rec.el.querySelector('.pj-item[data-id="' + tid + '"]');
    if (row) row.classList.toggle("is-lit", on);
  }

  // ---------------------------------------------------------------- the horizon (DESIGN.md §4.3)
  var measureCtx = null;
  function textW(s, font) { if (!measureCtx) measureCtx = doc.createElement("canvas").getContext("2d"); measureCtx.font = font; return measureCtx.measureText(s).width; }
  function renderHorizon(m) {
    var box = $("horizon"), now = App.now, today = App.today, marks = [];
    m.active.forEach(function (p) {
      if (p.deadline) { var at = instantOf(p.deadline); if (at > now) marks.push({ kind: "dl", p: p, at: at }); }
      (p.stages || []).forEach(function (st) { if (dayNum(st.date) >= dayNum(today)) marks.push({ kind: "st", p: p, st: st, at: msOfDay(st.date) + DAY / 2 }); });
    });
    if (!marks.length || !App.board.projects.length) { box.hidden = true; box.textContent = ""; return; }
    box.hidden = false;
    box.textContent = "";
    var W = box.clientWidth - parseFloat(getComputedStyle(box).paddingLeft) - parseFloat(getComputedStyle(box).paddingRight);
    if (!(W > 40)) return;
    var t0 = msOfDay(today), far = 0;
    marks.forEach(function (k) { far = Math.max(far, k.at); });
    var days = clamp(Math.ceil((far - t0) / DAY) + 4, 28, 182), t1 = t0 + days * DAY;
    var x = function (ms) { return clamp((ms - t0) / (t1 - t0), 0, 1) * W; };
    // labels for deadlines, stacked on up to three rows; the rest keep only their tooltip
    var fam = getComputedStyle(doc.body).fontFamily, FONT = "600 11px " + fam, ROW = 15, placed = [], used = 0;
    var todayW = textW("TODAY", "700 10.24px " + fam) + 5 * 1.2;
    var dls = marks.filter(function (k) { return k.kind === "dl"; }).sort(function (a, b) { return a.at - b.at; });
    dls.forEach(function (k) {
      var days2 = Math.max(0, Math.floor((k.at - now) / DAY)), lab = short(projLabel(k.p), 26), tail = " · " + (k.at - now < 2 * DAY ? Math.max(1, Math.floor((k.at - now) / HOUR)) + "h" : days2 + "d");
      var w = textW(lab + tail, FONT) + 2, xx = x(k.at), sx = Math.round(xx) + .5, right = xx + 6 + w <= W + 2;
      var a = right ? xx + 6 : xx - 6 - w, b = a + w;
      k.lab = lab; k.tail = tail; k.anchor = right ? "start" : "end";
      // row 0 sits nearest the axis; a label on row r has a stem that rises through rows 0..r-1, so a row is free when no
      // label there overlaps this one, this stem misses every label below it, and no stem from above runs through this label
      for (var r = 0; r < 3; r++) {
        var free = placed.every(function (o) {
          if (o.row === r) return b + 10 < o.a || a - 10 > o.b;
          if (o.row < r) return sx < o.a - 4 || sx > o.b + 4;
          return o.sx < a - 4 || o.sx > b + 4;
        });
        if (free) { placed.push({ row: r, a: a, b: b, sx: sx }); k.row = r; used = Math.max(used, r + 1); break; }
      }
    });
    var top = used * ROW + (used ? 6 : 0), axisY = top + 8, H = axisY + 24;
    var s = sv("svg", { width: W, height: H, viewBox: "0 0 " + W + " " + H, focusable: "false" }, box);
    sv("line", { x1: 0, x2: W, y1: axisY + .5, y2: axisY + .5, class: "hz-axis" }, s);
    // week ticks on Mondays, labelled when there is room
    var pxWeek = W / (days / 7), every = pxWeek < 44 ? 2 : 1, n = 0;
    for (var d = 1; d <= days; d++) {
      var iso = addDays(today, d), dt = dateOf(iso);
      if (dt.getDay() !== 1) continue;
      var tx = Math.round(x(dt.getTime())) + .5;
      sv("line", { x1: tx, x2: tx, y1: axisY, y2: axisY + 4, class: "hz-tick" }, s);
      var tlab = dt.getDate() + " " + monName(dt), tw = textW(tlab, "500 10.5px " + fam);
      if (n++ % every === 0 && tx - tw / 2 > todayW + 10 && tx + tw / 2 < W) { var tl = sv("text", { x: tx, y: axisY + 17, "text-anchor": "middle", class: "hz-tick-lbl" }, s); tl.textContent = tlab; }
    }
    sv("line", { x1: 1, x2: 1, y1: axisY - 7, y2: axisY + 7, class: "hz-today" }, s);
    var tdl = sv("text", { x: 0, y: axisY + 18, class: "hz-today-lbl" }, s); tdl.textContent = "TODAY";
    // pointing at any marker brings that project's markers forward and quiets the rest (whose stage is whose)
    function marker(k) {
      var g = sv("g", { class: "hz-m", "data-pid": k.p.id }, s);
      g.addEventListener("mouseenter", function () {
        box.classList.add("is-focus");
        s.querySelectorAll(".hz-m").forEach(function (o) { o.classList.toggle("is-on", o.getAttribute("data-pid") === k.p.id); });
      });
      g.addEventListener("mouseleave", function () { box.classList.remove("is-focus"); });
      g.addEventListener("click", function () { focusColumn(k.p.id, true); });
      return g;
    }
    box.classList.remove("is-focus");
    // stages first (under the deadlines), hollow, unlabelled
    marks.filter(function (k) { return k.kind === "st"; }).forEach(function (k) {
      var g = marker(k), xx = x(k.at);
      sv("rect", { x: xx - 7, y: axisY - 8, width: 14, height: 16, class: "hz-hit" }, g);
      sv("path", { d: diamondPath(xx, axisY, 3.4), class: "hz-st" }, g);
      svTip(g, projLabel(k.p) + " · " + k.st.label + " · " + fmtDay(k.st.date));
    });
    dls.forEach(function (k) {
      var g = marker(k), xx = x(k.at);
      if (k.row != null) {
        var baseY = top - k.row * ROW - 4;                        // row 0 sits nearest the axis, the stems of the rows above rise past it
        sv("line", { x1: Math.round(xx) + .5, x2: Math.round(xx) + .5, y1: axisY - 5, y2: baseY - 9, class: "hz-stem" }, g);
        var t = sv("text", { x: k.anchor === "start" ? xx + 6 : xx - 6, y: baseY, "text-anchor": k.anchor, class: "hz-lbl" }, g);
        t.appendChild(doc.createTextNode(k.lab));
        var ts = sv("tspan", { class: "hz-lbl-d" }, t); ts.textContent = k.tail;
        var bw = textW(k.lab + k.tail, FONT);
        sv("rect", { x: k.anchor === "start" ? xx : xx - bw - 8, y: baseY - 11, width: bw + 8, height: 14, class: "hz-hit" }, g);
      }
      sv("rect", { x: xx - 7, y: axisY - 8, width: 14, height: 16, class: "hz-hit" }, g);
      sv("path", { d: diamondPath(xx, axisY, 4.6), class: "hz-dl" }, g);
      svTip(g, projLabel(k.p) + " · " + (k.p.deadline.label || "Deadline") + " · " + fmtDeadline(k.p.deadline) + " · " + relIn(k.at - now));
    });
  }
  function focusColumn(pid, flash) {
    var rec = App.cols[pid];
    if (!rec) {
      var p = findP(App.board, pid);
      if (p && p.archived && !App.f.archived) { setFilter({ archived: true }); rec = App.cols[pid]; }
      else if (App.f.q || App.f.who !== "all") { $("search").value = ""; setFilter({ q: "", who: "all" }); rec = App.cols[pid]; }
      if (!rec) return;
    }
    var board = $("board"), pad = parseFloat(getComputedStyle(board).paddingLeft) || 0;
    var delta = rec.el.getBoundingClientRect().left - board.getBoundingClientRect().left - pad;
    board.scrollTo({ left: board.scrollLeft + delta, behavior: reduceMotion ? "auto" : "smooth" });
    var wbTop = $("wb").getBoundingClientRect().top;
    if (wbTop < 0 || wbTop > win.innerHeight * .6) win.scrollTo({ top: Math.max(0, wbTop + win.scrollY - 120), behavior: reduceMotion ? "auto" : "smooth" });
    if (flash) { rec.el.classList.remove("is-flash"); void rec.el.offsetWidth; rec.el.classList.add("is-flash"); setTimeout(function () { rec.el.classList.remove("is-flash"); }, 1500); }
  }

  // =========================================================================== popovers and menus (one component; DESIGN.md §4.5 "Popovers")
  var Pop = {
    el: null, scrim: null, trig: null, ret: null, opts: null,
    open: function (trig, opts, build) {
      Pop.close(true);
      opts = opts || {};
      var sheet = NARROW.matches && !opts.anchored, center = !sheet && !!opts.center;
      var el = h("div", { class: "pj-pop" + (opts.cls ? " " + opts.cls : "") + (sheet ? " is-sheet" : "") + (center ? " is-center" : ""), role: opts.role || "dialog", tabindex: "-1",
                          "aria-label": opts.label || null, "aria-modal": sheet || center ? "true" : null });
      Pop.el = el; Pop.trig = trig || null; Pop.ret = opts.ret || trig || null; Pop.opts = opts;
      build(el);
      if (sheet || center) { Pop.scrim = h("div", { class: "pj-pop-scrim" }); Pop.scrim.addEventListener("click", function () { Pop.close(); }); doc.body.appendChild(Pop.scrim); }
      // a popover never outlives focus leaving it: Tab past its last control (or Shift+Tab before its first) closes it
      // and hands focus back to where it came from; focus moved anywhere else (a click, a shortcut) just closes it
      if (!sheet && !center) el.addEventListener("keydown", function (e) {
        if (e.key !== "Tab" || e.defaultPrevented) return;
        var ae = doc.activeElement, ahead = tabbables(el).filter(function (x) {
          return x !== ae && !!(ae.compareDocumentPosition(x) & (e.shiftKey ? Node.DOCUMENT_POSITION_PRECEDING : Node.DOCUMENT_POSITION_FOLLOWING));
        });
        if (el.getAttribute("role") === "menu" || !ahead.length) { e.preventDefault(); Pop.close(); }
      });
      el.addEventListener("focusout", function (e) {
        var to = e.relatedTarget;
        if (!to || Pop.el !== el || el.contains(to) || (Pop.trig && Pop.trig.contains(to))) return;   // null: the window lost focus, or the content is being rebuilt
        Pop.close(true);
      });
      doc.body.appendChild(el);
      if (trig && trig.hasAttribute("aria-expanded")) trig.setAttribute("aria-expanded", "true");
      if (opts.mark) opts.mark.classList.add("is-open");
      Pop.place();
      hold("pop", true);
      var f = opts.focusSelf ? el : el.querySelector("[data-autofocus]") || el.querySelector(".pj-mi:not([aria-disabled='true'])") || el.querySelector("input, button, select, textarea, a[href]");
      (f || el).focus({ preventScroll: true });
    },
    place: function () {
      var el = Pop.el;
      if (!el || el.classList.contains("is-sheet") || el.classList.contains("is-center") || !Pop.trig) return;
      var r = Pop.trig.getBoundingClientRect(), w = el.offsetWidth, ht = el.offsetHeight, vw = doc.documentElement.clientWidth, vh = win.innerHeight, TOP = 62;
      var left = Pop.opts.align === "right" ? r.right - w : r.left;
      left = Math.max(8, Math.min(left, vw - w - 8));
      // under the trigger, else over it, else (a tall menu; CSS caps it at 70 % of the window and it scrolls) on the
      // roomier side, kept inside the window
      var below = vh - 8 - (r.bottom + 6), above = r.top - 6 - TOP, top;
      if (ht <= below) top = r.bottom + 6;
      else if (ht <= above) top = r.top - 6 - ht;
      else top = clamp(below >= above ? r.bottom + 6 : r.top - 6 - ht, TOP, Math.max(TOP, vh - 8 - ht));
      el.style.left = Math.round(left + win.scrollX) + "px";
      el.style.top = Math.round(top + win.scrollY) + "px";
    },
    close: function (quiet) {
      var el = Pop.el;
      if (!el) return;
      var trig = Pop.trig, ret = Pop.ret, opts = Pop.opts || {};
      Pop.el = null; Pop.trig = Pop.ret = Pop.opts = null;
      el.remove();
      if (Pop.scrim) { Pop.scrim.remove(); Pop.scrim = null; }
      if (trig && trig.getAttribute("aria-expanded") === "true") trig.setAttribute("aria-expanded", "false");
      if (opts.mark) opts.mark.classList.remove("is-open");
      if (!quiet && ret && doc.contains(ret)) ret.focus({ preventScroll: true });
      if (opts.onClose) opts.onClose();
      hold("pop", false);
    }
  };
  // arrows / Home / End move between the options (and the inputs) of a menu or a picker; Tab leaves
  function listKeys(e) {
    var el = Pop.el; if (!el) return;
    var items = Array.prototype.slice.call(el.querySelectorAll(".pj-mi:not([aria-disabled='true']), .pj-pop-nav"));
    var i = items.indexOf(doc.activeElement), n = items.length;
    if (!n) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (doc.activeElement && doc.activeElement.type === "date") return;
      e.preventDefault();
      items[i < 0 ? (e.key === "ArrowDown" ? 0 : n - 1) : (i + (e.key === "ArrowDown" ? 1 : n - 1)) % n].focus();
    } else if ((e.key === "Home" || e.key === "End") && !isTyping(e.target)) { e.preventDefault(); items[e.key === "Home" ? 0 : n - 1].focus(); }
    else if (e.key === " " && doc.activeElement && doc.activeElement.tagName === "A") { e.preventDefault(); doc.activeElement.click(); }
  }
  function tabbables(root) {
    return Array.prototype.filter.call(root.querySelectorAll("button, [href], input, select, textarea"), function (x) {
      return !x.disabled && x.getAttribute("tabindex") !== "-1" && x.offsetParent !== null;
    });
  }
  function menuItem(it) {
    if (it.sep) return h("div", { class: "pj-sep", role: "separator" });
    if (it.head) return h("div", { class: "pj-pop-h", role: "presentation", text: it.head });
    var lab = it.sub ? h("span", { class: "pj-mi-txt" }, [h("span", { class: "pj-mi-l", text: it.label }), h("span", { class: "pj-mi-sub", text: it.sub })]) : h("span", { class: "pj-mi-l", text: it.label });
    var kids = [it.icon ? (typeof it.icon === "string" ? icon(it.icon, 15) : it.icon) : null, lab, it.right ? h("span", { class: "pj-mi-r", text: it.right }) : null,
                it.checked ? h("span", { class: "pj-mi-check" }, [icon("check", 14)]) : null];
    var role = it.role || "menuitem";
    var el = it.href && !it.off
      ? h("a", { class: "pj-mi", role: role, tabindex: "-1", href: it.href, download: it.download != null ? it.download : null }, kids)
      : h("button", { class: "pj-mi" + (it.danger ? " is-danger" : ""), type: "button", role: role, tabindex: "-1", "aria-disabled": it.off ? "true" : null, "data-autofocus": it.focus ? "" : null }, kids);
    el.addEventListener("click", function (e) {
      if (it.off) { e.preventDefault(); return; }
      if (it.href) { setTimeout(function () { Pop.close(); if (it.after) it.after(); }, 0); return; }   // let the download start first
      e.preventDefault();
      Pop.close();
      if (it.act) it.act();
    });
    return el;
  }
  function openMenu(trig, items, opts) {
    opts = opts || {};
    Pop.open(trig, { role: "menu", label: opts.label, align: opts.align, ret: opts.ret, mark: opts.mark, anchored: opts.anchored }, function (el) {
      items.forEach(function (it) { el.appendChild(menuItem(it)); });
      el.addEventListener("keydown", listKeys);
    });
  }
  function whoPop(trig, current, onPick, ret) {
    var b = App.board;
    Pop.open(trig, { role: "dialog", label: "Assign to", ret: ret }, function (el) {
      el.appendChild(h("div", { class: "pj-pop-h", text: "Assign to" }));
      function opt(value, label, sub) {
        var on = value === (current || "");
        var btn = h("button", { class: "pj-mi pj-person", type: "button", tabindex: "-1", "aria-pressed": on ? "true" : "false", "data-autofocus": on ? "" : null },
          [avatar(value), h("span", { class: "pj-mi-l", text: label }), sub ? h("span", { class: "pj-mi-r", text: sub, title: sub }) : null, on ? h("span", { class: "pj-mi-check" }, [icon("check", 14)]) : null]);
        btn.addEventListener("click", function () { Pop.close(); onPick(value); });
        el.appendChild(btn);
      }
      opt("me", "Me", b.me || null);
      b.people.forEach(function (n) { opt(n, n); });
      opt("", "Nobody");
      el.appendChild(h("div", { class: "pj-sep" }));
      var inp = h("input", { class: "pj-in pj-pop-nav", type: "text", maxlength: "40", placeholder: "Someone else…", "aria-label": "Someone else: type a name, Enter assigns", autocomplete: "off" });
      inp.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); var v = inp.value.replace(/\s+/g, " ").trim(); if (v) { Pop.close(); onPick(v.toLowerCase() === "me" ? "me" : v); } }
      });
      el.appendChild(h("div", { class: "pj-pop-form" }, [inp]));
      el.addEventListener("keydown", listKeys);
    });
  }
  function nextWeekday(from, wd) { var cur = dateOf(from).getDay(); return addDays(from, ((wd - cur + 7) % 7) || 7); }
  function datePop(trig, current, p, onPick, ret) {
    var t = todayISO();
    Pop.open(trig, { role: "dialog", label: "Due date", ret: ret }, function (el) {
      el.appendChild(h("div", { class: "pj-pop-h", text: "Due date" }));
      var picks = [["Today", t], ["Tomorrow", addDays(t, 1)], [dateOf(t).getDay() === 5 ? "Next Friday" : "Friday", nextWeekday(t, 5)], ["Next Monday", nextWeekday(t, 1)]];
      if (p && p.deadline && validISO(p.deadline.date)) {
        var wk = addDays(p.deadline.date, -7);
        if (dayNum(wk) >= dayNum(t)) picks.push(["A week before the deadline", wk]);
        picks.push(["The deadline day", p.deadline.date]);
      }
      picks.forEach(function (pk) {
        var on = pk[1] === current;
        var b = h("button", { class: "pj-mi", type: "button", tabindex: "-1", "aria-pressed": on ? "true" : "false", "data-autofocus": on ? "" : null },
          [h("span", { class: "pj-mi-l", text: pk[0] }), h("span", { class: "pj-mi-r", text: fmtDay(pk[1]) }), on ? h("span", { class: "pj-mi-check" }, [icon("check", 14)]) : null]);
        b.addEventListener("click", function () { Pop.close(); onPick(pk[1]); });
        el.appendChild(b);
      });
      el.appendChild(h("div", { class: "pj-sep" }));
      var di = h("input", { class: "pj-in pj-pop-nav", type: "date", "aria-label": "Pick a date; Enter sets it" });
      di.value = current || "";
      var set = h("button", { class: "btn", type: "button", text: "Set" });
      var go = function () { if (validISO(di.value)) { Pop.close(); onPick(di.value); } };
      set.addEventListener("click", go);
      di.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); go(); } });
      el.appendChild(h("div", { class: "pj-pop-form pj-pop-row" }, [di, set]));
      if (current) {
        var clr = h("button", { class: "pj-mi", type: "button", tabindex: "-1" }, [icon("x", 14), h("span", { class: "pj-mi-l", text: "Clear the date" })]);
        clr.addEventListener("click", function () { Pop.close(); onPick(null); });
        el.appendChild(clr);
      }
      el.addEventListener("keydown", listKeys);
    });
  }
  function linkPop(trig, rec) {
    var p = rec.p;
    Pop.open(trig, { role: "dialog", label: "Add a link", cls: "is-wide" }, function (el) {
      var url = h("input", { class: "pj-in", type: "url", inputmode: "url", placeholder: "https://www.overleaf.com/project/…", "aria-label": "Web address", autocomplete: "off", spellcheck: "false", "data-autofocus": "" });
      var lab = h("input", { class: "pj-in", type: "text", maxlength: "40", placeholder: "Label (from the address)", "aria-label": "Label", autocomplete: "off" });
      var err = h("p", { class: "pj-err", hidden: true, role: "alert" });
      var touched = false;
      url.addEventListener("input", function () { err.hidden = true; url.classList.remove("is-bad"); if (!touched) lab.value = safeHref(url.value) ? linkKind(url.value).label : ""; });
      lab.addEventListener("input", function () { touched = !!lab.value; });
      var add = h("button", { class: "btn primary", type: "button", text: "Add link" });
      var go = function () {
        var u = url.value.trim();
        if (!safeHref(u)) { err.textContent = "Paste a full address that starts with http:// or https://."; err.hidden = false; url.classList.add("is-bad"); url.focus(); return; }
        var link = { label: lab.value.trim(), url: u }, pid = p.id;
        if ((p.links || []).length >= 12) { err.textContent = "A project holds at most 12 links."; err.hidden = false; return; }
        Pop.close();
        // the list is rebuilt from the board as it is when the edit goes out, so a link added in another tab stays
        var plus = function (b) { var bp = findP(b, pid); if (!bp) throw gone("this project was deleted elsewhere"); return (bp.links || []).map(function (l) { return { label: l.label, url: l.url }; }).concat([link]); };
        send("/api/projects/" + pid, function () { return fresh().then(function (b) { return { links: plus(b) }; }); },
          function (b) { Ops.patchProject(b, pid, { links: plus(b) }, nowS()); }).then(function () { announce("Link added."); }, function () {});
      };
      add.addEventListener("click", go);
      [url, lab].forEach(function (i) { i.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); go(); } }); });
      el.append(h("div", { class: "pj-pop-h", text: "Add a link" }), h("div", { class: "pj-pop-form" }, [url, err, h("div", { style: "height:6px" }), lab]),
        h("div", { class: "pj-pop-foot" }, [h("span", { class: "pj-hint", style: "margin:0 auto 0 4px", text: "Edit or remove links in Edit project" }), add]));
    });
  }
  function exportMenu() {
    var trig = $("export-btn"), src = App.src, live = !!(src && src.exportUrl), why = "Needs the server: uv run harness projects";
    openMenu(trig, [
      { icon: "doc", label: "Markdown", sub: live ? "A checklist per project, for notes or a README" : why, href: live && src.exportUrl("md"), download: "", off: !live, after: function () { toast("Saving the board as Markdown…"); } },
      { icon: "cal", label: "Calendar (.ics)", sub: live ? "Deadlines, stages and dated items for your calendar" : why, href: live && src.exportUrl("ics"), download: "", off: !live, after: function () { toast("Saving the calendar file…"); } },
      { sep: true },
      { icon: "braces", label: "JSON backup", sub: live ? "The whole board, to keep or to move" : why, href: live && src.exportUrl("json"), download: "", off: !live, after: function () { toast("Saving a backup of the board…"); } }
    ], { label: "Export", align: "right", anchored: true });
  }
  function settingsPop() {
    var trig = $("people-btn");
    Pop.open(trig, { role: "dialog", label: "You and your collaborators", align: "right", cls: "is-wide" }, function (el) {
      buildSettings(el, true);
    });
  }
  // add or remove a collaborator: `change` maps a people list to the new one (null = nothing to do), applied to the
  // local board at once and to the board as it is when the edit goes out (a name another tab added stays)
  function editPeople(change, msg) {
    var local = change(App.board.people.slice());
    if (!local) return;
    send("/api/settings", function () { return fresh().then(function (b) { var list = change(b.people.slice()); return list && { people: list }; }); },
      function (bb) { Ops.settings(bb, { people: local }); }).then(function () { announce(msg); }, function () {});
  }
  function buildSettings(el, first) {
    var keepAdd = !first && doc.activeElement && doc.activeElement.classList.contains("pj-add-person");
    el.textContent = "";
    var b = App.board;
    var me = h("input", { class: "pj-in", type: "text", maxlength: "40", placeholder: "Your name", "aria-label": "Your name", autocomplete: "off", "data-autofocus": first ? "" : null });
    me.value = b.me || "";
    var saveMe = function () { var v = me.value.replace(/\s+/g, " ").trim(); if (v === (App.board.me || "")) return; send("/api/settings", { me: v }, function (bb) { Ops.settings(bb, { me: v }); }).then(function () { announce("Saved your name."); }, function () {}); };
    me.addEventListener("change", saveMe);
    me.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); saveMe(); } });
    var list = h("ul", { class: "pj-plist", "aria-label": "Collaborators" });
    b.people.forEach(function (n) {
      var x = h("button", { class: "pj-iconbtn", type: "button", "aria-label": "Remove " + n, title: "Remove " + n + " (their items stay assigned)" }, [icon("x", 13)]);
      x.addEventListener("click", function () {
        editPeople(function (list) { return list.filter(function (z) { return z.toLowerCase() !== n.toLowerCase(); }); }, "Removed " + n + ".");
        buildSettings(el, false);
        var a = el.querySelector(".pj-add-person"); if (a) a.focus();
      });
      list.appendChild(h("li", null, [avatar(n), h("span", { class: "pj-mi-l", text: n }), x]));
    });
    var add = h("input", { class: "pj-in pj-add-person", type: "text", maxlength: "40", placeholder: "Add a name, then Enter", "aria-label": "Add a collaborator", autocomplete: "off" });
    var err = h("p", { class: "pj-err", hidden: true });
    add.addEventListener("keydown", function (e) {
      if (e.key !== "Enter" || e.isComposing) return;
      e.preventDefault();
      var v = add.value.replace(/\s+/g, " ").trim(); if (!v) return;
      if (v.toLowerCase() === "me" || App.board.people.some(function (z) { return z.toLowerCase() === v.toLowerCase(); })) { err.textContent = v + " is already on the list."; err.hidden = false; return; }
      editPeople(function (list) { return list.some(function (z) { return z.toLowerCase() === v.toLowerCase(); }) ? null : list.concat([v]); }, "Added " + v + ".");
      buildSettings(el, false);
      var a = el.querySelector(".pj-add-person"); if (a) a.focus();
    });
    add.addEventListener("input", function () { err.hidden = true; });
    el.append(
      h("div", { class: "pj-set-sec" }, [h("span", { class: "pj-set-lab", text: "You" }), me, h("p", { class: "pj-hint", text: "Shown for items assigned to Me." })]),
      h("div", { class: "pj-set-sec" }, [h("span", { class: "pj-set-lab", text: "Collaborators" }),
        b.people.length ? list : h("p", { class: "pj-plist-empty", text: "Nobody yet. Names you assign items to are added here too." }), add, err]));
    if (keepAdd) { var a2 = el.querySelector(".pj-add-person"); if (a2) a2.focus(); }
  }
  function shortcuts() {
    var ae = doc.activeElement, mod = /Mac|iPhone|iPad/.test(navigator.platform || "") ? "⌘" : "Ctrl";
    Pop.open(null, { role: "dialog", label: "Keyboard shortcuts", center: true, cls: "is-keys", focusSelf: true, ret: ae && ae !== doc.body ? ae : $("board") }, function (el) {
      var rows = [["N", "New item in this column"], ["P", "New project"], ["/", "Search"], ["?", "This sheet"], [mod + " Z", "Undo a delete"], ["Esc", "Close or cancel"]];
      var item = [["Space  X", "Tick off"], ["Enter  E", "Edit"], ["A", "Assign"], ["D", "Date"], ["M", "More: note, move, delete"], ["Delete", "Delete (with Undo)"], ["↑  ↓", "Previous / next item"], ["Alt ↑  Alt ↓", "Reorder"], ["Alt ←  Alt →", "Move to the next column"]];
      var col = [["Enter", "Rename the project"], ["Alt ←  Alt →", "Move the column"]];
      function dl(list) { var d = h("dl", { class: "pj-keys" }); list.forEach(function (r) { d.append(h("dt", null, r[0].split("  ").map(function (k) { return h("kbd", { text: k }); }).reduce(function (a, k, i) { if (i) a.push(" "); a.push(k); return a; }, [])), h("dd", { text: r[1] })); }); return d; }
      var close = h("button", { class: "pj-iconbtn", type: "button", "aria-label": "Close (Esc)", title: "Close (Esc)" }, [icon("x", 14)]);
      close.addEventListener("click", function () { Pop.close(); });
      el.append(h("div", { class: "pj-keys-head" }, [h("h2", { class: "pj-dlg-title", text: "Keyboard shortcuts" }), close]),
        h("div", { class: "pj-pop-h", text: "Anywhere" }), dl(rows), h("div", { class: "pj-pop-h", text: "On an item" }), dl(item), h("div", { class: "pj-pop-h", text: "On a project name" }), dl(col),
        h("div", { class: "pj-pop-h", text: "In the add box" }), dl([["@name", "Assign"], ["!fri  !nov 12  !+3d", "Date"]]));
    });
  }

  // =========================================================================== the project dialog (DESIGN.md §4.6)
  var VENUES = ["CVPR", "ICCV", "ECCV", "NeurIPS", "ICML", "ICLR", "AAAI", "IJCAI", "ACL", "EMNLP", "NAACL", "COLING", "KDD", "WWW", "SIGIR", "CHI", "WACV", "BMVC", "MICCAI", "TPAMI", "IJCV", "TMLR", "JMLR", "Nature", "Science", "arXiv"];
  var STAGE_LABELS = ["Abstract", "Full paper", "Supplementary", "Rebuttal", "Camera-ready", "Internal review", "Draft to advisor"];
  var ZONES = [["AoE", "Anywhere on Earth (AoE)"], ["America/Los_Angeles", "Pacific (Los Angeles)"], ["America/New_York", "Eastern (New York)"], ["UTC", "UTC"],
               ["Europe/Paris", "Central Europe (Paris)"], ["Asia/Shanghai", "China (Shanghai)"], ["local", "Your local time"]];
  // the dialog's fields of a project in the shape the dialog collects them, to tell which ones the learner changed
  function projFields(p) {
    var dl = p.deadline;
    return { name: p.name, venue: p.venue || "", links: (p.links || []).map(function (l) { return { url: l.url, label: l.label }; }),
             deadline: dl ? { label: dl.label || "", date: dl.date, time: dl.time || "", tz: dl.tz || "AoE" } : null,
             stages: (p.stages || []).map(function (s) { return { label: s.label, date: s.date, id: s.id }; }), start: p.start || "" };
  }
  function datalist(id, values) {
    if ($(id)) return;
    var d = h("datalist", { id: id });
    values.forEach(function (v) { d.appendChild(h("option", { value: v })); });
    doc.body.appendChild(d);
  }
  var Dialog = {
    el: null, scrim: null, ret: null,
    open: function (pid, opts) {
      opts = opts || {};
      Pop.close(true);
      if (Dialog.el) Dialog.close(true);
      var p = pid ? findP(App.board, pid) : null;
      if (pid && !p) return;
      var y = new Date().getFullYear();
      datalist("pj-venues", VENUES.reduce(function (a, v) { if (/^(arXiv|Nature|Science|TPAMI|IJCV|TMLR|JMLR)$/.test(v)) a.push(v); else a.push(v + " " + y, v + " " + (y + 1)); return a; }, []));
      datalist("pj-stage-labels", STAGE_LABELS);
      Dialog.ret = opts.ret || doc.activeElement;
      var form = h("form", { class: "pj-dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": "pj-dlg-title", novalidate: true, autocomplete: "off" });
      var close = h("button", { class: "pj-iconbtn", type: "button", "aria-label": "Close (Esc)", title: "Close (Esc)" }, [icon("x", 15)]);
      close.addEventListener("click", function () { Dialog.close(); });
      var formErr = h("div", { class: "pj-form-err", role: "alert", hidden: true });
      var body = h("div", { class: "pj-dlg-body" });
      var f = {};
      function field(label, control, opts2) {
        opts2 = opts2 || {};
        var id = control.id || ("f-" + hex8()); control.id = id;
        var err = h("p", { class: "pj-err", hidden: true, id: id + "-err" });
        var lab = h("label", { class: "pj-lab", for: id }, [h("span", null, [label, opts2.req ? h("span", { class: "req", "aria-hidden": "true", text: "*" }) : null]), opts2.note ? h("small", { text: opts2.note }) : null]);
        var box = h("div", { class: "pj-f" }, [lab, control].concat(opts2.extra || []).concat([err]));
        box._err = err;
        return box;
      }
      // name, venue
      f.name = h("input", { class: "pj-in pj-name-in", type: "text", maxlength: "120", placeholder: "Sparse attention for long video", "aria-required": "true" });
      f.name.value = p ? p.name : "";
      f.venue = h("input", { class: "pj-in", type: "text", maxlength: "60", list: "pj-venues", placeholder: "CVPR " + (y + 1) });
      f.venue.value = p ? p.venue : "";
      var fName = field("Name", f.name, { req: true }), fVenue = field("Venue", f.venue, { note: "Conference or journal, with the year" });
      // links
      var linkRows = h("div", { class: "pj-rows" }), links = [];
      function addLinkRow(u, l, focus) {
        var r = { url: h("input", { class: "pj-in", type: "url", inputmode: "url", placeholder: "https://…", "aria-label": "Link address", spellcheck: "false" }),
                  label: h("input", { class: "pj-in", type: "text", maxlength: "40", placeholder: "Label", "aria-label": "Link label" }), touched: !!l };
        r.url.value = u || ""; r.label.value = l || "";
        r.url.addEventListener("input", function () { r.url.classList.remove("is-bad"); if (!r.touched) r.label.value = safeHref(r.url.value) ? linkKind(r.url.value).label : ""; });
        r.label.addEventListener("input", function () { r.touched = !!r.label.value; });
        var x = h("button", { class: "pj-iconbtn", type: "button", "aria-label": "Remove this link", title: "Remove" }, [icon("x", 13)]);
        r.row = h("div", { class: "pj-rowf is-link" }, [r.url, r.label, x]);
        x.addEventListener("click", function () { links.splice(links.indexOf(r), 1); r.row.remove(); (linkRows.querySelector("input") || addBtns.querySelector("button")).focus(); });
        links.push(r); linkRows.appendChild(r.row);
        if (focus) { r.url.focus(); r.url.setSelectionRange(r.url.value.length, r.url.value.length); }
        return r;
      }
      (p ? p.links : []).forEach(function (l) { addLinkRow(l.url, l.label); });
      var addBtns = h("div", { class: "pj-addbtns" });
      [["Overleaf", "https://www.overleaf.com/project/", "Overleaf"], ["GitHub", "https://github.com/", "GitHub"], ["Link", "https://", ""]].forEach(function (k) {
        var bt = h("button", { class: "btn", type: "button" }, [icon("plus", 11), k[0]]);
        bt.addEventListener("click", function () { if (links.length >= 12) return; addLinkRow(k[1], k[2], true); });
        addBtns.appendChild(bt);
      });
      var fLinks = field("Links", linkRows, { note: "Overleaf, GitHub, anything" , extra: [addBtns] });
      fLinks.querySelector("label").removeAttribute("for");
      // deadline
      var dl = p && p.deadline;
      f.dlLabel = h("input", { class: "pj-in", type: "text", maxlength: "60", placeholder: "Paper submission", "aria-label": "Deadline label" });
      f.dlDate = h("input", { class: "pj-in", type: "date", "aria-label": "Deadline date" });
      f.dlTime = h("input", { class: "pj-in", type: "text", inputmode: "numeric", maxlength: "5", placeholder: "23:59", "aria-label": "Deadline time, 24 hours (optional)" });
      f.dlTz = h("select", { class: "pj-in", "aria-label": "Time zone" });
      var zones = ZONES.slice();
      if (dl && dl.tz && !zones.some(function (z) { return z[0] === dl.tz; })) zones.splice(zones.length - 1, 0, [dl.tz, dl.tz.replace(/_/g, " ")]);
      zones.forEach(function (z) { f.dlTz.appendChild(h("option", { value: z[0], text: z[1] })); });
      f.dlLabel.value = dl ? dl.label : ""; f.dlDate.value = dl ? dl.date : ""; f.dlTime.value = dl ? dl.time : ""; f.dlTz.value = dl ? dl.tz : "AoE";
      var live = h("p", { class: "pj-live-line", "aria-live": "polite" });
      function normTime() {
        var v = f.dlTime.value.trim(), m;
        if ((m = /^(\d{1,2})[:.h]?(\d{2})$/.exec(v)) && +m[1] < 24 && +m[2] < 60) f.dlTime.value = pad2(+m[1]) + ":" + m[2];
        else if ((m = /^(\d{1,2})$/.exec(v)) && +m[1] < 24) f.dlTime.value = pad2(+m[1]) + ":00";
      }
      function updateLive() {
        live.textContent = "";
        var d = f.dlDate.value;
        if (!validISO(d)) return;
        var tm = /^([01]\d|2[0-3]):[0-5]\d$/.test(f.dlTime.value.trim()) ? f.dlTime.value.trim() : "", z = f.dlTz.value;
        var o = { date: d, time: tm, tz: z }, at = instantOf(o);
        var src = fmtDay(d, true) + ", " + (tm ? tm : "end of the day") + (z === "local" ? " your time" : " " + zoneShort(z, nameAt(o, at)));
        live.append(icon("clock", 13), h("span", { text: src + (z === "local" ? "" : " = " + fmtLocal(at) + " your time") + " · " + relIn(at - Date.now()) }));
      }
      [f.dlDate, f.dlTime, f.dlTz].forEach(function (i) { i.addEventListener("input", updateLive); i.addEventListener("change", updateLive); });
      f.dlTime.addEventListener("blur", function () { normTime(); updateLive(); });
      var dlClear = h("button", { class: "btn", type: "button", style: "height:28px;padding:0 .7em;font-size:.74rem", text: "Clear" });
      dlClear.addEventListener("click", function () { f.dlLabel.value = ""; f.dlDate.value = ""; f.dlTime.value = ""; f.dlTz.value = "AoE"; updateLive(); f.dlDate.focus(); });
      var fDl = field("Deadline", f.dlLabel, { note: "Time optional: no time means the end of the day", extra: [h("div", { class: "pj-dl-grid" }, [f.dlDate, f.dlTime, f.dlTz]), live] });
      // stages
      var stageRows = h("div", { class: "pj-rows" }), stages = [];
      function addStageRow(s, focus) {
        var r = { id: s && s.id, label: h("input", { class: "pj-in", type: "text", maxlength: "60", list: "pj-stage-labels", placeholder: "Abstract", "aria-label": "Stage" }),
                  date: h("input", { class: "pj-in", type: "date", "aria-label": "Stage date" }) };
        r.label.value = s ? s.label : ""; r.date.value = s ? s.date : "";
        var x = h("button", { class: "pj-iconbtn", type: "button", "aria-label": "Remove this stage", title: "Remove" }, [icon("x", 13)]);
        r.row = h("div", { class: "pj-rowf is-stage" }, [r.label, r.date, x]);
        x.addEventListener("click", function () { stages.splice(stages.indexOf(r), 1); r.row.remove(); addStage.focus(); });
        stages.push(r); stageRows.appendChild(r.row);
        if (focus) r.label.focus();
        return r;
      }
      (p ? p.stages : []).forEach(function (s) { addStageRow(s); });
      var addStage = h("button", { class: "btn", type: "button" }, [icon("plus", 11), "Stage"]);
      addStage.addEventListener("click", function () { if (stages.length < 12) addStageRow(null, true); });
      var fStages = field("Stages", stageRows, { note: "Abstract, rebuttal, camera-ready…", extra: [h("div", { class: "pj-addbtns" }, [addStage])] });
      fStages.querySelector("label").removeAttribute("for");
      // start
      f.start = h("input", { class: "pj-in", type: "date" });
      f.start.value = p ? (p.start || isoOfTs(p.created)) : todayISO();
      var fStart = field("Timeline starts", f.start, { note: "Where the rail begins" });
      body.append(formErr, fName, fVenue, fLinks, fDl, fStages, h("div", { class: "pj-f-half" }, [fStart]));
      // footer
      var foot = h("div", { class: "pj-dlg-foot" });
      var cancel = h("button", { class: "btn", type: "button", text: "Cancel" });
      var save = h("button", { class: "btn primary", type: "submit", text: p ? "Save" : "Create project" });
      cancel.addEventListener("click", function () { Dialog.close(); });
      function plainFoot() {
        foot.textContent = "";
        if (p) {
          var arch = h("button", { class: "btn", type: "button" }, [icon("archive", 13), p.archived ? "Unarchive" : "Archive"]);
          arch.addEventListener("click", function () { Dialog.close(true); setArchived(p, !p.archived); });
          var del = h("button", { class: "btn is-danger-text", type: "button", text: "Delete…" });
          del.addEventListener("click", confirmFoot);
          foot.append(arch, del);
        }
        foot.append(h("span", { class: "spacer" }), cancel, save);
      }
      function confirmFoot() {
        foot.textContent = "";
        var n = p.tasks.length;
        var keep = h("button", { class: "btn", type: "button", text: "Keep" });
        var del = h("button", { class: "btn is-danger-text is-strong", type: "button", text: "Delete project" });
        keep.addEventListener("click", function () { plainFoot(); foot.querySelector(".is-danger-text").focus(); });
        del.addEventListener("click", function () { Dialog.close(true); removeProject(p); });
        foot.append(h("div", { class: "pj-del-confirm", role: "alert" }, [h("span", { text: "Delete this project" + (n ? " and its " + plural(n, "item") : "") + "? Undo is available for a while." }), keep, del]));
        keep.focus();
      }
      plainFoot();
      form.append(h("div", { class: "pj-dlg-head" }, [h("h2", { class: "pj-dlg-title", id: "pj-dlg-title", text: p ? "Edit project" : "New project" }), close]), body, foot);
      // validation: inline under the field; the server's 400 at the top of the form
      function fail(fieldBox, input, msg) { fieldBox._err.textContent = msg; fieldBox._err.hidden = false; if (input) { input.classList.add("is-bad"); input.setAttribute("aria-invalid", "true"); input.setAttribute("aria-describedby", fieldBox._err.id); } }
      function clearErrs() { form.querySelectorAll(".pj-err").forEach(function (e) { e.hidden = true; }); form.querySelectorAll(".is-bad").forEach(function (i) { i.classList.remove("is-bad"); i.removeAttribute("aria-invalid"); }); formErr.hidden = true; }
      function collect() {
        clearErrs(); normTime();
        var out = {}, first = null;
        function no(box, input, msg) { fail(box, input, msg); if (!first) first = input; }
        out.name = f.name.value.replace(/\s+/g, " ").trim();
        if (!out.name) no(fName, f.name, "Give the project a name.");
        out.venue = f.venue.value.replace(/\s+/g, " ").trim();
        out.links = [];
        links.forEach(function (r) {
          var u = r.url.value.trim(), l = r.label.value.trim();
          if (!u || /^https?:\/\/$/i.test(u) || u === "https://www.overleaf.com/project/" || u === "https://github.com/") { if (!l || l === "Overleaf" || l === "GitHub") return; }
          if (!safeHref(u)) { no(fLinks, r.url, "Each link needs a full address that starts with http:// or https://."); return; }
          out.links.push({ url: u, label: l });
        });
        var d = f.dlDate.value, tm = f.dlTime.value.trim(), lb = f.dlLabel.value.replace(/\s+/g, " ").trim();
        if (d) {
          if (!validISO(d)) no(fDl, f.dlDate, "Pick a real date for the deadline.");
          if (tm && !/^([01]\d|2[0-3]):[0-5]\d$/.test(tm)) no(fDl, f.dlTime, "Write the time as HH:MM, 24 hours (like 23:59), or leave it empty.");
          out.deadline = { label: lb, date: d, time: tm, tz: f.dlTz.value };
        } else {
          if (tm || lb) no(fDl, f.dlDate, "Pick a date for the deadline, or clear its label and time.");
          out.deadline = null;
        }
        out.stages = [];
        stages.forEach(function (r) {
          var l = r.label.value.replace(/\s+/g, " ").trim(), sd = r.date.value;
          if (!l && !sd) return;
          if (!l) { no(fStages, r.label, "Each stage needs a name and a date."); return; }
          if (!validISO(sd)) { no(fStages, r.date, "Each stage needs a name and a date."); return; }
          var o = { label: l, date: sd }; if (r.id) o.id = r.id; out.stages.push(o);
        });
        if (f.start.value) { if (validISO(f.start.value)) out.start = f.start.value; else no(fStart, f.start, "Pick a real date, or leave it empty."); }
        if (first) { first.focus(); return null; }
        return out;
      }
      // an edit sends only the fields changed here, so a change another tab made to any other field survives; when another
      // tab changed one of these same fields while the dialog was open, the first Save says so instead of overwriting it
      var snap = p ? projFields(p) : null, FIELDS = ["name", "venue", "links", "deadline", "stages", "start"];
      function same(a, b) { return JSON.stringify(a == null ? null : a) === JSON.stringify(b == null ? null : b); }
      var FIELD_NAMES = { name: "the name", venue: "the venue", links: "the links", deadline: "the deadline", stages: "the stages", start: "the start date" };
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var out = collect(); if (!out) return;
        var req = out;
        if (p) {
          req = {};
          FIELDS.forEach(function (k) { if (k in out && !same(out[k], snap[k])) req[k] = out[k]; });
          if (!Object.keys(req).length) { Dialog.close(); announce("No changes."); return; }
        }
        save.disabled = true; save.textContent = p ? "Saving…" : "Creating…";
        var path = p ? "/api/projects/" + p.id : "/api/projects";
        App.inflight++;
        call(path, !p ? req : function () {
          return fresh().then(function (b) {
            var fp = findP(b, p.id);
            if (!fp) throw gone("this project was deleted in another tab");
            var now = projFields(fp), clash = Object.keys(req).filter(function (k) { return !same(now[k], snap[k]) && !same(now[k], req[k]); });
            if (clash.length) { var c = new Error("changed elsewhere"); c.clash = clash; c.now = now; throw c; }
            return req;
          });
        }).then(function (res) {
          App.inflight--; App.mseq++;
          Dialog.close(true);
          if (res && res.board) setBoard(res.board);
          if (!p && res && res.id) {
            announce("Created " + out.name + ".");
            setTimeout(function () { focusColumn(res.id, true); var rec = App.cols[res.id]; if (rec) rec.add.open(); }, 30);
          } else {
            announce("Saved.");
            if (Dialog.retEl && doc.contains(Dialog.retEl)) Dialog.retEl.focus({ preventScroll: true });
            else { var nm = doc.querySelector('[data-fk="name:' + (p && p.id) + '"]'); if (nm) nm.focus({ preventScroll: true }); }
          }
        }, function (err) {
          App.inflight--; App.mseq++;
          save.disabled = false; save.textContent = p ? "Save" : "Create project";
          formErr.textContent = "";
          if (err.clash) {
            err.clash.forEach(function (k) { snap[k] = err.now[k]; });                // seen: a second Save replaces them
            var what = err.clash.map(function (k) { return FIELD_NAMES[k]; }), list = what.length > 1 ? what.slice(0, -1).join(", ") + " and " + what[what.length - 1] : what[0];
            formErr.append(h("b", { text: "Changed elsewhere. " }), "Another tab changed " + list + " while this was open. Save again to use what is here instead, or Cancel to keep that version.");
          } else formErr.append(h("b", { text: "Not saved. " }), cap(err.message || "Something went wrong.") + (/[.!?]$/.test(err.message || "") ? "" : "."));
          formErr.hidden = false;
          body.scrollTop = 0;
        });
      });
      form.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !Pop.el) { e.preventDefault(); e.stopPropagation(); Dialog.close(); }
        else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); form.requestSubmit ? form.requestSubmit() : save.click(); }
        else if (e.key === "Enter" && e.target.tagName === "INPUT" && e.target.type !== "submit") {
          // Enter in a field saves (like a form), except in the rows where it adds the next row
          if (stages.some(function (r) { return r.label === e.target; })) { e.preventDefault(); r2Next(e.target); }
        } else if (e.key === "Tab") {
          var fs = Array.prototype.filter.call(form.querySelectorAll("button, [href], input, select, textarea"), function (x) { return !x.disabled && x.offsetParent !== null; });
          if (!fs.length) return;
          if (e.shiftKey && doc.activeElement === fs[0]) { e.preventDefault(); fs[fs.length - 1].focus(); }
          else if (!e.shiftKey && doc.activeElement === fs[fs.length - 1]) { e.preventDefault(); fs[0].focus(); }
        }
        e.stopPropagation();
      });
      function r2Next(inp) { var r = null; stages.forEach(function (x) { if (x.label === inp) r = x; }); if (r) r.date.focus(); }
      Dialog.scrim = h("div", { class: "pj-scrim" });
      Dialog.scrim.addEventListener("click", function () { Dialog.close(); });
      doc.body.append(Dialog.scrim, form);
      Dialog.el = form; Dialog.retEl = Dialog.ret;
      doc.body.classList.add("has-overlay");
      hold("dialog", true);
      updateLive();
      var target = opts.focus === "deadline" ? f.dlDate : opts.focus === "stage" ? addStageRow(null, false).label : f.name;
      target.focus({ preventScroll: true });
      if (opts.focus) { var box = target.closest(".pj-f"); if (box) box.scrollIntoView({ block: "center" }); }
    },
    close: function (quiet) {
      if (!Dialog.el) return;
      var ret = Dialog.ret;
      Dialog.el.remove(); if (Dialog.scrim) Dialog.scrim.remove();
      Dialog.el = Dialog.scrim = null; Dialog.ret = null;
      doc.body.classList.remove("has-overlay");
      if (!quiet && ret && doc.contains(ret) && ret !== doc.body) ret.focus({ preventScroll: true });
      hold("dialog", false);
    }
  };

  // =========================================================================== drag and drop (pointer events: mouse, touch and pen alike)
  var Drag = {
    s: null, lastEnd: 0,
    itemDown: function (e, li, t, rec) {
      if (Drag.s || e.button !== 0 || t.done || !ID.test(t.id) || li.querySelector(".pj-edit, .pj-note-ed")) return;
      var grip = e.target.closest && e.target.closest(".pj-igrip"), touch = e.pointerType === "touch";
      if (!grip && !touch) return;
      if (!grip && e.target.closest("input, textarea, button, a, label")) return;
      if (grip) e.preventDefault();
      Drag.arm({ kind: "item", li: li, t: t, rec: rec, id: e.pointerId, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY }, grip ? 0 : 300);
    },
    colDown: function (e, rec) {
      if (Drag.s || e.button !== 0 || !ID.test(rec.pid)) return;
      e.preventDefault();
      Drag.arm({ kind: "col", rec: rec, id: e.pointerId, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY }, e.pointerType === "touch" ? 150 : 0);
    },
    arm: function (s, delay) {
      Drag.s = s;
      if (delay) s.timer = setTimeout(function () { if (Drag.s === s && !s.started) { s.timer = null; Drag.begin(); try { if (navigator.vibrate) navigator.vibrate(8); } catch (x) {} } }, delay);
      win.addEventListener("pointermove", Drag.move, true);
      win.addEventListener("pointerup", Drag.up, true);
      win.addEventListener("pointercancel", Drag.cancel, true);
      win.addEventListener("touchmove", Drag.touch, { passive: false, capture: true });
      doc.addEventListener("keydown", Drag.key, true);
    },
    unarm: function () {
      var s = Drag.s; if (!s) return;
      clearTimeout(s.timer); if (s.raf) cancelAnimationFrame(s.raf);
      win.removeEventListener("pointermove", Drag.move, true);
      win.removeEventListener("pointerup", Drag.up, true);
      win.removeEventListener("pointercancel", Drag.cancel, true);
      win.removeEventListener("touchmove", Drag.touch, { passive: false, capture: true });
      doc.removeEventListener("keydown", Drag.key, true);
    },
    move: function (e) {
      var s = Drag.s; if (!s || e.pointerId !== s.id) return;
      s.x = e.clientX; s.y = e.clientY;
      if (!s.started) {
        var d = Math.abs(s.x - s.x0) + Math.abs(s.y - s.y0);
        if (s.timer) { if (d > 10) Drag.cancel(); return; }                   // a long-press that moves is a scroll
        if (d < 5) return;
        Drag.begin();
      }
      if (e.cancelable) e.preventDefault();
      Drag.update();
    },
    touch: function (e) { if (Drag.s && Drag.s.started && e.cancelable) e.preventDefault(); },
    key: function (e) { if (e.key === "Escape" && Drag.s) { e.preventDefault(); e.stopPropagation(); Drag.cancel(); } },
    begin: function () {
      var s = Drag.s; if (!s || s.started) return;
      s.started = true;
      Pop.close(true);
      hold("drag", true);
      doc.body.classList.add("is-dragging");
      var board = $("board");
      board.classList.add("is-drag");
      Object.keys(App.cols).forEach(function (k) { railLight(App.cols[k], null, false); });
      if (s.kind === "item") {
        var r = s.li.getBoundingClientRect();
        s.dx = s.x0 - r.left; s.dy = s.y0 - r.top;
        var g = s.li.cloneNode(true);
        g.classList.add("pj-ghost"); g.classList.remove("is-lit");
        ["tabindex", "data-fk", "aria-describedby", "data-id"].forEach(function (a) { g.removeAttribute(a); });
        g.setAttribute("aria-hidden", "true");
        g.style.width = r.width + "px";
        doc.body.appendChild(g);
        s.ghost = g;
        s.li.classList.add("is-drag-src");
        s.line = h("div", { class: "pj-insert", "aria-hidden": "true" });
      } else {
        s.board = board; s.scroll0 = board.scrollLeft;
        s.maxScroll = Math.max(0, board.scrollWidth - board.clientWidth);   // before the lifted column widens the overflow
        s.cols = App.order.map(function (id) { var rc = App.cols[id], r2 = rc.el.getBoundingClientRect(); return { rec: rc, cx: r2.left + r2.width / 2 + board.scrollLeft }; });
        s.from = App.order.indexOf(s.rec.pid); s.to = s.from;
        var rr = s.rec.el.getBoundingClientRect(); s.W = rr.width + (parseFloat(getComputedStyle(board).columnGap) || 20);
        s.rec.el.classList.add("is-col-drag");
        s.cols.forEach(function (c) { if (c.rec !== s.rec) c.rec.el.classList.add("is-col-shift"); });
      }
      s.raf = requestAnimationFrame(Drag.loop);
      Drag.update();
    },
    // the board scrolls sideways near its edges and the page near the window's
    loop: function () {
      var s = Drag.s; if (!s || !s.started) return;
      var board = $("board"), r = board.getBoundingClientRect(), E = 64, vx = 0, vy = 0, topEdge = 54;
      if (s.x < r.left + E) vx = -Math.min(22, Math.ceil((r.left + E - s.x) / 3));
      else if (s.x > r.right - E) vx = Math.min(22, Math.ceil((s.x - (r.right - E)) / 3));
      if (s.kind === "item") {
        if (s.y < topEdge + E) vy = -Math.min(22, Math.ceil((topEdge + E - s.y) / 3));
        else if (s.y > win.innerHeight - E) vy = Math.min(22, Math.ceil((s.y - (win.innerHeight - E)) / 3));
      }
      var bx = board.scrollLeft, wy = win.scrollY;
      if (vx) board.scrollLeft = s.kind === "col" ? clamp(bx + vx, 0, s.maxScroll) : bx + vx;   // a lifted column never scrolls past the last one
      if (vy) win.scrollTo(win.scrollX, win.scrollY + vy);
      if (board.scrollLeft !== bx || win.scrollY !== wy) Drag.update();
      s.raf = requestAnimationFrame(Drag.loop);
    },
    target: function (x, y) {
      var s = Drag.s, recs = App.order.map(function (id) { return App.cols[id]; }).filter(Boolean), best = null, bd = Infinity;
      recs.forEach(function (rc) {
        var r = rc.el.getBoundingClientRect(), d = x < r.left ? r.left - x : x > r.right ? x - r.right : 0;
        if (d < bd) { bd = d; best = rc; }
      });
      if (!best || bd > 60) return null;
      var rows = Array.prototype.filter.call(best.list.children, function (n) { return n !== s.li && n.classList && n.classList.contains("pj-item"); });
      var slot = rows.length;
      for (var j = 0; j < rows.length; j++) { var rr = rows[j].getBoundingClientRect(); if (y < rr.top + rr.height / 2) { slot = j; break; } }
      return { rec: best, rows: rows, slot: slot, ids: rows.map(function (n) { return n.getAttribute("data-id"); }) };
    },
    update: function () {
      var s = Drag.s; if (!s || !s.started) return;
      if (s.kind === "item") {
        s.ghost.style.transform = "translate3d(" + Math.round(s.x - s.dx) + "px," + Math.round(s.y - s.dy) + "px,0) rotate(" + (reduceMotion ? 0 : 2) + "deg)";
        var tg = Drag.target(s.x, s.y);
        s.tg = tg;
        if (!tg) { if (s.line.parentNode) s.line.remove(); return; }
        var body = tg.rec.body, br = body.getBoundingClientRect(), y;
        if (tg.slot < tg.rows.length) y = tg.rows[tg.slot].getBoundingClientRect().top - br.top - 1;
        else if (tg.rows.length) y = tg.rows[tg.rows.length - 1].getBoundingClientRect().bottom - br.top + 1;
        else y = tg.rec.list.getBoundingClientRect().top - br.top + 2;
        if (s.line.parentNode !== body) body.appendChild(s.line);
        s.line.style.top = Math.round(y) + "px";
      } else {
        // the lifted column's centre stays between the first and the last slot
        var cx0 = s.cols[s.from].cx, dx = clamp((s.x - s.x0) + (s.board.scrollLeft - s.scroll0), s.cols[0].cx - cx0, s.cols[s.cols.length - 1].cx - cx0);
        s.rec.el.style.transform = "translate3d(" + Math.round(dx) + "px,-4px,0)";
        var c = cx0 + dx, to = s.from, best = Infinity;
        s.cols.forEach(function (o, i) { var d = Math.abs(o.cx - c); if (d < best) { best = d; to = i; } });   // the nearest slot
        s.to = to;
        s.cols.forEach(function (o, i) {
          if (i === s.from) return;
          var sh = 0;
          if (s.from < to && i > s.from && i <= to) sh = -s.W;
          else if (s.from > to && i >= to && i < s.from) sh = s.W;
          o.rec.el.style.transform = sh ? "translate3d(" + sh + "px,0,0)" : "";
        });
      }
    },
    teardown: function (s) {
      doc.body.classList.remove("is-dragging");
      $("board").classList.remove("is-drag");
      if (s.kind === "item") {
        if (s.ghost) s.ghost.remove();
        if (s.line) s.line.remove();
        s.li.classList.remove("is-drag-src");
      } else {
        (s.cols || []).forEach(function (c) { var el = c.rec.el; el.style.transition = "none"; el.style.transform = ""; el.classList.remove("is-col-shift", "is-col-drag"); });
        void $("board").offsetWidth;
        (s.cols || []).forEach(function (c) { c.rec.el.style.transition = ""; });
      }
    },
    up: function (e) {
      var s = Drag.s; if (!s || e.pointerId !== s.id) return;
      Drag.unarm();
      if (!s.started) { Drag.s = null; return; }
      e.preventDefault();
      Drag.lastEnd = Date.now();
      var plan = null;
      if (s.kind === "item" && s.tg) {
        var dst = s.tg.rec.p;
        plan = { pid: s.tg.rec.pid, idx: dropIndex(dst, s.tg.ids, s.tg.slot, s.t.id), slot: s.tg.slot };
      }
      var fromRect = s.kind === "col" ? s.rec.el.getBoundingClientRect() : null, ids = null;
      if (s.kind === "col" && s.to !== s.from) { ids = App.order.slice(); ids.splice(s.from, 1); ids.splice(s.to, 0, s.rec.pid); }
      Drag.teardown(s);
      Drag.s = null;
      App.refocus = s.kind === "item" ? [s.t.id] : ["name:" + s.rec.pid];
      hold("press", false);                                                   // the drop is the gesture's end: show it now (the glide measures it)
      hold("drag", false);
      if (plan) moveTask(s.t, plan.pid, plan.idx, plan.slot);
      if (ids) reorder(ids, s.rec.pid, s.to);
      if (fromRect && !reduceMotion) {                                          // glide the dropped column into its slot
        var el = s.rec.el, to = el.getBoundingClientRect(), dx = fromRect.left - to.left;
        if (Math.abs(dx) > 1) {
          el.style.transition = "none"; el.style.transform = "translate3d(" + dx + "px,-4px,0)";
          void el.offsetWidth;
          el.style.transition = "transform .22s cubic-bezier(.2,.7,.3,1)"; el.style.transform = "";
          setTimeout(function () { el.style.transition = ""; }, 260);
        }
      }
    },
    cancel: function () {
      var s = Drag.s; if (!s) return;
      Drag.unarm();
      if (s.started) { Drag.teardown(s); Drag.lastEnd = Date.now(); Drag.s = null; hold("drag", false); }
      else Drag.s = null;
    }
  };

  // =========================================================================== chrome, keyboard, sync, boot
  function sound(kind) { var u = win.LearnerUI; if (u && u.sound && u.sound.play) { try { u.sound.play(kind); } catch (e) {} } }
  function linkApps(info) {
    var urls = (info && info.urls) || {};
    [["research", "Learner Research", "papers and books turned into study pages", "uv run harness serve"],
     ["general", "Learner General", "learn any topic with a tutor", "uv run harness general"]].forEach(function (a) {
      doc.querySelectorAll("[data-app='" + a[0] + "']").forEach(function (el) {
        var u = urls[a[0]];
        if (u && /^https?:\/\//i.test(u)) { el.setAttribute("href", u); el.title = a[1] + ": " + a[2]; el.onclick = null; }
        else {
          el.setAttribute("href", "#"); el.title = a[1] + " runs as its own server: " + a[3];
          el.onclick = function (e) { e.preventDefault(); toast(a[1] + " runs as its own server: start it with " + a[3] + "."); };
        }
      });
    });
  }
  function bindChrome() {
    $("new-project").addEventListener("click", function () { if (App.board) Dialog.open(null, { ret: $("new-project") }); });
    $("export-btn").addEventListener("click", function () { if (!App.board) return; if (Pop.el && Pop.trig === $("export-btn")) Pop.close(); else exportMenu(); });
    $("export-btn").addEventListener("keydown", function (e) { if (App.board && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); exportMenu(); if (e.key === "ArrowUp" && Pop.el) { var it = Pop.el.querySelectorAll(".pj-mi"); if (it.length) it[it.length - 1].focus(); } } });
    $("people-btn").addEventListener("click", function () { if (!App.board) return; if (Pop.el && Pop.trig === $("people-btn")) Pop.close(); else settingsPop(); });
    $("brand-link").addEventListener("click", function (e) { if (location.search) return; e.preventDefault(); win.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" }); });
    var search = $("search"), st = null;
    search.addEventListener("input", function () {
      clearTimeout(st);
      st = setTimeout(function () { setFilter({ q: search.value }); }, 80);
    });
    search.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); if (search.value) { search.value = ""; setFilter({ q: "" }); } else search.blur(); }
      else if (e.key === "Enter") { e.preventDefault(); var first = doc.querySelector(".pj-item"); if (first) first.focus(); }
    });
    $("hide-done").addEventListener("change", function () { setFilter({ hideDone: $("hide-done").checked }); });
    $("archived-btn").addEventListener("click", function () { setFilter({ archived: !App.f.archived }); });
    // a press holds re-renders back until its click has landed: a board that arrives mid-press (a poll, an edit's answer,
    // the update a closing popover lets through) would otherwise rebuild the row under the pointer and the click would
    // fall on a detached node. Registered before the popover's own handler so the hold is already on when that one closes.
    var pressT = null, pressSafe = null;
    function pressEnd() { clearTimeout(pressT); clearTimeout(pressSafe); pressT = setTimeout(function () { hold("press", false); }, 0); }
    doc.addEventListener("pointerdown", function (e) {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      clearTimeout(pressT); clearTimeout(pressSafe);
      hold("press", true);
      pressSafe = setTimeout(function () { hold("press", false); }, 4000);   // a press whose release never reaches the page
    }, true);
    win.addEventListener("pointerup", pressEnd, true);
    win.addEventListener("pointercancel", pressEnd, true);
    win.addEventListener("blur", pressEnd);
    // popovers: an outside press closes them; the board scrolling sideways takes their anchor away
    doc.addEventListener("pointerdown", function (e) {
      if (!Pop.el || Pop.el.contains(e.target) || (Pop.trig && Pop.trig.contains(e.target)) || (Pop.scrim && e.target === Pop.scrim)) return;
      Pop.close(true);
    }, true);
    $("board").addEventListener("scroll", function () { if (Pop.el && !Pop.el.classList.contains("is-sheet") && !Pop.el.classList.contains("is-center") && Pop.trig && $("board").contains(Pop.trig)) Pop.close(true); }, { passive: true });
    var rt = null;
    win.addEventListener("resize", function () {
      clearTimeout(rt);
      rt = setTimeout(function () {
        if (Pop.el) Pop.place();
        if (!App.board) return;
        renderHorizon(buildModel());
        App.order.forEach(function (id) { drawRail(App.cols[id]); });
      }, 120);
    });
    doc.addEventListener("keydown", function (e) {
      if (e.defaultPrevented) return;
      if (e.key === "Escape") {
        if (Pop.el) { e.preventDefault(); Pop.close(); return; }
        if (Dialog.el) { e.preventDefault(); Dialog.close(); return; }
        return;
      }
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && (e.key === "z" || e.key === "Z") && App.undo && Date.now() < App.undo.until && !isTyping(e.target)) {
        e.preventDefault(); var u = App.undo; App.undo = null; hideToast(); restore(u.xid); return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target) || Dialog.el || Pop.el || Drag.s || !App.board) return;
      if (e.key === "/") { e.preventDefault(); search.focus(); search.select(); }
      else if (e.key === "p" || e.key === "P") { e.preventDefault(); Dialog.open(null); }
      else if (e.key === "n" || e.key === "N") { e.preventDefault(); newItemHere(); }
      else if (e.key === "?") { e.preventDefault(); shortcuts(); }
    });
    // Tab inside a centred popover or sheet stays inside it
    doc.addEventListener("keydown", function (e) {
      if (e.key !== "Tab" || !Pop.el || !Pop.el.getAttribute("aria-modal")) return;
      var fs = Array.prototype.filter.call(Pop.el.querySelectorAll("button, [href], input, select, textarea"), function (x) { return !x.disabled && x.offsetParent !== null; });
      if (!fs.length) return;
      if (e.shiftKey && (doc.activeElement === fs[0] || doc.activeElement === Pop.el)) { e.preventDefault(); fs[fs.length - 1].focus(); }
      else if (!e.shiftKey && doc.activeElement === fs[fs.length - 1]) { e.preventDefault(); fs[0].focus(); }
    });
    // sync: poll while the tab is visible, at once when it comes back
    setInterval(function () { if (!doc.hidden) poll(); }, 15000);
    win.addEventListener("focus", poll);
    doc.addEventListener("visibilitychange", function () { if (!doc.hidden) poll(); });
    setInterval(function () { if (App.board && !busy() && !doc.hidden) render(); }, 60000);     // countdowns, today, overdue
    if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(function () { if (App.board && !busy()) render(); });
  }
  function loadPrefs() {
    try { var f = JSON.parse(lsGet("filters") || "{}"); App.f.hideDone = !!f.hideDone; App.f.archived = !!f.archived; } catch (e) {}
    try { App.doneOpen = JSON.parse(lsGet("done-open") || "{}") || {}; } catch (e) { App.doneOpen = {}; }
  }
  function start(board) {
    App.board = board;
    App.offline = false;
    render();
    win.__pjReady = true;
  }
  function offline() {
    App.offline = true;
    ["new-project", "export-btn", "people-btn"].forEach(function (id) { var b = $(id); b.disabled = true; b.title = "The board needs its server: uv run harness projects"; });
    $("toolbar").hidden = true; $("horizon").hidden = true; $("board").hidden = true;
    $("summary").textContent = "";
    showState("offline");
    win.__pjReady = true;
  }
  function boot() {
    var demo = /(?:^|[?&])demo=1(?:&|$)/.test(location.search);
    loadPrefs();
    bindChrome();
    if (location.protocol === "file:") { linkApps(null); offline(); return; }   // opened from disk: no API to ask
    if (demo) {
      $("demo-pill").hidden = false;
      doc.title = "Learner Projects · Demo";
      fetch("../static/demo.json", { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (raw) {
        App.src = DemoSource(raw);
        App.src.health().then(linkApps, function () { linkApps(null); });
        return App.src.load();
      }).then(start, function () { linkApps(null); offline(); });
    } else {
      App.src = LiveSource();
      App.src.health().then(function (j) {
        linkApps(j);
        if (!j || j.app !== "learner-projects") throw new Error("not the board server");
        return App.src.load();
      }).then(start, function () { linkApps(null); offline(); });
    }
  }
  // hooks for the tests and the screenshot scripts; instantOf answers a Date here (inside, instants are ms numbers)
  win.LearnerProjects = { App: App, render: function () { render(); }, parseSmart: parseSmart, instantOf: function (dl) { return new Date(instantOf(dl)); }, countdown: countdown };
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", boot); else boot();
})();
