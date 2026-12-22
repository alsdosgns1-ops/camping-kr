"""us_recalls 표시 규칙: URL 슬러그, 보기 좋은 이름, 쉬운 부품 이름, 위험 등급, 4줄 요약.

AI를 쓰지 않고 규칙으로만 만든다 (설계 문서 7장).
"""
import re

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slug(s):
    """URL 한 칸에 들어갈 안전한 이름. '/'·'..'가 남지 않는다."""
    return _NON_ALNUM.sub("-", str(s).lower()).strip("-")


def model_key(s):
    """같은 모델의 다른 표기(F-150 / F150, CX 5 / CX-5)를 한 모델로 묶는 키."""
    return _NON_ALNUM.sub("", str(s).lower())


MAKE_NAMES = {"BMW": "BMW", "GMC": "GMC", "MINI": "MINI", "VINFAST": "VinFast"}

# 3글자 이하라도 약어가 아닌 단어
_WORDS = {"PHEV": "PHEV", "BEV": "BEV", "EV": "EV", "HEV": "HEV", "SRT": "SRT", "AMG": "AMG", "SUV": "SUV",
          "UTILIT": "Utility", "AIR": "Air", "ONE": "One", "MAX": "Max", "VAN": "Van", "CAB": "Cab", "BUS": "Bus", "FIT": "Fit",
          "NEW": "New", "SPORT": "Sport", "4RUNNER": "4Runner", "IONIQ": "Ioniq"}


def make_name(make):
    return MAKE_NAMES.get(make) or make.title()


_PARTS = {"IN": "In"}  # Plug-In


def _part(p):
    if not p or p in _PARTS:
        return _PARTS.get(p, p)
    if any(c.isdigit() for c in p) or len(p) <= 3:
        return p.upper()
    return p.capitalize()


def model_name(model):
    model = re.sub(r"\bMACH E\b", "MACH-E", model)
    words = []
    for w in model.split():
        words.append(_WORDS.get(w) or "-".join(_part(p) for p in w.split("-")))
    return " ".join(words)


# COMPNAME 앞부분 → (쉬운 이름, 아이콘). 앞에서부터 처음 맞는 것을 쓴다.
COMPONENTS = [
    ("AIR BAGS", "Airbags", "🎈"),
    ("SEAT BELTS", "Seat belts", "🔒"),
    ("SEATS", "Seats", "💺"),
    ("CHILD SEAT", "Child seat", "👶"),
    ("SERVICE BRAKES", "Brakes", "🛑"),
    ("PARKING BRAKE", "Parking brake", "🅿️"),
    ("STEERING", "Steering", "🎯"),
    ("SUSPENSION", "Suspension", "🔩"),
    ("POWER TRAIN", "Transmission/drivetrain", "⚙️"),
    ("HYBRID PROPULSION SYSTEM", "Hybrid/EV system", "🔋"),
    ("ENGINE", "Engine", "🔧"),
    ("FUEL SYSTEM", "Fuel system", "⛽"),
    ("ELECTRICAL SYSTEM", "Electrical", "⚡"),
    ("EXTERIOR LIGHTING", "Lights", "💡"),
    ("VISIBILITY", "Visibility (wipers, mirrors, glass)", "👁️"),
    ("BACK OVER PREVENTION", "Rearview camera", "📷"),
    ("STRUCTURE", "Body structure", "🚗"),
    ("LATCHES/LOCKS/LINKAGES", "Doors, latches & locks", "🚪"),
    ("TIRES", "Tires", "🛞"),
    ("WHEELS", "Wheels", "🛞"),
    ("VEHICLE SPEED CONTROL", "Speed control", "⏱️"),
    ("FORWARD COLLISION AVOIDANCE", "Collision avoidance", "🚨"),
    ("LANE DEPARTURE", "Lane assist", "🛣️"),
    ("ELECTRONIC STABILITY CONTROL", "Stability control", "🌀"),
    ("EQUIPMENT", "Equipment & accessories", "🧰"),
    ("UNKNOWN OR OTHER", "Other", "❔"),
]


def component(compname):
    head = str(compname).split(":")[0].strip().upper()
    for prefix, label, icon in COMPONENTS:
        if head.startswith(prefix):
            return label, icon
    return (head.capitalize() or "Other"), "❔"


_SAFETY = re.compile(r"\b(crash|fire|injur|death|fatal)", re.I)


def risk(item):
    if item.get("do_not_drive"):
        return "dnd", "Do not drive"
    if item.get("park_outside"):
        return "park", "Park outside (fire risk)"
    if _SAFETY.search(item.get("consequence") or ""):
        return "safety", "Safety risk"
    return "", ""


