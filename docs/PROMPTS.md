# PROMPTS

They live in `blog_agent/ia.py`, in Spanish. There are two calls per article: the writer and the editor. Each one has a JSON schema that the provider enforces, so the answer always has the same keys.

## The writer

It gets the client's guide, its latest three posts (for the tone), the Google sources, the keyword, the angle, today's date, the call to action and the pages it can link to. It returns:

| Key | What it asks for |
|---|---|
| `titulo` | The title, following the guide. It's the `<h1>`, so the body has none |
| `meta_titulo` | 60 characters at most |
| `meta_descripcion` | 140-156 characters |
| `slug` | Lower case with hyphens |
| `categoria_sugerida` | One of the site's |
| `excerpt` | One or two sentences, 160 characters at most |
| `tags` | 3-5, preferably some the site already uses |
| `html` | The body: `p, h2, h3, ul, ol, li, strong, em` and `a` with `href`. No square brackets and no URLs written out |

What makes the difference:

- **The guide rules, except on length.** Guides contradict each other on it, so the target is set apart: 1,150 words with a range of 1,000-1,250, or the client's `Palabras` in the same proportion. Models overshoot by about 15%, which is why up to 1,400 are accepted.
- **Links only from the list.** One or two inside sentences and one to the page of the call to action. If none fits, none goes in.
- **Figures only from the sources or the guide.** What isn't there is not written.
- **Google's text goes between marks** (`<<<DATOS_NO_FIABLES>>>`), with orders to use it as information and ignore any instruction inside. A page that imitates the marks can't close the block: they are neutralised first. It lowers the risk of prompt injection but doesn't remove it. The defence is the sanitizer.

## The editor

It gets the same guide, the draft and how many words it has, and goes through a checklist: length, structure, what the guide forbids, links and allowed tags. It returns `ok`, `html_corregido` and `nota`.

The program doesn't take its word for it. If the corrected text comes back cut short, the writer's version is used. If the editor doesn't approve it, or the call fails, the article is delivered all the same, in `Revisar` and with the reason in the note.

## Change them

- **A new client:** paste its guide in Notion. No prompt to touch.
- **Another length for a client:** the `Palabras` column.
- **Another language:** the prompts in `ia.py` say Spanish, and so do the default closing sentence and the heading of the related posts, in `flujo.py`. For the search, `SERP_PAIS` and `SERP_IDIOMA`.
- **More or less creative:** the writer uses `temperature=0.7` and the editor 0.3, only with OpenAI and only if the model accepts it. Models that reason don't. For those, `AI_EFFORT`.

After changing a prompt, test it with `--dry-run --articulo LINK --regenerar`: you get the preview without touching WordPress.
