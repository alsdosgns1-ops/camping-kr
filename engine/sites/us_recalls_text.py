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
_WORDS = {"AIR": "Air", "ONE": "One", "MAX": "Max", "VAN": "Van", "CAB": "Cab", "BUS": "Bus", "FIT": "Fit",
          "NEW": "New", "SPORT": "Sport", "4RUNNER": "4Runner", "IONIQ": "Ioniq"}


def make_name(make):
    return MAKE_NAMES.get(make) or make.title()


def _part(p):
    if not p:
        return p
    if any(c.isdigit() for c in p) or len(p) <= 3:
        return p.upper()
    return p.capitalize()


def model_name(model):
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


_SENT = re.compile(r"(?<=[.!?])\s+")


# 내용 없는 상투 문장 ("X is recalling certain ...", "Please refer to ...")
_BOILER = re.compile(r"\bis recalling\b|^please refer\b|^refer to\b", re.I)


def _clip(s, limit):
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return s


def first_sentence(text, limit=200):
    s = _SENT.split(" ".join(str(text or "").split()), 1)[0]
    return _clip(s, limit)


def key_sentence(text, limit=200):
    """상투 문장을 건너뛴 첫 문장. 그런 문장밖에 없으면 첫 문장."""
    sents = _SENT.split(" ".join(str(text or "").split()))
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
