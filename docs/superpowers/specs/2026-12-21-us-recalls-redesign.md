# carrecalllookup.com redesign: UX first, no "AI template" feel

Status: final, implemented 2026-12-21 (5 review rounds: own audit, research, UX walkthrough, copy/data rules, accessibility/SEO/feasibility).

## Why
The owner says the live site "looks AI-made" and is not user-friendly. Most visitors land from Google on a
model-year page ("2018 honda accord recalls"). In the first screen they need answers to three questions:
1. Does my car have recalls?
2. How serious are they?
3. What do I do now?

Everything else is secondary.

## Round 1 findings (audit of live pages + data)
- **Emoji on every card title** (⚡🎈🛞…). This is the strongest "generated" tell.
- **Rigid 4-row template on every card.** The "What to do" row repeats the same two sentences on every card.
  A 6-recall page shows the same sentence 6 times.
- **"Safety risk" pill on 4,045 of 4,188 recalls (97%).** It carries no information.
  The real signals are do-not-drive (53), park outside (80) and fire (635 mention fire).
- **Card titles are generic** ("Electrical recall"), not the problem in words.
- **Weak fix lines.** About 1,000 fix lines start with "<Maker> will notify owners, and dealers will…".
  163 start with "Owners are advised not to drive…", which is advice, not the fix.
- **Hidden useful facts:**
  - the maker's customer-service phone number is in 3,463 notices;
  - the maker's own recall number is in 3,265 notices (dealers ask for it);
  - about 250 notices say parts or the final fix are not available yet.
  None of these is surfaced today.
- **No way to check another car** without going back to the home page. There is no search in the header.
- **Year pages don't let you switch years easily.** Only the neighbouring years are linked.
- **Home page brand list** is a plain three-column bullet list. No popular brands first. No urgent section.
- **Ford page** is a 54-row table. BMW has 182 models and Mercedes-Benz has 234, with no filter.
- **Model-name casing:** "Escape Phev", "Mustang Mach E", "Police Interceptor Utilit".
- **Copy tells:**
  - self-praise ("explained in plain English");
  - filler ("newest first", "on file");
  - "Has your specific car been fixed?" box repeated on every page in the same wording.


## Round 2: research (carcomplaints, Justia, GOV.UK recall check and design system, NN/g, Google helpful content)
NHTSA, Edmunds, Cars.com, CR, CARFAX and DVSA blocked fetching, so nothing below is based on them.

- **Model-year pages on real recall sites:** a breadcrumb, an H1 with year and model, a count line, then a short list. Each item has a title, one sentence on the danger, the date and the number of vehicles. Links to the model's other years sit beside the list (carcomplaints).
- **Severity:** it comes from the words, not from badges. The only real NHTSA flags are "park it" (do not drive) and "park outside".
- **Copy (GOV.UK):** short, second person, firm ("You will not usually have to pay"). Use tags only for statuses that genuinely vary, and never show a status by color alone.
- **What makes a site look AI-made:**
  - colored left borders on cards
  - emoji used as icons
  - pills on everything
  - identical card grids
  - default font
  - em dashes
  - "it's not X, it's Y"
  - repeated boilerplate
- **Writing:** put the main words first in each heading, keep sentences to 25 words or fewer, and put the full official text inside `<details>`.

## Round 3: UX walkthrough (worried owner on a year page / owner holding a recall letter / owner unsure of the model spelling / owner with a VIN)
- **Phone, year page:** the first recall appears about 450px down. Each card is about 380px tall, so 6 recalls make about 2,300px of scrolling.
- **Recall letters print "23V-283" and the maker's code "23S17".** Neither can be found on the site. The recall page H1 is a list of vehicles.
- **Native selects can't handle Mercedes' 234 models.** Variants are also scattered: "C 300", "C 300 4MATIC", "C350"; "F-150", "F-150 Hybrid". Picking one variant hides recalls filed under the others.
- **VIN decode:** vPIC gives Model = "C-Class" and Trim = "C300" for Mercedes, and Model = "328i", Series = "3-series" for BMW (verified). The current VIN search matches only Model, auto-redirects after 1.5s, and says "No recalls on file" for makes we don't cover. That last message reads as "you're safe".
- **Ordering:** 97% of recalls have the same severity, so a pure "most serious first" sort reshuffles at random. Use two labelled groups instead: "Act now" (do not drive, park outside, fire, fix not ready), then "Other recalls" newest first.
- **Cut:** the full card lists on model and home pages, the ⚠️ column, the duplicate "Data updated" line.

