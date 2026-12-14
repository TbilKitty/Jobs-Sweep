"""Sort keys and display facts for the tracker's sub-tabs (Recommended / Highest Pay / Deadline Soonest / Newest).

Every card is rendered ONCE; these values go on it as data-* attributes and the page re-orders the same elements
for each view. Nothing here is stored — it is derived from the card, its lens research, or its posted text.

Pay rules
- Sort by the realistic STARTING figure: a published hiring/starting range beats the classification range; a range
  sorts by its LOWER end; a maximum is never used.
- Permanent jobs and internships / temporary placements are ranked in separate groups.
- Hourly pay is annualized only for full-time, year-round jobs, and the figure is labelled "est.".
- Student pay is shown as total stipend and hourly equivalent when hours and weeks are known.
- Unknown pay sorts after disclosed pay; qualifying unpaid law-firm pipelines go last.
"""
from __future__ import annotations

import datetime as dt
import re

MONEY = r"\$\s?([\d,]+(?:\.\d+)?)\s*([kK])?"
RANGE = re.compile(MONEY + r"(?:\s*(?:-|–|—|to)\s*" + MONEY + r")?")
UNITS = [("hour", r"/\s*h(?:ou)?r|per\s+hour|hourly|an hour|/hr\b"), ("week", r"/\s*w(?:ee)?k|per\s+week|weekly"),
         ("month", r"/\s*mo(?:nth)?|per\s+month|monthly"),
         ("total", r"stipend|total|lump"), ("year", r"/\s*y(?:ea)?r|per\s+year|annual|annually|a year|salary")]


def _num(s: str, k: str | None) -> float:
    v = float(s.replace(",", ""))
    return v * 1000 if k else v


def _unit(text: str, default: str = "year") -> str:
    t = text.lower()
    for u, pat in UNITS:
        if re.search(pat, t):
            return u
    return default


def parse_pay(text: str) -> dict | None:
    """Best realistic starting figure in a posted pay string, or None. Prefers a 'hiring/starting' range."""
    if not text or not re.search(r"\$\s?\d", text):
        return None
    segments = [x for x in re.split(r";|\n|\||·", text) if x.strip()]
    key = re.compile(r"hiring|starting|start(?:s)? at|entry|target|expected", re.I)
    starting = []
    for k, seg in enumerate(segments):
        if key.search(seg) and "$" in seg:
            starting.append(seg)
            # "Starting range: $30.91-$34.89/hour; $64,293-$72,571/year" — the annual half follows the keyword
            if k + 1 < len(segments) and "$" in segments[k + 1] and not key.search(segments[k + 1]):
                starting.append(segments[k + 1])
    pool = starting or [s for s in segments if "$" in s]
    # Prefer an annual figure among the chosen segments, else the first.
    best = None
    for seg in pool:
        m = RANGE.search(seg)
        if not m:
            continue
        lo = _num(m.group(1), m.group(2))
        hi = _num(m.group(3), m.group(4)) if m.group(3) else None
        unit = _unit(seg[m.start():] or seg, default=_unit(text))
        if hi is None and re.search(r"target|expected", seg, re.I):
            basis_word = "posted target salary"
        else:
            basis_word = None
        cand = {"low": lo, "high": hi, "unit": unit, "_target": basis_word,
                "basis": ("posted starting/hiring range" if starting else ("range minimum" if hi else "stated pay"))}
        if cand.pop("_target"):
            cand["basis"] = "posted target salary"
            return cand
        if best is None or (cand["unit"] == "year" and best["unit"] != "year"):
            best = cand
    return best


def money(v: float, unit: str = "year") -> str:
    if v is None:
        return ""
    s = f"${v:,.2f}" if (unit == "hour" or v < 100) else f"${v:,.0f}"
    return s + {"hour": "/hr", "week": "/wk", "month": "/mo", "total": " total", "year": "/yr"}.get(unit, "")


def _hours_weeks(text: str) -> tuple[float | None, float | None]:
    t = (text or "").lower()
    h = re.search(r"(\d{1,2}(?:\.\d)?)\s*(?:-|–|to)?\s*(?:\d{1,2}\s*)?(?:hrs?|hours)\s*(?:/|per|a|each)?\s*(?:wk|week)", t)
    w = re.search(r"(\d{1,2})\s*(?:-|–)?\s*weeks?", t)
    return (float(h.group(1)) if h else None, float(w.group(1)) if w else None)


