"""Wishing Well — post-graduation government-contracts and tax ATTORNEY roles to aim for.

Not applications for now: real, current openings that show what's waiting after the December 2027 JD. Each role is
judged against Audriana as she will be at graduation (about 5.5 years of federal government contracting, February 2028 bar taken and results pending), with the gaps to close,
a salary argument and a remote/hybrid argument. Lives on its own sub-tab in Audriana's tab; no email, no sent log.

Runs at most once every `every_days` (default weekly). Never raises, so it can't affect either sweep.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from . import ai
from .checks import GENERIC_PATHS, _parse_date, link_ok

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "data" / "wish_archive.json"
READINESS = ("Reachable at graduation", "Reachable in 1–2 years", "Dream role (3+ years)")

SCHEMA = """Return ONLY a JSON array (no prose, no code fences). One element per role:
{"title": exact title, "employer": employer, "url": DIRECT posting URL on the employer's own site / applicant system,
 "practice": "govcon" | "tax",
 "location": "City, ST", "city": one of "Maryland" | "Washington, DC" | "Chicago" | "Boston" | "Philadelphia",
 "arrangement": "in person" | "hybrid" | "remote" | "not stated",
 "salary": pay exactly as posted, or "Not stated",
 "likely_start": realistic starting figure for someone at HER level as a yearly number (posted hiring range's lower end,
                 the firm's published first-year scale, or GS step 1 of the grade she'd enter at), or null,
 "deadline": "MM/DD/YYYY" or "", "posted": "MM/DD/YYYY" or "",
 "level": "entry" | "junior" | "mid" | "senior",
 "years_required": what the posting asks for (e.g. "0-2 years post-JD", "5+ years"),
 "bar_required": exactly what bar admission it requires and when,
 "required": required qualifications, short, "preferred": preferred qualifications, short,
 "duties": the real substantive work, 1-2 sentences,
 "match_at_grad": how she matches AS OF GRADUATION (be concrete; do not inflate years),
 "gaps": the specific gaps between her-at-graduation and this role,
 "readiness": "Reachable at graduation" | "Reachable in 1–2 years" | "Dream role (3+ years)",
 "steps_now": 2-3 concrete things she can do during her last year of school to get closer (courses, clinics,
              certifications, writing, networking with this office), as one string,
 "salary_ask": a defensible ask for HER as a number (yearly), "salary_range": the range to name, e.g. "$118,000–$128,000",
 "salary_argument": 2-3 sentences: why that ask is justified — anchor on the posted range / public pay scale / market
                    data, plus her finance degree, government-contracting and fiscal experience; say what NOT to over-claim,
 "salary_sources": [{"title": "...", "url": "official pay table, posting, or reputable salary survey"}],
 "work_mode_argument": 1-2 sentences: the case for remote or hybrid (or why in-person is the better bet here),
                       grounded in the posting's policy and her Baltimore base,
 "why_wish": one warm but honest sentence on why this role is worth wishing for}"""


def _profile_at_grad(m: dict) -> str:
    return m["profile"] + """
AS OF GRADUATION (early 2028) — use this, not today's profile:
- JD conferred December 2027 (University of Baltimore). She sits for the February 2028 bar exam and is awaiting
  results: never treat her as admitted. Roles that hire "bar results pending" or allow admission within a set period
  fit; roles requiring admission at start are a timing gap, not a disqualifier.
- About 5.5 years of FEDERAL government-contracting experience by then — use "about 5.5 years"; do not round up,
  inflate it, or add overlapping periods together. It spans proposal development, procurement compliance, contract
  drafting and bid-protest litigation support:
  * legal research on the FAR, GAO bid-protest decisions and relevant case law; analyzing agency evaluation and
    procurement decisions; identifying potential protest grounds; preparing evidentiary materials in connection with
    the NIH CIO-SP4 procurement;
  * supporting complex federal pursuits including the Army MAPS procurement: drafting teaming agreements and NDAs,
    contractor due diligence, evaluating solicitation requirements, and developing subcontractor-utilization
    strategies across multiple prime contractors.
  This is pre-admission experience: it counts toward "experience with government contracts" requirements, but not
  toward "years of post-JD / licensed attorney practice" unless a posting says pre-JD experience counts.
- About 2.5 years at the Maryland Office of the Public Defender by then (procurement analysis, fiscal and staffing
  work, legislative testimony, statutory and administrative research, audit rebuttal).
- Completed coursework by then should include her planned corporate tax, tax policy, tax research and writing,
  corporate reorganization and securities regulation courses."""


def _prompt(m: dict, practice: str, already: list[str]) -> str:
    w = m["wishing_well"]
    p = w["practices"][practice]
    today = dt.date.today().strftime("%B %d, %Y")
    return f"""Today is {today}. Find CURRENT openings for {p['label']} that this person can aim for after she
graduates. These are aspirational examples to keep her motivated — include roles a bit beyond her reach, but say so
honestly. Open each posting and confirm it is live.

