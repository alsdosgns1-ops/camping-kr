# us_recalls Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a second site, `us_recalls`, to the existing site engine: a daily-built English static site at https://carrecalllookup.com with make → model → model-year → recall pages from the NHTSA recall flat file.

**Architecture:** Same flow as `camping_kr`: `run.py us_recalls` → `fetch` (download zip, stream-filter rows, group by campaign) → `normalize` → `core.validate` → `build` (static HTML + sitemap) → Cloudflare Pages via a GitHub Actions workflow → Telegram report. The site module is split into data (`us_recalls.py`), text rules (`us_recalls_text.py`) and HTML (`us_recalls_pages.py`), plus static assets.

**Tech Stack:** Python 3.10+ standard library only, `unittest`, GitHub Actions, Cloudflare Pages (wrangler-action), vanilla JS in the browser.

**Spec:** `docs/superpowers/specs/2026-12-21-us-recalls-design.md`

## Global Constraints

- No third-party Python packages. Run tests from `site-engine/` with `python3 -m unittest discover -s tests -t .`.
- Never load the whole 315 MB text file into memory: read the zip member line by line (`zipfile` + `io.TextIOWrapper(..., encoding="latin-1")`). The dev box has 1 GB RAM.
- Scope filter: `RCLTYPECD == "V"`, `MAKETXT` in the 48 brands of spec §5, `2015 <= year <= today.year + 1`, model not matching `EXCLUDE_RE` (spec §5 regex, verbatim).
- Field indices (0-based, 29 fields): CAMPNO 1, MAKETXT 2, MODELTXT 3, YEARTXT 4, COMPNAME 6, MFGNAME 7, RCLTYPECD 10, POTAFF 11, ODATE 12, INFLUENCED_BY 13, RCDATE 15, DESC_DEFECT 19, CONEQUENCE_DEFECT 20, CORRECTIVE_ACTION 21, NOTES 22, DO_NOT_DRIVE 27, PARK_OUTSIDE 28.
- `REQUIRED = ("id", "vehicles", "defect", "report_date")`, `MIN_COUNT = 3000`, `KEY_ENV = None`.
- Deploy guard: more than 19,000 files in the output dir → `core.ValidationError`.
- Every page: footer text "Independent site. Not affiliated with NHTSA or any automaker." plus "Data: NHTSA recall database (public domain), updated daily." and a link to https://www.nhtsa.gov/recalls. No NHTSA logo, no government styling.
- Every vehicle page: "Has your specific car been fixed? Check your VIN at nhtsa.gov/recalls" linking to https://www.nhtsa.gov/recalls. Never state that a VIN has no open recall.
- `SITE_URL` is `https://carrecalllookup.com`. Sample builds (`--sample`) get `<meta name="robots" content="noindex">` and a visible "Sample data" banner, as camping does.
- English UI copy. Code comments may be Korean, matching the codebase.

## Review Focus

1. Snapshot round trip: items are compared to yesterday's JSON. Tuples or non-JSON types make every recall "changed" every day. Expect `json.loads(json.dumps(item)) == item`. Test in Task 2.
2. Model slug collisions ("F-150" vs "F150", "CX-5" vs "CX 5"): a later model silently overwrites an earlier page. Expect raw names with the same slug to merge into one model page that lists all their recalls. Test in Task 4.
3. Odd model strings ("C/V TRADESMAN", "RAM 1500 (DT)", trailing spaces): must give safe one-segment slugs, never `/` or `..`. Test in Task 3.
4. Recall text with `<`, `&` or quotes: must be escaped in HTML. Test in Task 4.
5. Years `9999`, blank, or later than today.year + 1 are dropped. A campaign left with zero in-scope vehicles is dropped entirely. Test in Task 2.

---

### Task 1: Engine support (no-key sites, zip download, file-count guard, per-site last_run, report notes)

**Files:**
- Modify: `engine/core.py`, `run.py`
- Test: `tests/test_engine_ext.py`