REGIONS = [("Baltimore area", r"baltimore|towson|columbia|ellicott|catonsville|owings mills|glen burnie|linthicum|"
                              r"hunt valley|fort meade|odenton|bel air|aberdeen|howard county|anne arundel"),
           ("Annapolis", r"annapolis"),
           ("Remote", r"remote|telework"),
           ("Washington, DC", r"washington|\bd\.?c\.?\b"),
           ("Northern Virginia", r"arlington|alexandria|fairfax|reston|mclean|tysons|falls church|vienna|herndon|"
                                 r"chantilly|springfield|quantico|dulles|leesburg|ashburn|manassas|woodbridge|virginia"),
           ("Other Maryland", r"maryland|\bmd\b|rockville|bethesda|silver spring|frederick|gaithersburg|laurel|"
                              r"greenbelt|largo|upper marlboro|salisbury|hyattsville|college park")]


def region(location: str) -> str:
    t = (location or "").lower()
    for name, pat in REGIONS:
        if re.search(pat, t):
            return name
    return "Other"


def _arrangement(*texts: str) -> str:
    t = " ".join(x or "" for x in texts).lower()
    if "remote" in t or "telework" in t:
        return "hybrid" if "hybrid" in t else "remote"
    if "hybrid" in t:
        return "hybrid"
    if "in person" in t or "in-person" in t or "on-site" in t or "onsite" in t:
        return "in person"
    return "not stated"


def _deadline_kind(deadline_iso: str, *texts: str) -> tuple[str, bool]:
    t = " ".join(x or "" for x in texts).lower()
    immediate = bool(re.search(r"immediate|as (?:they are )?received|reviewed on a rolling|continuous(?:ly)? review", t))
    if deadline_iso:
        return "date", immediate
    if "until filled" in t:
        return ("ouf_immediate" if immediate else "ouf"), immediate
    if "rolling" in t:
        return "rolling", immediate
    return "none", immediate


def _time(text: str) -> str:
    m = re.search(r"\b(\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?))\s*(eastern|et|est|edt|pacific|pt|central|ct)?",
                  text or "", re.I)
    return (m.group(1) + (" " + m.group(2).upper().replace("EASTERN", "ET") if m.group(2) else "")).strip() if m else ""


