// Car Recall Lookup: one search box (make, model, year or recall number) and a VIN check.
// Without JS the pages still work: the brand list and links do the same job.
(function () {
  "use strict";
  function key(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9]/g, ""); }
  function slug(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, ""); }
  function words(s) { return String(s || "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean); }
  function el(tag, text, attrs) {
    var e = document.createElement(tag);
    if (text != null) e.textContent = text;
    for (var k in attrs || {}) e.setAttribute(k, attrs[k]);
    return e;
  }
  function plural(n, w) { return n.toLocaleString("en-US") + " " + w + (n === 1 ? "" : "s"); }
  function span(ys) { return ys.length > 1 ? ys[0] + "–" + ys[ys.length - 1] : String(ys[0]); }

  var data = null, loading = null, entries = [];
  function load() {
    if (!loading) {
      loading = fetch("/index.json").then(function (r) {
        if (!r.ok) throw new Error("index");
        return r.json();
      }).then(function (d) {
        data = d;
        d.makes.forEach(function (m) {
          entries.push({ make: m, model: null, words: words(m.name), key: key(m.name), mkey: "", n: 0 });
          m.models.forEach(function (x) {
            entries.push({ make: m, model: x, words: words(m.name + " " + x.name), key: key(m.name + x.name),
                           mkey: key(x.name), n: x.n || 0 });
          });
        });
        return d;
      }).catch(function (e) { loading = null; entries = []; throw e; });
    }
    return loading;
  }

  // ── search box ──────────────────────────────────────────
  var RECALL = /(?:^|[^0-9a-z])(\d{2})\s*v\s*-?\s*(\d{3})(?:000)?(?![0-9a-z])/i;
  var FIRST_YEAR = 2015;  // the site covers model year 2015 and newer

  // nicknames people type → words in our brand names
  var ALIAS = { chevy: "chevrolet", vw: "volkswagen", benz: "mercedes", merc: "mercedes", mb: "mercedes",
                hd: "harley", caddy: "cadillac", alfa: "alfa", rr: "rolls" };

  function parse(q) {
    var year = null, rest = [];
    words(q).map(function (w) { return ALIAS[w] || w; }).forEach(function (w) {
      var n = parseInt(w, 10);
      if (/^\d{4}$/.test(w) && n >= 1980 && n <= 2035 && year === null) year = n;
      else rest.push(w);
    });
    return { year: year, tokens: rest, joined: rest.join("") };
  }

  function matches(e, p) {
    if (!p.tokens.length) return false;
    var ok = p.tokens.every(function (t) {
      return e.words.some(function (w) { return w.indexOf(t) === 0; }) || e.key.indexOf(t) >= 0;
    });
    return ok || (p.joined.length >= 2 && e.key.indexOf(p.joined) >= 0);
  }

  function score(e, p) {
    // words that name the make ("mercedes", "ford") are dropped before comparing the model
    var mw = words(e.make.name);
    var qm = p.tokens.filter(function (t) {
      return !mw.some(function (w) { return w.indexOf(t) === 0; });
    }).join("");
    if (!e.model) return qm === "" ? -1 : 5;           // only the make typed: the make itself first
    if (e.mkey === qm || e.mkey === p.joined) return 0;  // "range rover": "rover" is also a make word
    if (e.mkey.indexOf(qm) === 0) return 1;
    return 2;
  }

  function suggest(q) {
    var m = RECALL.exec(q);
    if (m) {
      var id = (m[1] + "v" + m[2]).toLowerCase() + "000";
      return [{ label: "Recall " + m[1] + "V-" + m[2].toUpperCase(), meta: "NHTSA campaign", url: "/recall/" + id + "/" }];
    }
    if (!data) return [];
    var p = parse(q);
    var hits = entries.filter(function (e) { return matches(e, p); });
    function hasYear(e) { return p.year && e.model && e.model.years.indexOf(p.year) >= 0 ? 0 : 1; }
    function makeOnly(e) { return score(e, p) === -1 ? 0 : 1; }
    hits.sort(function (a, b) {
      return makeOnly(a) - makeOnly(b) || hasYear(a) - hasYear(b) || score(a, p) - score(b, p) || b.n - a.n ||
        a.words.length - b.words.length;
    });
    return hits.slice(0, 8).map(function (e) {
      var ms = e.make.slug;
      if (!e.model) return { label: e.make.name, meta: p.year ? "All models · pick a model for " + p.year : "All models",
                             url: "/" + ms + "/" };
      var x = e.model, name = e.make.name + " " + x.name;
      if (p.year && x.years.indexOf(p.year) >= 0)
        return { label: p.year + " " + name, meta: "See recalls", url: "/" + ms + "/" + x.slug + "/" + p.year + "/" };
      var meta = span(x.years) + " · " + plural(e.n, "recall");
      if (p.year) meta = (p.year < FIRST_YEAR ? "We cover " + FIRST_YEAR + " and newer · " : "No " + p.year + " recalls · ") + meta;
      return { label: name, meta: meta, url: "/" + ms + "/" + x.slug + "/" };
    });
  }

  var prefilled = false;
  function initSearch(form) {
    var input = form.querySelector("input"), list = form.querySelector('[role="listbox"]');
    var status = form.querySelector('[role="status"]'), items = [], active = -1;
    if (!input || !list) return;

    function close() {
      list.hidden = true; list.innerHTML = ""; active = -1;
      input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    }
    function go(url) { window.location.href = url; }
    function mark(i) {
      var lis = list.querySelectorAll('[role="option"]');
      for (var j = 0; j < lis.length; j++) lis[j].setAttribute("aria-selected", j === i ? "true" : "false");
      active = i;
      if (i >= 0 && lis[i]) {
        input.setAttribute("aria-activedescendant", lis[i].id);
        if (lis[i].scrollIntoView) lis[i].scrollIntoView({ block: "nearest" });
      } else input.removeAttribute("aria-activedescendant");
    }
    function render() {
      var q = input.value;
      if (!q.trim()) { close(); status.textContent = ""; return; }
      items = suggest(q);
      list.innerHTML = "";
      items.forEach(function (s, i) {
        var li = el("li", null, { id: "q-opt-" + i, role: "option", "aria-selected": "false" });
        li.appendChild(el("b", s.label));
        li.appendChild(el("span", s.meta));
        li.addEventListener("mousedown", function (ev) { ev.preventDefault(); go(s.url); });
        list.appendChild(li);
      });
      if (!items.length && data) {
        list.appendChild(el("li", "No match. Try the brand name, like Ford or Toyota.",
                            { "class": "none", role: "option", "aria-disabled": "true", id: "q-none" }));
      }
      var open = list.children.length > 0;
      list.hidden = !open;
      input.setAttribute("aria-expanded", open ? "true" : "false");
      active = -1;
      status.textContent = data ? (items.length ? plural(items.length, "suggestion") : "No match") : "";
    }

    function unavailable() {
      list.innerHTML = "";
      list.appendChild(el("li", "Search isn’t available right now. Pick your brand from the list on the home page.",
                          { "class": "none", role: "option", "aria-disabled": "true", id: "q-none" }));
      list.hidden = false; input.setAttribute("aria-expanded", "true");
      status.textContent = "Search isn’t available right now.";
    }
    input.addEventListener("focus", function () { load().then(function () { if (input.value) render(); }, function () {}); });
    input.addEventListener("input", function () {
      if (data) render(); else load().then(render, function () { if (RECALL.test(input.value)) render(); else unavailable(); });
    });
    // /?q=honda (shared links, the 404 page, search engines): fill the box and show suggestions
    var pre = new URLSearchParams(location.search).get("q");
    if (pre && !prefilled) {
      prefilled = true;
      input.value = pre;
      load().then(function () {
        var s = suggest(pre);
        if (s.length === 1) return go(s[0].url);
        input.focus(); render();
      }, unavailable);
    }
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown" && items.length) {
        ev.preventDefault();
        if (list.hidden) render();
        mark(Math.min(active + 1, items.length - 1));
      } else if (ev.key === "ArrowUp" && items.length) {
        ev.preventDefault();
        mark(Math.max(active - 1, 0));
      } else if (ev.key === "Escape") {
        close();
      }
    });
    input.addEventListener("blur", function () { setTimeout(close, 150); });
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var run = function () {
        var s = suggest(input.value);
        if (s.length) return go(s[active >= 0 && active < s.length ? active : 0].url);
        render();
        input.focus();
      };
      if (data || RECALL.test(input.value)) run(); else load().then(run, unavailable);
    });
  }

  // ── VIN check ───────────────────────────────────────────
  var VIN = /^[A-HJ-NPR-Z0-9]{17}$/;
  var NHTSA = "https://www.nhtsa.gov/recalls";

  // NHTSA lists one car under several names ("Silverado" and "Silverado 1500", "CR-V" and "CR-V Hybrid"),
  // so every name vPIC gives is tried and the ranked matches come back: exact names first, then those
  // that have the decoded model year.
  function vinCandidates(r) {
    var m = r.Model || "", c = [m, r.Series, r.Trim, m + " " + (r.Series || ""), m + " " + (r.Trim || ""),
                                m + " " + (r.Series || "") + " " + (r.Trim || "")];
    if (/hev|hybrid/i.test((r.ElectrificationLevel || "") + " " + (r.Trim || "") + " " + (r.Series || ""))) c.push(m + " Hybrid");
    if (/phev|plug/i.test(r.ElectrificationLevel || "")) c.push(m + " Plug-in Hybrid", m + " Prime");
    return c.map(key).filter(function (k, i, a) { return k.length >= 2 && a.indexOf(k) === i; });
  }
  function findModels(make, r, year) {
    var cands = vinCandidates(r), out = [];
    make.models.forEach(function (x) {
      var k = key(x.name), best = 0;
      cands.forEach(function (c) {
        if (c === k) best = Math.max(best, k.length + 100);
        else if (k.length >= 3 && c.length >= 3 && (k.indexOf(c) === 0 || c.indexOf(k) === 0))
          best = Math.max(best, Math.min(k.length, c.length));
      });
      if (best) out.push({ x: x, score: best, exact: best >= 100, has: x.years.indexOf(year) >= 0 });
    });
    out.sort(function (a, b) { return (b.exact - a.exact) || (b.has - a.has) || (b.score - a.score); });
    return out;
  }

  var vinData = {};
  function loadMake(slug) {
    if (!vinData[slug]) {
      vinData[slug] = fetch("/vin/" + slug + ".json").then(function (r) {
        if (!r.ok) throw new Error("vin");
        return r.json();
      });
      vinData[slug].catch(function () { delete vinData[slug]; });
    }
    return vinData[slug];
  }
  var TAGS = { dnd: "Do not drive", park: "Park outside", fire: "Fire risk", pending: "Fix not ready yet" };
  var SHOW = 5;
  function fmtDate(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || "");
    if (!m) return "";
    return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][+m[2] - 1] +
      " " + (+m[3]) + ", " + m[1];
  }
  function para(parts, cls) {
    var p = el("p", null, cls ? { "class": cls } : null);
    (parts || []).forEach(function (x) {
      if (typeof x === "string") p.appendChild(document.createTextNode(x));
      else p.appendChild(el("a", x[0], { href: x[1] }));
    });
    return p;
  }

  function initVin(form) {
    var input = form.querySelector('input[name="vin"]'), out = form.querySelector(".vin-result");
    var count = form.querySelector("#vin-count");
    if (!input || !out) return;
    function show(parts) {
      out.innerHTML = "";
      var p = el("p");
      parts.forEach(function (x) {
        if (typeof x === "string") p.appendChild(document.createTextNode(x));
        else p.appendChild(el("a", x[0], { href: x[1] }));
      });
      out.appendChild(p);
    }

    // 결과 카드: 차 이름 → 그 연식의 리콜 목록 → "고쳐졌는지"는 VIN으로 공식 확인.
    // recs: null = 목록을 못 가져옴, [] = 리콜 없음, [[id, 제목, 날짜, [태그]]...]
    function card(vin, name, make, recs, note, page) {
      out.innerHTML = "";
      var box = el("div", null, { "class": "vin-card" });
      var head = el("p", null, { "class": "vin-car" });
      head.appendChild(el("strong", name));
      head.appendChild(el("span", "VIN " + vin, { "class": "vin-no" }));
      box.appendChild(head);
      if (recs && recs.length) {
        var hot = recs.filter(function (x) { return x[3].indexOf("dnd") >= 0 || x[3].indexOf("park") >= 0; }).length;
        box.appendChild(para([recs.length + " recall" + (recs.length === 1 ? "" : "s") + " for this model year" +
          (hot ? ", " + hot + " with a do-not-drive or park-outside warning." : ".")], "vin-count"));
        var ul = el("ul", null, { "class": "vin-list" });
        recs.slice(0, SHOW).forEach(function (x) {
          var li = el("li", null, x[3].indexOf("dnd") >= 0 || x[3].indexOf("park") >= 0 ? { "class": "urgent" } : null);
          var top = el("span", fmtDate(x[2]), { "class": "when" });
          x[3].forEach(function (t) {
            if (TAGS[t]) top.appendChild(el("span", TAGS[t], { "class": "tag t-" + t }));
          });
          li.appendChild(top);
          li.appendChild(el("a", x[1], { href: "/recall/" + x[0].toLowerCase() + "/" }));
          ul.appendChild(li);
        });
        box.appendChild(ul);
        box.appendChild(para([[recs.length > SHOW ? "See all " + recs.length + " recalls" : "What to do about these recalls",
          page]], "vin-more"));
      }
      if (note) box.appendChild(para(note, "vin-note"));
      var next = el("div", null, { "class": "vin-next" });
      var q = el("p");
      q.appendChild(el("strong", "Was your car already fixed? "));
      q.appendChild(document.createTextNode(
        "Recalls are listed by model year, and not every car is included. A check with your VIN at NHTSA" +
        (make.lookup ? " or " + make.name : "") + " shows which recalls apply to this car and whether they were repaired."));
      next.appendChild(q);
      var btns = el("p", null, { "class": "vin-btns" });
      btns.appendChild(el("a", "Check this VIN at NHTSA", { href: NHTSA + "?vin=" + encodeURIComponent(vin),
        "class": "btn", target: "_blank", rel: "noopener nofollow" }));
      if (make.lookup) {
        btns.appendChild(el("a", make.name + " recall lookup", { href: make.lookup, "class": "btn alt",
          target: "_blank", rel: "noopener nofollow" }));
      }
      if (navigator.clipboard) {
        var cp = el("button", "Copy VIN", { type: "button", "class": "alt" });
        cp.addEventListener("click", function () {
          navigator.clipboard.writeText(vin).then(function () { cp.textContent = "Copied"; });
        });
        btns.appendChild(cp);
      }
      next.appendChild(btns);
      box.appendChild(next);
      out.appendChild(box);
    }
    input.addEventListener("input", function () {
      var v = input.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
      if (v !== input.value) {
        var pos = input.selectionStart, drop = input.value.slice(0, pos).replace(/[A-Za-z0-9]/g, "").length;
        input.value = v;
        try { input.setSelectionRange(pos - drop, pos - drop); } catch (e) { /* type=search in old browsers */ }
      }
      if (count) count.textContent = v.length + "/17";
    });
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var v = input.value.trim().toUpperCase();
      var nhtsa = NHTSA + "?vin=" + encodeURIComponent(v);
      if (!VIN.test(v)) {
        show(["A VIN has 17 letters and numbers. It never uses the letters I, O or Q."]);
        input.focus();
        return;
      }
      show(["Looking up your VIN…"]);
      // the two requests are handled apart: a missing index.json must not hide a VIN vPIC decoded fine
      var idx = load().then(function (d) { return d; }, function () { return null; });
      var dec = fetch("https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/" + v + "?format=json")
        .then(function (r) { return r.json(); });
      Promise.all([idx, dec])
        .then(function (res) {
          var r = ((res[1] && res[1].Results) || [])[0] || {};
          var year = parseInt(r.ModelYear, 10);
          if (!r.Make || !year) {
            show(["We couldn’t read that VIN. Check the 17 characters, or try it at ", ["nhtsa.gov/recalls", nhtsa], "."]);
            return;
          }
          // ErrorCode "1" = check digit doesn't match: usually one character was mistyped
          var typo = /(^|,)\s*1(,|$)/.test(String(r.ErrorCode || ""))
            ? ["This VIN may have a typo: its check digit doesn’t match. Compare it with your registration. "] : [];
          var desc = year + " " + r.Make.charAt(0) + r.Make.slice(1).toLowerCase() + " " + (r.Model || "");
          if (!res[0]) {
            show(typo.concat(["This VIN is a " + desc + ". Our recall list isn’t loading right now. Check it at ",
                              ["nhtsa.gov/recalls", nhtsa], "."]));
            return;
          }
          var make = data.makes.filter(function (m) { return m.slug === slug(r.Make); })[0];
          if (!make) {
            show(typo.concat(["This VIN is a " + desc + ". We don’t cover this brand. Check it at ", ["nhtsa.gov/recalls", nhtsa], "."]));
            return;
          }
          if (year < FIRST_YEAR) {
            card(v, desc, make, null, typo.concat(["We cover model year " + FIRST_YEAR + " and newer. Check this car at ",
                 ["nhtsa.gov/recalls", nhtsa], "."]));
            return;
          }
          var found = findModels(make, r, year);
          if (!found.length) {
            card(v, year + " " + make.name + " " + (r.Model || ""), make, null,
                 typo.concat(["We couldn’t match the model name. ", ["Pick it from the " + make.name + " list", "/" + make.slug + "/"], "."]));
            return;
          }
          // models with this year: exact names first; if the exact name lacks the year, the closest one that has it
          var withYear = found.filter(function (f) { return f.has; });
          var exactYear = withYear.filter(function (f) { return f.exact; });
          var use = exactYear.length ? exactYear : withYear.slice(0, 1);
          if (!use.length) {
            var x0 = found[0].x;
            card(v, year + " " + make.name + " " + x0.name, make, [], typo.concat(["We found no recalls for this model year. ",
                 ["See other " + make.name + " " + x0.name + " years", "/" + make.slug + "/" + x0.slug + "/"], "."]));
            return;
          }
          var x = use[0].x;
          var page = "/" + make.slug + "/" + x.slug + "/" + year + "/";
          var name = year + " " + make.name + " " + x.name;
          var note = typo.slice();
          function links(fs, lead, tail) {
            if (!fs.length) return;
            note.push(lead);
            fs.forEach(function (f, i) {
              if (i) note.push(", ");
              note.push([year + " " + make.name + " " + f.x.name, "/" + make.slug + "/" + f.x.slug + "/" + year + "/"]);
            });
            note.push(tail);
          }
          // the recalls of every exact name are merged below; other close names that have this year
          // (e.g. a hybrid version) are offered as links, not merged
          links(use.slice(1), "Recalls listed under ", " are included. ");
          if (!exactYear.length)  // matched only by a close name: show the other close names too
            links(withYear.filter(function (f) { return use.indexOf(f) < 0; }).slice(0, 3),
                  "Not sure it’s the right version? Also see ", ".");
          return loadMake(make.slug).then(function (d) {
            var seen = {}, recs = [];
            use.forEach(function (f) {
              ((d.y[f.x.slug] || {})[String(year)] || []).forEach(function (i) {
                if (d.r[i] && !seen[i]) { seen[i] = 1; recs.push([i].concat(d.r[i])); }
              });
            });
            recs.sort(function (a, b) { return (b[2] || "").localeCompare(a[2] || ""); });
            if (recs.length) card(v, name, make, recs, note.length ? note : null, page);
            else card(v, name, make, null, note.concat([["See its recalls", page], "."]));
          }).catch(function () {
            card(v, name, make, null, note.concat([["See its recalls", page], "."]));
          });
        })
        .catch(function () {
          show(["VIN lookup isn’t available right now. Use the search, or check it at ", ["nhtsa.gov/recalls", nhtsa], "."]);
        });
    });
  }

  // ── guided picker: make → model → year ───────────────────
  function initPicker(form) {
    var mk = form.querySelector("#mk"), md = form.querySelector("#md"), yr = form.querySelector("#yr");
    if (!mk || !md || !yr) return;
    function fill(sel, first, opts) {
      sel.innerHTML = "";
      sel.appendChild(new Option(first, ""));
      opts.forEach(function (o) { sel.appendChild(new Option(o[1], o[0])); });
    }
    function makeOf() { return data.makes.filter(function (m) { return m.slug === mk.value; })[0]; }
    function modelOf() { var m = makeOf(); return m && m.models.filter(function (x) { return x.slug === md.value; })[0]; }
    load().then(function (d) {
      fill(mk, "Choose make", d.makes.map(function (m) { return [m.slug, m.name]; }));
      mk.disabled = false;
    }, function () {
      fill(mk, "Couldn’t load. Use the brand list below.", []);
    });
    mk.addEventListener("change", function () {
      var m = makeOf();
      fill(md, m ? "Choose model" : "Choose a make first",
           m ? m.models.map(function (x) { return [x.slug, x.name]; }) : []);
      md.disabled = !m;
      fill(yr, "Any year", []); yr.disabled = true;
      if (m) md.focus();
    });
    md.addEventListener("change", function () {
      var x = modelOf();
      fill(yr, "Any year", x ? x.years.slice().reverse().map(function (y) { return [String(y), String(y)]; }) : []);
      yr.disabled = !x;
      if (x) yr.focus();
    });
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (!mk.value) { mk.focus(); return; }
      var url = "/" + mk.value + "/";
      if (md.value) url += md.value + "/" + (yr.value ? yr.value + "/" : "");
      window.location.href = url;
    });
  }

  // ── 404 page: help find the page that was meant ─────────
  function initNotFound(hint) {
    var path = location.pathname;
    function say(parts) { hint.innerHTML = ""; hint.appendChild(para(parts)); hint.hidden = false; }
    var rc = /^\/recall\/(\d{2}v)-?(\d{3})(\d{3})?\/?$/i.exec(path);
    if (rc) {
      var no = rc[1].toUpperCase() + "-" + rc[2];
      say(["Recall " + no + " isn’t in our list. We cover cars, SUVs, pickups and motorcycles from model year " +
           FIRST_YEAR + " on. ", ["Look up " + no + " at NHTSA", NHTSA], "."]);
      return;
    }
    var lower = path.toLowerCase().replace(/\/?$/, "/");
    if (lower !== path) {  // /Ford/F-150 → /ford/f-150/
      fetch(lower, { method: "HEAD" }).then(function (r) {
        if (r.ok && r.status === 200) location.replace(lower + location.search);
      }, function () {});
    }
    var parts = path.split("/").filter(Boolean);
    if (!parts.length) return;
    load().then(function (d) {
      var mk = key(parts[0]);
      var make = d.makes.filter(function (m) { return key(m.slug) === mk || key(m.name) === mk; })[0] ||
                 d.makes.filter(function (m) { return mk.length >= 3 && key(m.name).indexOf(mk) === 0; })[0];
      if (!make) return;
      var url = "/" + make.slug + "/", label = make.name, model = null;
      if (parts[1]) {
        var k = key(parts[1]);
        model = make.models.filter(function (x) { return key(x.slug) === k || key(x.name) === k; })[0] ||
                make.models.filter(function (x) { return k.length >= 2 && key(x.name).indexOf(k) === 0; })[0];
        if (model) { url += model.slug + "/"; label += " " + model.name; }
      }
      var y = parseInt(parts[2] || parts[1], 10);
      if (model && model.years.indexOf(y) >= 0) { url += y + "/"; label = y + " " + label; }
      if (url === lower) return;  // same page: the redirect above handles it
      say(["Did you mean ", [label, url], "?"]);
    }, function () {});
  }

  function start() {
    var nf = document.getElementById("nf-hint");
    if (nf && document.body.hasAttribute("data-nf")) initNotFound(nf);
    var pk = document.querySelectorAll("form[data-picker]");
    for (var k = 0; k < pk.length; k++) initPicker(pk[k]);
    var s = document.querySelectorAll("form[data-search]");
    for (var i = 0; i < s.length; i++) initSearch(s[i]);
    var v = document.querySelectorAll("form[data-vin]");
    for (var j = 0; j < v.length; j++) initVin(v[j]);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