**Interfaces:**
- Produces:
  - `core.http_get_bytes(url: str, retries: int = 6, timeout: int = 120) -> bytes`. It uses the same retry and sleep policy as `http_get_json`.
  - `core.MAX_FILES = 19000`
  - `core.count_files(out_dir: pathlib.Path) -> int`, which counts regular files recursively.
  - `core.save_snapshot(site, items)` now also writes `data/last_run_<site>.txt`, keeping `last_run.txt`.
  - `run.run()` contract for site modules:
    - `KEY_ENV is None` means `fetch(None)` is called with no env check.
    - After `build` and `write_sitemap`, if `count_files(out) > MAX_FILES` it raises `ValidationError("파일 N개 > 19000 (Cloudflare 한도)")`.
    - If the module has `report_notes(items: list[dict], added: list[dict]) -> list[str]`, those lines are appended to the report.

- [ ] **Step 1: Write failing tests** in `tests/test_engine_ext.py`:
  - `test_count_files`: a temp dir with `a/index.html`, `b/c/index.html` and `sitemap.xml` gives 3.
  - `test_http_get_bytes_file_url`: write bytes `b"PK\x03\x04x"` to a temp file. `core.http_get_bytes(pathlib.Path(f).as_uri())` returns the same bytes.
  - `test_snapshot_writes_site_last_run`: patch `core.DATA` to a temp dir and call `save_snapshot("x", [{"id": "1"}])`. Assert that `last_run_x.txt` and `last_run.txt` both contain today's ISO date.
  - `test_run_no_key_and_file_guard`: register a fake module `engine.sites.fake_nokey` in `sys.modules`. It has `KEY_ENV=None`, `REQUIRED=("id",)`, `MIN_COUNT=1`, a `fetch(key)` that asserts `key is None` and returns `[{"id": "a", "name": "A"}]`, `normalize=lambda r: r`, a `build` that writes N files and returns `[""]`, and `report_notes` returning `["note-x"]`.
    - Patch `core.DIST`, `core.DATA` and `core.OUT` to temp dirs.
    - With N=2, `run.run("fake_nokey")` returns 0 and the report contains `note-x`.
    - With `core.MAX_FILES` patched to 1, it returns 1 and the report contains `Cloudflare`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_engine_ext -v`. Expected: FAIL (`AttributeError: ... count_files` etc.)
- [ ] **Step 3: Implement** the Produces list in `engine/core.py` and `run.py`. Camping behaviour stays the same, because `KEY_ENV` is a string there.
- [ ] **Step 4: Run the full suite** `python3 -m unittest discover -s tests -t .`. Expected: all pass, including the existing camping tests.
- [ ] **Step 5: Commit** `git add engine/core.py run.py tests/test_engine_ext.py && git commit -m "엔진: 키 없는 사이트, zip 다운로드, 파일 수 한도, 사이트별 last_run"`

### Task 2: Data layer + real-data fixture

**Files:**
- Create: `engine/sites/us_recalls.py`, `tools/make_us_recalls_fixture.py`, `tests/fixtures/us_recalls_sample.tsv`
- Test: `tests/test_us_recalls.py`

**Interfaces:**
- Consumes: `core.http_get_bytes`. Also `us_recalls_text.make_name`, `model_name` and `component` (Task 3) for `name`. For Task 2 alone, give `name` a simple f-string; Task 3 replaces it.
- Produces, in `engine/sites/us_recalls.py`:
  - Constants: `KEY_ENV = None`, `REQUIRED`, `MIN_COUNT`, `BRANDS: frozenset[str]` (48 names, spec §5), `EXCLUDE_RE: re.Pattern`, `ZIP_URL`, `SITE_NAME = "Car Recall Lookup"`.
  - `in_scope(row: list[str], max_year: int) -> bool`
  - `group_rows(lines: Iterable[str], max_year: int) -> list[list[list[str]]]`. Lines are split on `\t` after stripping `\r\n`. Only in-scope rows are kept. The result is a list of campaigns ordered by first appearance; each campaign is its list of rows.
  - `fetch(key=None) -> list[list[list[str]]]`. It downloads `ZIP_URL` and streams the single member through `group_rows` with `max_year = date.today().year + 1`.
  - `load_fixture(path) -> list[list[list[str]]]`. It runs the same grouping over the TSV file. Read with latin-1. Use max_year = 2027 so the tests don't depend on the date.
  - `normalize(rows: list[list[str]]) -> dict` with the item shape from spec §5:
    - `vehicles` is a sorted, de-duplicated list of `[MAKE, MODEL, year:int]` lists, with the model `.strip()`-ed.
    - Dates become `YYYY-MM-DD`, or `""`.
    - `units` is an int (0 if blank).
    - Booleans come from `== "Yes"`.
    - Text fields are stripped.
    - `component` is the COMPNAME of the first row.
  - `report_notes(items, added) -> list[str]` returns `["Do Not Drive 신규 N건"]` when N > 0, else `[]`.
- Fixture: `tools/make_us_recalls_fixture.py <zip> <out.tsv>` copies every row whose CAMPNO is in the list below, capped at 40 rows per campaign. It streams; nothing is held beyond the kept rows. Campaigns and what each proves:
  - `23V283000`: Do Not Drive (Ford Ranger, Bronco 2023)
  - `22V346000`: Park Outside (Ford Expedition, Lincoln Navigator 2021)
  - `19V060000`: Honda Accord 2015–2017, a multi-year campaign
  - `22V013000`: Ford F-450 SD and F-550 SD are kept; the F-650 rows are excluded
  - `22V896000`: Volvo VNL only, so the whole campaign is excluded
  - `22V729000`: Forest River RV, not a brand, so excluded
  - `22E102000`: equipment, excluded
  - `10V035000`: Toyota Camry 2007–2008, pre-2015, excluded
  - `22V781000`: Harley-Davidson, kept, capped at 40 rows
- Regenerate it from `/tmp/claude-1001/s/074009010079/scratchpad/nhtsa/post2010.zip`. If that copy is gone, download `ZIP_URL` again first.

- [ ] **Step 1: Write** `tools/make_us_recalls_fixture.py` and generate the fixture. Check that `wc -l` is ≤ 400 and that every row has 29 tab fields: `awk -F'\t' 'NF!=29' tests/fixtures/us_recalls_sample.tsv | wc -l` gives `0`.
- [ ] **Step 2: Write failing tests** in `tests/test_us_recalls.py`, using `items = [normalize(c) for c in load_fixture(FIX)]`:
  - `test_scope_ids`: `{i["id"] for i in items} == {"23V283000","22V346000","19V060000","22V013000","22V781000"}`
  - `test_flags`: the 23V283000 item has `do_not_drive` True and `park_outside` False. The 22V346000 item has `park_outside` True.
  - `test_vehicles_exclude_trucks`: in the 22V013000 item, no vehicle model matches `EXCLUDE_RE`, and `["FORD","F-450 SD",2021]` is in `vehicles`.
  - `test_accord_years`: the 19V060000 item's years are `{2015, 2016, 2017}`.
  - `test_json_roundtrip`: `json.loads(json.dumps(it)) == it` for every item.
  - `test_in_scope_years`: build a 29-field row with Honda, Civic and V. Years `"9999"`, `""`, `"2014"` and `"2028"` (max_year 2027) give False. `"2027"` gives True.
  - `test_validate_passes`: `core.validate(items, None, REQUIRED, 1)` drops 0.
  - `test_report_notes`: one added DND item gives `["Do Not Drive 신규 1건"]`. None added gives `[]`.
- [ ] **Step 3: Run** `python3 -m unittest tests.test_us_recalls -v`. Expected: FAIL (module missing).
- [ ] **Step 4: Implement** `engine/sites/us_recalls.py` as in Interfaces. A stub `build` that raises NotImplementedError is fine until Task 4.
- [ ] **Step 5: Run** the full suite. Expected: PASS.
- [ ] **Step 6: Commit** `git add engine/sites/us_recalls.py tools/ tests/ && git commit -m "us_recalls: NHTSA 리콜 파일 수집·필터·정규화"`

### Task 3: Text rules (slugs, display names, plain components, risk, summary)

**Files:**
- Create: `engine/sites/us_recalls_text.py`
- Modify: `engine/sites/us_recalls.py` (build `name` with these helpers: `f"{make_name} {model_name} {component label.lower()} recall"`, from the first vehicle)
- Test: `tests/test_us_recalls_text.py`

**Interfaces:**
- Produces:
  - `slug(s: str) -> str`
  - `make_name(make: str) -> str`
  - `model_name(model: str) -> str`
  - `component(compname: str) -> tuple[str, str]`, returning `(label, icon_emoji)`
  - `risk(item: dict) -> tuple[str, str]`, returning `(level, label)` where level is one of `"dnd"`, `"park"`, `"safety"`, `""`
  - `first_sentence(text: str, limit: int = 200) -> str`
  - `summary(item: dict) -> dict`, with keys `wrong`, `risk`, `fix`, `free` (bool) and `todo`

- [ ] **Step 1: Write failing tests:**
  - `slug("MERCEDES-BENZ") == "mercedes-benz"`
  - `slug("C/V TRADESMAN") == "c-v-tradesman"`
  - `slug("RAM 1500 (DT) ") == "ram-1500-dt"`
  - `slug("../x") == "x"`
  - `make_name`:
    - `"BMW"` gives `"BMW"`, `"GMC"` gives `"GMC"`, `"MINI"` gives `"MINI"`
    - `"MERCEDES-BENZ"` gives `"Mercedes-Benz"`, `"HARLEY-DAVIDSON"` gives `"Harley-Davidson"`, `"LAND ROVER"` gives `"Land Rover"`
    - `"RAM"` gives `"Ram"`, `"HONDA"` gives `"Honda"`
  - `model_name`:
    - `"ACCORD HYBRID"` gives `"Accord Hybrid"`, `"CX-5"` gives `"CX-5"`, `"F-150"` gives `"F-150"`
    - `"MODEL 3"` gives `"Model 3"`, `"RX350"` gives `"RX350"`, `"GT"` gives `"GT"`
  - `component`:
    - `"AIR BAGS:FRONTAL"` gives a label `"Airbags"`
    - `"SERVICE BRAKES, HYDRAULIC:ANTILOCK"` gives `"Brakes"`
    - `"BACK OVER PREVENTION:REARVIEW CAMERA"` gives `"Rearview camera"`
    - `"STEERING"` gives `"Steering"`
    - an unknown `"FOO BAR:BAZ"` gives `"Foo bar"`
  - `risk`:
    - `{"do_not_drive": True, ...}` gives level `"dnd"`, label `"Do not drive"`
    - `park_outside` gives `"park"`, label `"Park outside (fire risk)"`
    - consequence `"...increasing the risk of a crash."` gives `"safety"`
    - otherwise `""`
  - `first_sentence("A b. C d.")` gives `"A b."`. A 500-char sentence comes back at ≤ 201 chars, ending with `"…"`.
  - `summary`:
    - a remedy containing `"free of charge"` gives `free` True
    - `todo` for a dnd item starts with `"Do not drive"`
    - every `todo` contains `"Check your VIN"`
- [ ] **Step 2: Run** `python3 -m unittest tests.test_us_recalls_text -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** The mapping tables and exception lists are the implementer's call (spec §13), but they must at least cover the test cases and these COMPNAME heads:
  AIR BAGS, SEAT BELTS, SEATS, SERVICE BRAKES, PARKING BRAKE, STEERING, SUSPENSION, POWER TRAIN, ENGINE, ENGINE AND ENGINE COOLING, FUEL SYSTEM, ELECTRICAL SYSTEM, EXTERIOR LIGHTING, VISIBILITY, BACK OVER PREVENTION, STRUCTURE, LATCHES/LOCKS/LINKAGES, TIRES, WHEELS, VEHICLE SPEED CONTROL, FORWARD COLLISION AVOIDANCE, LANE DEPARTURE, EQUIPMENT, HYBRID PROPULSION SYSTEM, ELECTRONIC STABILITY CONTROL, UNKNOWN OR OTHER.
