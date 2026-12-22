# ARCHITECTURE

A Python package without framework or database: the queue and the states live in Notion, the content in WordPress, and the disk only holds what is needed to avoid paying twice. Dependencies: `requests`, `python-dotenv`, `openai` and, only if you use Anthropic, `anthropic`.

## Flow

`blog_agent/flujo.py` takes each article through five phases:

```
Notion, row in Pendiente
 │
 ├─ 1 _preparar    client, quota, https URL and access to WordPress: nothing spent yet
 │                 row → En curso, before the first paid call
 ├─ 2 _redactar    Google (Serper) → guarded download → text marked as untrusted
 │                 AI: writer → editor, each with its JSON schema
 │                 everything paid for is saved to disk
 ├─ 3 _rematar     editor's version, sanitizer, links that exist, call to action,
 │                 related posts, length
 ├─ 4 _entregar    WordPress: POST with status=draft · DRY_RUN: local preview
 │
 └─ 5 _informar    Notion: Generado or Revisar, link and note · Telegram
```

If something fails after phase 2, the next run starts at phase 3 with the saved text.

## Modules

| Module | What it does |
|---|---|
| `cli` | Commands, options and exit code |
| `flujo` | One article from start to finish, and the loop over the pending ones |
| `comprobar`, `demo` | The commands with those names |
| `config` | Environment variables and paths. Importing it never fails: `problemas()` lists everything missing at once |
| `errores` | `ErrorExplicado`: a failure whose text we wrote ourselves, so it can be shown |
| `red` | HTTP with retries for the known APIs |
| `notion` | Queue, clients, style guide, quota and column check |
| `wordpress` | Reading the client's site and creating the draft |
| `serp` | Google search and guarded download of each page |
| `ia` | Prompts, JSON schemas, writer and editor |
| `proveedores` | OpenAI, Anthropic and Gemini with the same input and output |
| `costes` | Prices, cost of each article and history |
| `borradores` | Saved work and local preview |
| `html_seguro` | HTML to text, and the allowlist sanitizer |
| `urls` | Domains, URLs, slugs and Notion ids |
| `telegram` | Alerts |
| `secretos` | Redaction and log |
| `bloqueo` | One run at a time |

`blog_automation.py` is just the entry point.

## What it writes to disk

In `DATA_DIR`, which is the project folder if you don't set it:

| File | What for |
|---|---|
| `borradores/<id>.json` | The AI's work. Deleted once Notion has the link to the draft |
| `borradores/<id>.html` | Preview, only with `DRY_RUN` |
| `costes.jsonl` | One line per article: tokens, model and dollars |
| `.avisos.json` | Alerts sent lately, so they aren't repeated |
| `.blog_automation.lock` | The lock |

Only the agent's user can read `borradores/`, and whatever has been there for 90 days is deleted.

## When something fails

| What fails | Row | Rest of the run |
|---|---|---|
| The row: no client, no keyword, quota reached, `http` URL | `Revisar`, with the reason | Goes on |
| That client's WordPress rejects the user or the draft | `Revisar`, with the reason. The text stays saved | Goes on |
| That client's WordPress is down, or doesn't confirm that it has created the draft | `Pendiente`: the next run looks for the draft and, if it isn't there, tries again | Goes on |
| The AI account: no credit, bad key, rate limit, service down | `Pendiente`, one alert a day | Stops: the other articles would fail too |
| The AI is cut off while it writes, and may have billed it | `Revisar`: a person decides whether to ask again. If it was the editor, the article goes up uncorrected | Stops. If it was the editor, goes on |
| Google, one of its pages, the client's categories or tags | — | The article goes on without them |
| Notion | Stays as it was. If that was `En curso`, two hours later the next run picks it up | Ends if the queue can't be read, a column is missing or the integration can't write, with one alert a day |
| The machine is switched off halfway | `En curso`. Two hours later the next run resumes it from the saved text or, if there is none, sends it to `Revisar` | — |

Requests are repeated up to three times, waiting 2, 8 and 20 seconds or whatever the server asks for, up to 90. Only what can be repeated safely is repeated (decision 9).

The queue starts with the row that has gone longest without changes. Failing changes the row, so an article that always fails goes to the back and doesn't hold up the others. For the same reason, `--limite` doesn't count the articles put off because a service is down, if nothing was spent on them.

## Decisions, and the scars behind them

