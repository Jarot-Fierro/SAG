"""Complementa Mammoth con formato OOXML; no intenta reproducir el motor de Word.

Los marcadores temporales asocian estilos a párrafos y celdas, sin emparejar por
posición el HTML (Mammoth puede unir runs, listas y celdas). Nunca se persisten.
"""
from copy import deepcopy
from io import BytesIO
import re
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from tinyhtml5 import parse
from .tabulaciones import calcular_tabulaciones, alinear_tab_derecha
from .partes_docx import incorporar_partes

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def valor(elemento, nombre, atributo='val', defecto=None):
    hijo = elemento.find(W + nombre) if elemento is not None else None
    return hijo.get(W + atributo, defecto) if hijo is not None else defecto


def numero(valor):
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def puntos(valor, divisor=20):
    n = numero(valor)
    return f'{n / divisor:g}pt' if n is not None else None


def color(valor):
    return '#' + valor if valor and re.fullmatch(r'[0-9A-Fa-f]{6}', valor) else None


def propiedades(*grupos):
    """Fusionar por atributo conserva, por ejemplo, before al sobreescribir after."""
    combinado = ET.Element('propiedades')
    for grupo in grupos:
        if grupo is None:
            continue
        for hijo in grupo:
            existente = combinado.find(hijo.tag)
            if existente is None:
                combinado.append(deepcopy(hijo))
            else:
                existente.attrib.update(hijo.attrib)
                for nieto in hijo:
                    previo = existente.find(nieto.tag)
                    if hijo.tag == W + 'tabs':
                        previo = next((n for n in existente if n.get(W + 'pos') == nieto.get(W + 'pos')), None)
                    if previo is not None:
                        existente.remove(previo)
                    existente.append(deepcopy(nieto))
    return combinado


def css_texto(pr):
    css = {}
    fuente = valor(pr, 'rFonts', 'ascii') or valor(pr, 'rFonts', 'hAnsi')
    if fuente and re.fullmatch(r'[\w .-]{1,80}', fuente):
        css['font-family'] = f'"{fuente}"'
    css['font-size'] = puntos(valor(pr, 'sz'), 2)
    css['color'] = color(valor(pr, 'color'))
    css['background-color'] = color(valor(pr, 'shd', 'fill'))
    css['white-space'] = 'pre-wrap'
    for etiqueta, propiedad, activo, inactivo in [
        ('b', 'font-weight', 'bold', 'normal'), ('i', 'font-style', 'italic', 'normal'),
        ('caps', 'text-transform', 'uppercase', 'none'),
        ('smallCaps', 'font-variant', 'small-caps', 'normal'),
    ]:
        nodo = pr.find(W + etiqueta)
        if nodo is not None:
            css[propiedad] = inactivo if nodo.get(W + 'val') in {'0', 'false', 'off'} else activo
    decoraciones = []
    if pr.find(W + 'u') is not None and valor(pr, 'u', defecto='single') not in {'none', '0', 'false'}:
        decoraciones.append('underline')
    if pr.find(W + 'strike') is not None and valor(pr, 'strike') not in {'0', 'false'}:
        decoraciones.append('line-through')
    if decoraciones:
        css['text-decoration'] = ' '.join(decoraciones)
    return {k: v for k, v in css.items() if v is not None}


def bordes(pr, nombre):
    css = {}
    grupo = pr.find(W + nombre) if pr is not None else None
    if grupo is not None:
        for lado in ['top', 'bottom', 'left', 'right']:
            borde = grupo.find(W + lado)
            if borde is None:
                continue
            tipo = borde.get(W + 'val')
            if tipo in {'nil', 'none'}:
                css['border-' + lado] = 'none'
            else:
                estilo = {'dotted': 'dotted', 'dashed': 'dashed', 'double': 'double'}.get(tipo, 'solid')
                css['border-' + lado] = f"{puntos(borde.get(W + 'sz'), 8) or '0.5pt'} {estilo} {color(borde.get(W + 'color')) or '#000000'}"
    return css