- [ ] **Step 4: Run** the full suite. Expected: PASS (the Task 2 tests still pass with the new `name`).
- [ ] **Step 5: Commit** `git add engine/sites/us_recalls.py engine/sites/us_recalls_text.py tests/test_us_recalls_text.py && git commit -m "us_recalls: 쉬운 이름·요약·위험 등급 규칙"`

### Task 4: Static pages

**Files:**
- Create: `engine/sites/us_recalls_pages.py`, `engine/sites/us_recalls_assets/style.css`
- Modify: `engine/sites/us_recalls.py`. Implement `build(items, out_dir, base_url, coupang_url, sample=False, extras=None) -> list[str]` (the signature `run.py` uses) by delegating to `us_recalls_pages.build_site(items, out_dir, base_url, sample) -> list[str]`.
- Test: `tests/test_us_recalls_pages.py`

**Interfaces:**
- Consumes: Task 3 helpers, `core.write_page`, `core.esc`.
- Produces:
  - `tree(items) -> dict`, shaped `{make_slug: {"name", "models": {model_slug: {"name", "years": {year: [item,...]}}}}}`.
    - Raw model names that share a slug merge into one entry. Its display name is the raw name with the most vehicle rows; ties go to the shorter name.
    - Items in each year are sorted newest `report_date` first.
  - Writes, under `out_dir`:
    - `index.html`
    - `<make>/index.html`, `<make>/<model>/index.html` and `<make>/<model>/<year>/index.html`
    - `recall/<id lower>/index.html`
    - `do-not-drive/`, `park-outside/`, `latest/` (report_date within 90 days of the newest report_date in the data, so the page is deterministic) and `about/`
    - `index.json` (spec §8, shaped `{"makes":[{"slug","name","models":[{"slug","name","years":[int]}]}]}`)
    - `assets/style.css`
  - Returns the rel list for the sitemap. It covers every HTML page, with `""` for home, and nothing for `index.json` or assets.
  - Page content is set by spec §6.
    - Model-year page `<h1>`: `"{year} {Make} {Model} Recalls"`. The intro line is `"{N} recall(s) on file"`.
    - Each recall card uses `summary()` and `risk()` and links to its recall page.
    - The neighbour-year line shows counts for year−1 and year+1 when they exist.

