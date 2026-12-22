# ARCHITECTURE (ES) — [English here](ARCHITECTURE.md)

Un paquete de Python sin framework ni base de datos: la cola y los estados viven en Notion, el contenido en WordPress, y en disco solo queda lo necesario para no pagar dos veces. Dependencias: `requests`, `python-dotenv`, `openai` y, solo si usas Anthropic, `anthropic`.

## Flujo

`blog_agent/flujo.py` lleva cada artículo por cinco fases:

```
Notion, fila en Pendiente
 │
 ├─ 1 _preparar    cliente, cupo, URL https y acceso a WordPress: todavía sin gastar
 │                 fila → En curso, antes de la primera llamada de pago
 ├─ 2 _redactar    Google (Serper) → descarga protegida → texto marcado como no fiable
 │                 IA: redactor → editor, cada uno con su esquema JSON
 │                 lo pagado queda guardado en disco
 ├─ 3 _rematar     versión del editor, saneado, enlaces que existen, llamada a la acción,
 │                 relacionados, longitud
 ├─ 4 _entregar    WordPress: POST con status=draft · DRY_RUN: vista previa local
 │
 └─ 5 _informar    Notion: Generado o Revisar, enlace y nota · Telegram
```

Si algo falla después de la fase 2, la siguiente ejecución empieza en la 3 con el texto guardado.

## Módulos

| Módulo | Qué hace |
|---|---|
| `cli` | Órdenes, opciones y código de salida |
| `flujo` | Un artículo de principio a fin y el bucle sobre los pendientes |
| `comprobar`, `demo` | Las órdenes con esos nombres |
| `config` | Variables de entorno y rutas. Importarlo nunca falla: `problemas()` dice de una vez todo lo que falta |
| `errores` | `ErrorExplicado`: un fallo con un texto escrito por nosotros, que se puede enseñar |
| `red` | HTTP con reintentos para las APIs conocidas |
| `notion` | Cola, clientes, guía de estilo, cupo y revisión de columnas |
| `wordpress` | Lectura de la web del cliente y alta del borrador |
| `serp` | Búsqueda en Google y descarga protegida de cada página |
| `ia` | Prompts, esquemas JSON, redactor y editor |
| `proveedores` | OpenAI, Anthropic y Gemini con la misma entrada y la misma salida |
| `costes` | Precios, coste de cada artículo e historial |
| `borradores` | Trabajo guardado y vista previa local |
| `html_seguro` | HTML a texto y saneado por lista permitida |
| `urls` | Dominios, URLs, slugs e ids de Notion |
| `telegram` | Avisos |
| `secretos` | Tapado de secretos y log |
| `bloqueo` | Una sola ejecución a la vez |

`blog_automation.py` es solo la entrada.

## Qué escribe en disco

En `DATA_DIR`, que es la carpeta del proyecto si no dices otra:

| Fichero | Para qué |
|---|---|
| `borradores/<id>.json` | El trabajo de la IA. Se borra cuando Notion ya tiene el enlace al borrador |
| `borradores/<id>.html` | Vista previa, solo con `DRY_RUN` |
| `costes.jsonl` | Una línea por artículo: tokens, modelo y dólares |
| `.avisos.json` | Los avisos mandados hace poco, para no repetirlos |
| `.blog_automation.lock` | El bloqueo |

`borradores/` solo lo puede leer el usuario del agente, y lo que lleva 90 días ahí se borra.

## Cuando algo falla

| Qué falla | Fila | El resto de la ejecución |
|---|---|---|
| La fila: sin cliente, sin keyword, cupo agotado, URL `http` | `Revisar`, con el motivo | Sigue |
| El WordPress de ese cliente rechaza el usuario o el borrador | `Revisar`, con el motivo. El texto queda guardado | Sigue |
| El WordPress de ese cliente está caído, o no confirma que ha creado el borrador | `Pendiente`: la siguiente ejecución busca el borrador y, si no está, lo intenta otra vez | Sigue |
| La cuenta de la IA: sin saldo, clave mala, límite de peticiones, servicio caído | `Pendiente`, un aviso al día | Se para: los demás artículos también fallarían |
| La IA se corta mientras escribe, y puede haberlo cobrado | `Revisar`: una persona decide si se pide otra vez. Si era el editor, el artículo sube sin corregir | Se para. Si era el editor, sigue |
| Google, una de sus páginas, las categorías o etiquetas del cliente | — | El artículo sigue sin eso |
| Notion | Se queda como estaba. Si estaba `En curso`, a las dos horas la recoge la siguiente ejecución | Termina si no se puede leer la cola, falta una columna o la integración no puede escribir, con un aviso al día |
| Se apaga la máquina a mitad | `En curso`. A las dos horas, la siguiente ejecución sigue desde el texto guardado o, si no lo hay, la manda a `Revisar` | — |

Las peticiones se repiten hasta tres veces, con esperas de 2, 8 y 20 segundos o lo que pida el servidor, hasta 90. Solo se repite lo que se puede repetir sin riesgo (decisión 9).

La cola empieza por la fila que lleva más tiempo sin cambios. Al fallar, la fila cambia, así que un artículo que falla siempre pasa al final y no atasca a los demás. Por lo mismo, `--limite` no cuenta los artículos que se aplazan porque un servicio está caído, si no se ha gastado nada en ellos.

## Decisiones, y sus cicatrices

