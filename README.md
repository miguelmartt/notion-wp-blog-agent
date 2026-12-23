# notion-wp-blog-agent

[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE) [![Python](https://img.shields.io/badge/Python-3.9+-37734A?logo=python&logoColor=white)](https://www.python.org/) [![CI](https://github.com/miguelmartt/notion-wp-blog-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/miguelmartt/notion-wp-blog-agent/actions/workflows/ci.yml)

**🌐 English** · [Español](README.es.md)

AI-assisted Notion → WordPress blog agent: Google research, a style guide per client and drafts that a person reviews.

You add a row in **Notion** with the client, the keyword and the angle. A cron job reads the top Google results, writes the article with **AI** in two passes (writer and editor), leaves it in **WordPress as a draft** (SEO title and description, slug, excerpt, category, tags, internal links) and pings you on **Telegram** with the link to edit it. You review it, add the photo and publish.

> **The agent drafts, you decide.** It never publishes. And it starts safe: with `DRY_RUN=true` it writes the article but only leaves a preview on your disk.

It writes in Spanish: the prompts, the Notion columns and the messages are in Spanish too.

## See it in a minute

No accounts, no keys and no network:

```bash
git clone https://github.com/miguelmartt/notion-wp-blog-agent.git
cd notion-wp-blog-agent
python3 -m venv venv && source venv/bin/activate   # Windows: python -m venv venv, then venv\Scripts\activate
pip install -r requirements.txt
python blog_automation.py demo
```

Better with Python 3.10 or later. It works on 3.9, but `requests` and `urllib3` no longer publish security fixes for that version.

The demo runs the real program on an article for a made-up bike workshop. Only the outside answers are samples: Notion, Google, the AI, WordPress and Telegram. One of the web pages it reads hides instructions for the AI, and the sample AI falls for them on purpose. This is the note the agent leaves in Notion:

```
~1034 palabras | 3 fuentes de Google
Revisa:
- el HTML, que se ha saneado (etiquetas quitadas: script×1; enlaces externos, no https o sin
  href pasados a texto: 1)
- los enlaces: he quitado los que iban a páginas que no existen:
  https://taller.example/cadena-bici-electrica/
Simulación: no hay nada en WordPress. Vista previa: …/borradores/demo.html.
Para subir este mismo texto, pon DRY_RUN=false y la fila en Pendiente.
```

And this is the article, exactly as it would reach WordPress:

![Preview of the demo article: a panel with the URL, SEO title, SEO description, excerpt, category and tags, and the article below](docs/img/demo.png)

## What it does

- **Researches before writing.** It reads the first Google results that can be read (three by default, through [Serper](https://serper.dev)) and gives them to the model as source material.
- **Follows each client's guide.** Every site has its style guide in its own Notion page, and the model only gets that one.
- **Links to pages that exist.** The model gets the list of posts it can link to, and the agent checks any other link before the draft goes up. Categories and tags are only used if the site already has them.
- **Flags what a person has to look at.** Wrong length, links or HTML removed, an editor pass that was not happy: the row ends in `Revisar`, with each reason in the note.
- **Doesn't lose what you've paid for.** The text is saved on disk. If WordPress or Notion fail, the next run carries on from there instead of paying the AI again. A call that may have been billed, or a draft that may already exist, is never repeated blindly.
- **Tells you what each article cost,** worked out from the tokens the API returns, and adds it up by month and client.
- **Runs unattended.** Monthly quota per client, one run at a time, retries with backoff, exit codes for your monitor and at most one alert a day for a failure that repeats.
- **Distrusts what it reads.** The model reads third-party pages, so its output is treated as hostile. See [Security](#security).

## Set it up

1. Create the two Notion databases: [`docs/NOTION_SETUP.md`](docs/NOTION_SETUP.md).
2. Fill in the settings and one WordPress application password per site:

   ```bash
   cp .env.example .env
   cp wp_credentials.example.json wp_credentials.json
   ```

3. Check everything. It doesn't write or spend anything:

   ```bash
   python blog_automation.py comprobar
   ```

4. Set one row to `Pendiente` and run it. It uses the AI for real, and that costs money, but it only leaves a preview on your disk:

   ```bash
   python blog_automation.py
   ```

5. Set `DRY_RUN=false` to get real drafts, and put it in cron: [`docs/DEPLOY_VPS.md`](docs/DEPLOY_VPS.md).

Something doesn't work? [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md).

## Commands

| `python blog_automation.py …` | |
|---|---|
| *(nothing)* | Generates the pending articles. It's what cron runs |
| `--articulo LINK` | Only that article: its Notion link or its id |
| `--limite N` | At most N articles in this run |
| `--dry-run` | Simulates even if `.env` says `DRY_RUN=false` |
| `--regenerar` | Ignores the saved text and writes it again, paying again |
| `comprobar` | Checks the settings, the Notion columns, access to each WordPress, the AI key and Telegram |
| `demo` | The run with sample data described above |
| `costes` | What the AI has cost, by month and client |

Exit code: `0` all good, `1` something failed, `2` settings missing.

## Choose the AI

| `AI_PROVIDER` | Default model | Key | Worth knowing |
|---|---|---|---|
| `openai` *(default)* | `gpt-5.4` | `OPENAI_API_KEY` | Compatible servers work too, with `OPENAI_BASE_URL` |
| `anthropic` | `claude-opus-5-6` | `ANTHROPIC_API_KEY` | Needs `pip install -r requirements-anthropic.txt`. Not available to organizations with zero data retention: use `claude-opus-5-5` there |
| `gemini` | `gemini-3.8-flash` | `GEMINI_API_KEY` | On the free tier Google can use what you send to improve its products: use a paid project for clients' work |

Any other model of theirs goes in `OPENAI_MODEL`, `ANTHROPIC_MODEL` or `GEMINI_MODEL`. Prices and what to expect per article: [`docs/COSTS.md`](docs/COSTS.md).

## How it works

1. **You brief.** A row in `Artículos` with client, `Keyword`, `Enfoque` and state `Pendiente`.
2. **It checks before spending.** Quota, client URL and access to WordPress. Then the row goes to `En curso`.
3. **It researches and writes.** It downloads the Google results, cleans them and passes them on marked as untrusted data. One pass writes the article and another one edits it against that client's guide.
4. **It drafts.** It sanitizes the HTML, removes links to pages that don't exist, adds the call to action and related posts, and creates the entry with `status=draft`.
5. **You review.** The row ends in `Generado`, or in `Revisar` with the reasons, and Telegram has the link to edit the draft.

Design and decisions: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). The prompts: [`docs/PROMPTS.md`](docs/PROMPTS.md).

## Add a client

1. Ask for the site URL, the monthly quota and its style guide. There is a template in [`guides/style-guide.example.md`](guides/style-guide.example.md).
2. Create its row in `Clientes`, with the guide pasted inside the page, and a WordPress user with the Author or Contributor role. Its application password goes in `wp_credentials.json`.
3. Run `python blog_automation.py comprobar` and test with one article. No code to touch.

## Repo layout

```
blog_automation.py      # entry point: what cron runs
blog_agent/             # the program, one module per responsibility (map in docs/ARCHITECTURE.md)
guides/                 # template of a client's style guide, in both languages
tests/                  # offline tests: python -m unittest discover -s tests
docs/                   # NOTION_SETUP, DEPLOY_VPS, ARCHITECTURE, PROMPTS, COSTS, TROUBLESHOOTING
```

## Security

- **What the model writes is hostile until cleaned.** An allowlist sanitizer rebuilds the HTML right before it is sent: only `p, h2, h3, ul, ol, li, strong, em` and `a`, with links only to the client's own `https` domain. Shortcodes and bare URLs, which WordPress would run or embed, are disarmed too. Everything removed is listed in the note.
- **Downloads can't reach your network.** Google results are only fetched over `https` from public IPs. Every redirect is checked again, and so is the IP it actually connects to. There are size and time caps.
- **Secrets stay out of sight.** They are redacted from the log, Notion and Telegram, and errors never show text that could carry a token.
- **Least privilege.** One application password per site, a Notion integration that only sees two databases, and an agent that runs as a user of its own and can't change its own code.

Do this on every site too, step by step in [`docs/DEPLOY_VPS.md`](docs/DEPLOY_VPS.md):

- **A WordPress user just for the agent, as Author or Contributor.** Neither has `unfiltered_html`, so WordPress filters whatever it receives as a second layer. Never an Administrator.
- **`define('DISALLOW_UNFILTERED_HTML', true);`** in `wp-config.php`, so not even an administrator's leaked password can store a script.
- **`https://` URLs only.** The agent refuses `http`, where the password would travel in clear.

This repo has no real hosts, tokens or client content. Yours go in `.env` and `wp_credentials.json`, which git ignores.

## License

[MIT](LICENSE) © 2026 VerticeDev. Use, modify and share freely; attribution appreciated. No warranty.
