/* 캠핑장 찾기: 정렬, 지도(카카오), 찜·비교·공유, 준비물 체크, 지도 페이지의 검색·조건·내 주변. 실패해도 본문은 그대로 보인다. */
(function () {
  "use strict";
  var KEY = document.documentElement.getAttribute("data-kakao");
  var PIN = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="30" height="40" viewBox="0 0 30 40">' +
    '<path d="M15 39C15 39 2 23.5 2 14a13 13 0 0 1 26 0c0 9.5-13 25-13 25z" fill="#1F3A2E" stroke="#F1F4EF" stroke-width="2"/>' +
    '<path d="M15 7l7 12H8z" fill="#D9A441"/></svg>');
  var ME = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22"><circle cx="11" cy="11" r="8" fill="#2B6CB0" stroke="#fff" stroke-width="3"/></svg>');

  // 지도 데이터의 짧은 사진 경로 → 작은 WebP 주소 (sites/camping_kr.py 의 img_url 과 같은 규칙)
  function thumb(p) {
    if (!p) return "";
    var u = p.indexOf("http") === 0 ? p : "https://gocamping.or.kr/upload/camp/" + p;
    return "https://wsrv.nl/?url=" + encodeURIComponent(u) + "&w=240&h=150&fit=cover&output=webp&q=70";
  }

  // ---------- 목록 정렬 ----------
  document.querySelectorAll("select.sort").forEach(function (sel) {
    sel.addEventListener("change", function () {
      var box = sel.closest(".tools").nextElementSibling;
      var cards = Array.prototype.slice.call(box.children);
      var k = sel.value;
      cards.sort(function (a, b) {
        if (k === "d") return a.dataset.d - b.dataset.d;
        if (k === "n") return (a.dataset.k || a.dataset.n).localeCompare(b.dataset.k || b.dataset.n, "ko");
        if (k === "m") return (b.dataset.m || "").localeCompare(a.dataset.m || "");
        return (b.dataset.i - a.dataset.i) || (a.dataset.k || a.dataset.n).localeCompare(b.dataset.k || b.dataset.n, "ko");
      });
      cards.forEach(function (c) { box.appendChild(c); });
    });
  });

  // ---------- 목록 페이지: 조건 토글 (여러 개 = AND) ----------
  document.querySelectorAll(".filter").forEach(function (box) {
    var section = box.parentNode;
    var cards = Array.prototype.slice.call(section.querySelectorAll(".cards > .card"));
    var btns = Array.prototype.slice.call(box.querySelectorAll(".chip[data-f]"));
    var out = box.querySelector(".fcount");
    var empty = section.querySelector(".empty");
    var nf = new Intl.NumberFormat("ko-KR");
    function on() { return btns.filter(function (b) { return b.getAttribute("aria-pressed") === "true"; }).map(function (b) { return b.dataset.f; }); }
    function run(push) {
      var fs = on(), shown = 0;
      cards.forEach(function (c) {
        var have = " " + (c.dataset.f || "") + " ";
        var ok = fs.every(function (f) { return have.indexOf(" " + f + " ") >= 0; });
        c.hidden = !ok;
        if (ok) shown++;
      });
      out.textContent = fs.length ? "조건 " + fs.length + "개를 모두 만족하는 곳 " + nf.format(shown) + "곳" : "";
      if (empty) empty.hidden = shown > 0;
      if (push) {
        var u = new URLSearchParams(location.search);
        if (fs.length) u.set("f", fs.join(",")); else u.delete("f");
        history.replaceState(null, "", location.pathname + (u.toString() ? "?" + u : "") + location.hash);
      }
    }
    var pre = (new URLSearchParams(location.search).get("f") || "").split(",");
    btns.forEach(function (b) {
      if (pre.indexOf(b.dataset.f) >= 0) b.setAttribute("aria-pressed", "true");
      b.addEventListener("click", function () {
        b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") === "true" ? "false" : "true");
        run(true);
      });
    });
    if (empty) empty.querySelector("[data-reset]").addEventListener("click", function () {
      btns.forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
      run(true);
      btns[0] && btns[0].focus();
    });
    if (on().length) run(false);
  });

  // ---------- 카카오 지도 불러오기 (필요할 때만: 쿼터 절약) ----------
  var waiting = null;
  function loadKakao(cb) {
    if (window.kakao && kakao.maps && kakao.maps.Map) return cb();
    if (waiting) return waiting.push(cb);
    waiting = [cb];
    var s = document.createElement("script");
    s.src = "https://dapi.kakao.com/v2/maps/sdk.js?appkey=" + encodeURIComponent(KEY) + "&libraries=clusterer&autoload=false";
    s.onload = function () {
      kakao.maps.load(function () { waiting.forEach(function (f) { f(); }); waiting = null; });
    };
    s.onerror = function () { waiting.forEach(function (f) { f(new Error("load")); }); waiting = null; };
    document.head.appendChild(s);
  }

  function failBox(el) {
    el.innerHTML = '<p class="map-err">지도를 불러오지 못했습니다. 아래 목록과 주소로 찾아 주세요. 잠시 뒤 새로고침하면 다시 시도합니다.</p>';
  }

  function popup(p, close) {
    // p = [id, 이름, 위도, 경도, 지역, 사진, 유형]. 상세 보기는 이 사이트 안, 카카오맵은 새 창.
    var box = document.createElement("div");
    box.className = "pop";
    var a = document.createElement("a");
    a.className = "pop-main";
    a.href = "/camp/" + p[0] + "/";
    if (p[5]) {
      var img = document.createElement("img");
      img.src = thumb(p[5]); img.alt = ""; img.width = 240; img.height = 150; img.loading = "lazy";
      img.onerror = function () { img.remove(); };
      a.appendChild(img);
    }
    var b = document.createElement("b"); b.textContent = p[1]; a.appendChild(b);
    var s = document.createElement("span"); s.textContent = p[4] + (p[6] ? " / " + p[6] : ""); a.appendChild(s);
    box.appendChild(a);
    var row = document.createElement("div"); row.className = "pop-acts";
    var go = document.createElement("a"); go.href = a.href; go.textContent = "자세히 보기"; row.appendChild(go);
    var km = document.createElement("a");
    km.href = "https://map.kakao.com/link/map/" + encodeURIComponent(p[1]) + "," + p[2] + "," + p[3];
    km.target = "_blank"; km.rel = "noopener nofollow";
    km.innerHTML = '카카오맵에서 보기<span class="sr"> (새 창)</span>';
    row.appendChild(km);
    box.appendChild(row);
    var x = document.createElement("button");
    x.type = "button"; x.className = "pop-x"; x.setAttribute("aria-label", "닫기"); x.textContent = "×";
    x.addEventListener("click", function (e) { e.preventDefault(); e.stopPropagation(); close(); });
    box.appendChild(x);
    return box;
  }

  function makeMap(el, opts) {
    el.innerHTML = "";
    var map = new kakao.maps.Map(el, { center: new kakao.maps.LatLng(36.4, 127.8), level: 13 });
    map.addControl(new kakao.maps.ZoomControl(), kakao.maps.ControlPosition.RIGHT);
    var clusterer = new kakao.maps.MarkerClusterer({
      map: map, averageCenter: true, minLevel: opts.minLevel || 8, gridSize: 56, calculator: [10, 50, 200],
      styles: [20, 26, 32, 40].map(function (r) {
        return { width: r * 2 + "px", height: r * 2 + "px", lineHeight: r * 2 + "px", borderRadius: "50%",
          background: "rgba(31,58,46,.88)", color: "#F1F4EF", textAlign: "center", fontWeight: "700",
          fontSize: "14px", border: "2px solid #F1F4EF" };
      })
    });
    var pinImg = new kakao.maps.MarkerImage(PIN, new kakao.maps.Size(30, 40), { offset: new kakao.maps.Point(15, 39) });
    var overlay = new kakao.maps.CustomOverlay({ clickable: true, yAnchor: 1.32, zIndex: 5 });
    function close() { overlay.setMap(null); }
    kakao.maps.event.addListener(map, "click", close);
    var cache = {};
    function marker(p) {
      if (cache[p[0]]) return cache[p[0]];
      var m = new kakao.maps.Marker({ position: new kakao.maps.LatLng(p[2], p[3]), image: pinImg, title: p[1] });
      kakao.maps.event.addListener(m, "click", function () {
        overlay.setContent(popup(p, close));
        overlay.setPosition(m.getPosition());
        overlay.setMap(map);
      });
      return (cache[p[0]] = m);
    }
    function show(pts, fit) {
      close();
      clusterer.clear();
      clusterer.addMarkers(pts.map(marker));
      if (!fit || !pts.length) return;
      if (pts.length === 1) { map.setLevel(5); map.setCenter(new kakao.maps.LatLng(pts[0][2], pts[0][3])); return; }
      var bounds = new kakao.maps.LatLngBounds();
      pts.forEach(function (p) { bounds.extend(new kakao.maps.LatLng(p[2], p[3])); });
      map.setBounds(bounds, 40, 40, 40, 40);
    }
    return { map: map, show: show, open: function (p) { kakao.maps.event.trigger(marker(p), "click"); } };
  }

  // ---------- 목록·상세 페이지의 작은 지도 (버튼을 눌렀을 때만) ----------
  document.querySelectorAll(".minimap [data-map]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var wrap = btn.parentNode;
      var pts = JSON.parse(wrap.querySelector("script").textContent);
      var box = document.createElement("div");
      box.className = "map";
      box.innerHTML = '<p class="muted">지도를 불러오는 중…</p>';
      wrap.replaceChild(box, btn);
      loadKakao(function (err) {
        if (err) return failBox(box);
        var m = makeMap(box, { minLevel: 7 });
        m.show(pts, true);
        if (wrap.closest(".detail-map")) m.open(pts[0]);
      });
    });
  });


  // ---------- 찜 (이 기기에만 저장) ----------
  var SKEY = "camp-saved";
  function saved() { try { return JSON.parse(localStorage.getItem(SKEY) || "[]"); } catch (e) { return []; } }
  function setSaved(a) { try { localStorage.setItem(SKEY, JSON.stringify(a.slice(0, 50))); } catch (e) { /* 저장 불가 */ } }
  function paintSave(btn) {
    var on = saved().indexOf(btn.dataset.id) >= 0;
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.querySelector("span").textContent = on ? "찜함" : "찜하기";
  }
  document.querySelectorAll("button.save[data-id]").forEach(function (btn) {
    paintSave(btn);
    btn.addEventListener("click", function () {
      var a = saved(), i = a.indexOf(btn.dataset.id);
      if (i >= 0) a.splice(i, 1); else a.unshift(btn.dataset.id);
      setSaved(a);
      document.querySelectorAll('button.save[data-id="' + btn.dataset.id + '"]').forEach(paintSave);
    });
  });
  var badge = document.querySelector("[data-saved-count]");
  if (badge) { var nS = saved().length; badge.textContent = nS ? String(nS) : ""; }

  // ---------- 공유 (휴대폰은 공유 창, PC는 주소 복사) ----------
  document.querySelectorAll("button.share").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var data = { title: document.title, url: location.href.split("?")[0] };
      var label = btn.querySelector("span");
      function done(t) { label.textContent = t; setTimeout(function () { label.textContent = "공유하기"; }, 2000); }
      if (navigator.share) { navigator.share(data).catch(function () {}); return; }
      if (navigator.clipboard) navigator.clipboard.writeText(data.url).then(function () { done("주소를 복사했습니다"); }, function () { done("복사하지 못했습니다"); });
      else done("주소창의 주소를 복사해 주세요");
    });
  });

  // ---------- 준비물 체크리스트 (체크 상태를 이 기기에 저장) ----------
  var CKEY = "camp-checklist";
  var checks = document.querySelectorAll(".checklist input[type=checkbox]");
  if (checks.length) {
    var st = {};
    try { st = JSON.parse(localStorage.getItem(CKEY) || "{}"); } catch (e) { st = {}; }
    var prog = document.getElementById("ck-count");
    var paint = function () {
      var n = 0, t = 0;
      checks.forEach(function (c) { if (!c.closest("[hidden]")) { t++; if (c.checked) n++; } });
      if (prog) prog.textContent = "챙긴 것 " + n + " / " + t;
    };
    checks.forEach(function (c) {
      c.checked = !!st[c.id];
      c.addEventListener("change", function () {
        st[c.id] = c.checked;
        try { localStorage.setItem(CKEY, JSON.stringify(st)); } catch (e) { /* 저장 불가 */ }
        paint();
      });
    });
    document.querySelectorAll(".ck-opt").forEach(function (opt) {
      var box = document.getElementById(opt.dataset.box);
      var key = "opt-" + opt.dataset.box;
      opt.checked = !!st[key] || location.hash === "#" + opt.dataset.box.replace("box-", "");
      box.hidden = !opt.checked;
      opt.addEventListener("change", function () {
        st[key] = opt.checked; box.hidden = !opt.checked;
        try { localStorage.setItem(CKEY, JSON.stringify(st)); } catch (e) { /* 저장 불가 */ }
        paint();
      });
    });
    var rs = document.getElementById("ck-reset");
    if (rs) rs.addEventListener("click", function () {
      checks.forEach(function (c) { c.checked = false; st[c.id] = false; });
      try { localStorage.setItem(CKEY, JSON.stringify(st)); } catch (e) { /* 저장 불가 */ }
      paint();
    });
    paint();
  }

  // ---------- 주소 복사 ----------
  document.querySelectorAll("button.copy[data-copy]").forEach(function (btn) {
    var label = btn.textContent;
    function done(t) { btn.textContent = t; setTimeout(function () { btn.textContent = label; }, 2000); }
    function legacy() {  // 클립보드 API가 없거나 막힌 브라우저
      var t = document.createElement("textarea");
      t.value = btn.dataset.copy; t.setAttribute("readonly", ""); t.style.position = "fixed"; t.style.opacity = "0";
      document.body.appendChild(t); t.select();
      var ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      t.remove();
      done(ok ? "복사했습니다" : "길게 눌러 복사해 주세요");
    }
    btn.addEventListener("click", function () {
      if (!navigator.clipboard) return legacy();
      navigator.clipboard.writeText(btn.dataset.copy).then(function () { done("복사했습니다"); }, legacy);
    });
  });

  // ---------- 가로 사진 줄: 마우스로 쓰는 화면에 이전·다음 버튼 ----------
  if (window.innerWidth >= 720 && !(window.matchMedia && matchMedia("(pointer:coarse)").matches)) {
    document.querySelectorAll(".strip").forEach(function (strip) {
      if (strip.scrollWidth <= strip.clientWidth + 4) return;
      var wrap = document.createElement("div"); wrap.className = "strip-wrap";
      strip.parentNode.insertBefore(wrap, strip); wrap.appendChild(strip);
      [["prev", "이전", -1], ["next", "다음", 1]].forEach(function (d) {
        var b = document.createElement("button");
        b.type = "button"; b.className = "strip-btn " + d[0]; b.setAttribute("aria-label", d[1] + " 사진 보기");
        b.textContent = d[2] < 0 ? "‹" : "›";
        b.addEventListener("click", function () { strip.scrollBy({ left: d[2] * strip.clientWidth * 0.8, behavior: "smooth" }); });
        wrap.appendChild(b);
      });
      function paint() {
        wrap.querySelector(".prev").disabled = strip.scrollLeft < 8;
        wrap.querySelector(".next").disabled = strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 8;
      }
      strip.addEventListener("scroll", paint, { passive: true });
      paint();
    });
  }

  // ---------- 긴 목록: 맨 위로 ----------
  if (document.querySelectorAll(".card").length > 24 && !document.querySelector(".bar")) {
    var up = document.createElement("button");
    up.type = "button"; up.className = "to-top"; up.textContent = "↑ 맨 위로"; up.hidden = true;
    up.addEventListener("click", function () { window.scrollTo({ top: 0, behavior: "smooth" }); document.getElementById("main").focus({ preventScroll: true }); });
    document.body.appendChild(up);
    var ticking = false;
    window.addEventListener("scroll", function () {
      if (ticking) return; ticking = true;
      requestAnimationFrame(function () { up.hidden = window.scrollY < 1600; ticking = false; });
    }, { passive: true });
  }

  // ---------- 404: 없어진 캠핑장 주소면 안내 한 줄 ----------
  if (document.body.hasAttribute("data-nf") && /^\/camp\//.test(location.pathname)) {
    var nfc = document.querySelector(".nf-camp"); if (nfc) nfc.hidden = false;
  }

  // ---------- 찜 목록·비교 페이지 ----------
  var savedBox = document.getElementById("saved");
  if (savedBox) {
    var names = JSON.parse(document.getElementById("fnames").textContent);
    fetch("/assets/camps.json").then(function (r) { return r.json(); }).then(function (data) {
      var byId = {};
      data.forEach(function (p) { byId[p[0]] = p; });
      var ids = saved().filter(function (id) { return byId[id]; });
      var cmp = document.getElementById("compare");
      if (!ids.length) {
        savedBox.innerHTML = '<p>아직 찜한 캠핑장이 없습니다. 캠핑장 페이지에서 <b>찜하기</b>를 누르면 여기에 모입니다. 찜 목록은 이 기기의 브라우저에만 저장됩니다.</p><p><a class="btn" href="/map/">지도에서 찾기</a></p>';
        return;
      }
      savedBox.innerHTML = "";
      var pick = [];
      ids.forEach(function (id) {
        var p = byId[id];
        var row = document.createElement("div"); row.className = "srow";
        var lab = document.createElement("label");
        var cb = document.createElement("input"); cb.type = "checkbox"; cb.value = id;
        lab.appendChild(cb); lab.appendChild(document.createTextNode(" 비교"));
        var c = card(p, null);
        var rm = document.createElement("button"); rm.type = "button"; rm.className = "btn ghost sm"; rm.textContent = "빼기";
        rm.addEventListener("click", function () {
          setSaved(saved().filter(function (x) { return x !== id; }));
          row.remove(); pick = pick.filter(function (x) { return x !== id; }); drawCmp();
        });
        cb.addEventListener("change", function () {
          if (cb.checked) { if (pick.length >= 3) { cb.checked = false; cmp.querySelector(".muted").textContent = "비교는 3곳까지 고를 수 있습니다."; return; } pick.push(id); }
          else pick = pick.filter(function (x) { return x !== id; });
          drawCmp();
        });
        row.appendChild(c); row.appendChild(lab); row.appendChild(rm);
        savedBox.appendChild(row);
      });
      function drawCmp() {
        var msg = cmp.querySelector(".muted"), tbl = cmp.querySelector("table");
        if (pick.length < 2) { msg.textContent = "비교할 캠핑장을 2~3곳 고르세요."; tbl.hidden = true; return; }
        msg.textContent = "";
        var ps = pick.map(function (id) { return byId[id]; });
        var rows = [["이름", function (p) { return p[1]; }], ["지역", function (p) { return p[4]; }],
          ["유형", function (p) { return p[6]; }], ["반려동물", function (p) { return p[8] || "-"; }],
          ["사이트 수", function (p) { return p[9] ? p[9] + "개" : "-"; }], ["예약 경로", function (p) { return p[10] || "-"; }]];
        Object.keys(names).forEach(function (f) {
          if (ps.some(function (p) { return (" " + p[7] + " ").indexOf(" " + f + " ") >= 0; }))
            rows.push([names[f], function (p) { return (" " + p[7] + " ").indexOf(" " + f + " ") >= 0 ? "✓" : "-"; }]);
        });
        tbl.innerHTML = "";
        rows.forEach(function (r) {
          var tr = document.createElement("tr");
          var th = document.createElement("th"); th.scope = "row"; th.textContent = r[0]; tr.appendChild(th);
          ps.forEach(function (p) { var td = document.createElement("td"); td.textContent = r[1](p); tr.appendChild(td); });
          tbl.appendChild(tr);
        });
        tbl.hidden = false;
      }
      drawCmp();
    }).catch(function () {
      savedBox.innerHTML = '<p class="map-err">찜 목록을 불러오지 못했습니다. 인터넷 연결을 확인하고 새로고침해 주세요.</p>';
    });
  }

  // ---------- 지도 페이지 ----------
  var big = document.getElementById("bigmap");
  if (!big) return;
  var q = document.getElementById("q");
  var chips = Array.prototype.slice.call(document.querySelectorAll(".chip[data-f]"));
  var resetBtn = document.querySelector(".chip[data-reset]");
  var count = document.getElementById("count");
  var results = document.getElementById("results");
  var params = new URLSearchParams(location.search);
  var all = [], me = null, mm = null, timer = null, meMarker = null, limit = 30, more = null;
  q.value = params.get("q") || "";
  var preset = (params.get("f") || "").split(",").filter(Boolean);
  chips.forEach(function (c) {
    var on = preset.indexOf(c.dataset.f) >= 0;
    c.setAttribute("aria-pressed", on ? "true" : "false");
  });

  function active() { return chips.filter(function (c) { return c.getAttribute("aria-pressed") === "true"; }).map(function (c) { return c.dataset.f; }); }
  function norm(s) { return (s || "").toLowerCase().replace(/\s+/g, ""); }
  function km(a, b, c, d) {
    var r = Math.PI / 180, x = Math.sin((c - a) * r / 2), y = Math.sin((d - b) * r / 2);
    return 12742 * Math.asin(Math.sqrt(x * x + Math.cos(a * r) * Math.cos(c * r) * y * y));
  }
  function filtered() {
    var words = norm(q.value), fs = active();
    return all.filter(function (p) {
      if (words && norm(p[1] + p[4] + p[6]).indexOf(words) < 0) return false;
      for (var i = 0; i < fs.length; i++) if ((" " + p[7] + " ").indexOf(" " + fs[i] + " ") < 0) return false;
      return true;
    });
  }
  function card(p, dist) {
    var a = document.createElement("a");
    a.className = "card"; a.href = "/camp/" + p[0] + "/";
    var ph = document.createElement("div"); ph.className = "ph t-tent";
    if (p[5]) {
      var img = document.createElement("img");
      img.src = thumb(p[5]); img.alt = p[1] + " 사진"; img.width = 240; img.height = 150; img.loading = "lazy";
      img.onerror = function () { img.remove(); };
      ph.appendChild(img);
    }
    a.appendChild(ph);
    var cb = document.createElement("div"); cb.className = "cb";
    var b = document.createElement("b"); b.textContent = p[1]; cb.appendChild(b);
    var rg = document.createElement("span"); rg.className = "rg";
    if (dist != null) {
      var nt = document.createElement("span"); nt.className = "note"; nt.textContent = dist.toFixed(1) + "km";
      rg.appendChild(nt);
    }
    rg.appendChild(document.createTextNode(p[4]));
    cb.appendChild(rg);
    a.appendChild(cb);
    return a;
  }
  function list(pts) {
    var c = mm ? mm.map.getCenter() : null;
    var ref = me || (c && { lat: c.getLat(), lng: c.getLng() });
    var inView = pts;
    if (mm) {
      var bd = mm.map.getBounds();
      inView = pts.filter(function (p) { return bd.contain(new kakao.maps.LatLng(p[2], p[3])); });
    }
    var rows = inView.map(function (p) { return { p: p, d: ref ? km(ref.lat, ref.lng, p[2], p[3]) : null }; });
    rows.sort(function (a, b) { return (a.d || 0) - (b.d || 0); });
    if (!ref) rows.sort(function (a, b) { return a.p[1].localeCompare(b.p[1], "ko"); });
    results.innerHTML = "";
    rows.slice(0, limit).forEach(function (r) { results.appendChild(card(r.p, me ? r.d : null)); });
    var n = new Intl.NumberFormat("ko-KR");
    if (more) more.remove();
    more = null;
    if (!pts.length) { count.textContent = "고른 조건을 모두 만족하는 캠핑장이 없습니다. 조건을 하나 빼거나 검색어를 지워 보세요."; return; }
    var head = "조건에 맞는 캠핑장 " + n.format(pts.length) + "곳";
    if (mm) head += ", 지금 지도 화면에 " + n.format(inView.length) + "곳";
    var shown = Math.min(limit, inView.length);
    count.textContent = head + (inView.length > shown ? " (" + (me ? "가까운 " : mm ? "지도 가운데에서 가까운 " : "이름순 ") + n.format(shown) + "곳을 아래에 표시)" : "");
    if (inView.length > shown) {  // 지도를 못 불러와도 목록으로 끝까지 볼 수 있게
      more = document.createElement("button");
      more.type = "button"; more.className = "btn ghost wide more";
      more.textContent = "30곳 더 보기 (남은 " + n.format(inView.length - shown) + "곳)";
      more.addEventListener("click", function () { limit += 30; list(filtered()); });
      results.parentNode.insertBefore(more, results.nextSibling);
    }
  }
  function syncUrl() {
    var u = new URLSearchParams();
    if (q.value.trim()) u.set("q", q.value.trim());
    if (active().length) u.set("f", active().join(","));
    history.replaceState(null, "", location.pathname + (u.toString() ? "?" + u : ""));
  }
  function apply(fit) {
    limit = 30;
    var pts = filtered();
    syncUrl();
    if (mm) mm.show(pts, fit);
    list(pts);
  }

  chips.forEach(function (c) {
    c.addEventListener("click", function () {
      c.setAttribute("aria-pressed", c.getAttribute("aria-pressed") === "true" ? "false" : "true");
      apply(true);
    });
  });
  if (resetBtn) resetBtn.addEventListener("click", function () {
    chips.forEach(function (c) { c.setAttribute("aria-pressed", "false"); });
    apply(false);
  });
  q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { apply(true); }, 250); });
  document.getElementById("near").addEventListener("click", function () {
    var btn = this;
    if (!navigator.geolocation) { count.textContent = "이 브라우저는 위치 찾기를 지원하지 않습니다. 검색창에 지역 이름을 넣어 주세요."; return; }
    btn.textContent = "위치 찾는 중…";
    navigator.geolocation.getCurrentPosition(function (pos) {
      btn.textContent = "내 주변";
      me = { lat: pos.coords.latitude, lng: pos.coords.longitude };
      if (mm) {
        var here = new kakao.maps.LatLng(me.lat, me.lng);
        if (meMarker) meMarker.setPosition(here);
        else meMarker = new kakao.maps.Marker({ map: mm.map, position: here, zIndex: 3,
          image: new kakao.maps.MarkerImage(ME, new kakao.maps.Size(22, 22)) });
        mm.map.setLevel(9); mm.map.setCenter(here);
      }
      list(filtered());
    }, function () {
      btn.textContent = "내 주변";
      count.textContent = "위치를 확인하지 못했습니다. 브라우저 설정에서 위치 권한을 허용하거나 검색창에 지역 이름을 넣어 주세요.";
    }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
  });

  fetch("/assets/camps.json").then(function (r) { return r.json(); }).then(function (data) {
    all = data;
    list(filtered());
    loadKakao(function (err) {
      if (err) return failBox(big);
      mm = makeMap(big, { minLevel: 8 });
      var fit = !!(q.value || preset.length);
      mm.show(filtered(), fit);
      kakao.maps.event.addListener(mm.map, "idle", function () { list(filtered()); });
      list(filtered());
    });
  }).catch(function () { failBox(big); });
})();