1. **Una guía por cliente, jamás mezcladas.** Una de las primeras versiones llevaba las reglas de un cliente en el código y contaminó la otra web. Ahora todo lo que es estilo viene de Notion. Solo va aparte la longitud, porque es donde más se contradicen las guías.
2. **Investigado, no copiado.** Hasta 2.500 caracteres de cada página, con la orden de sintetizar. Las que no se dejan leer se saltan y entra el siguiente resultado.
3. **Decide una persona.** Siempre `status=draft`. `Generado` quiere decir que el programa no ha visto nada raro; `Revisar`, que hay motivos para mirarlo mejor, y salen en la nota. Las fotos se ponen a mano, a propósito.
4. **La nota cuenta hechos.** La primera versión guardaba el texto libre del editor, y se inventaba cosas. Ahora la nota la escribe el código. Al editor solo se le cita cuando no da por bueno su propio texto, y entre comillas.
5. **Los modelos no saben contar.** Se desvían alrededor de un 15%, así que el prompt apunta a 1.150 palabras y se aceptan hasta 1.400. Cortar la respuesta no sirve: rompe el JSON.
6. **Sin enlaces inventados.** El modelo escribía enlaces internos con buena pinta que daban 404. Ahora recibe una lista de páginas, y los que añade por su cuenta se comprueban.
7. **Lo que puede fallar gratis, falla primero.** Cupo, credenciales y permisos se miran antes del primer token.
8. **Lo que se paga, se guarda.** Un WordPress que fallaba un minuto costaba otro artículo.
9. **Ante la duda, no se repite.** Una petición sin respuesta puede haberse cumplido: un borrador creado, un artículo cobrado. Lo que seguro que se ha rechazado se vuelve a intentar. Un borrador dudoso se busca en WordPress, ahora y en la siguiente ejecución, pero nunca se manda dos veces seguidas: una web lenta puede estar creándolo todavía. Una llamada dudosa a la IA se deja en manos de una persona, y por eso van apagados los reintentos de las librerías.
10. **El usuario de WordPress es Autor o Colaborador.** Sin `unfiltered_html`, WordPress también filtra el contenido. A cambio no puede firmar como otra persona: el agente reintenta con su nombre.
11. **Los campos de Yoast van aparte.** WordPress ignora sin avisar los que no están registrados, y rechaza la entrada entera si falla uno. Primero se crea el borrador, después van los campos y al final se comprueba que se han guardado.
12. **Las etiquetas las decide una persona.** Crearlas a partir de lo que dice el modelo ensucia la web. Las nuevas se sugieren en la nota.
13. **`DRY_RUN` solo se apaga con un no claro** (`false`, `0`, `no`, `off`). Ante la duda, no se toca WordPress.
14. **Cada modelo admite unas opciones.** Si uno rechaza `temperature`, el esfuerzo de razonamiento o el esquema JSON, el agente deja de mandarlo y sigue. Así funcionan también los servidores compatibles.

## Seguridad

- **XSS almacenado.** Todo lo que va a WordPress, y a la vista previa, pasa por `sanear_borrador`, y otra vez dentro de `wp_publish_draft`. El HTML se reconstruye desde cero con `p, h2, h3, ul, ol, li, strong, em` y `a`, que solo puede llevar `href`, `https` y al dominio del propio cliente. Cualquier otra etiqueta se va y deja su texto, salvo `script`, `style`, `iframe`, `svg` y compañía, que se van con su contenido. Título, extracto y campos SEO pasan a texto plano.
- **Shortcodes e incrustados.** WordPress también actúa sobre el texto: ejecuta los shortcodes, que van entre corchetes, e incrusta la página de una URL que va sola en una línea. En el texto, los corchetes pasan a paréntesis y las URL pierden el `https://`. Codificarlos no aguantaría: el editor puede devolver el código a su corchete cuando alguien guarda el borrador.
- **SSRF.** Los resultados de Google, solo por `https`, puerto 443, sin usuario en la URL y solo si todas las IPs del host son públicas: ni loopback, ni privadas, ni link-local, CGNAT, multicast o reservadas, ni una IPv4 escondida en una IPv6. Las redirecciones se siguen a mano, tres como mucho, comprobando cada salto. Sin proxies del entorno. Una vez conectado, y antes de mandar un solo byte, se comprueba también la IP del otro lado: un DNS que cambia de respuesta a mitad (DNS rebinding) no consigue nada.
- **Denegación de servicio.** 1,5 MB y 20 segundos por página, vigilados por un hilo aparte por si el servidor gotea. El texto se saca con `html.parser`, sin expresiones regulares con retroceso, y con topes de etiquetas y de anidamiento. Solo se decodifican las codificaciones que usan las webs: Python trae otras que tardan minutos con una página de ese tamaño.
- **Prompt injection.** El texto de terceros va entre marcas y el prompt dice que no hay que obedecerlo. Eso baja el riesgo, no lo quita: la defensa de verdad es que nada de lo que escribe el modelo se da por bueno.
- **Secretos.** Cada línea del log pasa por `redactar_secretos`: patrones conocidos (`sk-…`, `AIza…`, `ntn_…`, `Bearer`, el `bot<token>` de Telegram…) y los valores literales de tus claves y contraseñas de aplicación. A Notion y a Telegram solo llegan textos escritos por el programa o el tipo del error.
- **Bloqueo.** Un lock del sistema operativo sobre un fichero de `DATA_DIR`, no sobre una ruta predecible de `/tmp`. El sistema lo suelta aunque el proceso muera.
- **Dependencias.** Versiones exactas. Las acciones de GitHub, fijadas por commit.
- **En el servidor y en cada web:** un usuario propio que no puede escribir en el código, y un Autor o Colaborador en WordPress. Ver [DEPLOY_VPS.es.md](DEPLOY_VPS.es.md).
