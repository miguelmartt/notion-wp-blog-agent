"""HTML: texto plano y saneado (html.parser, sin regex con backtracking)."""

import html
import re
from html.parser import HTMLParser
from urllib.parse import urlparse

from .urls import _sin_www, slug_de

# HTML que se acepta en el cuerpo del borrador; todo lo demás se quita.
ETIQUETAS_PERMITIDAS = frozenset({"p", "h2", "h3", "ul", "ol", "li", "strong", "em", "a"})
# Se quitan con todo su contenido: no es texto del artículo.
ETIQUETAS_SIN_CONTENIDO = frozenset({
    "script", "style", "iframe", "frame", "frameset", "object", "embed", "applet",
    "noscript", "template", "svg", "math", "title", "textarea", "select",
})
# Tope de los campos de texto plano del borrador.
TOPES_CAMPOS = {"titulo": 160, "meta_titulo": 70, "meta_descripcion": 170, "excerpt": 320}

# WordPress no se queda en el HTML: ejecuta lo que va entre corchetes (un shortcode puede
# ser un vídeo, un formulario o lo que haya puesto un plugin) e incrusta la página de una
# URL suelta. Los corchetes pasan a paréntesis y las URL pierden el https://.
_SIN_CORCHETES = str.maketrans("[]", "()")
_ESQUEMA_URL = re.compile(r"(?<!\w)\w*:/{2,}")

# Contenido que no es texto útil al extraer texto de una página.
_SALTAR_TEXTO = frozenset({
    "script", "style", "nav", "footer", "header", "noscript", "form",
    "template", "svg", "iframe", "object",
})
# Etiquetas en línea: quitarlas no separa palabras (el resto deja un espacio).
_EN_LINEA = frozenset({
    "a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em", "font", "i",
    "kbd", "mark", "q", "s", "samp", "small", "span", "strong", "sub", "sup", "time",
    "u", "var", "wbr",
})


# Tope de etiquetas por página: una web hostil llena de etiquetas no se come la CPU.
_MAX_ETIQUETAS_TEXTO = 100_000
# Tope de anidamiento que se sigue (las pilas se recorren en cada etiqueta).
_MAX_ANIDADO = 64


class _Bastante(Exception):
    """Ya hay texto (o etiquetas) de sobra: se deja de parsear."""


class _ExtractorTexto(HTMLParser):
    """Texto visible de un HTML, descartando el contenido de `saltar`."""

    def __init__(self, saltar, tope=None):
        super().__init__(convert_charrefs=True)
        self._saltar = saltar
        self._dentro = []  # etiquetas abiertas cuyo contenido se descarta
        self._tope = tope
        self._etiquetas = 0
        self.partes = []
        self.longitud = 0

    def error(self, message):  # Python 3.9 (_markupbase) lo llama con HTML muy roto
        raise ValueError(message)

    def _contar(self):
        self._etiquetas += 1
        if self._tope is not None and self._etiquetas > _MAX_ETIQUETAS_TEXTO:
            raise _Bastante

    def _separar(self, tag):
        if not self._dentro and tag not in _EN_LINEA:
            self.partes.append(" ")

    def handle_starttag(self, tag, attrs):
        self._contar()
        if tag in self._saltar:
            if len(self._dentro) < _MAX_ANIDADO:
                self._dentro.append(tag)
        else:
            self._separar(tag)

    def handle_startendtag(self, tag, attrs):
        self._contar()
        self._separar(tag)

    def handle_endtag(self, tag):
        self._contar()
        if tag in self._dentro:
            while self._dentro.pop() != tag:
                pass
        else:
            self._separar(tag)

    def handle_data(self, data):
        if not self._dentro:
            self.partes.append(data)
            self.longitud += len(data)
            if self._tope is not None and self.longitud > self._tope:
                raise _Bastante


def html_a_texto(contenido, max_chars=None, saltar=_SALTAR_TEXTO):
    """HTML → texto plano: sin etiquetas, entidades decodificadas y espacios colapsados.

    Con `max_chars` deja de parsear en cuanto hay texto de sobra (o demasiadas etiquetas).
    """
    if not contenido:
        return ""
    tope = None if max_chars is None else 2 * max_chars + 1000
    extractor = _ExtractorTexto(saltar, tope)
    try:
        extractor.feed(str(contenido))
        extractor.close()
    except Exception:
        pass  # _Bastante o HTML imposible: vale el texto extraído hasta ahí
    texto = " ".join("".join(extractor.partes).split())
    return texto[:max_chars] if max_chars else texto


def contar_palabras(contenido_html):
    return len(re.findall(r"\w+", html_a_texto(contenido_html)))


