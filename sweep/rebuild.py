"""Rebuild the tracker page (site/index.html) from the saved data with the current code.

Used by the workflow when main moved on while a sweep was running: after bringing in the newer commits, the page is
re-rendered so it matches both the newest code and this run's data.  Usage: python -m sweep.rebuild
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from . import me, site


def main() -> None:
    site.render(site.load(), dt.datetime.now(ZoneInfo("America/New_York")), mine=me.load_archive())
    print("Rebuilt site/index.html")


if __name__ == "__main__":
    main()