## Round 4: copy and data rules (tested on all 4,188 recalls)
- **Headline:**
  - Treat "Please see the recall report" (13) as boilerplate.
  - If only an "is recalling" sentence exists (9), fall back to the consequence.
  - Strip "In/On the affected vehicles," (127) wherever it appears, then capitalise.
  - Keep "Due to…" and "In the event of…".
  - Cut at a clause break (", which" / ", causing" / ", resulting" / ", possibly") after 40 characters rather than with "…".
- **Fix:**
  - "dealers will" covers 3,758 recalls and misses 430 (Tesla Service will, a dealer will, passive OTA wording, past tense).
  - Fallback: the first remedy sentence with "X will notify owners, and" removed, skipping any "Owners are advised" sentence.
- **Phone:** `(?:contact|call)\s+(?:the\s+)?([^.]{1,40}?)\s*customer service at\s*(?:1-)?-?(\d{3}-\d{3}-\d{4})`.
  - `[^.]` stops the match crossing sentences.
  - Keep every match.
  - Normalise to 1-XXX-XXX-XXXX.
  - Map MBUSA to Mercedes-Benz.
- **Maker number:** `number for this recall is ([^.]+?)(?:\.\s|\.?$| Owners)`. Some notices list several numbers; show those as written.
- **Fix not ready:** use only `remedy is (?:currently|still) under development|parts? (?:are|is) (?:not yet|expected to become) available`. "interim" over-triggers. Word it in the past tense: "When this recall was filed on {date}, {Maker} said the fix was still being developed."
- **Software update:**
  - 685 recalls are software-only. Label "Software update" only when the remedy has no replace/inspect/install verb.
  - Label OTA separately (146): "Can be done over the air".
  - Recalls replaced by a later one ("replaced by recall 24V838"): link to the new recall.
- **Legal and factual:**
  - **"Free" is not absolute.** The free-remedy rule doesn't apply to vehicles sold more than 15 years before, tires have a 60-day window, and some recalls are buybacks. Say "Free" only when the remedy says "free of charge"; 87 recalls don't. Otherwise say "Ask the maker about cost".
  - **"Do not drive" / "Park outside":** always attribute these to the maker ("Honda says not to drive…").
  - Don't promise towing.
- **Trust:** the source line on every recall (NHTSA campaign, filed date, last checked), who started the recall (maker vs NHTSA investigation, 277 recalls), the NHTSA hotline, and an About page that explains how the site works.

## Plan v2 (after rounds 1–4)

### A. Look (style.css rewrite, no web fonts, no emoji)
- **Type:**
  - Wordmark "Car Recall Lookup" in a system serif (Charter / "Iowan Old Style" / Georgia). Headings use the same serif.
  - Body uses a system sans, 17px / 1.6, with a reading width of about 46rem.
- **Colors:**
  - ink #1b1f27, muted #59606d, lines #dfe2e7, white page, header band #f4f1ea (warm paper)
  - brand #0b5a75 for links and buttons
  - red #b3261e only for do-not-drive and orange #a14a00 only for park outside / fire
  - Every status also carries a word.
- **Recalls are rows split by 1px rules.** No boxes, no left borders, no shadows. Radius 6px only on buttons and inputs.
- **Accessibility:** buttons and inputs at least 44px tall, a visible 3px focus ring, a skip link, contrast of 4.5:1 or better, and layouts built for 360px first.
- **Header on every page:**
  - the wordmark
  - a compact search field "Make, model or recall #" (JS); without JS it is a link to the home page search
  - "About" link
- **Footer:** "Car Recall Lookup is an independent site, not affiliated with NHTSA or any automaker. Recall details come from NHTSA's public database and are checked for updates every day. Always confirm with your VIN at nhtsa.gov/recalls." Add the updated date, About link and the NHTSA hotline 1-888-327-4236.

### B. One search for everything (find.js rewrite)
- **Single text input** with suggestions taken from index.json (loaded on first focus, 15KB gzip).
  - Matching key: lowercase letters and digits only; every query token must prefix-match the "make model" key words, or the joined key must contain the query key ("f150" finds F-150 and F-150 Hybrid; "model3" finds Model 3).
  - Up to 8 suggestions: "Ford F-150 · 2015–2026 · 105 recalls".
  - Keyboard: up/down/enter/escape. Built as a listbox with `aria-activedescendant`.
  - If the query contains a year between 2015 and 2027 and the model has that year, the suggestion goes to the year page; otherwise to the model page.
  - Recall numbers: `^\d{2}V-?\d{3}(000)?$` goes to /recall/{nn}v{nnn}000/.