_SPLIT = re.compile(r"(?<=[.!?])\s+")
# 마침표가 문장 끝이 아닌 약어 (회사명, 단위 등)
_ABBR = re.compile(r"(?:\b(?:Inc|Co|Corp|Ltd|LLC|Mfg|Mfr|No|approx|Approx|in|ft|lb|lbs|mph|vs|etc|e\.g|i\.e|St|Jr|Sr)|\b[A-Z]\.[A-Z](?:\.[A-Z])*)\.$")


def _sentences(text):
    """약어 뒤에서는 자르지 않고 문장으로 나눈다."""
    parts, buf = [], ""
    for chunk in _SPLIT.split(" ".join(str(text or "").split())):
        buf = f"{buf} {chunk}" if buf else chunk
        if not _ABBR.search(buf):
            parts.append(buf)
            buf = ""
    if buf:
        parts.append(buf)
    return parts or [""]


# 내용 없는 상투 문장 ("X is recalling certain ...", "Please refer to ...")
_BOILER = re.compile(r"\bis recalling\b|^please refer\b|^refer to\b", re.I)


def _clip(s, limit):
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return s


def first_sentence(text, limit=200):
    return _clip(_sentences(text)[0], limit)


def key_sentence(text, limit=200):
    """상투 문장을 건너뛴 첫 문장. 그런 문장밖에 없으면 첫 문장."""
    sents = _sentences(text)
    for s in sents:
        if s and not _BOILER.search(s):
            return _clip(s, limit)
    return _clip(sents[0], limit)



TODO = {
    "dnd": "Do not drive this vehicle until it is repaired. Contact a dealer for a free fix or a tow.",
    "park": "Park outside and away from buildings until the repair is done.",
    "safety": "Get the free repair at a dealer as soon as you can.",
    "": "Schedule the free repair with a dealer.",
}
VIN_NOTE = " Check your VIN at nhtsa.gov/recalls to see if your car is affected."


def summary(item):
    level, _ = risk(item)
    remedy = item.get("remedy") or ""
    return {
        "wrong": key_sentence(item.get("defect")),
        "risk": first_sentence(item.get("consequence")),
        "fix": first_sentence(remedy),
        "free": "free of charge" in remedy.lower(),
        "todo": TODO[level] + VIN_NOTE,
    }


# ── 2026-12-21 개편: 사람이 읽는 제목·수리·연락처·상태 ─────────────────

_LEAD_IN = re.compile(r"(?:^|(?<=, ))(?:in|on|for) (?:the |certain |some )?(?:affected |subject )?vehicles,\s*", re.I)
_BOILER2 = re.compile(r"\bis recalling\b|^please (?:refer|see)\b|^refer to\b|^\S+ vehicles\.$", re.I)
_CLAUSE = re.compile(r", (?:which|causing|resulting|possibly|potentially|preventing|allowing|leading|and as|such as)\b")


def _cap(s):
    return s[:1].upper() + s[1:] if s else s


def _short(sentence, limit=150):
    """절 경계(', which' 등)에서 끊는다. 경계가 없을 때만 말줄임."""
    s = sentence.strip()
    if len(s) <= limit:
        return s
    m = _CLAUSE.search(s, 40)
    if m and m.start() <= limit:
        return s[:m.start()].rstrip(",;: ") + "."
    return _clip(s, limit)


def headline(item, limit=150):
    """리콜의 문제를 한 문장으로. 상투 문장만 있으면 위험(consequence) 첫 문장."""
    for s in _sentences(item.get("defect")):
        if s and not _BOILER2.search(s):
            break
    else:
        s = _sentences(item.get("consequence"))[0] or _sentences(item.get("defect"))[0]
    s = _LEAD_IN.sub("", s)
    return _cap(_short(s, limit))


def risk_line(item, limit=170):
    return _short(_sentences(item.get("consequence"))[0], limit)


_NOTIFY = re.compile(r"^.+? will notify (?:the )?(?:affected )?owners?,? and\s+", re.I)
_ADVICE = re.compile(r"^owners (?:are|have been) advised\b", re.I)
_DEALERS = re.compile(r"\b(?:dealers|a dealer|the dealer) will\b", re.I)


def fix_line(item, limit=200):
    sents = [s for s in _sentences(item.get("remedy")) if s and not _ADVICE.search(s)]
    pick = next((s for s in sents if _DEALERS.search(s)), None) or (sents[0] if sents else "")
    pick = _NOTIFY.sub("", pick)
    return _cap(_clip(pick, limit))


_FREE = re.compile(r"free (?:of|or)? ?charge", re.I)


def is_free(item):
    return bool(_FREE.search(item.get("remedy") or ""))


