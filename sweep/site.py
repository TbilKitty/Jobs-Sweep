"""The Job Sweep Archive web page: data/archive.json → site/index.html."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "data" / "archive.json"
OUT = ROOT / "site" / "index.html"
AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]


def ap_date(d: dt.date) -> str:
    return f"{AP_MONTHS[d.month - 1]} {d.day}, {d.year}"


def _iso(mmddyyyy: str) -> str:
    try:
        return dt.datetime.strptime(mmddyyyy.strip(), "%m/%d/%Y").date().isoformat()
    except (ValueError, AttributeError):
        return ""


def load() -> dict:
    return json.loads(ARCHIVE.read_text()) if ARCHIVE.exists() else {"groups": []}


def known_jobs(archive: dict) -> list[dict]:
    """Every job already on the page, so the sweep never repeats one."""
    return [j for g in archive["groups"] for j in g["jobs"]]


def add_run(archive: dict, jobs: list[dict], day: dt.date, save: bool = True) -> str:
    """Add this run's jobs as a dated section (merging with a same-day section). Returns its anchor id."""
    gid = f"sweep-{day.isoformat()}"
    group = next((g for g in archive["groups"] if g["id"] == gid), None)
    if group is None:
        group = {"id": gid, "title": f"Job Sweep · {ap_date(day)}", "kind": "sweep", "date": day.isoformat(), "jobs": []}
        archive["groups"].append(group)
    have = {j["url"] for j in group["jobs"]}
    for j in jobs:
        if j["url"] in have:
            continue
        have.add(j["url"])
        closes = j.get("closes", "")
        group["jobs"].append({
            "title": j["title"], "url": j["url"], "employer": j["employer"], "location": j["location"],
            "salary": j["salary"],
            "status": f"Closes {closes}" if closes else f"Open until filled (posted {j.get('posted') or 'recently'})",
            "fit": j.get("fit", ""), "stretch": bool(j.get("stretch")), "note": "",
            "deadline": _iso(closes), "section": j.get("section", ""),
        })
    if save:
        ARCHIVE.write_text(json.dumps(archive, indent=2, ensure_ascii=False) + "\n")
    return gid


def _my_runs(mine: dict) -> list[dict]:
    """Audriana's runs, newest first, each with a readable title. Kept entirely separate from David's groups."""
    runs = []
    for r in sorted(mine.get("runs", []), key=lambda r: r["date"], reverse=True):
        items = [i for i in r["items"] if not i.get("excluded")]   # e.g. unpaid, non-pipeline placements
        if items:
            runs.append(dict(r, items=items, title=f"Sweep · {ap_date(dt.date.fromisoformat(r['date']))}"))
    return runs


def render(archive: dict, now: dt.datetime, latest_id: str | None = None, out: Path = OUT,
           mine: dict | None = None) -> None:
    if mine is None:
        from . import me
        mine = me.load_archive()
    my_runs = _my_runs(mine)
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text()) or {}
    my_cfg = cfg.get("my_sweep") or {}
    # Open cards still waiting for their Mission & Cover-Letter Lens show a short "researching" note.
    from . import lens
    lens_pending: set[str] = set()
    if (cfg.get("lens") or {}).get("enabled"):
        age = int(cfg["lens"].get("max_age_days", 45))
        lens_pending = {c["url"] for c in lens.open_david_cards(archive, now.date(), age) + lens.open_audriana_cards(mine, now.date(), age)
                        if not c.get("lens")}
    sweeps = sorted((g for g in archive["groups"] if g.get("kind") == "sweep"), key=lambda g: g["date"], reverse=True)
    curated = [g for g in archive["groups"] if g.get("kind") != "sweep"]
    groups = [g for g in sweeps + curated if g["jobs"]]
    newest = sweeps[0] if sweeps else None
    latest = {"id": newest["id"], "short": ap_date(dt.date.fromisoformat(newest["date"]))} if newest else None
    # Sort keys and display facts for the sub-tabs (one card each; the page re-orders them per view)
    from . import views
    dviews = {j["url"]: views.derive(j, "david", g.get("date", "")) for g in groups for j in g["jobs"]}
    aviews = {i["url"]: views.derive(i, "audriana", i.get("found") or r["date"]) for r in my_runs for i in r["items"]}
    order = [n for n, _ in views.REGIONS] + ["Other"]
    present = lambda vs: [r for r in order if any(v["region"] == r for v in vs.values())]
    # ✦ Wishing Well (Audriana's tab): readiness first, then the highest ask
    from . import wish
    w = wish.load()
    today_iso = now.date().isoformat()
    wish_roles = [dict(r, ready_i=wish.READINESS.index(r["readiness"]) if r["readiness"] in wish.READINESS else 1)
                  for r in w.get("roles", []) if not r.get("deadline_iso") or r["deadline_iso"] >= today_iso]
    wish_roles.sort(key=lambda r: (r["ready_i"], -(r.get("salary_ask") or r.get("likely_start") or 0)))
    city_order = ["Maryland", "Washington, DC", "Chicago", "Boston", "Philadelphia", "Other"]
    env = Environment(loader=FileSystemLoader(ROOT / "sweep" / "templates"), autoescape=select_autoescape(["html"]))
    html = env.get_template("archive.html").render(
        wish_roles=wish_roles, wish_readiness=list(wish.READINESS),
        wish_cities=[c for c in city_order if any(r["city"] == c for r in wish_roles)],
        wish_updated=(ap_date(dt.date.fromisoformat(w["updated"])) if w.get("updated") else ""),
        dviews=dviews, aviews=aviews, david_regions=present(dviews), my_regions=present(aviews),
        groups=groups, latest=latest, my_runs=my_runs, my_latest_id=(my_runs[0]["id"] if my_runs else ""),
        my_count=sum(len(r["items"]) for r in my_runs),
        my_title=my_cfg.get("tab_title", "Audriana's Opportunities"),
        my_tracks=[(k, t["label"]) for k, t in (my_cfg.get("tracks") or {}).items()],
        my_warn=my_cfg.get("deadline_warning_days", 14), lens_pending=lens_pending,
        david_name=(cfg.get("candidate") or {}).get("name", "David"), my_name=my_cfg.get("name", "Audriana"), latest_id=latest_id or (newest["id"] if newest else ""),
        updated=f"{ap_date(now.date())}, {now.strftime('%-I:%M %p').lower().replace('am', 'a.m.').replace('pm', 'p.m.')} ET")
    out.parent.mkdir(exist_ok=True)
    out.write_text(html)
