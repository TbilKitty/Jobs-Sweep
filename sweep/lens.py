"""Mission & Cover-Letter Lens — added to every open job card in both tabs.

Two stages, so the employer picture stays consistent while the advice stays personal:

1. RESEARCH (web search, shared by both candidates). For each job: the employer's official mission and operating
   ethos, what the specific office / division / practice group / program does, concrete initiatives worth citing,
   and the official sources. Cached by posting URL, and the mission/ethos are also cached by employer, so an
   employer reads the same in David's tab and Audriana's tab.

2. GUIDANCE (no web, one candidate at a time). Alignment, thesis, three points, the employer detail to use, the
   honest concern, what to avoid, and a confidence label. Each call sees ONLY that candidate's profile, so one
   person's guidance can never be reused for the other — even for the same job.

Runs after both emails have gone out. Any failure leaves the card without a lens; it never affects an email.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from . import ai

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "lens_research.json"
CONFIDENCE = ("officially stated", "reasonably inferred", "uncertain")

RULES = """WHAT COUNTS AS ETHOS
- Use the employer's actual work: governing statute or mandate, strategic plan, annual report, published priorities,
  enforcement record, programs, publications, practice descriptions, budget testimony.
- Generic diversity statements, employee benefits, "commitment to excellence", "people first" and similar boilerplate
  are NOT a meaningful ethical profile. Leave them out unless the employer's real work, mandate, strategic plan or
  documented priorities back them up — and then cite that evidence, not the slogan.
