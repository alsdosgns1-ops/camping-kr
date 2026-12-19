/* 캠핑장 찾기: 정렬, 지도(카카오), 지도 페이지의 검색·조건·내 주변. 실패해도 본문은 그대로 보인다. */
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
        if (k === "n") return a.dataset.n.localeCompare(b.dataset.n, "ko");
        if (k === "m") return (b.dataset.m || "").localeCompare(a.dataset.m || "");
        return (b.dataset.i - a.dataset.i) || a.dataset.n.localeCompare(b.dataset.n, "ko");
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

  // ---------- 지도 페이지 ----------
  var big = document.getElementById("bigmap");
  if (!big) return;
  var q = document.getElementById("q");
  var chips = Array.prototype.slice.call(document.querySelectorAll(".chip[data-f]"));
  var resetBtn = document.querySelector(".chip[data-reset]");
  var count = document.getElementById("count");
  var results = document.getElementById("results");
  var params = new URLSearchParams(location.search);
  var all = [], me = null, mm = null, timer = null, meMarker = null;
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
    results.innerHTML = "";
    rows.slice(0, 30).forEach(function (r) { results.appendChild(card(r.p, me ? r.d : null)); });
    var n = new Intl.NumberFormat("ko-KR");
    if (!pts.length) { count.textContent = "고른 조건을 모두 만족하는 캠핑장이 없습니다. 조건을 하나 빼거나 검색어를 지워 보세요."; return; }
    var head = "조건에 맞는 캠핑장 " + n.format(pts.length) + "곳";
    if (mm) head += ", 지금 지도 화면에 " + n.format(inView.length) + "곳";
    count.textContent = head + (inView.length > 30 ? " (" + (me ? "가까운" : "지도 가운데에서 가까운") + " 30곳을 아래에 표시)" : "");
  }
  function syncUrl() {
    var u = new URLSearchParams();
    if (q.value.trim()) u.set("q", q.value.trim());
    if (active().length) u.set("f", active().join(","));
    history.replaceState(null, "", location.pathname + (u.toString() ? "?" + u : ""));
  }
  function apply(fit) {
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
