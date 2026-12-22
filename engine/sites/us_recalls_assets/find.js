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
      });
    }
    return loading;
  }

  // ── search box ──────────────────────────────────────────
  var RECALL = /^\s*(\d{2})\s*v\s*-?\s*([0-9a-z]{3})(?:000)?\s*$/i;

  // nicknames people type → words in our brand names
  var ALIAS = { chevy: "chevrolet", vw: "volkswagen", benz: "mercedes", merc: "mercedes", mb: "mercedes",
                range: "land", hd: "harley", caddy: "cadillac", alfa: "alfa", rr: "rolls" };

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
    if (e.mkey === qm) return 0;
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
    hits.sort(function (a, b) {
      return hasYear(a) - hasYear(b) || score(a, p) - score(b, p) || b.n - a.n || a.words.length - b.words.length;
    });
    return hits.slice(0, 8).map(function (e) {
      var ms = e.make.slug;
      if (!e.model) return { label: e.make.name, meta: "All models", url: "/" + ms + "/" };
      var x = e.model, name = e.make.name + " " + x.name;
      if (p.year && x.years.indexOf(p.year) >= 0)
        return { label: p.year + " " + name, meta: "See recalls", url: "/" + ms + "/" + x.slug + "/" + p.year + "/" };
      var meta = span(x.years) + " · " + plural(e.n, "recall");
      if (p.year) meta = "No " + p.year + " recalls · " + meta;
      return { label: name, meta: meta, url: "/" + ms + "/" + x.slug + "/" };
    });
  }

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

    input.addEventListener("focus", function () { load().then(function () { if (input.value) render(); }, function () {}); });
    input.addEventListener("input", function () {
      if (data) render(); else load().then(render, function () {});
    });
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
      if (data || RECALL.test(input.value)) run(); else load().then(run, function () { go("/"); });
    });
  }

  // ── VIN check ───────────────────────────────────────────
  var VIN = /^[A-HJ-NPR-Z0-9]{17}$/;
  var NHTSA = "https://www.nhtsa.gov/recalls";

  function findModel(make, r) {
    var cands = [r.Model, r.Series, r.Trim, (r.Model || "") + " " + (r.Trim || "")]
      .map(key).filter(function (k) { return k.length >= 2; });
    var best = null, bestLen = 0;
    make.models.forEach(function (x) {
      var k = key(x.name);
      cands.forEach(function (c) {
        if (c === k) {
          if (k.length + 100 > bestLen) { best = x; bestLen = k.length + 100; }
        } else if (k.length >= 3 && c.length >= 3 && (k.indexOf(c) === 0 || c.indexOf(k) === 0)) {
          var l = Math.min(k.length, c.length);
          if (l > bestLen) { best = x; bestLen = l; }
        }
      });
    });
    return best;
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
      if (v !== input.value) input.value = v;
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
      Promise.all([load(), fetch("https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/" + v + "?format=json")
        .then(function (r) { return r.json(); })])
        .then(function (res) {
          var r = ((res[1] && res[1].Results) || [])[0] || {};
          var year = parseInt(r.ModelYear, 10);
          if (!r.Make || !year) {
            show(["We couldn’t read that VIN. Check the 17 characters, or try it at ", ["nhtsa.gov/recalls", nhtsa], "."]);
            return;
          }
          var desc = year + " " + r.Make.charAt(0) + r.Make.slice(1).toLowerCase() + " " + (r.Model || "");
          var make = data.makes.filter(function (m) { return m.slug === slug(r.Make); })[0];
          if (!make) {
            show(["This VIN is a " + desc + ". We don’t cover this brand. Check it at ", ["nhtsa.gov/recalls", nhtsa], "."]);
            return;
          }
          var x = findModel(make, r);
          if (!x) {
            card(v, year + " " + make.name + " " + (r.Model || ""), make, null,
                 ["We couldn’t match the model name. ", ["Pick it from the " + make.name + " list", "/" + make.slug + "/"], "."]);
            return;
          }
          var page = "/" + make.slug + "/" + x.slug + "/" + year + "/";
          var name = year + " " + make.name + " " + x.name;
          if (x.years.indexOf(year) < 0) {
            card(v, name, make, [], ["We found no recalls for this model year. ",
                 ["See other " + make.name + " " + x.name + " years", "/" + make.slug + "/" + x.slug + "/"], "."]);
            return;
          }
          return loadMake(make.slug).then(function (d) {
            var recs = ((d.y[x.slug] || {})[String(year)] || []).filter(function (i) { return d.r[i]; })
              .map(function (i) { return [i].concat(d.r[i]); });
            if (recs.length) card(v, name, make, recs, null, page);
            else card(v, name, make, null, [["See its recalls", page], "."]);
          }).catch(function () {
            card(v, name, make, null, [["See its recalls", page], "."]);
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

  function start() {
    var pk = document.querySelectorAll("form[data-picker]");
    for (var k = 0; k < pk.length; k++) initPicker(pk[k]);
    var s = document.querySelectorAll("form[data-search]");
    for (var i = 0; i < s.length; i++) initSearch(s[i]);
    var v = document.querySelectorAll("form[data-vin]");
    for (var j = 0; j < v.length; j++) initVin(v[j]);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