1. **One guide per client, never mixed.** An early version had one client's rules in the code and they contaminated the other site. Now everything about style comes from Notion. Only the length is set apart, because that's where guides contradict each other most.
2. **Researched, not copied.** Up to 2,500 characters of each page, with orders to synthesize. Pages that can't be read are skipped and the next result takes their place.
3. **A person decides.** Always `status=draft`. `Generado` means the program found nothing odd; `Revisar`, that there are reasons to look closer, and they are listed. Photos are added by hand, on purpose.
4. **The note states facts.** The first version stored the editor's free text and it made things up. Now the code writes the note. The editor is only quoted when it doesn't approve its own text, and as a quote.
5. **Models can't count.** They miss by about 15%, so the prompt aims for 1,150 words and up to 1,400 are accepted. Cutting the answer short is no use: it breaks the JSON.
6. **No invented links.** The model used to write internal links that looked right and led to a 404. Now it gets a list of pages, and the ones it adds on its own are checked.
7. **Anything that can fail for free fails first.** Quota, credentials and permissions are checked before the first token.
8. **What is paid for is saved.** A WordPress that fails for a minute used to cost another article.
9. **When in doubt, it isn't repeated.** A request without an answer may have been carried out: a draft created, an article billed. What was surely refused is tried again. A draft in doubt is looked for in WordPress, now and in the next run, but never sent twice in a row: a slow site may still be creating it. An AI call in doubt is left to a person, and that's why the libraries' own retries are off.
10. **The WordPress user is an Author or a Contributor.** Without `unfiltered_html`, WordPress filters the content too. In exchange it can't sign as somebody else: the agent retries as itself.
11. **Yoast's fields go separately.** WordPress ignores unregistered fields without a word, and rejects the whole entry if one of them fails. The draft is created first, then the fields, and then the agent checks that they were stored.
12. **Tags are a person's decision.** Creating them from the model's output litters the site. The new ones are suggested in the note.
13. **`DRY_RUN` only turns off with a clear no** (`false`, `0`, `no`, `off`). When in doubt, nothing touches WordPress.
14. **Each model accepts different options.** If one rejects `temperature`, the reasoning effort or the JSON schema, the agent stops sending it and goes on. That's how compatible servers work too.

## Security

- **Stored XSS.** Everything that goes to WordPress, and to the preview, goes through `sanear_borrador`, and once more inside `wp_publish_draft`. The HTML is rebuilt from scratch with `p, h2, h3, ul, ol, li, strong, em` and `a`, whose only attribute is `href`, `https` and on the client's own domain. Any other tag goes and its text stays, except `script`, `style`, `iframe`, `svg` and the like, which go with their content. Title, excerpt and SEO fields become plain text.
- **Shortcodes and embeds.** WordPress also acts on plain text: it runs shortcodes, which go between square brackets, and embeds the page of a URL that stands alone on a line. In the text, brackets become parentheses and URLs lose their `https://`. Encoding them wouldn't last: the editor can turn the code back into a bracket when somebody saves the draft.
- **SSRF.** Google results only over `https`, port 443, without a user in the URL, and only if every IP of the host is public: no loopback, private, link-local, CGNAT, multicast or reserved addresses, nor IPv4 hidden inside IPv6. Redirects are followed by hand, three at most, checking each hop. No proxies from the environment. After connecting, and before sending a single byte, the IP at the other end is checked as well: a DNS that changes its answer halfway (DNS rebinding) gets nowhere.
- **Denial of service.** 1.5 MB and 20 seconds per page, enforced by a separate thread in case the server drips. Text is extracted with `html.parser`, without backtracking regular expressions, and with caps on tags and nesting. Only the character encodings that websites use are decoded: Python has others that take minutes with a page that size.
- **Prompt injection.** Third-party text goes between marks, and the prompt says it is not to be obeyed. That lowers the risk but doesn't remove it: the real defence is that nothing the model writes is trusted.
- **Secrets.** Every log line goes through `redactar_secretos`: known patterns (`sk-…`, `AIza…`, `ntn_…`, `Bearer`, Telegram's `bot<token>`…) and the literal values of your keys and application passwords. Notion and Telegram only get texts written by the program or the type of the error.
- **Lock.** An operating system lock on a file in `DATA_DIR`, not on a predictable path in `/tmp`. The system releases it even if the process dies.
- **Dependencies.** Exact versions. GitHub Actions pinned by commit.
- **On the server and on each site:** a user of its own that can't write to the code, and an Author or Contributor in WordPress. See [DEPLOY_VPS.md](DEPLOY_VPS.md).
