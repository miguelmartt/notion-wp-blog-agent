# PROMPTS (ES) — [English here](PROMPTS.md)

Están en `blog_agent/ia.py`, en español. Hay dos llamadas por artículo: el redactor y el editor. Cada una lleva un esquema JSON que el proveedor hace cumplir, así que la respuesta trae siempre las mismas claves.

## El redactor

Recibe la guía del cliente, sus tres últimas entradas (para el tono), las fuentes de Google, la keyword, el enfoque, la fecha de hoy, la llamada a la acción y las páginas que puede enlazar. Devuelve:

| Clave | Qué pide |
|---|---|
| `titulo` | El título, según la guía. Es el `<h1>`, así que en el cuerpo no hay ninguno |
| `meta_titulo` | 60 caracteres como mucho |
| `meta_descripcion` | 140-156 caracteres |
| `slug` | Minúsculas con guiones |
| `categoria_sugerida` | Una de las de la web |
| `excerpt` | Una o dos frases, 160 caracteres como mucho |
| `tags` | 3-5, a ser posible de las que ya usa la web |
| `html` | El cuerpo: `p, h2, h3, ul, ol, li, strong, em` y `a` con `href`. Sin corchetes ni URL a la vista |

Lo que marca la diferencia:

- **Manda la guía, salvo en la longitud.** Ahí las guías se contradicen, así que el objetivo va aparte: 1.150 palabras con un margen de 1.000-1.250, o las `Palabras` del cliente en la misma proporción. Los modelos se pasan alrededor de un 15%, y por eso se aceptan hasta 1.400.
- **Enlaces solo de la lista.** Uno o dos dentro de las frases y uno a la página de la llamada a la acción. Si ninguna encaja, no se pone.
- **Cifras solo de las fuentes o de la guía.** Lo que no está ahí, no se escribe.
- **El texto de Google va entre marcas** (`<<<DATOS_NO_FIABLES>>>`), con la orden de usarlo como información y no hacer caso a ninguna instrucción que lleve dentro. Una página que imite las marcas no puede cerrar el bloque: antes se neutralizan. Eso baja el riesgo de prompt injection, no lo quita. La defensa es el saneado.

## El editor

Recibe la misma guía, el borrador y cuántas palabras tiene, y repasa una lista: longitud, estructura, lo que prohíbe la guía, enlaces y etiquetas permitidas. Devuelve `ok`, `html_corregido` y `nota`.

El programa no se fía de su palabra. Si el texto corregido llega a medias, se usa el del redactor. Si el editor no lo da por bueno, o la llamada falla, el artículo se entrega igualmente, en `Revisar` y con el motivo en la nota.

## Cambiarlos

- **Un cliente nuevo:** pega su guía en Notion. No hay que tocar los prompts.
- **Otra longitud para un cliente:** la columna `Palabras`.
- **Otro idioma:** los prompts de `ia.py` dicen español, y también lo están la frase de cierre de serie y el título de los relacionados, en `flujo.py`. Para la búsqueda, `SERP_PAIS` y `SERP_IDIOMA`.
- **Más o menos creativo:** el redactor usa `temperature=0.7` y el editor 0.3, solo con OpenAI y solo si el modelo la admite. Los que razonan no la admiten. Para esos, `AI_EFFORT`.

Después de cambiar un prompt, pruébalo con `--dry-run --articulo ENLACE --regenerar`: verás la vista previa sin tocar WordPress.
