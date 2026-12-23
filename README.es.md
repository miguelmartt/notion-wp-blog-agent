# notion-wp-blog-agent

[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE) [![Python](https://img.shields.io/badge/Python-3.9+-37734A?logo=python&logoColor=white)](https://www.python.org/) [![CI](https://github.com/miguelmartt/notion-wp-blog-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/miguelmartt/notion-wp-blog-agent/actions/workflows/ci.yml)

**🌐 [English](README.md)** · Español

Agente de blog de Notion a WordPress con IA: investiga en Google, sigue la guía de estilo de cada cliente y deja borradores que revisa una persona.

Añades una fila en **Notion** con el cliente, la keyword y el enfoque. Un cron lee los primeros resultados de Google, escribe el artículo con **IA** en dos pasadas (redactor y editor), lo deja en **WordPress como borrador** (título y descripción SEO, slug, extracto, categoría, etiquetas, enlaces internos) y te avisa por **Telegram** con el enlace para editarlo. Lo revisas, pones la foto y publicas.

> **El agente redacta, tú decides.** Nunca publica. Y empieza seguro: con `DRY_RUN=true` escribe el artículo, pero solo deja una vista previa en tu disco.

Escribe en español, y también están en español los prompts, las columnas de Notion y los mensajes.

## Pruébalo en un minuto

Sin cuentas, sin claves y sin red:

```bash
git clone https://github.com/miguelmartt/notion-wp-blog-agent.git
cd notion-wp-blog-agent
python3 -m venv venv && source venv/bin/activate   # Windows: python -m venv venv y venv\Scripts\activate
pip install -r requirements.txt
python blog_automation.py demo
```

Mejor con Python 3.10 o posterior. Con 3.9 funciona, pero `requests` y `urllib3` ya no publican arreglos de seguridad para esa versión.

La demo ejecuta el programa de verdad con un artículo para un taller de bicis inventado. Solo son de ejemplo las respuestas de fuera: Notion, Google, la IA, WordPress y Telegram. Una de las webs que lee esconde instrucciones para la IA, y la de la demo pica a propósito. Esta es la nota que deja el agente en Notion:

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

Y este es el artículo, tal como llegaría a WordPress:

![Vista previa del artículo de la demo: un panel con la URL, el título SEO, la descripción SEO, el extracto, la categoría y las etiquetas, y debajo el artículo](docs/img/demo.png)

## Qué hace

- **Investiga antes de escribir.** Lee los primeros resultados de Google que se dejan leer (tres si no dices otra cosa, a través de [Serper](https://serper.dev)) y se los da al modelo como material de consulta.
- **Sigue la guía de cada cliente.** Cada web tiene su guía de estilo en su página de Notion, y el modelo solo recibe esa.
- **Enlaza a páginas que existen.** El modelo recibe la lista de entradas que puede enlazar, y el agente comprueba cualquier otro enlace antes de subir el borrador. Las categorías y las etiquetas solo se usan si la web ya las tiene.
- **Señala lo que tiene que mirar una persona.** Longitud fuera de lo pedido, enlaces o HTML quitados, un editor que no lo da por bueno: la fila acaba en `Revisar`, con cada motivo en la nota.
- **No pierde lo que ya has pagado.** El texto queda guardado en disco. Si fallan WordPress o Notion, la siguiente ejecución sigue desde ahí en vez de volver a pagar la IA. Una llamada que puede estar cobrada, o un borrador que puede estar ya creado, nunca se repite a ciegas.
- **Dice lo que ha costado cada artículo,** a partir de los tokens que devuelve la API, y lo suma por mes y cliente.
- **Funciona sin nadie delante.** Cupo mensual por cliente, una sola ejecución a la vez, reintentos con espera, códigos de salida para tu monitor y como mucho un aviso al día de un fallo que se repite.
- **Desconfía de lo que lee.** El modelo lee webs de terceros, así que su salida se trata como hostil. Más en [Seguridad](#seguridad).

## Puesta en marcha

1. Crea las dos bases de Notion: [`docs/NOTION_SETUP.es.md`](docs/NOTION_SETUP.es.md).
2. Rellena la configuración y una contraseña de aplicación de WordPress por web:

   ```bash
   cp .env.example .env
   cp wp_credentials.example.json wp_credentials.json
   ```

3. Compruébalo todo. No escribe ni gasta nada:

   ```bash
   python blog_automation.py comprobar
   ```

4. Pon una fila en `Pendiente` y lánzalo. Usa la IA de verdad, y eso cuesta dinero, pero solo deja una vista previa en tu disco:

   ```bash
   python blog_automation.py
   ```

5. Pon `DRY_RUN=false` para que cree borradores de verdad y mételo en el cron: [`docs/DEPLOY_VPS.es.md`](docs/DEPLOY_VPS.es.md).

¿Algo no funciona? [`docs/TROUBLESHOOTING.es.md`](docs/TROUBLESHOOTING.es.md).

## Órdenes

| `python blog_automation.py …` | |
|---|---|
| *(nada)* | Genera los artículos pendientes. Es lo que lanza el cron |
| `--articulo ENLACE` | Solo ese artículo: su enlace de Notion o su id |
| `--limite N` | Como mucho N artículos en esta ejecución |
| `--dry-run` | Simula aunque `.env` diga `DRY_RUN=false` |
| `--regenerar` | No usa el texto guardado: lo escribe otra vez y vuelve a pagar |
| `comprobar` | Revisa la configuración, las columnas de Notion, el acceso a cada WordPress, la clave de la IA y Telegram |
| `demo` | La ejecución con datos de ejemplo de más arriba |
| `costes` | Lo que ha costado la IA, por mes y cliente |

Código de salida: `0` todo bien, `1` algo ha fallado, `2` falta configuración.

## Elige la IA

| `AI_PROVIDER` | Modelo de serie | Clave | Conviene saber |
|---|---|---|---|
| `openai` *(de serie)* | `gpt-5.4` | `OPENAI_API_KEY` | También valen servidores compatibles, con `OPENAI_BASE_URL` |
| `anthropic` | `claude-opus-5-6` | `ANTHROPIC_API_KEY` | Necesita `pip install -r requirements-anthropic.txt`. No está disponible para organizaciones con retención cero de datos: ahí, `claude-opus-5-5` |
| `gemini` | `gemini-3.8-flash` | `GEMINI_API_KEY` | En el nivel gratuito Google puede usar lo que envías para mejorar sus productos: para trabajo de clientes, usa un proyecto de pago |

Cualquier otro modelo suyo va en `OPENAI_MODEL`, `ANTHROPIC_MODEL` o `GEMINI_MODEL`. Precios y qué esperar por artículo: [`docs/COSTS.es.md`](docs/COSTS.es.md).

## Cómo funciona

1. **Tú pides.** Una fila en `Artículos` con el cliente, `Keyword`, `Enfoque` y estado `Pendiente`.
2. **Comprueba antes de gastar.** El cupo, la URL del cliente y el acceso a WordPress. Después, la fila pasa a `En curso`.
3. **Investiga y escribe.** Descarga los resultados de Google, los limpia y los pasa marcados como datos no fiables. Una pasada escribe el artículo y otra lo corrige con la guía de ese cliente delante.
4. **Deja el borrador.** Sanea el HTML, quita los enlaces a páginas que no existen, añade la llamada a la acción y los artículos relacionados, y crea la entrada con `status=draft`.
5. **Tú revisas.** La fila acaba en `Generado`, o en `Revisar` con los motivos, y por Telegram llega el enlace para editar el borrador.

Diseño y decisiones: [`docs/ARCHITECTURE.es.md`](docs/ARCHITECTURE.es.md). Los prompts: [`docs/PROMPTS.es.md`](docs/PROMPTS.es.md).

## Dar de alta un cliente

1. Pide la URL de la web, el cupo mensual y su guía de estilo. Hay una plantilla en [`guides/style-guide.example.es.md`](guides/style-guide.example.es.md).
2. Crea su fila en `Clientes`, con la guía pegada dentro de la página, y un usuario de WordPress con rol Autor o Colaborador. Su contraseña de aplicación va en `wp_credentials.json`.
3. Lanza `python blog_automation.py comprobar` y prueba con un artículo. No hay que tocar código.

## Estructura

```
blog_automation.py      # entrada: lo que lanza el cron
blog_agent/             # el programa, un módulo por responsabilidad (mapa en docs/ARCHITECTURE.es.md)
guides/                 # plantilla de guía de estilo, en los dos idiomas
tests/                  # tests sin red: python -m unittest discover -s tests
docs/                   # NOTION_SETUP, DEPLOY_VPS, ARCHITECTURE, PROMPTS, COSTS, TROUBLESHOOTING
```

## Seguridad

- **Lo que escribe el modelo es hostil hasta que se limpia.** Un saneado por lista permitida reconstruye el HTML justo antes de enviarlo: solo `p, h2, h3, ul, ol, li, strong, em` y `a`, con enlaces solo al dominio `https` del propio cliente. También desactiva los shortcodes y las URL sueltas, que WordPress ejecutaría o incrustaría. Todo lo que quita sale en la nota.
- **Las descargas no llegan a tu red.** Los resultados de Google solo se bajan por `https` y de IPs públicas. Se vuelve a comprobar cada redirección, y también la IP a la que se conecta de verdad. Hay topes de tamaño y de tiempo.
- **Los secretos no se ven.** Se tapan en el log, en Notion y en Telegram, y los errores nunca enseñan un texto que pueda llevar un token.
- **Mínimo privilegio.** Una contraseña de aplicación por web, una integración de Notion que solo ve dos bases y un agente que corre con su propio usuario y no puede cambiar su propio código.

Haz también esto en cada web, paso a paso en [`docs/DEPLOY_VPS.es.md`](docs/DEPLOY_VPS.es.md):

- **Un usuario de WordPress solo para el agente, con rol Autor o Colaborador.** Ninguno tiene `unfiltered_html`, así que WordPress filtra lo que recibe como segunda capa. Nunca un Administrador.
- **`define('DISALLOW_UNFILTERED_HTML', true);`** en `wp-config.php`, para que ni la contraseña filtrada de un administrador pueda guardar un script.
- **Solo URLs `https://`.** El agente rechaza `http`, donde la contraseña viajaría en claro.

En este repo no hay hosts, tokens ni contenido de clientes de verdad. Los tuyos van en `.env` y `wp_credentials.json`, que git ignora.

## Licencia

[MIT](LICENSE) © 2026 VerticeDev. Úsalo, modifícalo y compártelo; se agradece la atribución. Sin garantía.