def texto_plano(valor, tope):
    """Campo de texto (título, extracto, meta, tag): sin etiquetas ni < >, sin corchetes, sin
    caracteres de control y como mucho `tope` caracteres (cortando por palabra)."""
    texto = html_a_texto("" if valor is None else str(valor)).translate(_SIN_CORCHETES)
    texto = "".join(c for c in texto if c.isprintable() and c not in "<>")
    texto = " ".join(texto.split())
    if len(texto) > tope:
        corte = texto[:tope]
        texto = corte.rsplit(" ", 1)[0] if " " in corte else corte
    return texto


def href_permitido(href, dominio):
    """Enlace válido en el borrador: https y al dominio del propio cliente (con o sin www)."""
    href = (href or "").strip()
    if not href or not dominio or "\\" in href:
        return False
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in href):
        return False
    try:
        partes = urlparse(href)
        puerto = partes.port
    except ValueError:
        return False
    if partes.scheme != "https" or "@" in partes.netloc or puerto not in (None, 443):
        return False
    return bool(partes.hostname) and _sin_www(partes.hostname) == _sin_www(dominio)


def nuevo_informe():
    return {"etiquetas": {}, "atributos": 0, "enlaces": 0, "otros": 0, "incrustados": 0, "h1": 0, "campos": []}


class _Saneador(HTMLParser):
    """Allowlist estricta: reconstruye el HTML desde cero con ETIQUETAS_PERMITIDAS,
    sin atributos (salvo href válido en <a>) y con todo el texto escapado.

    Lo que no está permitido se quita dejando su texto; lo de ETIQUETAS_SIN_CONTENIDO
    se quita entero. El <h1> se quita entero sin contar como incidencia (el título va
    en su campo). Todo lo quitado se anota en `informe`.
    """

    _BLOQUES = frozenset({"p", "h2", "h3", "ul", "ol"})

    def __init__(self, dominio, quitar=()):
        super().__init__(convert_charrefs=True)
        self.dominio = dominio
        self.quitar = quitar  # href concretos que se dejan en texto (enlaces rotos)
        self.salida = []
        self.pila = []  # [(etiqueta, emitida)]; un <a> no válido queda como ("a", False)
        self.saltar = []  # etiquetas abiertas cuyo contenido se descarta
        self.informe = nuevo_informe()

    def error(self, message):  # Python 3.9 (_markupbase) lo llama con HTML muy roto
        raise ValueError(message)

    def _quitar(self, tag):
        etiquetas = self.informe["etiquetas"]
        etiquetas[tag] = etiquetas.get(tag, 0) + 1
        if tag not in _EN_LINEA:
            self.salida.append(" ")

    def _buscar(self, tag, hasta=()):
        """Índice de la última `tag` abierta sin cruzar ninguna de `hasta`, o None."""
        for i in range(len(self.pila) - 1, -1, -1):
            if self.pila[i][0] == tag:
                return i
            if self.pila[i][0] in hasta:
                return None
        return None

    def _cerrar_desde(self, indice):
        while len(self.pila) > indice:
            tag, emitida = self.pila.pop()
            if emitida:
                self.salida.append(f"</{tag}>")

    def handle_starttag(self, tag, attrs):
        if self.saltar:
            if self.saltar == ["h1"] and (tag in self._BLOQUES or tag == "li"):
                self.saltar = []  # <h1> sin cerrar: el cuerpo empieza aquí
            else:
                if (tag in ETIQUETAS_SIN_CONTENIDO or tag == "h1") and len(self.saltar) < _MAX_ANIDADO:
                    self.saltar.append(tag)
                return
        if tag == "h1":
            self.informe["h1"] += 1
            self.saltar.append(tag)
            return
        if tag in ETIQUETAS_SIN_CONTENIDO:
            self._quitar(tag)
            self.saltar.append(tag)
            return
        if tag not in ETIQUETAS_PERMITIDAS:
            self._quitar(tag)
            return
        if len(self.pila) >= _MAX_ANIDADO:  # anidamiento absurdo: fuera, se queda el texto
            self.informe["otros"] += 1
            return
        # Cierres implícitos (como el navegador) para que la salida quede equilibrada.
        if tag == "li":
            i = self._buscar("li", hasta=("ul", "ol"))
        elif tag in self._BLOQUES:
            i = self._buscar("p", hasta=("li",))
        else:
            i = None
        if i is not None:
            self._cerrar_desde(i)
        if tag == "a":
            self._abrir_enlace(attrs)
            return
        self.informe["atributos"] += len(attrs)
        self.salida.append(f"<{tag}>")
        self.pila.append((tag, True))

    def _abrir_enlace(self, attrs):
        href = None
        for nombre, valor in attrs:
            if nombre == "href" and href is None:
                href = valor
            else:
                self.informe["atributos"] += 1
        if self._buscar("a") is not None:  # <a> dentro de <a>: se queda en texto
            self.informe["otros"] += 1
            self.pila.append(("a", False))
        elif not href_permitido(href, self.dominio):
            self.informe["enlaces"] += 1
            self.pila.append(("a", False))
        elif href.strip() in self.quitar:
            self.pila.append(("a", False))
        else:
            destino = href.strip().replace("[", "%5B").replace("]", "%5D")
            self.salida.append(f'<a href="{html.escape(destino, quote=True)}">')
            self.pila.append(("a", True))

    def handle_startendtag(self, tag, attrs):
        if self.saltar:
            return
        if tag == "h1":
            self.informe["h1"] += 1
        elif tag in ETIQUETAS_PERMITIDAS:
            self.informe["otros"] += 1  # <p/>, <a/>: vacíos, fuera
        else:
            self._quitar(tag)

    def handle_endtag(self, tag):
        if self.saltar:
            if tag in self.saltar:
                while self.saltar.pop() != tag:
                    pass
            return
        if tag not in ETIQUETAS_PERMITIDAS:
            if tag not in _EN_LINEA:
                self.salida.append(" ")
            return
        i = self._buscar(tag)
        if i is not None:
            self._cerrar_desde(i)

    def handle_data(self, data):
        if not self.saltar:
            self.salida.append(html.escape(data, quote=False))

    def _otro(self, data):
        if not self.saltar:
            self.informe["otros"] += 1

    # Comentarios, <!DOCTYPE>, <?pi>, <![CDATA[...]]>: fuera.
    handle_comment = handle_decl = handle_pi = unknown_decl = _otro

    def resultado(self):
        self.close()
        self._cerrar_desde(0)
        return "".join(self.salida)


