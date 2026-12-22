"""notion-wp-blog-agent: Notion → IA (con investigación en Google) → borrador en WordPress.

Módulos por responsabilidad:

- config        variables de entorno y rutas
- secretos      redacción de secretos y log
- bloqueo       una sola ejecución a la vez
- urls          comprobaciones de dominios y URLs
- html_seguro   HTML a texto y saneado por lista blanca
- notion        cola de artículos, clientes y cupo
- wordpress     lectura de la web del cliente y alta del borrador
- serp          búsqueda en Google y descarga protegida contra SSRF
- ia            prompts, redactor y editor
- telegram      avisos
- flujo         un artículo de principio a fin y el bucle principal

Se lanza con `python blog_automation.py`, como siempre.
"""

__version__ = "1.1.0"
