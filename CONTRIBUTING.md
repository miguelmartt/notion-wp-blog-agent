# Contributing

PRs welcome. Keep them clean (no real hosts, tokens, ids or client content) and the docs in both languages: each `docs/X.md` has its `docs/X.es.md`.

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests
ruff check .
```

- **Python 3.9 or later.** The CI runs 3.9, 3.12 and 3.14: no newer syntax or standard library.
- **No network or credentials in the tests.** `tests/_env.py` blocks both, and `tests/_doubles.py` has stand-ins for Notion, WordPress, Google, the AI and Telegram that remember what they are sent. To see a run from start to finish, `python blog_automation.py demo`.
- **What reaches WordPress goes through `sanear_borrador`,** what is downloaded from Google goes through `validar_url_publica`, and what people read is an `ErrorExplicado` or the type of the error. If you touch any of the three, add a test with the payload.
- **The agent never publishes** and `DRY_RUN` is on by default. That's not up for discussion.
- **Dependencies:** only those that are worth it, with an exact version published at least 14 days ago. Dependabot's pull requests are a heads-up: the update goes in a normal commit.
- The code, its comments and what the program says are in Spanish; the tests, the commits and the changelog, in English.
