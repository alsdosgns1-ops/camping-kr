// 내 차 찾기: 제조사·모델·연식 메뉴 + VIN 해석 (브라우저에서만 동작, 실패해도 본문은 그대로)
(function () {
  var form = document.getElementById("find");
  if (!form) return;
  var mk = form.elements.make, md = form.elements.model, yr = form.elements.year;
  var vin = form.elements.vin, msg = form.querySelector(".msg");
  var data = null;

  // Python slug()와 같은 규칙
  function slug(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, ""); }
  function key(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9]/g, ""); }
  function opt(sel, label, items) {
    sel.innerHTML = "";
    sel.appendChild(new Option(label, ""));
    items.forEach(function (it) { sel.appendChild(new Option(it[1], it[0])); });
    sel.disabled = !items.length;
  }
  function say(t) { msg.textContent = t || ""; }
  function makeOf(s) { return data && data.makes.filter(function (m) { return m.slug === s; })[0]; }
  function modelOf(m, s) { return m && m.models.filter(function (x) { return x.slug === s; })[0]; }

  // VIN 조회는 목록을 다 받은 뒤에만 판단한다 (안 받아졌는데 "리콜 없음"이라고 하면 안 됨)
  var ready = fetch("/index.json").then(function (r) { return r.json(); }).then(function (d) {
    data = d;
    opt(mk, "Make", d.makes.map(function (m) { return [m.slug, m.name]; }));
    opt(md, "Model", []); opt(yr, "Year", []);
    return d;
  });
  ready.catch(function () {});

  mk.addEventListener("change", function () {
    var m = makeOf(mk.value);
    opt(md, "Model", m ? m.models.map(function (x) { return [x.slug, x.name]; }) : []);
    opt(yr, "Year", []);
  });
  md.addEventListener("change", function () {
    var x = modelOf(makeOf(mk.value), md.value);
    opt(yr, "Year", x ? x.years.slice().reverse().map(function (y) { return [String(y), String(y)]; }) : []);
  });

  function go(path) { window.location.href = path; }

  function byVin(v) {
    say("Looking up your VIN…");
    ready.then(function () {
      return fetch("https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/" + v + "?format=json");
    })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var r = (d.Results || [])[0] || {};
        var m = makeOf(slug(r.Make));
        if (!m) { say("No recalls on file for this vehicle in our database (2015+). Confirm with your VIN at nhtsa.gov/recalls."); return; }
        var x = m.models.filter(function (x) { return key(x.name) === key(r.Model); })[0];
        var y = parseInt(r.ModelYear, 10);
        if (x && x.years.indexOf(y) >= 0) return go("/" + m.slug + "/" + x.slug + "/" + y + "/");
        if (x) {
          say("No recalls on file for the " + (y || "") + " " + x.name + " in our database (2015+). Showing other years…");
          setTimeout(function () { go("/" + m.slug + "/" + x.slug + "/"); }, 2000);
          return;
        }
        say("We couldn't match your exact model. Pick it from the list.");
        setTimeout(function () { go("/" + m.slug + "/"); }, 1500);
      })
      .catch(function () { say("VIN lookup is unavailable right now. Use the menus above."); });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var v = (vin.value || "").trim().toUpperCase();
    if (v) {
      if (!/^[A-HJ-NPR-Z0-9]{17}$/.test(v)) { say("A VIN has 17 letters and numbers (no I, O or Q)."); return; }
      return byVin(v);
    }
    if (!mk.value) { say("Choose a make, or enter your VIN."); return; }
    if (!md.value) return go("/" + mk.value + "/");
    go("/" + mk.value + "/" + md.value + "/" + (yr.value ? yr.value + "/" : ""));
  });
})();
