# COSTS

The agent doesn't estimate. It adds up the tokens each AI call returns, including what the model spends on thinking, and multiplies them by the price in `blog_agent/costes.py`. The result is in each article's note, as in `0,095 $ (gpt-5.4)`, and in this command:

```bash
python blog_automation.py costes
```

```
Mes      Cliente              Artículos          IA   Por artículo
2026-11  https://example.com          9     0,847 $        0,094 $
2026-12  https://example.com         12      1,16 $        0,097 $
2026-12  https://example.org          4     0,413 $        0,103 $
```

The figures above are samples. Yours come from `costes.jsonl`, in `DATA_DIR`.

Do you have another price, or a model the table doesn't know? Put it in `.env`, in dollars per million tokens: input, cached input, output.

```bash
AI_PRECIO=2.5,0.25,15
```

Without a known price, the note shows the tokens. An answer that is cut off halfway isn't in the total, because the API never gets to say what it used.

## What to expect

As a reference, an article took about 8,000 input tokens and 5,000 output tokens in production with version 1.0. The input is the client's guide, three of its posts and three Google sources. The output is the draft plus the editor's rewrite.

With the list prices of 22 December 2026, before tax:

| Model | Input, 1M | Output, 1M | One article | 40 articles |
|---|---|---|---|---|
| `gpt-5.4` *(default)* | $2.50 | $15.00 | $0.095 | $3.80 |
| `gpt-5.4-mini` | $0.75 | $4.50 | $0.029 | $1.14 |
| `gpt-6.2-sol` | $2.00 | $10.00 | $0.066 | $2.64 |
| `gpt-6-luna` | $0.10 | $0.50 | $0.003 | $0.13 |
| `claude-opus-5-6` *(Anthropic's default)* | $4.00 | $20.00 | $0.132 | $5.28 |
| `claude-sonnet-5-6` | $2.00 | $10.00 | $0.066 | $2.64 |
| `claude-haiku-5-5` | $0.10 | $0.50 | $0.003 | $0.13 |
| `gemini-3.8-flash` *(Gemini's default)* | $0.75 | $3.75 | $0.025 | $0.99 |

- **Expect more than that with models that think before answering.** Thinking is billed as output, and how much there is depends on the model and on `AI_EFFORT`. That's why it's worth looking at the note of your first articles.
- `gemini-3.8-flash` doubles its price on 1 January 2027. The agent already knows and will apply it from that day.
- OpenAI switches off `gpt-4o`, `gpt-4o-mini`, `gpt-4.1` and `gpt-4.1-mini` on 14 January 2027. If you use one of them, the agent warns you.

## Google

Each article is one [Serper](https://serper.dev) search, or two if the first one finds nothing. The free account comes with 2,500. The agent doesn't add that cost to the note. While the AI is down or out of credit, each run spends one search before it finds out and stops.

## Keep it cheap

1. **Set a spending limit** in your provider's console. It's the only cap that doesn't depend on this program.
2. **Fewer sources.** `SERP_NUM_RESULTADOS` is the number of pages read. Each one adds up to 2,500 characters to the prompt.
3. **Less thinking.** `AI_EFFORT=low`. If your model doesn't accept it, the agent stops sending it and says so in the log.
4. **Don't lower `AI_MAX_TOKENS`** (16,000 by default) to save money. It caps each answer, thinking included. An answer that doesn't fit is asked for again with up to 32,000, and you pay for both.
5. **Test one article at a time,** with `--articulo` or `--limite 1`. A dry run also pays for the AI and the search, but the text isn't wasted: set `DRY_RUN=false` and the row to `Pendiente`, and that same text goes up without paying again.
