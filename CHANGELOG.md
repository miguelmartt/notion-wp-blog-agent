# CHANGELOG

## [1.2.0] - 2026-12-22

An article is no longer lost, duplicated or paid for twice when something fails halfway. There are new commands to check the setup and to try the agent without credentials, a choice of AI provider, and the real cost of each article. Still Python 3.9+, and cron still runs `python blog_automation.py`.

### Added
- **`demo`**: the whole program with sample data, without credentials or network, and a preview of the result.
- **`comprobar`**: checks the settings, the Notion columns, the access to each WordPress, the AI key and Telegram. It doesn't write or spend anything.
- **`costes`**: what the AI has cost, by month and client. Each article's cost is also in its Notion note, worked out from the tokens the API returns.
- **Options** `--articulo LINK`, `--limite N`, `--dry-run` and `--regenerar`, and **exit codes** for your monitor: `0` all good, `1` something failed, `2` settings missing.
- **Anthropic and Gemini** as well as OpenAI, with `AI_PROVIDER`, and OpenAI-compatible servers with `OPENAI_BASE_URL`. `AI_EFFORT` sets how much the model thinks.
- **Retries with backoff** on 429, 5xx and dropped connections, only for what can be repeated safely. If it isn't clear whether WordPress created the draft, the agent looks for it instead of sending it again.
- **Resumable articles.** The AI's work is saved to disk. If WordPress or Notion fail, the next run carries on from there without paying again, and so does a row that a dead run left in `En curso`. The text of a dry run can also be uploaded as it is.
- **A local preview** of each dry run.
- **Two optional columns in `Clientes`:** `CTA`, the closing sentence with its link, and `Palabras`, the target length.
- `DATA_DIR`, to keep what the agent writes away from its code. `SERP_PAIS` and `SERP_IDIOMA`, for searches outside Spain. `NOTION_ARTICULOS_DB_ID` accepts the database's link. Telegram is now optional. It also runs on Windows.

### Fixed
- **Links to pages that don't exist.** The model made up internal URLs. Now it gets a list of real pages, and any other link is checked and removed if it leads nowhere.
- **One client's call to action on everybody's site.** The closing sentence was written in the code. Now it comes from `CTA`, or is a neutral one.
- **Paid articles thrown away** when WordPress returned an error, when its password turned out to be revoked, or when the editor's answer came back cut short. Access is now checked before spending, and the writer's version is used if the editor's isn't whole.
- **Duplicate drafts** when WordPress rejected the Yoast fields: it had already created the entry.
- **Yoast fields reported as saved** on sites that ignore them. Now it's checked, and if they weren't stored the note has both texts.
- **An AI account without credit sent the whole queue to `Revisar`.** Now the articles wait in `Pendiente`, with one alert a day.
- **AI calls repeated by the library.** OpenAI's client sends a call that times out up to twice more, and each one could be billed. Now a call in doubt isn't repeated: the row goes to `Revisar`, and you decide.
- **`DRY_RUN=on`, `si` or a typo created real drafts.** Now it's only turned off by `false`, `0`, `no` or `off`.
- **Dry runs** ended in `Generado`, with a link that led nowhere, and used up quota.
- **Parts of the style guide that weren't read:** tables, toggles, columns and nested lists.
- Categories with `&` were never matched, and the model wasn't told which ones existed.
- Without a slug from the model, the draft got an address like `none-6`.
- The note counted sources that couldn't be read, and never said what the editor objected to.
- On a site that redirects (with or without `www`), the draft was lost along the way. Now it says which URL to use.
- Articles were generated in no particular order. Now the row that has gone longest without changes goes first, and one that keeps failing goes to the back.
- A missing variable ended in a traceback, one at a time, and a bad `AUTHOR_MAP_JSON` was silently ignored. Now everything missing is listed at once.

### Changed
- The program is now the `blog_agent` package. `blog_automation.py` is only the entry point: importing functions from it no longer works.
- The default OpenAI model is `gpt-5.4`. It was `gpt-4o`, which OpenAI switches off on 14 January 2027. The agent warns you if you use a model with a shutdown date.
- `AI_MAX_TOKENS` (16,000) replaces `OPENAI_MAX_TOKENS` (3,500), which is still read.
- `Cupo/mes` at `0` means no articles. It meant no limit, which is now the empty cell. Failed attempts no longer count.
- `SERP_NUM_RESULTADOS` counts pages actually read. The ones that can't be read are replaced with the next result, and the client's own site is skipped.
- Dry runs end in `Revisar`. The Notion note and the Telegram messages have a new format, with one line per reason to look closer.
- `requests` 2.34.2, `python-dotenv` 1.2.4 and `urllib3` 2.8.0, now pinned too. Python 3.9 keeps the last versions that support it.

### Security
- **Shortcodes and embeds:** WordPress runs shortcodes, which go between square brackets, and embeds the page of a URL that stands alone on a line. The 1.1.0 sanitizer only looked at the HTML, so a page that deceived the model could get either of them into a draft. Now brackets become parentheses, URLs in the text lose their `https://`, and the row goes to `Revisar`.
- **DNS rebinding:** the IP actually connected to is checked before sending anything, which closes the window left in 1.1.0.
- **DoS:** a page that declared an odd character encoding could hold up a run for minutes, past its time limit. Only the ones websites use are decoded now.
- The deployment guide now keeps the code out of the agent's reach: it can only write to `DATA_DIR`.
- Saved drafts can only be read by the agent's user, and `comprobar` warns if anybody can read your credentials.
- Google API keys are redacted too.

