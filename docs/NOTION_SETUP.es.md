# NOTION_SETUP (ES) — [English here](NOTION_SETUP.md)

Dos bases de datos en el mismo workspace: los clientes y la cola de artículos. Los nombres de las columnas y de los estados tienen que ser exactamente estos, con sus tildes.

## 1. La integración

1. En [notion.so/my-integrations](https://www.notion.so/my-integrations), crea una integración interna con las capacidades de *leer contenido* y *actualizar contenido*. No necesita más: ni insertar contenido ni información de usuarios.
2. Copia su token en `NOTION_TOKEN`, en `.env`.
3. Comparte con ella solo las dos bases: en cada una, `•••` → *Conexiones* → tu integración.

## 2. Clientes — una fila por web

| Columna | Tipo | Qué va dentro |
|---|---|---|
| `Cliente` | Título | La URL de la web: `https://example.com`. La misma que en `wp_credentials.json`. Solo `https://` |
| `Cupo/mes` | Número | Artículos al mes. Vacío: sin límite. `0`: ninguno, y así se pausa un cliente |
| `CTA` *(opcional)* | Texto | La frase que cierra cada artículo, con su enlace: `¿Te echamos una mano? [Pide cita]`, con el enlace puesto en Notion. Sin enlace, toda la frase lleva a la home. Sin la columna, una frase neutra que lleva a la home |
| `Palabras` *(opcional)* | Número | Palabras a las que se apunta. Sin ella, 1.150 |

**La guía de estilo va dentro de la página** de cada cliente: abre la fila y pégala ahí. Se leen títulos, listas, tablas, desplegables y columnas. Las páginas que haya dentro, no, ni los bloques sincronizados con una página que la integración no ve. Hay una plantilla en [`guides/style-guide.example.es.md`](../guides/style-guide.example.es.md).

## 3. Artículos — la cola

| Columna | Tipo | Qué va dentro |
|---|---|---|
| `Artículo` | Título | Un nombre para reconocerlo. Opcional |
| `Cliente` | Relación → Clientes | Obligatorio |
| `Keyword` | Texto | Obligatorio: `cómo desatascar un fregadero` |
| `Enfoque` | Texto | Desde dónde se cuenta: `ayuda práctica para inquilinos, sin jerga` |
| `Estado` | Selección | Los estados de abajo. No vale el tipo *Estado* de Notion |
| `Enlace al borrador` | URL | Lo rellena el agente |
| `Nota` | Texto | La rellena el agente |

Copia el enlace de esta base en `NOTION_ARTICULOS_DB_ID`: vale el enlace entero o solo su id.

Compruébalo todo con `python blog_automation.py comprobar`. Dice qué columna falta o es de otro tipo.

## Estados

| Estado | Quién lo pone | Qué quiere decir |
|---|---|---|
| `Pendiente` | Tú | Por generar. Va primero la fila que lleva más tiempo sin cambios. Si un servicio está caído, el agente lo deja aquí y lo dice en la nota |
| `En curso` | El agente | Se está generando. Lo pone antes de gastar nada, para que no lo coja otra ejecución |
| `Generado` | El agente | El borrador está en WordPress y el programa no ha visto nada raro |
| `Revisar` | El agente | Le toca a una persona: los motivos están en `Nota` |
| `Publicado` | Tú | Ya lo has publicado |

Si una ejecución se corta (un reinicio, por ejemplo) y la fila se queda en `En curso`, a las dos horas la recoge la siguiente. Con el texto guardado, sigue sin volver a pagar. Sin él, la fila va a `Revisar`.

## La nota

```
~1180 palabras | 3 fuentes de Google | 0,095 $ (gpt-5.4)
Revisa:
- los enlaces: he quitado los que iban a páginas que no existen: https://example.com/no-existe/
Tags sugeridas que no existen en WP (créalas a mano si encajan): fontanería.
```

La primera línea está siempre. Después, una línea por cada motivo para mirarlo mejor y, al final, lo que el agente no ha podido hacer por ti.

## Cupo

Cuenta las filas del cliente creadas este mes que ya tienen borrador o se están generando. Los intentos fallidos y las simulaciones no cuentan.

## Generar un artículo otra vez

Vacía `Enlace al borrador` y pon la fila en `Pendiente`. El borrador anterior sigue en WordPress: bórralo si no lo quieres.
