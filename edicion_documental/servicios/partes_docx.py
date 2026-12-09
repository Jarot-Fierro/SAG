"""Conservar encabezados y pies como contenido editable de cada sección."""
from copy import deepcopy
import posixpath
from xml.etree import ElementTree as ET
from uuid import uuid4

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'


def incorporar_partes(documento, paquete, registrar_seccion=None):
    ruta = 'word/_rels/document.xml.rels'
    existe_relaciones = ruta in paquete.namelist()
    relaciones = ET.fromstring(paquete.read(ruta)) if existe_relaciones else ET.Element(REL + 'Relationships')
    originales = {n.get('Id'): n for n in relaciones}
    cuerpo = documento.find(W + 'body')
    bloques = list(cuerpo)
    seccion, resultado = [], []
    importadas = False

    def leer_referencia(referencia):
        nonlocal importadas
        relacion = originales.get(referencia.get(R + 'id'))
        if relacion is None or relacion.get('TargetMode') == 'External':
            return []
        parte = posixpath.normpath(posixpath.join('word', relacion.get('Target', '')))
        if parte not in paquete.namelist():
            return []
        raiz = ET.fromstring(paquete.read(parte))
        tiene_contenido = any((n.text or '').strip() for n in raiz.iter(W + 't')) or any(n.tag == W + 'drawing' for n in raiz.iter())
        if not tiene_contenido:
            return []
        remapeo = {}
        rel_parte = posixpath.join(posixpath.dirname(parte), '_rels', posixpath.basename(parte) + '.rels')
        if rel_parte in paquete.namelist():
            for origen in ET.fromstring(paquete.read(rel_parte)):
                copia = deepcopy(origen)
                nuevo_id = 'sagPart' + uuid4().hex
                remapeo[origen.get('Id')] = nuevo_id
                copia.set('Id', nuevo_id)
                if copia.get('TargetMode') != 'External':
                    destino = posixpath.normpath(posixpath.join(posixpath.dirname(parte), copia.get('Target', '')))
                    copia.set('Target', posixpath.relpath(destino, 'word'))
                relaciones.append(copia)
        contenido = [deepcopy(n) for n in raiz]
        for bloque in contenido:
            for nodo in bloque.iter():
                for atributo, valor in list(nodo.attrib.items()):
                    if atributo.startswith(R) and valor in remapeo:
                        nodo.set(atributo, remapeo[valor])
        importadas = True
        return contenido

    def terminar(propiedades):
        fragmento = []
        if propiedades is not None:
            for referencia in propiedades.findall(W + 'headerReference'):
                fragmento.extend(leer_referencia(referencia))
        fragmento.extend(seccion)
        if propiedades is not None:
            for referencia in propiedades.findall(W + 'footerReference'):
                fragmento.extend(leer_referencia(referencia))
        resultado.extend(registrar_seccion(fragmento, propiedades) if registrar_seccion else fragmento)

    for bloque in bloques:
        if bloque.tag == W + 'sectPr':
            terminar(bloque)
            seccion = []
            resultado.append(bloque)
        else:
            seccion.append(bloque)
            propiedades = bloque.find(f'{W}pPr/{W}sectPr') if bloque.tag == W + 'p' else None
            if propiedades is not None:
                terminar(propiedades)
                seccion = []
    if seccion:
        terminar(None)
    cuerpo[:] = resultado
    return ET.tostring(relaciones, encoding='utf-8', xml_declaration=True) if existe_relaciones else None, importadas
