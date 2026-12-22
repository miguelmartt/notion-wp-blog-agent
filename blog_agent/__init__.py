"""notion-wp-blog-agent: Notion → IA (con investigación en Google) → borrador en WordPress.

Módulos por responsabilidad:

- cli           órdenes, opciones y código de salida
- flujo         un artículo de principio a fin y el bucle principal
- comprobar     orden `comprobar`: configuración y conexiones
- demo          orden `demo`: datos de ejemplo, sin credenciales ni red
- config        variables de entorno y rutas
- errores       errores con un mensaje que se puede enseñar
- red           HTTP con reintentos
- notion        cola de artículos, clientes y cupo
- wordpress     lectura de la web del cliente y alta del borrador
- serp          búsqueda en Google y descarga protegida contra SSRF
- ia            prompts, redactor y editor
- proveedores   OpenAI, Anthropic y Gemini
- costes        lo que cuesta cada artículo
- borradores    trabajo guardado en disco y vista previa
- html_seguro   HTML a texto y saneado por lista blanca
- urls          comprobaciones de dominios, URLs e identificadores
- telegram      avisos
- secretos      redacción de secretos y log
- bloqueo       una sola ejecución a la vez

Se lanza con `python blog_automation.py`, como siempre.
"""

__version__ = "1.2.0"
