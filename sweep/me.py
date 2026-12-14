"""Audriana's Opportunities: four co-equal career tracks, each with jobs and student opportunities.

Runs after David's sweep in the same workflow but is entirely separate from it: its own searches, log
(data/my_sent.json), archive (data/my_archive.json → the "Audriana's Opportunities" tab) and email to
Audriana only. Nothing here is combined, deduplicated, ranked or compared against David's results, and a
failure here never stops or changes David's email.

Pipeline: one web search per track → hard rules in code → repeat check → a verdict pass (Apply / Track / Skip,
plus dropping excluded roles) → live link check → archive + email.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import ai
from .checks import GENERIC_PATHS, SentLog, _parse_date, link_ok

ROOT = Path(__file__).resolve().parent.parent
SENT = ROOT / "data" / "my_sent.json"
ARCHIVE = ROOT / "data" / "my_archive.json"
VERDICTS = ("apply", "track", "skip")

ITEM_SCHEMA = """Return ONLY a JSON array (no prose, no code fences). One element per opportunity:
{"kind": "job" or "student",
 "title": exact title as posted, "employer": employer name,
 "url": DIRECT application / posting URL on the employer's own site or applicant system (never an aggregator,
        never a generic careers page),
 "location": "City, ST" or "Remote (MD residence OK)" etc.,
 "arrangement": "in person" | "hybrid" | "remote" | "not stated",
 "salary": pay exactly as listed (full posted range), or "Not stated",
 "salary_max": top of range as a yearly number, or null,
 "paid": "paid" | "unpaid" | "unknown"   (volunteer, academic-credit-only, or "outside funding possible" = "unpaid"),
 "employment": "permanent" | "temporary" | "internship" | "fellowship",
 "full_time": true/false/null,
 "benefits": "Yes" | "No" | "Not stated",
 "likely_start": the realistic STARTING figure as a number — the published hiring/starting range's lower end, or the
                 stated pay; never the classification maximum; null if unknown,
 "pay_unit": "year" | "hour" | "week" | "month" | "total" (total = whole-program stipend),
 "pay_basis": a few words on where likely_start came from, e.g. "posted hiring range minimum",
 "deadline_time": the deadline time and timezone exactly as published (e.g. "11:59 PM ET"), or "",
 "immediate_review": true if the posting says applications are reviewed immediately / on a rolling basis as received,
 "materials": required application materials (résumé, cover letter, writing sample, transcript, references, ...),
 "eligibility_uncertainties": what must be resolved before applying ("None" if nothing),
 "completable": can she realistically finish the application before the deadline — "Yes", "Tight" or "Unlikely" + why,
 "eligible": "yes" | "no" | "uncertain",
 "unpaid_pipeline": null unless this is a qualifying UNPAID LAW-FIRM placement; then
   {"evidence": evidence supporting the hiring pathway, "anticipated_position": the paid role it could lead to,
    "offer_likelihood": "customary" | "possible" | "speculative", "practice_relevance": ..., "converted_pay": compensation
    expected if converted, "requirements": graduation / bar / GPA / class-rank requirements,
    "cost": financial and scheduling cost of participating, "conversion": "Strong" | "Plausible" | "Weak" | "Unknown"},
 "deadline": application deadline MM/DD/YYYY, or "" if none,
 "deadline_text": "" or e.g. "Rolling", "Open until filled", "Priority review 01/15/2027",
 "posted": posted date MM/DD/YYYY or "",
 "law_firm": true/false,
 "duties": the actual substantive duties, 1-2 sentences, from the posting,
 "required": required qualifications, short,
 "preferred": preferred qualifications, short ("" if none),
 "eligibility_now": can she apply now? say exactly why (class year, graduation window, citizenship, GPA cutoff
                    — mention her GPA only if the posting states a GPA requirement),
 "resume_match": concrete match to her actual experience (no inflated years, no GIS),
 "gaps_risks": material gaps or risks,
 "pre_jd_counts": whether requested experience may include pre-JD work ("Yes", "No", "Unclear", plus a few words),
 "credentials": whether a JD, bar admission, clearance or contracting/award authority is required (be specific),
 "career_value": why it advances — or risks diverting from — a tax / government-contracts / policy / legislative
                 career; for DC/NoVA/Boston/Chicago, say why the commute or temporary move is justified,
 "student": null for jobs; for student opportunities an object:
   {"pay": pay or stipend, "schedule": "full-time" or "part-time", "dates_hours": dates and weekly hours,
    "credit": academic credit available/required/not offered, "class_year": exact class-year or graduation-window
    eligibility, "restrictions": citizenship / clearance / GPA restrictions ("None stated" if none),
    "coexist": can it coexist with full-time State employment and a full course load — yes/no/maybe and why,
    "leave_housing": would leave or temporary housing probably be required,
    "summer_2027": true/false}}"""


def _track_prompt(m: dict, key: str, already: list[str]) -> str:
    t = m["tracks"][key]
    today = dt.date.today().strftime("%B %d, %Y")
    return f"""Today is {today}. Search the web for CURRENTLY OPEN opportunities in ONE career track for this candidate.
