# TROUBLESHOOTING (ES) — [English here](TROUBLESHOOTING.md)

Empieza por aquí. Lo revisa todo sin escribir ni gastar nada, y cada línea marcada como `FALLA` dice qué hay que arreglar:

```bash
python blog_automation.py comprobar
```

Los títulos de abajo son lo que verás en la nota, en Telegram o en el log.

## Notion

### `Notion no encuentra la página o la base: compártela con la integración`
La integración no ve esa base. Comparte las dos con ella: `•••` → *Conexiones*. Si ya lo están, mira `NOTION_ARTICULOS_DB_ID`.

### `Notion no acepta NOTION_TOKEN`
El token está revocado o incompleto. Cópialo otra vez de la integración.

### `La integración de Notion no tiene permiso para esto`
Le falta la capacidad de *actualizar contenido*. Los artículos esperan en `Pendiente` hasta que la tenga.

### `Falta la propiedad «…»` o `tiene que ser de tipo …`
Falta una columna, le han cambiado el nombre o es de otro tipo. Están todas en [NOTION_SETUP.es.md](NOTION_SETUP.es.md). Los artículos esperan en `Pendiente` hasta que lo arregles.

### `El borrador ya está en WordPress (…), pero no puedo apuntarlo en Notion`
El artículo está terminado y el enlace va en el mensaje. La siguiente ejecución lo apunta en Notion, sin generarlo otra vez.

### La fila se queda en `En curso`
La ejecución se cortó: un reinicio, falta de memoria… A las dos horas la recoge la siguiente: sigue desde el texto guardado o manda la fila a `Revisar`. Si tienes prisa, mira que no haya un borrador en WordPress y ponla en `Pendiente`.

### `Cupo mensual alcanzado (10/10)`
No es un error. Sube `Cupo/mes` o vuelve a poner la fila en `Pendiente` el mes que viene. Si el cliente no tiene límite, deja la celda vacía: `0` quiere decir ninguno.

## WordPress

### `no acepta el usuario o la contraseña de aplicación`
La contraseña de aplicación está revocada o es de otro usuario. Crea una nueva y pégala en `wp_credentials.json`. Si WordPress no enseña ese apartado, puede que lo haya desactivado un plugin de seguridad: Wordfence tiene un ajuste para eso.

### `no recibe la contraseña: el servidor descarta la cabecera Authorization`
La contraseña está bien, pero no llega a WordPress. Pasa con Apache y PHP como CGI o FastCGI. Añade esto al `.htaccess` de la web, encima del bloque de WordPress:

```apache
SetEnvIf Authorization "(.*)" HTTP_AUTHORIZATION=$1
```

### `no deja crear entradas a ese usuario`
Su rol no puede escribir entradas: es un Suscriptor, por ejemplo. Dale el rol Autor o Colaborador.

### `bloquea la API REST (403)`
Algo que hay delante de WordPress dice que no: un plugin de seguridad, el cortafuegos del hosting o Cloudflare. Deja pasar las peticiones de la IP de tu servidor a `/wp-json/`.

### `redirige a https://…`
La URL de verdad es otra, normalmente con o sin `www`. Usa esa en Notion y en `wp_credentials.json`: con una redirección, el borrador se perdería por el camino.

### `no ha confirmado si ha creado el borrador`
La web ha fallado o ha tardado más de un minuto justo entonces. El texto sigue guardado. La siguiente ejecución busca el borrador y solo lo crea si no está, así que no habrá dos. Si se repite, mira los errores y el límite de tiempo de PHP en esa web.

### `rechaza el borrador (4xx)`
El motivo que da WordPress está en el log. El texto sigue guardado: arréglalo, pon la fila en `Pendiente` y sube sin volver a pagar.

### `El certificado https de … no es válido`
Ha caducado o es de otro dominio. El agente no manda una contraseña sin uno válido. Renuévalo y pon la fila en `Pendiente`.

### `corchetes o URL sueltas que WordPress podría ejecutar o incrustar`
El texto llevaba corchetes, que WordPress puede tomar por un shortcode, o una URL escrita tal cual. Los corchetes son ahora paréntesis y la URL ha perdido el `https://`. Si al artículo le hacen falta, vuelve a ponerlos a mano.

### `Meta Yoast no guardado, ponlo a mano`
La web no deja que la API escriba esos dos campos. Los textos están en la nota. Para que se guarden, añade el código que hay en [DEPLOY_VPS.es.md](DEPLOY_VPS.es.md).

