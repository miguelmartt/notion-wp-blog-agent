# TROUBLESHOOTING

Start here. It checks everything without writing or spending anything, and each line marked `FALLA` says what to fix:

```bash
python blog_automation.py comprobar
```

The program speaks Spanish. The titles below are what you'll find in the note, on Telegram or in the log.

## Notion

### `Notion no encuentra la página o la base: compártela con la integración`
The integration doesn't see that database. Share both with it: `•••` → *Connections*. If they are shared, look at `NOTION_ARTICULOS_DB_ID`.

### `Notion no acepta NOTION_TOKEN`
The token was revoked or isn't complete. Copy it again from the integration.

### `La integración de Notion no tiene permiso para esto`
It lacks the *Update content* capability. The articles wait in `Pendiente` until it has it.

### `Falta la propiedad «…»` or `tiene que ser de tipo …`
A column is missing, was renamed or has another type. They are all in [NOTION_SETUP.md](NOTION_SETUP.md). The articles wait in `Pendiente` until you fix it.

### `El borrador ya está en WordPress (…), pero no puedo apuntarlo en Notion`
The article is finished, and the link is in the message. The next run writes it down in Notion, without generating it again.

### The row stays in `En curso`
The run was cut short: a reboot, no memory left… Two hours later the next run picks it up: it carries on from the saved text or sends the row to `Revisar`. If you're in a hurry, make sure there's no draft in WordPress and set it to `Pendiente`.

### `Cupo mensual alcanzado (10/10)`
Not an error. Raise `Cupo/mes`, or set the row back to `Pendiente` next month. If the client has no limit, leave the cell empty: `0` means none.

## WordPress

### `no acepta el usuario o la contraseña de aplicación`
The application password was revoked or belongs to another user. Create a new one and paste it in `wp_credentials.json`. If WordPress doesn't show that section, a security plugin may have switched it off: Wordfence has a setting for it.

### `no recibe la contraseña: el servidor descarta la cabecera Authorization`
The password is right but never reaches WordPress. It happens with Apache and PHP as CGI or FastCGI. Add this to the site's `.htaccess`, above WordPress's block:

```apache
SetEnvIf Authorization "(.*)" HTTP_AUTHORIZATION=$1
```

### `no deja crear entradas a ese usuario`
Its role can't write posts: a Subscriber, for example. Give it the Author or Contributor role.

### `bloquea la API REST (403)`
Something in front of WordPress says no: a security plugin, the hosting's firewall or Cloudflare. Let through the requests from your server's IP to `/wp-json/`.

### `redirige a https://…`
The site's real URL is another one, usually with or without `www`. Use that one in Notion and in `wp_credentials.json`: on a redirect, the draft would be lost along the way.

### `no ha confirmado si ha creado el borrador`
The site failed or took over a minute just then. The text stays saved. The next run looks for the draft and only creates it if it isn't there, so there won't be two. If it keeps happening, look at the site's PHP errors and time limit.

### `rechaza el borrador (4xx)`
WordPress's reason is in the log. The text stays saved: fix it, set the row to `Pendiente` and it goes up without paying again.

### `El certificado https de … no es válido`
It has expired or belongs to another domain. The agent doesn't send a password without a valid one. Renew it and set the row to `Pendiente`.

### `corchetes o URL sueltas que WordPress podría ejecutar o incrustar`
The text had square brackets, which WordPress can take for a shortcode, or a URL written out. The brackets are now parentheses, and the URL has lost its `https://`. If the article does need them, put them back by hand.

### `Meta Yoast no guardado, ponlo a mano`
The site doesn't let the API write those two fields. The texts are in the note. To have them stored, add the snippet in [DEPLOY_VPS.md](DEPLOY_VPS.md).

### The draft isn't signed by the author I set
An Author or a Contributor can't sign as somebody else. Change the author when you publish. Don't raise the role just for that: an Editor can store unfiltered HTML. If the log says `coincidencias exactas`, the name in `AUTHOR_MAP_JSON` is not exactly the user's public name, or that person hasn't published anything yet.

### `Tags sugeridas que no existen en WP`
Not an error. Create in WordPress the ones that fit, and add them to the draft.

## AI

### `No queda saldo en …, o has llegado a tu límite de gasto`
Top up your provider's account or raise the limit you set there. The articles wait in `Pendiente`.

### `ha llegado al límite de peticiones` or `está fallando ahora`
Nothing to do: the agent retries on its own and, if that isn't enough, the articles wait in `Pendiente` for the next run. If you hit the limit every day, your account's is too low for that model.

### `no ha terminado de responder (…) y puede haberlo cobrado`
The connection was cut, or the time ran out, while the model was writing. The agent doesn't ask again on its own, because you could pay for it twice. Set the row to `Pendiente` to try again. If it keeps happening, the model takes too long: try a lower `AI_EFFORT`.

### `no acepta la clave` or `no tiene permiso para usar …`
Look at the key of the provider set in `AI_PROVIDER`, and at whether your account has access to that model.

### `no tiene el modelo …`
The name is wrong or the model has been retired. Choose another one in `OPENAI_MODEL`, `ANTHROPIC_MODEL` or `GEMINI_MODEL`.

### `no cabe en … tokens, sube AI_MAX_TOKENS`
The answer didn't fit, not even the second time. In models that think, thinking counts too. If you come from 1.1, delete `OPENAI_MAX_TOKENS=3500` from `.env`: it's too little for current models.

### `Falta la librería anthropic`
`pip install -r requirements-anthropic.txt`, inside the venv.

### `se ha negado a escribir este artículo` or `El filtro de contenido …`
The model won't touch that topic. Change the angle, or write it yourself.

### `el editor (la IA) no lo da por bueno`
The second pass says it couldn't leave it as the guide asks. If it happens with every article of a client, its guide probably contradicts itself or asks for something the program doesn't allow, such as tables or images.

### Too long or too short
Models don't count, they estimate. If it's always off to the same side, move `Palabras` the other way.

## Google

### `0 fuentes de Google`
`comprobar` says whether `SERPER_API_KEY` is there. If it is, look at the credit in Serper's console and at the warnings in the log. The article is written all the same, without research. With the key in place, that also sends it to `Revisar`.

### `No pude descargar …`
Only a warning: the next result is used instead. Many sites block bots (403). `URLNoPermitida` means that the page isn't `https`, isn't HTML or leads to an internal address.

## The program

### It doesn't create drafts: it only leaves a preview
`DRY_RUN` is on, as it comes by default. It's only turned off by `false`, `0`, `no` or `off`. The text isn't lost: change it, set the row to `Pendiente`, and it goes up without paying again.

### `Otra ejecución en curso (lock …), salgo`
The previous one hasn't finished. Nothing to do. If it repeats all day, look at what that process is doing.

### `No puedo escribir en …: revisa DATA_DIR y sus permisos`
The user that runs the agent can't write to its data folder. See [DEPLOY_VPS.md](DEPLOY_VPS.md).

### `Error: ConnectionError. Detalle en el log del servidor`
An error the program didn't expect. Notion and Telegram only get its type, because the text could carry a token. The log has it whole, with secrets redacted.

### `ModuleNotFoundError`
You've run the system's Python instead of the venv's: `./venv/bin/python blog_automation.py`.

### Telegram is silent
The bot can't write to you first. Open the chat and send it any message, or add it to the group, and run `comprobar`. It needs both variables: with only one, there are no alerts and the log says so.