- [ ] **Step 1: Write failing tests.** Build the fixture items into a temp dir with `base_url="https://carrecalllookup.com"` and `sample=False`.
  - `test_pages_exist`:
    - these exist: `honda/accord/2016/index.html`, `ford/ranger/2023/index.html`, `recall/23v283000/index.html`, `do-not-drive/index.html` and `index.json`
    - `ford/f-650` does not exist
  - `test_every_year_page_has_card`: every `*/*/[0-9]*/index.html` contains `class="card"` at least once.
  - `test_dnd_badge`: the Ranger 2023 page contains `Do not drive`.
  - `test_footer_and_vin`: every HTML file contains `Not affiliated with NHTSA`. Every year page contains `nhtsa.gov/recalls`.
  - `test_canonical`: the Accord 2016 page contains `<link rel="canonical" href="https://carrecalllookup.com/honda/accord/2016/">`.
  - `test_escape`: copy one item and set `defect = 'Bolt <b>&</b> "x".'`. Its recall page contains `&lt;b&gt;` and does not contain `<b>&</b>`.
  - `test_slug_merge`: two items, one with vehicle `["FORD","F-150",2020]` and one with `["FORD","F150",2020]`. `tree()` has one model `f-150`, its 2020 list holds 2 items, and both recall ids appear in `ford/f-150/2020/index.html`.
  - `test_rels_match_files`: the number of rels equals the number of `index.html` files.
  - `test_sample_noindex`: with `sample=True`, the home page contains `noindex`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `us_recalls_pages.py`, plus a mobile-first, plain stylesheet. Each page gets `<title>`, a meta description, the canonical link, breadcrumbs, JSON-LD `BreadcrumbList` and the footer from Global Constraints.