- **VIN field** on the home page and on year pages: its own labelled input with `autocapitalize=characters` and a live "n/17" count.
  - Decode with vPIC, then match the model on Model, Series and Trim keys (exact first, then prefix).
  - Show the result inline, with no auto-redirect: "2015 Mercedes-Benz C 300 → 4 recalls (link)". Close matches are listed as links.
  - Make not covered: "We don't cover {Make} yet. Check your VIN at nhtsa.gov/recalls."
  - Year with no recalls: "We found no recalls for the {year} {model}. Confirm with your VIN at nhtsa.gov/recalls."
- **index.json** gains per-model recall totals (n).

### C. Recall row (year, model, make, list and home pages)
- **Headline:** `headline(item)`, as an h3 link to the recall page.
- **Tags, only when true, in this order:**
  - `Do not drive` (red)
  - `Park outside` (orange)
  - `Fire risk` (orange)
  - `Fix not ready yet` (neutral)
  - `Software update` / `Over-the-air` (neutral)
  - The "Safety risk" tag is removed.
- **Meta line (small):** `Brakes · May 21, 2026 · 98,892 vehicles · NHTSA 26V332000`
- **Two lines:** "Risk:" (first consequence sentence, clipped at a clause break) and "Fix:" (`fix_line`, plus " Free." only if "free of charge" appears).
- **Removed:** the per-row "What to do" and VIN text.

### D. Model-year page
1. Breadcrumb, then H1 "2018 Honda Accord recalls".
2. **Answer box:**
   - "**6 recalls** for the 2018 Honda Accord."
   - Second line, only when it applies: "1 says don't drive · 2 fire risk · 1 fix not ready yet"
   - Third line: "Repairs are free at Honda dealers.", or, if any recall lacks "free of charge", "Most repairs are free at Honda dealers."
   - "Not every 2018 Accord is included. Your VIN shows which recalls apply to your car and whether they've been fixed."
   - VIN input + "Check" button (inline result), plus a secondary link "Check at nhtsa.gov/recalls".
   - "Your VIN is on the driver's side of the dashboard (seen through the windshield), on the door jamb, and on your registration."
3. **Year chips:** every model year with its count, the current year highlighted, horizontal scroll on phones.
4. **Act now (k):** rows for do not drive / park outside / fire / fix not ready, if any. Then **Other recalls (m)**, newest first. Headings only when both groups exist.
5. **Contact box:** "Questions? {Maker} customer service: 1-xxx (tel link). Give them the recall number below." It lists each recall's maker no. next to its NHTSA id, plus "NHTSA hotline 1-888-327-4236".
6. **Also check:** sibling models of the same make that share a family key (first word with digits stripped, e.g. "C 300" ↔ "C 300 4MATIC" ↔ "C350"; "F-150" ↔ "F-150 Hybrid"). At most 6 links.

### E. Recall page
1. H1 = headline. Sub-line: "NHTSA 23V-283 (23V283000) · Ford recall 23S17 · Reported Apr 20, 2023".
2. Status line with tags + "Free repair" or "Ask the maker about cost" + "1,434 vehicles".
3. **What to do now** (ordered list):
   - when flagged: "Ford says not to drive these vehicles until they're repaired. Ask the dealer about towing or a loaner." or "Ford says to park outside, away from buildings, until repaired."
   - when the fix isn't ready: "When this recall was filed on {date}, Ford said the fix was still being developed."
   - "Check your VIN at nhtsa.gov/recalls to see if your car is included and whether it was fixed."
   - "Call a Ford dealer, or Ford customer service at 1-866-436-7332, and give them recall number 23S17."
   - "Bought it used? Recalls stay with the car, so you can still get the repair."
4. **Vehicles covered** (links to year pages), shown as compact "Model: years" lines.
5. **Official notice:** a "Summary shortened from the official notice. Full text:" line, then Defect / Risk / Remedy / Notes, open (not collapsed).
6. **Facts:** manufacturer, component, reported, owners notified, units, and "Started by: the manufacturer" or "NHTSA investigation". Link to the replacing recall when there is one.

