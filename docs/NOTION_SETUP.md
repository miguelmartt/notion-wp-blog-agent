# NOTION_SETUP

Two databases in the same workspace: the clients and the queue of articles. The names of the columns and of the states have to be exactly these, in Spanish and with their accents.

## 1. The integration

1. In [notion.so/my-integrations](https://www.notion.so/my-integrations), create an internal integration with the *Read content* and *Update content* capabilities. It needs nothing else: neither inserting content nor user information.
2. Copy its token to `NOTION_TOKEN`, in `.env`.
3. Share only the two databases with it: in each one, `•••` → *Connections* → your integration.

## 2. Clientes — one row per website

| Column | Type | What goes in it |
|---|---|---|
| `Cliente` | Title | The site's URL: `https://example.com`. The same one as in `wp_credentials.json`. Only `https://` |
| `Cupo/mes` | Number | Articles per month. Empty: no limit. `0`: none, which is how you pause a client |
| `CTA` *(optional)* | Text | The closing sentence of every article, with its link: `Need a hand? [Book a visit]`, with the link set in Notion. Without a link, the whole sentence links to the home page. Without the column, a neutral sentence that links to the home page |
| `Palabras` *(optional)* | Number | Target words. Without it, 1,150 |

**The style guide goes inside the page** of each client: open the row and paste it there. Headings, lists, tables, toggles and columns are read. The pages inside it are not, nor the blocks synced from a page that the integration can't see. There is a template in [`guides/style-guide.example.md`](../guides/style-guide.example.md).

## 3. Artículos — the queue

| Column | Type | What goes in it |
|---|---|---|
| `Artículo` | Title | A name for you to recognise it. Optional |
| `Cliente` | Relation → Clientes | Required |
| `Keyword` | Text | Required: `cómo desatascar un fregadero` |
| `Enfoque` | Text | The angle: `ayuda práctica para inquilinos, sin jerga` |
| `Estado` | Select | The states below. Not Notion's *Status* type |
| `Enlace al borrador` | URL | Filled in by the agent |
| `Nota` | Text | Filled in by the agent |

Copy the link of this database into `NOTION_ARTICULOS_DB_ID`: the whole link will do, or just its id.

Check it all with `python blog_automation.py comprobar`. It says which column is missing or has the wrong type.

## States

| State | Who sets it | What it means |
|---|---|---|
| `Pendiente` | You | To be generated. The row that has gone longest without changes goes first. If a service is down, the agent leaves it here and says so in the note |
| `En curso` | The agent | It's being generated. It's set before spending anything, so that no other run picks it up |
| `Generado` | The agent | The draft is in WordPress and the program found nothing odd |
| `Revisar` | The agent | It needs a person: the reasons are in `Nota` |
| `Publicado` | You | You've already published it |

If a run is cut short (a reboot, for example) and the row stays in `En curso`, two hours later the next run picks it up. With the text saved, it carries on without paying again. Without it, the row goes to `Revisar`.

## The note

```
~1180 palabras | 3 fuentes de Google | 0,095 $ (gpt-5.4)
Revisa:
- los enlaces: he quitado los que iban a páginas que no existen: https://example.com/no-existe/
Tags sugeridas que no existen en WP (créalas a mano si encajan): fontanería.
```

The first line is always there. After it, one line per reason to look closer and, at the end, what the agent couldn't do for you.

## Quota

It counts the client's rows created this month that already have a draft or are being generated. Failed attempts and dry runs don't count.

## Generate an article again

Clear `Enlace al borrador` and set the row to `Pendiente`. The previous draft stays in WordPress: delete it if you don't want it.