- [ ] **Step 4: Run** the full suite. Expected: PASS. Then run `python3 run.py us_recalls --sample tests/fixtures/us_recalls_sample.tsv` and `python3 -m http.server -d dist/us_recalls 8001`, and check the home, Accord 2016, Ranger 2023 and one recall page with curl. Expected: HTTP 200, and the text reads correctly.
- [ ] **Step 5: Commit** `git add engine/sites/us_recalls* tests/test_us_recalls_pages.py && git commit -m "us_recalls: 정적 페이지 생성"`

### Task 5: Find my car (dropdowns + VIN, browser-only)

**Files:**
- Create: `engine/sites/us_recalls_assets/find.js`
- Modify: `engine/sites/us_recalls_pages.py` (the home page has a `<form id="find">` with make/model/year selects and a VIN input; copy `find.js` to `assets/`)
- Test: extend `tests/test_us_recalls_pages.py`

**Interfaces:**
- Consumes: `/index.json` (Task 4).
- Behaviour:
  - The selects fill from `index.json`. Submit goes to `/<make>/<model>/<year>/`, or to `/<make>/<model>/` if no year is chosen.
  - A VIN must be 17 characters, `[A-HJ-NPR-Z0-9]`. It is checked with `fetch("https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/"+vin+"?format=json")`, which reads `Results[0].Make`, `.Model` and `.ModelYear`. Slug them with the same rule as Python (lowercase; runs of non-alphanumerics become `-`; trim `-`).
    - If the make, model and year all exist in `index.json`, go to that page.
    - If only the make matches, go to `/<make>/` and show "We couldn't match your exact model. Pick it from the list."
    - If nothing matches, show "No recalls on file for this vehicle in our database (2015+). Confirm with your VIN at nhtsa.gov/recalls."
    - A network error shows "VIN lookup is unavailable right now. Use the menus above."
  - The page works without JS: static brand links stay visible below the form.