### Docs
- Every document rewritten, the same in English and Spanish. The style guide template is also in Spanish.
- The logrotate recipe works on Ubuntu, where `/var/log` belongs to another group, and comes with a command to check that it really rotates.

### Tests
- The whole program is run against stand-ins that remember their state, with failures at each step. The providers are tested with their own libraries.
- The CI also runs Python 3.14, Windows, the demo and Ruff. The smoke tests were not running there: now they are.

### How to upgrade
1. `git pull` and `pip install -r requirements.txt`, inside the venv.
2. In `.env`: delete `OPENAI_MAX_TOKENS=3500`, too little for current models. If you use `gpt-4o` or `gpt-4.1`, choose another model before 14 January 2027. Check that `DRY_RUN` says what you want: if it's empty or can't be understood, it now simulates.
3. In Notion: if a client has `Cupo/mes` at `0` because it has no limit, empty the cell. If you want a closing sentence of your own, add the `CTA` column.
4. `python blog_automation.py comprobar`.

Optional: move to the new folder layout, in [docs/DEPLOY_VPS.md](docs/DEPLOY_VPS.md#from-11).

## [1.1.0] - 2026-10-31

Security hardening after an audit. Still Python 3.9+, no new dependencies.

### Security
- **Stored XSS:** the model's output (it has just read third-party pages) is sanitized right before posting by a stdlib (`html.parser`) allowlist: only `p, h2, h3, ul, ol, li, strong, em` and `a[href]`; links only `https` to the client's own domain (others become plain text); every other tag and attribute is dropped, `script`/`style`/`iframe`/`svg`… with their content; text re-escaped. Title, excerpt and Yoast meta become plain text with length caps. Anything removed → row goes to `Revisar` and the Nota lists it. `wp_publish_draft` re-applies the sanitizer.
- **SSRF:** SERP downloads are `https`-only (port 443, no userinfo), the host must resolve only to public IPs (loopback, private, link-local, CGNAT, multicast, reserved, unspecified and IPv4-in-IPv6 forms refused), redirects are followed by hand (max 3) re-validating every hop, env proxies ignored, neutral User-Agent. The downloaded text is marked as untrusted data in the prompt. Residual DNS-rebinding window documented, with an egress-firewall recipe.
- **DoS:** downloads use `stream=True` with a 1.5 MB cap and a 20 s overall deadline (watchdog thread, so slow-drip servers can't pin the run); the backtracking regex stripping (`<(script|style|…).*?>.*?</\1>`, `<h1.*?>.*?</h1>`) is replaced by `html.parser` text extraction with tag and nesting caps.
- **Secret leaks:** the Telegram notifier never raises and logs only the exception type (requests' errors contain `/bot<TOKEN>/`); Notion `Nota` and Telegram never get `str(e)`; new `redactar_secretos` helper (Telegram bot tokens, `Bearer`/`Basic`, `sk-…`, `secret_…`/`ntn_…`, `api_key=`-style pairs, configured keys and WP app passwords) wired into the log formatter, Notion notes and Telegram messages.
- **Lock:** the predictable `/tmp/blog_automation.lock` (`O_EXCL` + `atexit`) is replaced by `fcntl.flock` on `.blog_automation.lock` next to the script, released by the kernel even on a crash. `LOCK_FILE` is no longer read.
- **https-only client URLs:** a Notion `Cliente` that isn't `https://` is refused before any WordPress call.

### Changed
- New Notion state `En curso`, written before any Serper/OpenAI call, so a crash can't regenerate (and pay for) duplicate drafts every cron run.
- If the monthly quota can't be checked, nothing is generated (was: carry on).
- Author reassignment only on an exact, unique WordPress name match (was: first partial match). `AUTHOR_MAP_JSON` keys match the host or its subdomains, not any substring.
- Tags: only existing tags are assigned; the model's new suggestions go to the Notion Nota for a human (was: created automatically). `wp_ensure_tags` → `wp_resolve_tags`.
- `requirements.txt` pinned to the versions running in production: `requests==2.32.5`, `python-dotenv==1.2.1`, `openai==2.48.0`.
- Prompts list the allowed tags (`em` and `a` added) and forbid attributes and external links.

### Docs
- Recommend a dedicated WordPress user with the Author or Contributor role (no `unfiltered_html`) and `define('DISALLOW_UNFILTERED_HTML', true)`; run cron as an unprivileged user; log file `0640` + logrotate; optional egress firewall.

### Tests
- Offline suite (network mocked, no credentials): sanitizer (payload corpus + idempotence), SSRF/redirects/caps/deadline, secret redaction, lock, quota/`En curso`/tags/author flow. `python -m pytest tests/ -q` or `python -m unittest discover -s tests`.

## [1.0.0] - 2026-09-23
- Initial public release (MIT).
- Notion queue + per-client guides + quota.
- SERP research (Serper) + writer/editor passes.
- WordPress drafts: SEO meta, excerpt, tags, categories, internal + conversion links, unique slugs, author mapping.
- Telegram pings, file lock, DRY_RUN, factual Notion notes.