def css_parrafo(pr):
    css = bordes(pr, 'pBdr')
    alineacion = valor(pr, 'jc')
    css['text-align'] = {'both': 'justify', 'start': 'left', 'end': 'right'}.get(alineacion, alineacion) if alineacion in {'both', 'start', 'end', 'left', 'right', 'center', 'justify'} else None
    css['margin-top'] = puntos(valor(pr, 'spacing', 'before')) or '0pt'
    css['margin-bottom'] = puntos(valor(pr, 'spacing', 'after')) or '0pt'
    css['line-height'] = 'normal'
    linea = numero(valor(pr, 'spacing', 'line'))
    if linea is not None:
        css['line-height'] = f'{linea / 240:g}' if valor(pr, 'spacing', 'lineRule', 'auto') == 'auto' else puntos(linea)
    css['margin-left'] = puntos(valor(pr, 'ind', 'left') or valor(pr, 'ind', 'start'))
    css['margin-right'] = puntos(valor(pr, 'ind', 'right') or valor(pr, 'ind', 'end'))
    sangria = numero(valor(pr, 'ind', 'firstLine'))
    francesa = numero(valor(pr, 'ind', 'hanging'))
    if sangria is not None or francesa is not None:
        css['text-indent'] = puntos(sangria if sangria is not None else -francesa)
    css['background-color'] = color(valor(pr, 'shd', 'fill'))
    if pr.find(W + 'pageBreakBefore') is not None and valor(pr, 'pageBreakBefore') not in {'0', 'false'}:
        css['break-before'] = 'page'
    return {k: v for k, v in css.items() if v is not None}


def css_celda(pr):
    css = bordes(pr, 'tcBorders')
    css['background-color'] = color(valor(pr, 'shd', 'fill'))
    css['vertical-align'] = {'center': 'middle', 'top': 'top', 'bottom': 'bottom'}.get(valor(pr, 'vAlign'))
    ancho = numero(valor(pr, 'tcW', 'w'))
    if ancho and valor(pr, 'tcW', 'type') == 'pct':
        css['width'] = f'{ancho / 50:g}%'
    elif ancho and valor(pr, 'tcW', 'type') == 'dxa':
        css['width'] = puntos(ancho)
    for lado in ['top', 'bottom', 'left', 'right']:
        css['padding-' + lado] = puntos(valor(pr.find(W + 'tcMar'), lado, 'w'))
    return {k: v for k, v in css.items() if v is not None}


def serializar_css(css):
    return ';'.join(f'{k}:{v}' for k, v in css.items())


