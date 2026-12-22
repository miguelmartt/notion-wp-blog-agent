# COSTS (ES) — [English here](COSTS.md)

El agente no estima. Suma los tokens que devuelve cada llamada a la IA, también los que el modelo gasta en pensar, y los multiplica por el precio que hay en `blog_agent/costes.py`. El resultado sale en la nota de cada artículo, como `0,095 $ (gpt-5.4)`, y con esta orden:

```bash
python blog_automation.py costes
```

```
Mes      Cliente              Artículos          IA   Por artículo
2026-11  https://example.com          9     0,847 $        0,094 $
2026-12  https://example.com         12      1,16 $        0,097 $
2026-12  https://example.org          4     0,413 $        0,103 $
```

Esas cifras son de ejemplo. Las tuyas salen de `costes.jsonl`, en `DATA_DIR`.

¿Tienes otro precio, o un modelo que no está en la tabla? Ponlo en `.env`, en dólares por millón de tokens: entrada, entrada en caché y salida.

```bash
AI_PRECIO=2.5,0.25,15
```

Si no se conoce el precio, la nota dice los tokens. Una respuesta que se corta a mitad no entra en la suma, porque la API no llega a decir lo que ha gastado.

## Qué esperar

Como referencia, en producción con la versión 1.0 un artículo gastaba unos 8.000 tokens de entrada y 5.000 de salida. La entrada es la guía del cliente, tres de sus entradas y tres fuentes de Google. La salida, el borrador más la versión del editor.

Con los precios de lista del 22 de diciembre de 2026, sin impuestos:

| Modelo | Entrada, 1M | Salida, 1M | Un artículo | 40 artículos |
|---|---|---|---|---|
| `gpt-5.4` *(de serie)* | $2.50 | $15.00 | $0.095 | $3.80 |
| `gpt-5.4-mini` | $0.75 | $4.50 | $0.029 | $1.14 |
| `gpt-6.2-sol` | $2.00 | $10.00 | $0.066 | $2.64 |
| `gpt-6-luna` | $0.10 | $0.50 | $0.003 | $0.13 |
| `claude-opus-5-6` *(de serie en Anthropic)* | $4.00 | $20.00 | $0.132 | $5.28 |
| `claude-sonnet-5-6` | $2.00 | $10.00 | $0.066 | $2.64 |
| `claude-haiku-5-5` | $0.10 | $0.50 | $0.003 | $0.13 |
| `gemini-3.8-flash` *(de serie en Gemini)* | $0.75 | $3.75 | $0.025 | $0.99 |

- **Con los modelos que piensan antes de contestar, cuenta con más.** Lo que piensan se cobra como salida, y cuánto es depende del modelo y de `AI_EFFORT`. Por eso merece la pena mirar la nota de tus primeros artículos.
- `gemini-3.8-flash` dobla su precio el 1 de enero de 2027. El agente ya lo sabe y lo aplicará desde ese día.
- OpenAI apaga `gpt-4o`, `gpt-4o-mini`, `gpt-4.1` y `gpt-4.1-mini` el 14 de enero de 2027. Si usas uno de ellos, el agente te avisa.

## Google

Cada artículo es una búsqueda en [Serper](https://serper.dev), o dos si la primera no encuentra nada. La cuenta gratuita trae 2.500. El agente no suma ese coste en la nota. Mientras la IA esté caída o sin saldo, cada ejecución gasta una búsqueda antes de enterarse y parar.

## Que no se dispare

1. **Pon un límite de gasto** en la consola de tu proveedor. Es el único tope que no depende de este programa.
2. **Menos fuentes.** `SERP_NUM_RESULTADOS` es el número de páginas que lee. Cada una añade hasta 2.500 caracteres al prompt.
3. **Menos pensar.** `AI_EFFORT=low`. Si tu modelo no lo admite, el agente deja de mandarlo y lo dice en el log.
4. **No bajes `AI_MAX_TOKENS`** (16.000 de serie) para ahorrar. Es el tope de cada respuesta, con lo que piensa incluido. Una respuesta que no cabe se pide otra vez con hasta 32.000, y pagas las dos.
5. **Prueba de uno en uno,** con `--articulo` o `--limite 1`. Una simulación también paga la IA y la búsqueda, pero el texto no se tira: pon `DRY_RUN=false` y la fila en `Pendiente`, y sube ese mismo texto sin volver a pagar.