### El borrador no lo firma el autor que he puesto
Un Autor o un Colaborador no puede firmar como otra persona. Cambia el autor al publicar. No le subas el rol solo por eso: un Editor puede guardar HTML sin filtrar. Si el log dice `coincidencias exactas`, el nombre de `AUTHOR_MAP_JSON` no es exactamente el nombre público del usuario, o esa persona todavía no ha publicado nada.

### `Tags sugeridas que no existen en WP`
No es un error. Crea en WordPress las que encajen y añádelas al borrador.

## IA

### `No queda saldo en …, o has llegado a tu límite de gasto`
Recarga la cuenta de tu proveedor o sube el límite que pusiste ahí. Los artículos esperan en `Pendiente`.

### `ha llegado al límite de peticiones` o `está fallando ahora`
No hay que hacer nada: el agente lo reintenta por su cuenta y, si no basta, los artículos esperan en `Pendiente` a la siguiente ejecución. Si llegas al límite todos los días, el de tu cuenta se queda corto para ese modelo.

### `no ha terminado de responder (…) y puede haberlo cobrado`
Se ha cortado la conexión, o se ha acabado el tiempo, mientras el modelo escribía. El agente no lo pide otra vez por su cuenta, porque podrías pagarlo dos veces. Pon la fila en `Pendiente` para intentarlo de nuevo. Si se repite, el modelo tarda demasiado: prueba con un `AI_EFFORT` más bajo.

### `no acepta la clave` o `no tiene permiso para usar …`
Mira la clave del proveedor que hay en `AI_PROVIDER`, y si tu cuenta tiene acceso a ese modelo.

### `no tiene el modelo …`
El nombre está mal o han retirado el modelo. Elige otro en `OPENAI_MODEL`, `ANTHROPIC_MODEL` o `GEMINI_MODEL`.

### `no cabe en … tokens, sube AI_MAX_TOKENS`
La respuesta no ha cabido, ni a la segunda. En los modelos que piensan, eso también cuenta. Si vienes de la 1.1, borra `OPENAI_MAX_TOKENS=3500` de `.env`: es poco para los modelos de ahora.

### `Falta la librería anthropic`
`pip install -r requirements-anthropic.txt`, dentro del venv.

### `se ha negado a escribir este artículo` o `El filtro de contenido …`
El modelo no quiere saber nada de ese tema. Cambia el enfoque o escríbelo tú.

### `el editor (la IA) no lo da por bueno`
La segunda pasada dice que no ha podido dejarlo como pide la guía. Si pasa con todos los artículos de un cliente, lo más probable es que su guía se contradiga o pida algo que el programa no deja, como tablas o imágenes.

### Se pasa de largo o se queda corto
Los modelos no cuentan, estiman. Si se desvía siempre hacia el mismo lado, mueve `Palabras` hacia el otro.

## Google

### `0 fuentes de Google`
`comprobar` dice si está `SERPER_API_KEY`. Si está, mira el saldo en la consola de Serper y los avisos del log. El artículo se escribe igual, sin investigar. Si la clave está puesta, eso también lo manda a `Revisar`.

### `No pude descargar …`
Es solo un aviso: entra el siguiente resultado. Muchas webs bloquean a los bots (403). `URLNoPermitida` quiere decir que la página no es `https`, no es HTML o lleva a una dirección interna.

## El programa

### No crea borradores: solo deja una vista previa
`DRY_RUN` está activado, que es como viene. Solo lo apagan `false`, `0`, `no` u `off`. El texto no se pierde: cámbialo, pon la fila en `Pendiente` y sube sin volver a pagar.

### `Otra ejecución en curso (lock …), salgo`
La anterior no ha terminado. No hay que hacer nada. Si se repite todo el día, mira qué está haciendo ese proceso.

### `No puedo escribir en …: revisa DATA_DIR y sus permisos`
El usuario que lanza el agente no puede escribir en su carpeta de datos. Ver [DEPLOY_VPS.es.md](DEPLOY_VPS.es.md).

### `Error: ConnectionError. Detalle en el log del servidor`
Un error que el programa no esperaba. A Notion y a Telegram solo llega su tipo, porque el texto podría llevar un token. El log lo tiene entero, con los secretos tapados.

### `ModuleNotFoundError`
Has lanzado el Python del sistema en vez del del venv: `./venv/bin/python blog_automation.py`.

### Telegram no dice nada
El bot no puede escribirte primero. Abre el chat y mándale cualquier mensaje, o añádelo al grupo, y lanza `comprobar`. Hacen falta las dos variables: con una sola no hay avisos, y el log lo dice.