CANDIDATE
{_profile_at_grad(m)}

ROLES
{p['find']}

PLACES (only these): {w['places']}

WHERE TO LOOK
{p['sources']}

RULES
- The url must be the employer's own posting for that specific role (no aggregators, no generic careers pages).
- Attorney roles only (JD required). Skip anything already listed: {json.dumps(already[:150])}
- Never invent pay, sources or programs. Salary arguments must rest on the posting, an official pay table, or a
  reputable published survey — cite it.
- Up to {w.get('per_practice', 8)} roles, spread across levels and places.

{SCHEMA}"""


def _blocked(cfg: dict) -> list[str]:
    return list(cfg.get("aggregator_domains", [])) + list((cfg.get("my_sweep") or {}).get("aggregator_domains", []))


def _clean(r: dict, practice: str, cfg: dict, today: dt.date) -> dict | None:
    url = str(r.get("url") or "")
    host = urlparse(url).netloc.lower()
    if not (r.get("title") and r.get("employer") and re.match(r"^https?://", url, re.I)):
        return None
    if any(host == d or host.endswith("." + d) for d in _blocked(cfg)) or GENERIC_PATHS.search(urlparse(url).path or "/"):
        return None
    d = _parse_date(str(r.get("deadline") or ""))
    if d and d < today:
        return None
    s = lambda k: str(r.get(k) or "").strip()
    srcs = []
    for x in r.get("salary_sources") or []:
        if isinstance(x, dict) and re.match(r"^https?://", str(x.get("url") or ""), re.I):
            srcs.append({"title": str(x.get("title") or urlparse(x["url"]).netloc)[:120], "url": x["url"]})
    readiness = s("readiness") if s("readiness") in READINESS else "Reachable in 1–2 years"
    return {
        "practice": practice, "title": s("title"), "employer": s("employer"), "url": url,
        "location": s("location"), "city": s("city") or "Other", "arrangement": s("arrangement") or "not stated",
        "salary": s("salary") or "Not stated",
        "likely_start": r.get("likely_start") if isinstance(r.get("likely_start"), (int, float)) else None,
        "deadline": s("deadline"), "deadline_iso": d.isoformat() if d else "", "posted": s("posted"),
        "level": s("level") or "—", "years_required": s("years_required"), "bar_required": s("bar_required"),
        "required": s("required"), "preferred": s("preferred"), "duties": s("duties"),
        "match_at_grad": s("match_at_grad"), "gaps": s("gaps"), "readiness": readiness, "steps_now": s("steps_now"),
        "salary_ask": r.get("salary_ask") if isinstance(r.get("salary_ask"), (int, float)) else None,
        "salary_range": s("salary_range"), "salary_argument": s("salary_argument"), "salary_sources": srcs[:3],
        "work_mode_argument": s("work_mode_argument"), "why_wish": s("why_wish"),
        "found": today.isoformat(),
    }


def load() -> dict:
    return json.loads(ARCHIVE.read_text()) if ARCHIVE.exists() else {"updated": "", "roles": []}


def due(arch: dict, today: dt.date, every_days: int) -> bool:
    return not arch.get("updated") or (today - dt.date.fromisoformat(arch["updated"])).days >= every_days


def refresh(cfg: dict, today: dt.date, save: bool) -> dict:
    """Search for new wish roles (if due) and keep earlier ones that are still open and recent."""
    m = cfg.get("my_sweep") or {}
    w = m.get("wishing_well") or {}
    arch = load()
    if not w.get("enabled") or not due(arch, today, int(w.get("every_days", 7))):
        return arch
    keep_days = int(w.get("keep_days", 60))
    kept = [r for r in arch["roles"]
            if (not r.get("deadline_iso") or r["deadline_iso"] >= today.isoformat())
            and (today - dt.date.fromisoformat(r["found"])).days <= keep_days]
    have = {r["url"].rstrip("/").lower() for r in kept} | {f"{r['title']}|{r['employer']}".lower() for r in kept}
    new = []
    for practice in w["practices"]:
        try:
            rows = ai._extract_json(ai._call(cfg, _prompt(m, practice, [f"{r['title']} — {r['employer']}" for r in kept]),
                                             web=True))
        except Exception as e:
            print(f"NOTE (wishing well): {practice} search failed: {e}")
            continue
        for r in rows:
            if not isinstance(r, dict):
                continue
            c = _clean(r, practice, cfg, today)
            if not c:
                continue
            k1, k2 = c["url"].rstrip("/").lower(), f"{c['title']}|{c['employer']}".lower()
            if k1 in have or k2 in have or not link_ok(c):
                continue
            have |= {k1, k2}
            new.append(c)
    print(f"Wishing Well: {len(new)} new, {len(kept)} kept")
    arch = {"updated": today.isoformat(), "roles": new + kept}
    if save:
        ARCHIVE.write_text(json.dumps(arch, indent=2, ensure_ascii=False) + "\n")
    return arch
