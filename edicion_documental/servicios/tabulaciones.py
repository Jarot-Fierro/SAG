"""Espaciadores editables derivados de las posiciones de tabulación OOXML."""
from functools import lru_cache
from math import floor
from PIL import ImageFont


@lru_cache(maxsize=128)
def fuente(familia, tamano, negrita, cursiva):
    nombres = {'arial': 'arial', 'calibri': 'calibri', 'aptos': 'aptos',
               'times new roman': 'times', 'courier new': 'cour'}
    base = nombres.get(familia.lower(), familia.replace(' ', ''))
    sufijo = ('bi' if cursiva else 'bd') if negrita else ('i' if cursiva else '')
    for nombre in [base + sufijo + '.ttf', base + '.ttf', 'arial.ttf', 'DejaVuSans.ttf']:
        try:
            return ImageFont.truetype(nombre, max(1, round(tamano * 4)))
        except OSError:
            continue
    return ImageFont.load_default(size=max(1, round(tamano * 4)))


def medir(texto, css):
    familia = css.get('font-family', 'Arial').strip('"')
    try:
        tamano = float(css.get('font-size', '12pt').removesuffix('pt'))
    except ValueError:
        tamano = 12
    f = fuente(familia, tamano, css.get('font-weight') == 'bold', css.get('font-style') == 'italic')
    return f.getlength(texto) / 4


def calcular_tabulaciones(tokens, posiciones, intervalo=36, inicio=0):
    """tokens: (tipo, elemento XML, CSS). Devuelve (nodo, ancho, relleno).

    Para right/center/decimal se descuenta el texto que sigue al tabulador.
    El cálculo usa métricas de fuentes instaladas; no reproduce el ajuste de Word.
    Cada resultado añade la alineación como cuarto elemento.
    """
    if not any(tipo == 'tab' for tipo, _, _ in tokens):
        return []
    x = inicio
    salida = []
    for indice, (tipo, nodo, css) in enumerate(tokens):
        if tipo == 'texto':
            x += medir(nodo.text or '', css)
        elif tipo == 'salto':
            x = 0
        elif tipo == 'tab':
            siguientes = []
            for t, n, c in tokens[indice + 1:]:
                if t != 'texto':
                    break
                siguientes.append((n.text or '', c))
            total = sum(medir(t, c) for t, c in siguientes)
            parada = next((p for p in posiciones if p[0] > x + 0.1), None)
            if parada is None:
                parada = ((floor(x / intervalo) + 1) * intervalo, 'left', None)
            destino, alineacion, lider = parada
            descuento = total if alineacion == 'right' else total / 2 if alineacion == 'center' else 0
            if alineacion == 'decimal':
                parte = ''
                descuento = 0
                for texto, estilo in siguientes:
                    parte = texto.split(',', 1)[0].split('.', 1)[0]
                    descuento += medir(parte, estilo)
                    if parte != texto:
                        break
            ancho = max(0, destino - x - descuento)
            caracter = {'dot': '.', 'hyphen': '-', 'underscore': '_'}.get(lider, '\u00a0')
            cantidad = max(1, min(2000, int(ancho / max(medir(caracter, css), 0.1))))
            salida.append((nodo, ancho, caracter * cantidad if caracter != '\u00a0' else caracter, alineacion))
            x += ancho
    return salida


def alinear_tab_derecha(parrafo, tabulador):
    """Una etiqueta y un número a la derecha, con relleno que se adapta al ancho."""
    from xml.etree import ElementTree as ET
    izquierda = ET.Element('span', {'style': 'flex-shrink:1;min-width:0;white-space:normal;text-indent:0'})
    derecha = ET.Element('span', {'style': 'flex-shrink:0;white-space:nowrap;text-indent:0'})
    activo = izquierda
    pila = []

    def texto(valor):
        if not valor:
            return
        if len(activo):
            activo[-1].tail = (activo[-1].tail or '') + valor
        else:
            activo.text = (activo.text or '') + valor

    def recorrer(nodo):
        nonlocal activo
        if nodo is tabulador:
            activo = derecha
            for anterior in pila:
                copia = ET.SubElement(activo, anterior.tag, anterior.attrib)
                activo = copia
            return
        padre = activo
        copia = ET.SubElement(activo, nodo.tag, nodo.attrib)
        activo = copia
        pila.append(nodo)
        texto(nodo.text)
        for hijo in nodo:
            recorrer(hijo)
            texto(hijo.tail)
        pila.pop()
        # Tras la división, volver al padre equivalente de la nueva rama.
        if tabulador in nodo.iter():
            activo = derecha
            for anterior in pila:
                activo = list(activo)[-1]
        else:
            activo = padre

    texto(parrafo.text)
    for hijo in list(parrafo):
        recorrer(hijo)
        texto(hijo.tail)
    parrafo.text = None
    parrafo[:] = [izquierda, tabulador, derecha]
    tabulador.tail = None
    tabulador.set('style', 'display:block;flex-grow:1;flex-shrink:1;flex-basis:0;min-width:0;overflow:hidden;white-space:nowrap;text-indent:0')
    if tabulador.text and tabulador.text.strip():
        tabulador.text = tabulador.text[0] * 500
    parrafo.set('style', parrafo.get('style', '') + ';display:flex;align-items:baseline')