- Prefer official sources (the employer's own site, .gov, statute, official reports). Never cite job boards or
  aggregators as a mission source."""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _employer_key(name: str) -> str:
    # "Maryland Office of the Attorney General — Consumer Protection" → the organisation before any office suffix
    return _norm(re.split(r"\s+[—–-]\s+|,\s+", name or "", maxsplit=1)[0])


def _load_cache() -> dict:
    if CACHE.exists():
        c = json.loads(CACHE.read_text())
        c.setdefault("jobs", {})
        c.setdefault("employers", {})
        return c
    return {"jobs": {}, "employers": {}}


def _save_cache(cache: dict) -> None:
    CACHE.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\n")


def _links(raw, blocked: list[str]) -> list[dict]:
    out = []
    for s in raw or []:
        if isinstance(s, str):
            s = {"title": "", "url": s}
        if not isinstance(s, dict):
            continue
        url = str(s.get("url") or "").strip()
        if not re.match(r"^https?://", url, re.I):
            continue
        host = urlparse(url).netloc.lower()
        if any(host == d or host.endswith("." + d) for d in blocked):
            continue
        out.append({"title": str(s.get("title") or host).strip()[:120], "url": url})
    seen, uniq = set(), []
    for s in out:
        if s["url"] not in seen:
            seen.add(s["url"])
            uniq.append(s)
    return uniq[:5]


def _conf(v: str) -> str:
    v = str(v or "").strip().lower()
    return v if v in CONFIDENCE else "uncertain"


def _facts(f) -> dict:
    f = f if isinstance(f, dict) else {}
    out = {k: str(f.get(k) or "").strip() for k in (
        "pay_posted", "pay_unit", "pay_basis", "employment", "benefits", "arrangement", "deadline_time", "materials")}
    out["likely_start"] = f.get("likely_start") if isinstance(f.get("likely_start"), (int, float)) else None
    out["full_time"] = f.get("full_time") if isinstance(f.get("full_time"), bool) else None
    out["immediate_review"] = bool(f.get("immediate_review"))
    return out


# ── stage 1: shared research ─────────────────────────────────
def _research_prompt(jobs: list[dict], known: dict) -> str:
    listing = []
    for i, j in enumerate(jobs):
        e = known.get(_employer_key(j["employer"]))
        listing.append({"i": i, "title": j["title"], "employer": j["employer"], "posting_url": j["url"],
                        "duties": j.get("duties") or j.get("summary") or "",
                        "known_employer_profile": ({"mission": e["mission"], "ethos": e["ethos"]} if e else None)})
    today = dt.date.today().strftime("%B %d, %Y")
    return f"""Today is {today}. For each job below, research the EMPLOYER and the specific OFFICE using official sources.
Open the posting and the employer's own pages (about / mission / strategic plan / annual report / the office's or
practice group's page / statute or mandate).

{RULES}

If "known_employer_profile" is given, reuse that mission and ethos exactly (it keeps the employer consistent across
candidates) and spend your effort on the office-specific role and concrete details.

JOBS
{json.dumps(listing, ensure_ascii=False)}

Return ONLY a JSON array, one element per job:
{{"i": <index>,
 "mission": "1-2 sentences: the employer's official mission, in your own words",
 "ethos": "1-2 sentences: demonstrated priorities, institutional approach and material values, grounded in its actual work",
 "office_role": "1-2 sentences: how this division / practice group / committee / program serves the broader mission",
 "details": [{{"text": "one concrete initiative, responsibility, publication, mandate or priority", "url": "official source"}}],  (1-3 items)
 "sources": [{{"title": "...", "url": "official page supporting the mission and priorities"}}],  (1-4 items)
 "confidence": "officially stated" | "reasonably inferred" | "uncertain",
 "facts": {{  (from the POSTING itself)
   "pay_posted": pay exactly as posted, "likely_start": realistic starting figure as a number (the published hiring /
   starting range's lower end, or stated pay — never the classification maximum), or null,
   "pay_unit": "year" | "hour" | "week" | "month" | "total", "pay_basis": a few words on where likely_start came from,
   "employment": "permanent" | "temporary" | "term" | "internship" | "fellowship", "full_time": true/false/null,
   "benefits": "Yes" | "No" | "Not stated",
   "arrangement": "in person" | "hybrid" | "remote" | "not stated",
   "deadline_time": deadline time and timezone exactly as published, or "",
   "immediate_review": true if applications are reviewed immediately / as received,
   "materials": required application materials}}}}
Use "officially stated" only when the mission and priorities come straight from the employer's own materials.
Never invent a URL or a program. If you cannot find official material, say so and use "uncertain"."""


def research(cfg: dict, jobs: list[dict], cache: dict, notes: list[str]) -> None:
    lc = cfg.get("lens") or {}
    blocked = list(cfg.get("aggregator_domains", [])) + list((cfg.get("my_sweep") or {}).get("aggregator_domains", []))
    todo = [j for j in jobs if j["url"] not in cache["jobs"]]
    size = int(lc.get("research_batch", 4))
    for k in range(0, len(todo), size):
        batch = todo[k:k + size]
        try:
            rows = ai._extract_json(ai._call(cfg, _research_prompt(batch, cache["employers"]), web=True))
        except Exception as e:
            notes.append(f"Lens research failed for {len(batch)} jobs: {e}")
            continue
        for r in rows:
            try:
                j = batch[int(r["i"])]
            except (KeyError, IndexError, ValueError, TypeError):
                continue
            ek = _employer_key(j["employer"])
            emp = cache["employers"].get(ek)
            sources = _links(r.get("sources"), blocked)
            rec = {
                "mission": (emp or {}).get("mission") or str(r.get("mission") or "").strip(),
                "ethos": (emp or {}).get("ethos") or str(r.get("ethos") or "").strip(),
                "office_role": str(r.get("office_role") or "").strip(),
                "details": [d for d in ({"text": str(x.get("text") or "").strip(),
                                         "url": (_links([x.get("url")], blocked) or [{"url": ""}])[0]["url"]}
                                        for x in (r.get("details") or []) if isinstance(x, dict)) if d["text"]][:3],
                "sources": sources or (emp or {}).get("sources", []),
                "confidence": _conf(r.get("confidence")) if sources else "uncertain",
                "employer": j["employer"],
                "researched": dt.date.today().isoformat(),
                "facts": _facts(r.get("facts")),
            }
            if not rec["mission"]:
                continue
            cache["jobs"][j["url"]] = rec
            if not emp and rec["confidence"] != "uncertain":
                cache["employers"][ek] = {"name": j["employer"], "mission": rec["mission"], "ethos": rec["ethos"],
                                          "sources": rec["sources"], "researched": rec["researched"]}


# ── stage 2: per-candidate guidance ──────────────────────────
def _guidance_prompt(name: str, profile: str, extra: str, jobs: list[dict], cache: dict) -> str:
    items = []
    for i, j in enumerate(jobs):
        r = cache["jobs"][j["url"]]
        items.append({"i": i, "title": j["title"], "employer": j["employer"],
                      "deadline": j.get("deadline") or j.get("status") or "", "materials": r.get("facts", {}).get("materials", ""),
                      "duties": j.get("duties") or j.get("summary") or "",
                      "requirements": j.get("required") or "", "sweep_fit_note": j.get("fit") or j.get("resume_match") or "", "mission": r["mission"], "ethos": r["ethos"],
                      "office_role": r["office_role"], "employer_details": [d["text"] for d in r["details"]]})
    return f"""Write cover-letter guidance for ONE candidate, {name}. Use only this candidate's real experience below —
no invented accomplishments, no inflated years, no credentials they don't have.

CANDIDATE: {name}
{profile}
{extra}

{RULES}

JOBS (employer research already done — use it, don't contradict it)
{json.dumps(items, ensure_ascii=False)}

Return ONLY a JSON array, one element per job:
{{"i": <index>,
 "alignment": "1-2 sentences: {name}'s strongest evidence of GENUINE alignment with this employer's mission and this office's work",
 "thesis": "one sentence: the argument for hiring {name} for this role",
 "points": ["three specific experiences or accomplishments from the profile that support the thesis"],
 "detail": "the ONE employer-specific initiative / mandate / publication / priority worth referencing, and how to use it",
 "detail_index": index into employer_details that this refers to, or null,
 "concern": "the qualification gap, ideological tension, career-direction question or credibility issue to address honestly — and how",
 "avoid": "framing to avoid: generic, unsupported, exaggerated or institutionally mismatched",
 "eligible": "yes" | "no" | "uncertain"  ({name}'s eligibility to apply now),
 "eligibility_uncertainties": "what {name} must resolve before applying, or 'None'",
 "completable": "Yes" | "Tight" | "Unlikely" + a few words — can {name} realistically finish the application before the deadline (deadline: see job),
 "confidence": "officially stated" | "reasonably inferred" | "uncertain"  (how well-supported this guidance is)}}"""


def guidance(cfg: dict, who: str, name: str, profile: str, extra: str, jobs: list[dict], cache: dict,
             notes: list[str]) -> dict[str, dict]:
    size = int((cfg.get("lens") or {}).get("guidance_batch", 6))
    ready = [j for j in jobs if j["url"] in cache["jobs"]]
    out: dict[str, dict] = {}
    for k in range(0, len(ready), size):
        batch = ready[k:k + size]
        try:
            rows = ai._extract_json(ai._call(cfg, _guidance_prompt(name, profile, extra, batch, cache), web=False))
        except Exception as e:
            notes.append(f"Lens guidance ({who}) failed for {len(batch)} jobs: {e}")
            continue
        for g in rows:
            try:
                j = batch[int(g["i"])]
            except (KeyError, IndexError, ValueError, TypeError):
                continue
            r = cache["jobs"][j["url"]]
            pts = [str(p).strip() for p in (g.get("points") or []) if str(p).strip()][:3]
            if not g.get("thesis") or len(pts) < 2:
                continue
            di = g.get("detail_index")
            detail_url = ""
            if isinstance(di, int) and 0 <= di < len(r["details"]):
                detail_url = r["details"][di]["url"]
            conf = _conf(g.get("confidence"))
            if r["confidence"] == "uncertain":
                conf = "uncertain"
            out[j["url"]] = {
                "for": who,
                "mission": r["mission"], "ethos": r["ethos"], "office_role": r["office_role"],
                "alignment": str(g.get("alignment") or "").strip(), "thesis": str(g["thesis"]).strip(),
                "points": pts, "detail": str(g.get("detail") or "").strip(), "detail_url": detail_url,
                "concern": str(g.get("concern") or "").strip(), "avoid": str(g.get("avoid") or "").strip(),
                "sources": r["sources"], "mission_confidence": r["confidence"], "confidence": conf,
                "facts": r.get("facts") or {},
                "eligible": str(g.get("eligible") or "").strip().lower() if str(g.get("eligible") or "").strip().lower()
                            in ("yes", "no", "uncertain") else "uncertain",
                "eligibility_uncertainties": str(g.get("eligibility_uncertainties") or "").strip(),
                "completable": str(g.get("completable") or "").strip(),
                "generated": dt.date.today().isoformat(),
            }
    return out


# ── one candidate's archive ──────────────────────────────────
def open_david_cards(archive: dict, today: dt.date, max_age: int) -> list[dict]:
    """David's cards that are still open, newest sweep first. Cards with no deadline count only if their sweep is
    recent; older curated sections need a future deadline."""
    out = []
    sweeps = sorted((g for g in archive["groups"] if g.get("kind") == "sweep"), key=lambda g: g["date"], reverse=True)
    curated = [g for g in archive["groups"] if g.get("kind") != "sweep"]
    for g in sweeps + curated:
        recent = bool(g.get("date")) and (today - dt.date.fromisoformat(g["date"])).days <= max_age
        for c in g["jobs"]:
            d = c.get("deadline") or ""
            if (d and d >= today.isoformat()) or (not d and recent):
                out.append(c)
    return out


def open_audriana_cards(archive: dict, today: dt.date, max_age: int) -> list[dict]:
    out = []
    for r in sorted(archive.get("runs", []), key=lambda r: r["date"], reverse=True):
        recent = (today - dt.date.fromisoformat(r["date"])).days <= max_age
        for c in r["items"]:
            if c.get("excluded"):
                continue
            d = c.get("deadline_iso") or ""
            if (d and d >= today.isoformat()) or (not d and recent):
                out.append(c)
    return out


def fill(cfg: dict, who: str, name: str, profile: str, extra: str, cards: list[dict],
         cache: dict, notes: list[str], limit: int) -> int:
    """Add a lens to open cards (from open_*_cards) that lack one for this candidate. Cards are the archive's own
    dicts, so the lens is saved with the archive. Returns how many were filled."""
    want = [c for c in cards if not c.get("lens") or c["lens"].get("for") != who][:limit]
    if not want:
        return 0
    research(cfg, want, cache, notes)
    got = guidance(cfg, who, name, profile, extra, want, cache, notes)
    for c in want:
        if c["url"] in got:
            c["lens"] = got[c["url"]]
    return sum(c["url"] in got for c in want)