def derive(card: dict, who: str, found: str) -> dict:
    """Everything the sub-tabs need for one card. `who` is 'david' or 'audriana'."""
    lens = card.get("lens") or {}
    facts = lens.get("facts") or {}
    student = card.get("student") or {}
    kind = card.get("kind") or "job"
    posted = (student.get("pay") if student.get("pay") and kind == "student" else None) or card.get("salary") or \
        facts.get("pay_posted") or ""

    employment = (card.get("employment") or facts.get("employment") or
                  ("internship" if kind == "student" else "permanent")).lower()
    temporary = kind == "student" or employment in ("temporary", "term", "internship")
    full_time = card.get("full_time") if card.get("full_time") is not None else facts.get("full_time")
    if full_time is None and re.search(r"part[- ]time", posted, re.I):
        full_time = False
    if full_time is None and re.search(r"full[- ]time", " ".join([posted, card.get("title", "")]), re.I):
        full_time = True
    benefits = card.get("benefits") or facts.get("benefits") or ("Not stated")
    pipeline = card.get("unpaid_pipeline") if card.get("unpaid_pipeline") else None

    # realistic starting figure: posting-derived values first, then parse the posted text
    likely, unit, basis = None, None, ""
    for src in (card, facts):
        if isinstance(src.get("likely_start"), (int, float)) and src.get("likely_start") > 0:
            likely, unit, basis = float(src["likely_start"]), (src.get("pay_unit") or "year"), src.get("pay_basis") or ""
            break
    parsed = parse_pay(posted)
    if likely is None and parsed:
        likely, unit, basis = parsed["low"], parsed["unit"], parsed["basis"]
    elif parsed and parsed["unit"] == "year" and parsed["basis"] in ("posted starting/hiring range", "posted target salary"):
        likely, unit, basis = parsed["low"], "year", parsed["basis"]   # a published annual hiring/target figure wins

    out = {"pay_posted": posted or "Not stated", "employment": employment, "benefits": benefits,
           "temporary": temporary, "pipeline": bool(pipeline), "paid": "unpaid" if pipeline else "unknown",
           "pay_sort": 0.0, "pay_cat": "unknown", "pay_label": "Compensation unknown", "pay_note": "",
           "hourly_equiv": None, "total": None}
    if pipeline:
        out.update(pay_cat="pipeline", pay_label="Unpaid", paid="unpaid",
                   pay_note=f"If converted: {pipeline.get('converted_pay') or 'not stated'}")
    elif likely:
        out["paid"] = "paid"
        hours, weeks = _hours_weeks(" ".join([student.get("dates_hours", ""), posted]))
        if not temporary:
            if unit == "year":
                annual, label = likely, money(likely, "year")
            elif unit == "hour" and full_time:
                annual, label = likely * 2080, f"{money(likely * 2080, 'year')} est. ({money(likely, 'hour')} × 2,080)"
            elif unit == "month" and full_time:
                annual, label = likely * 12, f"{money(likely * 12, 'year')} est. ({money(likely, 'month')} × 12)"
            else:   # hourly/monthly pay without confirmed full-time, year-round status: not annualized
                annual, label = None, money(likely, unit) + (" (full-time status not confirmed — not annualized)"
                                                             if unit in ("hour", "month") else "")
            if annual:
                out.update(pay_cat="perm", pay_sort=annual, pay_label=label)
            else:
                out.update(pay_cat="perm_other", pay_sort=likely, pay_label=label)
        else:
            hourly = likely if unit == "hour" else (likely / hours if unit == "week" and hours else
                     (likely / (hours * weeks) if unit == "total" and hours and weeks else None))
            total = likely if unit == "total" else (likely * hours * weeks if unit == "hour" and hours and weeks else
                    (likely * weeks if unit == "week" and weeks else None))
            out.update(pay_cat="temp", hourly_equiv=hourly, total=total,
                       pay_sort=hourly if hourly else 0.0,
                       pay_label=(f"{money(hourly, 'hour')}" + (" (hourly equivalent)" if unit != "hour" else ""))
                       if hourly else money(likely, unit),
                       pay_note=" · ".join(x for x in [f"Total {money(total, 'year')[:-3]}" if total else "",
                                                        f"{hours:g} hrs/wk" if hours else "",
                                                        f"{weeks:g} weeks" if weeks else ""] if x))
            if not hourly:
                out["pay_cat"] = "temp_total"     # disclosed but not comparable per hour: after hourly ones
                out["pay_sort"] = likely
        out["pay_basis"] = basis or "posted pay"
    elif re.search(r"\bpaid\b", posted, re.I) and not re.search(r"unpaid", posted, re.I):
        out.update(paid="paid", pay_label="Paid — amount not stated")

    # deadline
    dl_iso = (card.get("deadline") or "") if who == "david" else (card.get("deadline_iso") or "")
    status_text = " ".join(x for x in [card.get("deadline_text", ""), card.get("status", ""),
                                        card.get("deadline_time", ""), facts.get("deadline_time", "")] if x)
    kind_dl, immediate = _deadline_kind(dl_iso, status_text)
    if card.get("immediate_review") or facts.get("immediate_review"):
        immediate = True
        if kind_dl == "ouf":
            kind_dl = "ouf_immediate"
    dl_time = card.get("deadline_time") or facts.get("deadline_time") or _time(status_text)

    elig = (card.get("eligible") or lens.get("eligible") or "").lower()
    if not elig:
        e = (card.get("eligibility_now") or "").lower()
        elig = "yes" if re.match(r"(yes|eligible)", e) else ("no" if re.match(r"(no|not eligible|ineligible)", e)
                                                           else "uncertain")
    key = re.sub(r"[^a-z0-9]+", " ", f"{card.get('title', '')} {card.get('location', '')}".lower()).strip()
    return out | {
        "key": key,
        "deadline_iso": dl_iso, "deadline_kind": kind_dl, "deadline_time": dl_time,
        "deadline_text": card.get("deadline") if who == "audriana" else (dl_iso and card.get("status", "")),
        "materials": card.get("materials") or facts.get("materials") or "",
        "uncertainties": card.get("eligibility_uncertainties") or lens.get("eligibility_uncertainties") or "",
        "completable": card.get("completable") or lens.get("completable") or "",
        "found": card.get("found") or found or "",
        "arrangement": (card.get("arrangement") if card.get("arrangement") not in (None, "", "not stated") else
                        facts.get("arrangement")) or _arrangement(card.get("location", "")) or "not stated",
        "region": region(card.get("location", "")),
        "eligible": elig if elig in ("yes", "no", "uncertain") else "uncertain",
    }