### F. Home page
- H1 "Look up recalls for your car". Sub-line "Search US safety recalls for 48 brands, model years 2015 and newer, updated daily from NHTSA."
- Big search field (B), then VIN field (B).
- **Popular brands:** 12 tiles (Ford, Chevrolet, Toyota, Honda, Nissan, Jeep, Hyundai, Kia, Subaru, Ram, GMC, Tesla) with counts. Then **All brands** A–Z in a compact grid with counts.
- **Don't drive / park outside, latest 5:** compact rows.
- **Latest recalls:** 6 compact rows.
- **Good to know** (FAQ, 4 items, careful wording):
  - "Are recall repairs free?" "Almost always. Federal law requires the maker to fix safety defects at no cost for vehicles up to 15 years old. Tires must be brought in within 60 days of the notice."
  - "Does a recall here mean my car is affected?" "Not always. Many recalls cover only cars built in certain date ranges. Your VIN is the sure check."
  - "I already paid for this repair." "Ask the maker about reimbursement. Many recalls cover earlier repairs."
  - "Is this site official?" "No. We're an independent site. The data comes from NHTSA."

### G. Make and model pages
- **Make page:**
  - H1 and a count line.
  - "Don't drive / park outside" line if any.
  - Filter box (JS, filters the grid live).
  - Model grid "Model · n recalls · latest year", alphabetical.
  - Latest 6 compact rows.
- **Model page:**
  - H1 and an answer line.
  - Year chips.
  - Act now + other recalls as rows (deduplicated across years), each with its year range.
  - Also check.

### H. Text rules (us_recalls_text.py) as in round 4
- New functions: `headline`, `fix_line`, `contacts`, `maker_numbers`, `fix_pending`, `software_only`, `ota`, `replaced_by`, `is_free`, `tags`, `family_key`.
- Keep `risk()` for counts.
- Model-name fixes: PHEV, BEV, EV, HEV, SRT, AMG, GT, SUV in caps; "Mach E" becomes "Mach-E"; "Utilit" becomes "Utility".

### I. Not changing
URLs, page set, sitemap and the data pipeline. The disclaimer meaning stays the same. No ads yet.

## Round 5: final review (accessibility, SEO, feasibility)
- **The family rule in plan v2 D6 is broken.**
  - "First word with digits stripped" groups 52 BMW "i" models and 29 Porsche models under an empty key.
  - It also puts F-150 together with F-550 SD.
- **Line colour #dfe2e7 is only 1.3:1.** Borders of inputs, chips and buttons need at least 3:1.
- **Year chips:** wrap them onto more lines. No horizontal scroll at 360px, so no year is hidden. Mark the current year with `aria-current`.
- **Search box:** use the ARIA 1.2 combobox pattern.
  - Put the polite live status on a separate element ("8 suggestions"), not on the listbox.
  - Call `mousedown` `preventDefault` on options.
  - The VIN counter is not a live region.
- **Home page:** no header search there. Two search boxes would duplicate IDs.
- **Recall titles:** keep the vehicle and the ID in the `<title>`. Single-recall year pages put the headline in the title.
- **Search IDs:** six recall IDs contain letters, so the search pattern becomes `\d{2}V-?[0-9A-Z]{3}(000)?`.
- **Fallbacks:**
  - no phone number → "Call a {Make} dealer";
  - no maker number → NHTSA "23V-283".
- **Model pages:** show compact rows (headline, years, date). Show "Act now" in full; show "Other" as the newest 15 plus the year chips.

## Final plan (what gets built today)
Plan v2 as written, with these changes from round 5:

1. **Siblings** (replaces D6 family_key):
   - Same make.
   - Two models are siblings when one model_key is a prefix of the other, and the shorter key is at least 3 characters. Examples: F150 → F150HYBRID and F150LIGHTNINGBEV; C300 → C3004MATIC; 911 → 911 variants; EXPLORER → EXPLORERHYBRID.
   - Rank siblings by shared length and show at most 6. If there are none, show no section.
   - `family_key` equality also counts, which covers words such as HYBRID or 4MATIC.
2. **Pills only for dnd, park, fire and pending.** The software/OTA fix shows only in the Fix line, never as a pill. This keeps pill clutter low.
3. **Cut today:**
   - the make-page live filter;
   - VIN close-match lists (exact Model/Series/Trim match, otherwise a link to the make page);
   - brand tiles (a "Popular" line of links plus an A–Z grid instead);
   - maker-code search.
4. **Colours:** line #dfe2e7 for dividers only; borders of inputs, chips and buttons #8a919c.
5. **Tests that pin the risky parts:**
   - the page URL set is unchanged;
   - headline and fix are never empty on all real recalls, with no em dash, no "is recalling" and no "In the affected vehicles";
   - sibling cases;
   - the free wording;
   - every page has unique `id`s and no jump from h1 to h3;
   - there are no emoji anywhere in the built HTML.
