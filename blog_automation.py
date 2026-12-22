"""
notion-wp-blog-agent — Notion → AI (SERP research) → WordPress draft.

Entry point, the one cron calls: `python blog_automation.py`. Add `--help` for
the other commands. The code lives in the `blog_agent` package next to this
file (module map in docs/ARCHITECTURE.md).

It never publishes — always draft, human review required. Starts safe:
DRY_RUN=true only simulates.
"""

import sys

from blog_agent.cli import main

if __name__ == "__main__":
    sys.exit(main())