def _sin_incrustados(limpio, informe):
    """Desactiva los shortcodes y las URL sueltas del texto. `limpio` ya solo tiene etiquetas nuestras.

    Va al final porque al quitar etiquetas se pueden juntar dos trozos inofensivos.
    """
    partes = re.split("(<[^<>]*>)", limpio)
    for i in range(0, len(partes), 2):  # en las impares van las etiquetas
        texto, urls = _ESQUEMA_URL.subn("", partes[i])
        informe["incrustados"] += urls + texto.count("[")
        partes[i] = texto.translate(_SIN_CORCHETES)
    return "".join(partes).strip()


def sanear_html(contenido, dominio, quitar=()):
    """Sanea el cuerpo HTML del borrador. Devuelve (html_limpio, informe)."""
    contenido = "" if contenido is None else str(contenido)
    saneador = _Saneador(dominio, quitar)
    try:
        saneador.feed(contenido)
        limpio, informe = saneador.resultado(), saneador.informe
    except Exception:
        # Si el parser no puede, todo como texto escapado: nunca HTML sin sanear.
        informe = nuevo_informe()
        informe["otros"] += 1
        texto = html.escape(contenido, quote=False).strip()
        limpio = f"<p>{texto}</p>" if texto else ""
    return _sin_incrustados(limpio, informe), informe


def sanear_borrador(draft, wp_url):
    """Último paso antes de WordPress: HTML por allowlist y campos a texto plano.

    Devuelve (draft_saneado, informe). Es idempotente.
    """
    dominio = urlparse(wp_url).hostname or ""
    limpio = dict(draft)
    limpio["html"], informe = sanear_html(draft.get("html", ""), dominio)
    for campo, tope in TOPES_CAMPOS.items():
        original = "" if draft.get(campo) is None else str(draft.get(campo))
        limpio[campo] = texto_plano(original, tope)
        if limpio[campo] != " ".join(html.unescape(original).translate(_SIN_CORCHETES).split()):
            informe["campos"].append(campo)  # un «[2026]» en el título no es para alarmarse
    limpio["slug"] = slug_de(draft.get("slug")) or slug_de(limpio["titulo"]) or "articulo"
    return limpio, informe


class _LectorEnlaces(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs += [valor for nombre, valor in attrs if nombre == "href" and valor]


def enlaces(contenido_html):
    """Los href de un HTML ya saneado, en orden."""
    lector = _LectorEnlaces()
    lector.feed(contenido_html)
    lector.close()
    return lector.hrefs


def resumen_saneado(informe):
    """Resumen corto para la Nota de Notion; vacío si el saneado no quitó nada."""
    partes = []
    if informe["etiquetas"]:
        quitadas = ", ".join(f"{t}×{n}" for t, n in sorted(informe["etiquetas"].items()))
        partes.append(f"etiquetas quitadas: {quitadas}")
    if informe["enlaces"]:
        partes.append(f"enlaces externos, no https o sin href pasados a texto: {informe['enlaces']}")
    if informe["incrustados"]:
        partes.append(f"corchetes o URL sueltas que WordPress podría ejecutar o incrustar: {informe['incrustados']}")
    if informe["atributos"]:
        partes.append(f"atributos quitados: {informe['atributos']}")
    if informe["otros"]:
        partes.append(f"comentarios, declaraciones o enlaces anidados quitados: {informe['otros']}")
    if informe["campos"]:
        partes.append("texto saneado en: " + ", ".join(informe["campos"]))
    return "; ".join(partes)