Use current official employer sources, open each posting, and confirm it is still accepting applications.

CANDIDATE
{m['profile']}

TRACK: {t['label']}
Find: {t['find']}
Favor: {t['favor']}

FIND BOTH
1. Jobs she could hold now or on graduating in December 2027.
2. Student opportunities: {m['student_search']}

LOCATION
{m['location_rule']}

PAY
Prefer pay above ${m['current_salary']:,}/yr, but do not exclude an unusually strong career-building opportunity
solely because pay is lower or undisclosed.

WHERE TO LOOK
{m['sources']}
Law firms to check directly:
{chr(10).join('- ' + f for f in m.get('target_firms', []))}

UNPAID OPPORTUNITIES
{m['unpaid_rule']}

EXCLUDE ENTIRELY
{m['exclude']}
Also skip anything already reported: {json.dumps(already[:200])}

RULES
- Open now: deadline today or later, or rolling / open-until-filled AND posted within {m['max_posting_age_days']} days.
- Never invent a field. If something isn't stated, say "Not stated". If you can't confirm it's open, leave it out.
- Quality over quantity: up to 8 jobs and up to 6 student opportunities. Return [] rather than pad with weak roles.

{ITEM_SCHEMA}"""


def _verdict_prompt(m: dict, items: list[dict]) -> str:
    slim = [{k: it.get(k) for k in ("title", "employer", "track_label", "kind", "location", "arrangement", "salary",
                                    "paid", "deadline", "duties", "required", "eligibility_now", "gaps_risks",
                                    "credentials", "career_value", "student", "unpaid_pipeline")} | {"i": i}
            for i, it in enumerate(items)]
    return f"""You are reviewing opportunities for this candidate. Be honest and strict.

CANDIDATE
{m['profile']}

LOCATION
{m['location_rule']}

EXCLUDE ENTIRELY (drop these — do not return them)
{m['exclude']}
{m['unpaid_rule']}
An unpaid law-firm pipeline may be "apply" ONLY if its conversion assessment is Strong or Plausible.

OPPORTUNITIES
{json.dumps(slim, ensure_ascii=False)}

