"""
notion-wp-blog-agent — Notion → AI (SERP research) → WordPress draft.

Entry point, the one cron calls: `python blog_automation.py`. The code lives
in the `blog_agent` package next to this file (module map in
docs/ARCHITECTURE.md).

It never publishes — always draft, human review required. Starts safe:
DRY_RUN=true only simulates.
"""

from blog_agent.flujo import main

if __name__ == "__main__":
    main()