class FormatoDocx:
    def __init__(self, datos):
        self.datos = datos
        self.prefijo = 'sag' + uuid4().hex
        self.marcas = {}
        self.clases = {}
        self.tabulaciones = {}
        self.imagenes = {}
        self.secciones = {}
        self.columnas = {}
        self.advertencias = []
        self.mapas = ['u => u', "p[style-name='List Bullet'] => ul > li:fresh", "br[type='page'] => br.sag-page-break"]

    def preparar(self):
        """DOCX temporal y style map para Mammoth; el original permanece intacto."""
        with ZipFile(BytesIO(self.datos)) as paquete:
            documento = ET.fromstring(paquete.read('word/document.xml'))
            relaciones, partes_importadas = incorporar_partes(documento, paquete, self.registrar_seccion)
            if partes_importadas:
                self.advertencias.append('Los encabezados y pies se incorporaron como texto editable al inicio/final de sus secciones. No se repiten por página; los números de página del Word son valores originales, no campos automáticos.')
            estilos = ET.fromstring(paquete.read('word/styles.xml')) if 'word/styles.xml' in paquete.namelist() else ET.Element(W + 'styles')
            definiciones = {e.get(W + 'styleId'): e for e in estilos.findall(W + 'style')}
            normal = next((e.get(W + 'styleId') for e in definiciones.values() if e.get(W + 'type') == 'paragraph' and e.get(W + 'default') == '1'), None)

            def herencia(style_id, grupo):
                cadena, vistos = [], set()
                while style_id in definiciones and style_id not in vistos:
                    vistos.add(style_id)
                    estilo = definiciones[style_id]
                    cadena.insert(0, estilo.find(W + grupo))
                    style_id = valor(estilo, 'basedOn')
                return propiedades(*cadena)

            defecto_p = estilos.find(f'{W}docDefaults/{W}pPrDefault/{W}pPr')
            defecto_r = estilos.find(f'{W}docDefaults/{W}rPrDefault/{W}rPr')
            ajustes = ET.fromstring(paquete.read('word/settings.xml')) if 'word/settings.xml' in paquete.namelist() else None
            intervalo = (numero(valor(ajustes, 'defaultTabStop')) or 720) / 20
            padres_xml = {hijo: padre for padre in documento.iter() for hijo in padre}
            for dibujo in list(documento.iter(W + 'drawing')):
                extension = dibujo.find('.//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent')
                if extension is None:
                    continue
                ancho = numero(extension.get('cx'))
                if ancho:
                    identificador = f'{self.prefijo}i{len(self.imagenes)}'
                    self.imagenes[identificador] = {'width': f'{ancho / 12700:g}pt', 'height': 'auto', 'max-width': '100%'}
                    padre = padres_xml[dibujo]
                    padre.insert(list(padre).index(dibujo), ET.Element(W + 'bookmarkStart', {W + 'name': identificador, W + 'id': str(200000 + len(self.imagenes))}))
            runs = {}
            for parrafo in documento.iter(W + 'p'):
                pr = parrafo.find(W + 'pPr')
                sid = valor(pr, 'pStyle', defecto=normal)
                estilo_r = propiedades(defecto_r, herencia(sid, 'rPr'))
                efectivo_p = propiedades(defecto_p, herencia(sid, 'pPr'), pr)
                css = {**css_texto(estilo_r), **css_parrafo(efectivo_p)}
                self.marcar(parrafo, {'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li'}, css)
                tokens = []
                for run in parrafo.iter(W + 'r'):
                    rpr = run.find(W + 'rPr')
                    efectivo = propiedades(estilo_r, herencia(valor(rpr, 'rStyle'), 'rPr'), rpr)
                    css_efectivo = css_texto(efectivo)
                    for nodo in run:
                        tipo = {W + 't': 'texto', W + 'tab': 'tab', W + 'br': 'salto'}.get(nodo.tag)
                        if tipo:
                            tokens.append((tipo, nodo, css_efectivo))
                    # Tipografía heredada queda en el párrafo; solo guardar diferencias.
                    css_run = {k: v for k, v in css_texto(efectivo).items() if css.get(k) != v}
                    if not css_run:
                        continue
                    clave = serializar_css(css_run)
                    if clave not in runs:
                        identificador = f'{self.prefijo}r{len(runs)}'
                        runs[clave] = identificador
                        self.clases[identificador] = css_run
                        estilo = ET.SubElement(estilos, W + 'style', {W + 'type': 'character', W + 'styleId': identificador})
                        ET.SubElement(estilo, W + 'name', {W + 'val': identificador})
                        self.mapas.append(f'r.{identificador} => span.{identificador}')
                    if rpr is None:
                        rpr = ET.Element(W + 'rPr')
                        run.insert(0, rpr)
                    previo = rpr.find(W + 'rStyle')
                    if previo is not None:
                        rpr.remove(previo)
                    ET.SubElement(rpr, W + 'rStyle', {W + 'val': runs[clave]})

                posiciones = sorted((float(n.get(W + 'pos')) / 20, n.get(W + 'val', 'left'), n.get(W + 'leader'))
                                    for n in efectivo_p.findall(f'{W}tabs/{W}tab')
                                    if numero(n.get(W + 'pos')) is not None and n.get(W + 'val') not in {'clear', 'bar'})
                inicio = (numero(valor(efectivo_p, 'ind', 'left')) or numero(valor(efectivo_p, 'ind', 'start')) or 0) / 20
                inicio += ((numero(valor(efectivo_p, 'ind', 'firstLine')) or 0) - (numero(valor(efectivo_p, 'ind', 'hanging')) or 0)) / 20
                for nodo, ancho, relleno, alineacion in calcular_tabulaciones(tokens, posiciones, max(intervalo, 1), inicio):
                    identificador = f'{self.prefijo}t{len(self.tabulaciones)}'
                    self.tabulaciones[identificador] = (ancho, relleno, alineacion)
                    nodo.tag = W + 'bookmarkStart'
                    nodo.attrib.clear()
                    nodo.set(W + 'name', identificador)
                    nodo.set(W + 'id', str(300000 + len(self.tabulaciones)))

            for tabla in documento.iter(W + 'tbl'):
                pr = tabla.find(W + 'tblPr')
                sid = valor(pr, 'tblStyle')
                efectivo = propiedades(herencia(sid, 'tblPr'), pr)
                css_tabla = {'border-collapse': 'collapse', 'width': '100%', 'max-width': '100%', 'table-layout': 'fixed'}
                marca_tabla = self.marcar(tabla, {'table'}, css_tabla)
                bordes_tabla = efectivo.find(W + 'tblBorders')
                grid = [numero(col.get(W + 'w')) or 0 for col in tabla.findall(f'{W}tblGrid/{W}gridCol')]
                ancho_grid = sum(grid)
                if ancho_grid > 0:
                    self.columnas[marca_tabla] = [100 * ancho / ancho_grid for ancho in grid]
                filas = tabla.findall(W + 'tr')
                for fila_indice, fila in enumerate(filas):
                    celdas = fila.findall(W + 'tc')
                    for celda_indice, celda in enumerate(celdas):
                        base = ET.Element('propiedades')
                        margenes = efectivo.find(W + 'tblCellMar')
                        if margenes is not None:
                            copia = deepcopy(margenes)
                            copia.tag = W + 'tcMar'
                            base.append(copia)
                        cpr = propiedades(base, herencia(sid, 'tcPr'), celda.find(W + 'tcPr'))
                        css = css_celda(cpr)
                        if ancho_grid > 0:
                            # La rejilla es la autoridad para todas las filas; evita
                            # sumar porcentajes de celdas, padding y bordes por separado.
                            css.pop('width', None)
                        # Bordes interiores definidos a nivel de tabla.
                        if bordes_tabla is not None:
                            for lado, interior, exterior in [('top', 'insideH', fila_indice == 0), ('bottom', 'insideH', fila_indice == len(filas) - 1), ('left', 'insideV', celda_indice == 0), ('right', 'insideV', celda_indice == len(celdas) - 1)]:
                                borde = bordes_tabla.find(W + (lado if exterior else interior))
                                if borde is not None:
                                    temporal = ET.Element('propiedades')
                                    grupo = ET.SubElement(temporal, W + 'tcBorders')
                                    copia = deepcopy(borde)
                                    copia.tag = W + lado
                                    grupo.append(copia)
                                    css = {**bordes(temporal, 'tcBorders'), **css}
                        self.marcar(celda, {'td', 'th'}, css)

            salida = BytesIO()
            with ZipFile(salida, 'w', compression=ZIP_DEFLATED) as destino:
                for entrada in paquete.infolist():
                    if entrada.filename not in {'word/document.xml', 'word/styles.xml'} and not (relaciones is not None and entrada.filename == 'word/_rels/document.xml.rels'):
                        destino.writestr(entrada.filename, paquete.read(entrada))
                destino.writestr('word/document.xml', ET.tostring(documento, encoding='utf-8', xml_declaration=True))
                destino.writestr('word/styles.xml', ET.tostring(estilos, encoding='utf-8', xml_declaration=True))
                if relaciones is not None:
                    destino.writestr('word/_rels/document.xml.rels', relaciones)
            salida.seek(0)
            return salida, '\n'.join(self.mapas)

    def registrar_seccion(self, bloques, pr):
        ancho = numero(valor(pr, 'pgSz', 'w'))
        alto = numero(valor(pr, 'pgSz', 'h'))
        if not ancho or not alto:
            return bloques
        indice = len(self.secciones) // 2 + 1
        datos = {'data-word-section': str(indice), 'data-word-page-width': f'{ancho / 20:g}',
                 'data-word-page-height': f'{alto / 20:g}'}
        for lado in ['top', 'right', 'bottom', 'left']:
            datos['data-word-margin-' + lado] = f'{(numero(valor(pr, "pgMar", lado)) or 0) / 20:g}'
        salida = []
        for extremo in ['inicio', 'fin']:
            identificador = f'{self.prefijo}sec{indice}{extremo}'
            self.secciones[identificador] = (extremo, datos)
            p = ET.Element(W + 'p')
            ET.SubElement(p, W + 'bookmarkStart', {W + 'name': identificador, W + 'id': str(400000 + len(self.secciones))})
            salida.append(p)
        return [salida[0], *bloques, salida[1]]

    def marcar(self, elemento, etiquetas, css):
        if not css:
            return
        parrafo = elemento if elemento.tag == W + 'p' else next(elemento.iter(W + 'p'), None)
        if parrafo is None:
            return
        identificador = f'{self.prefijo}m{len(self.marcas)}'
        self.marcas[identificador] = (etiquetas, css)
        marca = ET.Element(W + 'bookmarkStart', {W + 'id': str(100000 + len(self.marcas)), W + 'name': identificador})
        # Marcadores de celda/tabla antes del marcador del primer párrafo.
        parrafo.insert(1 if parrafo.find(W + 'pPr') is not None else 0, marca)
        return identificador

    def aplicar(self, html):
        """Resolver anotaciones por identidad antes de sanear el HTML final."""
        raiz = parse(html, namespace_html_elements=False)
        padres = {hijo: padre for padre in raiz.iter() for hijo in padre}
        pendientes = None
        tabs_derecha = set()
        for nodo in list(raiz.iter()):
            if nodo.tag == 'a' and nodo.get('href'):
                # El azul/subrayado del navegador no debe sustituir los estilos Word.
                nodo.set('style', 'color:inherit;text-decoration:inherit')
            if nodo.get('id') in self.imagenes:
                pendientes = self.imagenes[nodo.get('id')]
                nodo.attrib.clear()
                nodo.tag = 'span'
            elif nodo.tag == 'img' and pendientes:
                nodo.set('style', serializar_css(pendientes))
                pendientes = None
            if nodo.get('id') in self.tabulaciones:
                ancho, relleno, alineacion = self.tabulaciones[nodo.get('id')]
                if alineacion == 'right':
                    tabs_derecha.add(nodo)
                nodo.tag = 'span'
                nodo.attrib.clear()
                nodo.set('data-word-tab', 'true')
                nodo.set('style', f'display:inline-block;width:{ancho:g}pt;white-space:pre;overflow:hidden')
                nodo.text = relleno
            clase = nodo.attrib.pop('class', '')
            if clase in self.clases:
                nodo.set('style', serializar_css(self.clases[clase]))
            elif clase == 'sag-page-break':
                nodo.tag = 'span'
                nodo.set('style', 'display:block;break-before:page;height:0;line-height:0')
                nodo.text = '\u00a0'
            marca = self.marcas.get(nodo.get('id'))
            if marca:
                etiquetas, css = marca
                padre = padres.get(nodo)
                destino = padre
                while destino is not None and destino.tag not in etiquetas:
                    destino = padres.get(destino)
                if destino is not None:
                    destino.set('style', serializar_css(css))
                    if nodo.get('id') in self.columnas:
                        grupo = ET.Element('colgroup')
                        for ancho in self.columnas[nodo.get('id')]:
                            ET.SubElement(grupo, 'col', {'style': f'width:{ancho:g}%'})
                        destino.insert(0, grupo)
                # Mantener el texto posterior al marcador al retirarlo.
                indice = list(padre).index(nodo)
                if indice:
                    previo = padre[indice - 1]
                    previo.tail = (previo.tail or '') + (nodo.tail or '')
                else:
                    padre.text = (padre.text or '') + (nodo.tail or '')
                padre.remove(nodo)
        cuerpo = raiz.find('body')
        for parrafo in cuerpo.iter('p'):
            tabs = [n for n in parrafo.iter() if n.get('data-word-tab')]
            if len(tabs) == 1 and tabs[0] in tabs_derecha:
                alinear_tab_derecha(parrafo, tabs[0])
        bloques = list(cuerpo)
        cuerpo[:] = []
        destino = cuerpo
        for bloque in bloques:
            seccion = next((self.secciones[n.get('id')] for n in bloque.iter() if n.get('id') in self.secciones), None)
            if seccion:
                extremo, datos = seccion
                if extremo == 'inicio':
                    destino = ET.SubElement(cuerpo, 'div', datos)
                else:
                    destino = cuerpo
            else:
                destino.append(bloque)
        for nodo in cuerpo.iter('p'):
            if not len(nodo) and not nodo.text:
                nodo.text = '\u00a0'
        return (cuerpo.text or '') + ''.join(ET.tostring(hijo, encoding='unicode', method='html') for hijo in cuerpo)