- [ ] **Step 1: Write failing tests:**
  - `test_home_has_form`: the home page contains `id="find"`, `name="vin"`, `assets/find.js`, and a link to `/honda/`.
  - `test_find_js_copied`: `assets/find.js` exists and contains `vpic.nhtsa.dot.gov`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the suite. Expected: PASS. Then do a manual browser check on the sample build at `http://localhost:8001`: choose Honda › Accord › 2016 and you land on that page. Enter VIN `1HGCR2F3XFA000000` (a 2015 Accord pattern); it should resolve to the Honda page or the Accord page, without a JS error in the console.
- [ ] **Step 5: Commit** `git commit -am "us_recalls: 내 차 찾기 (드롭다운·VIN)"` (add the new file first)

### Task 6: Workflow

**Files:**
- Create: `.github/workflows/us_recalls.yml`
- Modify: `.github/workflows/camping_kr.yml` (the retry gate reads `data/last_run_$SITE.txt` instead of `data/last_run.txt`)

**Interfaces:**
- `us_recalls.yml` is a copy of `camping_kr.yml` with these changes:
  - `name: us_recalls daily`
  - crons `"30 10 * * *"` and the retry `"30 13 * * *"`; the gate compares against `"30 13 * * *"`
  - `concurrency: us_recalls`, `SITE: us_recalls`
  - the build step env has only `SITE_URL: https://carrecalllookup.com` (no DATA_GO_KR_KEY, API_KEY_EXPIRES or COUPANG_URL)
  - deploy `dist/us_recalls --project-name=${{ vars.RECALLS_CF_PROJECT }}`
  - the commit, rebase and push step and the Telegram step stay the same

- [ ] **Step 1: Write both files.**
- [ ] **Step 2: Validate the YAML.** Run `python3 - <<'EOF'` with a small check that loads each file as text and asserts the key strings above (there is no YAML library). Also run `grep -n "last_run_" .github/workflows/*.yml`, which should show both gates.
- [ ] **Step 3: Commit** `git add .github/workflows && git commit -m "us_recalls 워크플로, 재시도 판단을 사이트별 last_run으로"`

### Task 7: Real-data run, push, first deploy

**Files:** none new. `data/us_recalls.json` comes from the first CI run, not a local one.

- [ ] **Step 1: Local full run on real data**, with `SITE_URL=https://carrecalllookup.com python3 run.py us_recalls`. Expected:
  - exit 0
  - the report shows about 4,000–4,400 items and about 11,000–12,500 pages
  - `find dist/us_recalls -type f | wc -l` is under 19000

  Keep an eye on memory with `free -h`. If it fails on memory, fix streaming before going on.
  Then **delete the local snapshot it wrote** (`git checkout data/ || rm data/us_recalls.json data/last_run_us_recalls.txt`), so CI makes the first commit. Restore `data/last_run.txt` with `git checkout data/last_run.txt`.
- [ ] **Step 2: Spot-check** 5 random model-year pages and 3 recall pages for readable names, correct counts and badges. Fix any display-name problems in the Task 3 tables and add a test for each fix.
- [ ] **Step 3: Push** to `origin main`, using the token workflow in memory (`github-token-workflow`).
- [ ] **Step 4: Human gate.** Confirm the user has made the Cloudflare Pages project, attached `carrecalllookup.com` and `www`, and set the variable `RECALLS_CF_PROJECT`. Don't dispatch before that.
- [ ] **Step 5: Dispatch** `us_recalls daily` and watch it to completion. Expected:
  - the run is green
  - Telegram shows "✅ us_recalls 배포 완료"
  - `curl -sI https://carrecalllookup.com/` gives 200
  - `curl -s https://carrecalllookup.com/sitemap.xml | grep -c "<loc>"` matches the page count
  - the snapshot commit `data: us_recalls <date>` is on main