For each opportunity you keep, choose:
- "apply": strong fit she is eligible for now, worth applying to this cycle.
- "track": promising but not yet — eligibility window, deadline later, or worth watching.
- "skip": real and open, but a poor trade-off (commute, diversion from her tracks, GPA cutoff, credentials).
Return ONLY a JSON array: {{"i": <index>, "verdict": "apply"|"track"|"skip", "reason": "<= 20 words"}}"""


UNPAID_WORDS = re.compile(r"\b(unpaid|volunteer|uncompensated|no compensation|without compensation|academic credit only|"
                          r"for academic credit|credit only|outside funding)\b", re.I)
PIPELINE_OK = ("Strong", "Plausible")


def is_unpaid(j: dict) -> bool:
    if str(j.get("paid") or "").lower() == "unpaid":
        return True
    s = j.get("student") if isinstance(j.get("student"), dict) else {}
    text = " ".join(str(x or "") for x in (j.get("salary"), (s or {}).get("pay"), j.get("title")))
    return bool(UNPAID_WORDS.search(text)) and not re.search(r"\$\s?\d", str(j.get("salary") or ""))


def pipeline_ok(j: dict) -> bool:
    """An unpaid placement survives only as a law-firm pipeline with Strong or Plausible conversion evidence."""
    p = j.get("unpaid_pipeline") if isinstance(j.get("unpaid_pipeline"), dict) else None
    return bool(j.get("law_firm")) and bool(p) and str(p.get("conversion", "")).capitalize() in PIPELINE_OK \
        and bool(str(p.get("evidence") or "").strip())


def rule_problems(j: dict, cfg: dict, today: dt.date) -> list[str]:
    m = cfg["my_sweep"]
    p = [f"missing {f}" for f in ("title", "employer", "url") if not str(j.get(f) or "").strip()]
    url = str(j.get("url") or "")
    if not re.match(r"^https?://", url, re.I):
        p.append("bad link")
    host = urlparse(url).netloc.lower()
    blocked = list(cfg.get("aggregator_domains", [])) + list(m.get("aggregator_domains", []))
    if any(host == d or host.endswith("." + d) for d in blocked):
        p.append("aggregator link")
    if GENERIC_PATHS.search(urlparse(url).path or "/"):
        p.append("generic careers page")
    if is_unpaid(j) and not pipeline_ok(j):
        p.append("unpaid (not a qualifying law-firm pipeline)")
    deadline = _parse_date(j.get("deadline") or "")
    if deadline:
        if deadline < today:
            p.append("closed")
    else:
        posted = _parse_date(j.get("posted") or "")
        if posted and (today - posted).days > m["max_posting_age_days"]:
            p.append("stale")
    return p


def _clean(j: dict, key: str, label: str) -> dict:
    s = j.get("student") if isinstance(j.get("student"), dict) else None
    out = {k: (str(j.get(k)).strip() if j.get(k) is not None else "") for k in (
        "title", "employer", "url", "location", "arrangement", "salary", "deadline", "deadline_text", "posted",
        "duties", "required", "preferred", "eligibility_now", "resume_match", "gaps_risks", "pre_jd_counts",
        "credentials", "career_value", "paid", "employment", "benefits", "pay_unit", "pay_basis", "deadline_time",
        "materials", "eligibility_uncertainties", "completable", "eligible")}
    student = None
    if s:
        student = {k: str(s.get(k) or "").strip() for k in (
            "pay", "schedule", "dates_hours", "credit", "class_year", "restrictions", "coexist", "leave_housing")}
        student["summer_2027"] = bool(s.get("summer_2027")) or \
            "summer 2027" in (student["dates_hours"] + " " + out["title"]).lower()
    out.update({
        "track": key, "track_label": label,
        "kind": "student" if (j.get("kind") == "student" or student) else "job",
        "law_firm": bool(j.get("law_firm")),
        "student": student,
        "full_time": j.get("full_time") if isinstance(j.get("full_time"), bool) else None,
        "immediate_review": bool(j.get("immediate_review")),
        "likely_start": j.get("likely_start") if isinstance(j.get("likely_start"), (int, float)) else None,
        "unpaid_pipeline": None,
        "found": dt.date.today().isoformat(),
    })
    pp = j.get("unpaid_pipeline")
    if isinstance(pp, dict) and is_unpaid(j):
        out["unpaid_pipeline"] = {k: str(pp.get(k) or "").strip() for k in (
            "evidence", "anticipated_position", "offer_likelihood", "practice_relevance", "converted_pay",
            "requirements", "cost", "conversion")}
        out["unpaid_pipeline"]["conversion"] = out["unpaid_pipeline"]["conversion"].capitalize() or "Unknown"
        out["paid"] = "unpaid"
    d = _parse_date(out["deadline"])
    out["deadline_iso"] = d.isoformat() if d else ""
    out["salary"] = out["salary"] or "Not stated"
    return out


def days_left(item: dict, today: dt.date) -> int | None:
    return (dt.date.fromisoformat(item["deadline_iso"]) - today).days if item.get("deadline_iso") else None


def _order(items: list[dict]) -> list[dict]:
    rank = {v: i for i, v in enumerate(VERDICTS)}
    return sorted(items, key=lambda x: (rank.get(x.get("verdict"), 3), x.get("deadline_iso") or "9999"))


def search(cfg: dict, today: dt.date, log: SentLog) -> tuple[list[dict], list[str]]:
    m = cfg["my_sweep"]
    notes, found, seen = [], [], set()
    for key, t in m["tracks"].items():
        try:
            raw = ai._extract_json(ai._call(cfg, _track_prompt(m, key, log.labels()), web=True))
        except Exception as e:
            notes.append(f"{t['label']} search failed: {e}")
            continue
        print(f"Audriana / {t['label']}: {len(raw)} candidates")
        for j in raw:
            if not isinstance(j, dict):
                continue
            probs = rule_problems(j, cfg, today)
            url_key = str(j.get("url") or "").rstrip("/").lower()
            if probs or url_key in seen or log.is_repeat({"url": str(j.get("url") or ""),
                                                          "title": str(j.get("title") or ""),
                                                          "employer": str(j.get("employer") or "")}):
                print(f"drop: {j.get('title')} — {j.get('employer')}: {probs or 'repeat/duplicate'}")
                continue
            seen.add(url_key)
            found.append(_clean(j, key, t["label"]))
    return found, notes


def judge(cfg: dict, items: list[dict]) -> list[dict]:
    if not items:
        return []
    verdicts = ai._extract_json(ai._call(cfg, _verdict_prompt(cfg["my_sweep"], items), web=False))
    kept = []
    for v in verdicts:
        try:
            it = dict(items[int(v["i"])])
        except (KeyError, IndexError, ValueError, TypeError):
            continue
        it["verdict"] = v.get("verdict") if v.get("verdict") in VERDICTS else "track"
        if it["verdict"] == "apply" and is_unpaid(it) and not pipeline_ok(it):
            it["verdict"] = "track"
        it["reason"] = str(v.get("reason") or "").strip()
        kept.append(it)
    return kept


# ── archive (the tab) ────────────────────────────────────────
def load_archive() -> dict:
    a = json.loads(ARCHIVE.read_text()) if ARCHIVE.exists() else {"runs": []}
    return apply_unpaid_rule(a)


def apply_unpaid_rule(archive: dict) -> dict:
    """Unpaid items that aren't qualifying law-firm pipelines are kept in the data (history) but marked excluded,
    so they never appear in active views or get a lens."""
    for r in archive.get("runs", []):
        for i in r["items"]:
            if is_unpaid(i) and not pipeline_ok(i):
                i["excluded"] = "unpaid"
            elif i.get("excluded") == "unpaid":
                i.pop("excluded")
    return archive


def known(archive: dict) -> list[dict]:
    return [i for r in archive["runs"] for i in r["items"]]


def add_run(archive: dict, items: list[dict], day: dt.date, save: bool) -> None:
    rid = f"aud-{day.isoformat()}"
    run_ = next((r for r in archive["runs"] if r["id"] == rid), None)
    if run_ is None:
        run_ = {"id": rid, "date": day.isoformat(), "items": []}
        archive["runs"].append(run_)
    have = {i["url"] for i in run_["items"]}
    run_["items"] = _order(run_["items"] + [i for i in items if i["url"] not in have])
    if save:
        ARCHIVE.write_text(json.dumps(archive, indent=2, ensure_ascii=False) + "\n")


# ── email ────────────────────────────────────────────────────
def render_email(cfg: dict, items: list[dict], now: dt.datetime, tab_link: str) -> tuple[str, str, str]:
    m = cfg["my_sweep"]
    today = now.date()
    warn = m.get("deadline_warning_days", 14)
    items = [dict(i) for i in items]
    for it in items:
        it["days_left"] = days_left(it, today)
        it["soon"] = it["days_left"] is not None and it["days_left"] <= warn
    tracks = []
    for key, t in m["tracks"].items():
        mine = [i for i in items if i["track"] == key]
        tracks.append({"label": t["label"], "jobs": _order([i for i in mine if i["kind"] == "job"]),
                       "students": _order([i for i in mine if i["kind"] == "student"]),
                       "strong": sum(i["verdict"] != "skip" for i in mine)})
    lists = {v: [i for i in items if i["verdict"] == v] for v in VERDICTS}
    soon = sorted([i for i in items if i["soon"] and i["verdict"] != "skip"], key=lambda i: i["days_left"])
    date_long = now.strftime("%A, %B %-d, %Y")
    env = Environment(loader=FileSystemLoader(ROOT / "sweep" / "templates"), autoescape=select_autoescape(["html"]))
    html = env.get_template("my_email.html").render(
        title=m["tab_title"], date_long=date_long, tracks=tracks, lists=lists, soon=soon, warn=warn,
        tab_link=tab_link, total=len(items))

    t = [f"{m['tab_title']} — {date_long}", ""]
    if tab_link:
        t += [f"Open the tab: {tab_link}", ""]
    if soon:
        t += [f"DEADLINES WITHIN {warn} DAYS"]
        t += [f"  ! {i['days_left']} days — {i['title']} — {i['employer']} ({i['track_label']})" for i in soon]
        t.append("")
    for tr in tracks:
        t.append(tr["label"].upper())
        if not tr["strong"]:
            t.append("  No strong new matches this run.")
        for group, name in ((tr["jobs"], "Jobs"), (tr["students"], "Student opportunities")):
            if not group:
                continue
            t.append(f"  {name}")
            for i in group:
                dl = i["deadline"] or i["deadline_text"] or "No deadline stated"
                t += [f"  [{i['verdict'].upper()}] {i['title']} — {i['employer']}",
                      f"    {i['location']} · {i['arrangement']} · {i['salary']} · Deadline: {dl}",
                      f"    Why: {i['reason']}", f"    Match: {i['resume_match']}", f"    Risks: {i['gaps_risks']}",
                      f"    Apply: {i['url']}"]
        t.append("")
    for v in VERDICTS:
        t.append(f"{v.upper()}: " + ("; ".join(f"{i['title']} — {i['employer']}" for i in lists[v]) or "none"))
    subject = (f"{m['tab_title']} — {now.strftime('%a %b %-d')} — {len(lists['apply'])} Apply · "
               f"{len(lists['track'])} Track")
    if soon:
        subject += f" · {len(soon)} deadline{'s' if len(soon) != 1 else ''} soon"
    return subject, html, "\n".join(t)


def run(cfg: dict, now: dt.datetime, dry_run: bool, send) -> tuple[list[dict], dict, list[str]]:
    """Returns (items, archive, notes). Saves the archive/log and sends Audriana's email unless dry_run.
    If every track search fails, nothing is sent or saved and the notes say so."""
    m = cfg["my_sweep"]
    today = now.date()
    archive = load_archive()
    log = SentLog(SENT, known(archive))
    found, notes = search(cfg, today, log)
    if len(notes) == len(m["tracks"]):
        # Every track search failed (e.g. the AI model is unavailable): send nothing rather than an empty report.
        notes.append("All of Audriana's searches failed; no email sent and nothing logged this run.")
        return [], archive, notes
    try:
        judged = judge(cfg, found)
    except Exception as e:
        notes.append(f"Verdict pass failed, marking all as Track: {e}")
        judged = [dict(i, verdict="track", reason="Not reviewed this run.") for i in found]
    items = _order([i for i in judged if link_ok(i)])
    print(f"Audriana: {len(items)} kept — " + ", ".join(f"{v} {sum(i['verdict'] == v for i in items)}" for v in VERDICTS))
    if items:
        add_run(archive, items, today, save=not dry_run)
    tracker = (cfg.get("tracker_url") or "").rstrip("/")
    subject, html, text = render_email(cfg, items, now, f"{tracker}/#opportunities" if tracker else "")
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    (out / "my_email.html").write_text(html)
    (out / "my_email.txt").write_text(subject + "\n\n" + text)
    if dry_run:
        return items, archive, notes
    log.add([dict(i, closes=i["deadline"]) for i in items], today.isoformat())
    if m.get("email", True):
        try:
            send(subject, html, text, [m["email_to"]])
        except Exception as e:
            notes.append(f"Audriana's email failed: {e}")
    return items, archive, notes