_PHONE = re.compile(r"(?:contact|call)\s+(?:the\s+)?([^.]{1,40}?)\s*customer service at\s*(?:1-)?-?(\d{3}-\d{3}-\d{4})"
                    r"|\band\s+([A-Z][^.]{0,30}?)\s*customer service at\s*(?:1-)?-?(\d{3}-\d{3}-\d{4})")
_WHO = {"MBUSA": "Mercedes-Benz", "FCA": "Chrysler", "FCA US": "Chrysler", "DVUSA": "Mercedes-Benz", "VW": "Volkswagen"}


def contacts(item):
    """[(누구, 1-XXX-XXX-XXXX)] 순서대로, 중복 없이. NHTSA 핫라인은 제외."""
    text = f"{item.get('remedy') or ''} {item.get('notes') or ''}"
    out = []
    for m in _PHONE.finditer(text):
        who, num = (m.group(1), m.group(2)) if m.group(2) else (m.group(3), m.group(4))
        who = re.sub(r"^.*\b(?:contact|call)\s+(?:the\s+)?", "", who.strip(), flags=re.I).strip(" ,")
        who = "Chrysler" if who.upper().startswith("FCA") else _WHO.get(who, who)
        if not who or not who[0].isupper():
            continue
        pair = (who, "1-" + num)
        if pair not in out:
            out.append(pair)
    return out


_MAKER_NO = re.compile(r"number for this recall (?:is|are) ([^.]+?)(?:\.\s|\.?$|\s+Owners\b)")


def maker_number(item):
    m = _MAKER_NO.search(f"{item.get('remedy') or ''} {item.get('notes') or ''}".strip())
    return m.group(1).split(";")[0].strip() if m else ""


_PENDING = re.compile(r"remedy (?:is|are) (?:currently |still )under development"
                      r"|parts? (?:are|is) (?:not (?:yet|currently) available|expected to become available)", re.I)


def fix_pending(item):
    return bool(_PENDING.search(item.get("remedy") or ""))


_SOFT = re.compile(r"\b(?:software|reprogram\w*|re-?flash\w*)\b", re.I)
_HARD = re.compile(r"\b(?:replac\w*|inspect\w*|install\w*|repair\w*|adjust\w*|retighten\w*|repurchas\w*)\b", re.I)
_OTA = re.compile(r"over[- ]the[- ]air|\bOTA\b", re.I)


def ota(item):
    return bool(_OTA.search(item.get("remedy") or ""))


def software_only(item):
    r = item.get("remedy") or ""
    return bool(_SOFT.search(r)) and not _HARD.search(r)


# "replaced by 18V-685", "superseded by Recall 23V361", "replaced by NHTSA recall number 22V-354"
_REPLACED = re.compile(r"(?:replaced|superseded) by (?:nhtsa )?(?:safety )?(?:recall )?(?:campaign )?(?:numbers? )?(?:no\.? )?"
                       r"(\d{2}V)-?(\d{3})(\d{3})?\b", re.I)


def replaced_by(item):
    m = _REPLACED.search(" ".join(item.get(k) or "" for k in ("remedy", "notes")))
    return f"{m.group(1).upper()}{m.group(2)}{m.group(3) or '000'}" if m else ""


_FIRE = re.compile(r"\bfire\b", re.I)
TAG_LABELS = {"dnd": "Do not drive", "park": "Park outside", "fire": "Fire risk", "pending": "Fix not ready yet",
              "ota": "Over-the-air fix", "software": "Software update"}


def tags(item):
    """보여줄 상태 태그 [(key, label)]. 대부분의 리콜에는 아무 태그도 없다."""
    out = []
    if item.get("do_not_drive"):
        out.append("dnd")
    elif item.get("park_outside"):
        out.append("park")
    elif _FIRE.search(item.get("consequence") or ""):
        out.append("fire")
    if fix_pending(item):
        out.append("pending")
    return [(k, TAG_LABELS[k]) for k in out]


def urgent(item):
    return any(k in ("dnd", "park", "fire", "pending") for k, _ in tags(item))


_VARIANT = {"HYBRID", "PHEV", "BEV", "EV", "PLUG-IN", "ENERGI", "ELECTRIC", "LIGHTNING", "4MATIC", "4MATIC+",
            "XDRIVE", "SDRIVE", "AWD", "4WD", "2WD", "FWD", "RWD", "QUATTRO", "E-HYBRID"}


def family_key(model):
    """'C 300' ↔ 'C 300 4MATIC', 'F-150' ↔ 'F-150 HYBRID' 를 같은 가족으로. 숫자가 다르면 다른 차."""
    words = [w for w in str(model).upper().split() if w not in _VARIANT]
    return model_key(" ".join(words)) or model_key(model)
