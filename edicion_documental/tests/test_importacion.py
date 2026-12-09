from io import BytesIO
from zipfile import ZipFile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from edicion_documental.servicios import importar_docx, sanear_html


def word_con_imagen_y_tab():
    from PIL import Image
    imagen = BytesIO()
    Image.new('RGB', (40, 20), '#1F4E79').save(imagen, format='PNG')
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="png" ContentType="image/png"/></Types>')
        archive.writestr('word/_rels/document.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image.png"/></Relationships>')
        archive.writestr('word/media/image.png', imagen.getvalue())
        archive.writestr('word/document.xml', '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><w:body>
            <w:p><w:r><w:drawing><wp:inline><wp:extent cx="508000" cy="254000"/><wp:docPr id="1" name="Logo" descr="Imagen de prueba"/><a:graphic><a:graphicData><pic:pic><pic:blipFill><a:blip r:embed="rId1"/></pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>
            <w:p><w:pPr><w:ind w:left="720" w:hanging="360"/><w:tabs><w:tab w:val="right" w:pos="4000" w:leader="dot"/></w:tabs></w:pPr><w:r><w:t xml:space="preserve">Texto  con espacios</w:t><w:tab/><w:t>25</w:t></w:r></w:p>
            <w:p><w:r><w:t>Antes</w:t><w:tab/><w:t>Después</w:t></w:r></w:p>
            </w:body></w:document>''')
    return SimpleUploadedFile('imagen.docx', stream.getvalue())


def word_prueba():
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        archive.writestr('word/document.xml', '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
            <w:p><w:r><w:t>Contenido importado</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Celda</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
            </w:body></w:document>''')
    return SimpleUploadedFile('documento.docx', stream.getvalue())


class ImportacionTests(SimpleTestCase):
    def test_conserva_imagen_dimensiones_sangria_y_tabulaciones(self):
        from html.parser import HTMLParser
        from edicion_documental.servicios.imagenes import leer_imagen_embebida
        html = importar_docx(word_con_imagen_y_tab()).html
        class Inspeccion(HTMLParser):
            def __init__(self):
                super().__init__(); self.nodos = []
            def handle_starttag(self, tag, attrs):
                self.nodos.append((tag, dict(attrs)))
        parser = Inspeccion(); parser.feed(html)
        imagen = next(attrs for tag, attrs in parser.nodos if tag == 'img')
        self.assertEqual(leer_imagen_embebida(imagen['src'])[0], 'image/png')
        self.assertIn('width:40pt', imagen['style'])
        self.assertEqual(imagen['alt'], 'Imagen de prueba')
        self.assertIn('margin-left:36pt', html)
        self.assertIn('text-indent:-18pt', html)
        tabs = [attrs for tag, attrs in parser.nodos if attrs.get('data-word-tab')]
        self.assertEqual(len(tabs), 2)
        self.assertTrue(any('display:inline-block' in attrs['style'] for attrs in tabs))
        self.assertTrue(any('flex-grow:1' in attrs['style'] for attrs in tabs))
        self.assertIn('Texto  con espacios', html)
        self.assertIn('white-space:pre-wrap', html)
        self.assertEqual(sanear_html(html), html)

    def test_bloquea_imagenes_activas_y_remotas(self):
        import base64
        for src in ['https://example.com/image.png', 'file:///C:/secret.png',
                    'data:image/svg+xml;base64,' + base64.b64encode(b'<svg onload="alert(1)"/>').decode(),
                    'data:image/png;base64,' + base64.b64encode(b'<svg onload="alert(1)"/>').decode()]:
            with self.subTest(src=src[:30]):
                html = sanear_html(f'<img src="{src}" onerror="alert(1)"><a href="{src}">Enlace</a>')
                self.assertNotIn('<img src=', html)
                self.assertNotIn('onerror', html)
                self.assertNotIn('href="data:', html)
        self.assertNotIn('href=', sanear_html('<a href="d&#9;ata:text/html;base64,PHNjcmlwdD4=">Enlace</a>'))

    def test_encabezado_pie_y_pagina_horizontal(self):
        from xml.etree import ElementTree as E
        from types import SimpleNamespace
        from pypdf import PdfReader
        from convenios_aps.servicios.pdf import generar_pdf_convenio
        w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        rel = '{http://schemas.openxmlformats.org/package/2006/relationships}'
        salida = BytesIO()
        with ZipFile(BytesIO(word_con_imagen_y_tab().read())) as original, ZipFile(salida, 'w') as archive:
            for entry in original.infolist():
                datos = original.read(entry)
                if entry.filename == 'word/document.xml':
                    root = E.fromstring(datos)
                    seccion = E.SubElement(root.find(w + 'body'), w + 'sectPr')
                    E.SubElement(seccion, w + 'pgSz', {w + 'w': '15840', w + 'h': '12240'})
                    E.SubElement(seccion, w + 'pgMar', {w + lado: '720' for lado in ['top', 'right', 'bottom', 'left']})
                    for tipo in ['header', 'footer']:
                        E.SubElement(seccion, w + tipo + 'Reference', {'{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id': tipo, w + 'type': 'default'})
                    datos = E.tostring(root)
                elif entry.filename == 'word/_rels/document.xml.rels':
                    root = E.fromstring(datos)
                    for tipo in ['header', 'footer']:
                        E.SubElement(root, rel + 'Relationship', {'Id': tipo, 'Type': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/' + tipo, 'Target': tipo + '1.xml'})
                    datos = E.tostring(root)
                archive.writestr(entry.filename, datos)
            for tipo, texto in [('header', 'Texto del encabezado'), ('footer', 'Texto del pie')]:
                archive.writestr(f'word/{tipo}1.xml', f'<w:hdr xmlns:w="{w[1:-1]}"><w:p><w:r><w:t>{texto}</w:t></w:r></w:p></w:hdr>')
        resultado = importar_docx(SimpleUploadedFile('secciones.docx', salida.getvalue()))
        self.assertLess(resultado.html.index('Texto del encabezado'), resultado.html.index('Texto  con espacios'))
        self.assertGreater(resultado.html.index('Texto del pie'), resultado.html.index('Después'))
        self.assertIn('data-word-page-width="792"', resultado.html)
        self.assertTrue(any('encabezados y pies' in mensaje for mensaje in resultado.advertencias))
        pdf = PdfReader(BytesIO(generar_pdf_convenio(SimpleNamespace(pk=1, documento_principal=resultado.html))))
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.width), 792, places=1)
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.height), 612, places=1)

    def test_salto_de_pagina_conserva_texto_en_dos_paginas(self):
        from types import SimpleNamespace
        from pypdf import PdfReader
        from convenios_aps.servicios.pdf import generar_pdf_convenio
        stream = BytesIO()
        with ZipFile(stream, 'w') as archive:
            archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
            archive.writestr('word/document.xml', '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
                <w:p><w:r><w:t>Primera hoja</w:t></w:r></w:p><w:p><w:r><w:br w:type="page"/></w:r></w:p>
                <w:p><w:r><w:t>Segunda hoja</w:t></w:r></w:p></w:body></w:document>''')
        resultado = importar_docx(SimpleUploadedFile('saltos.docx', stream.getvalue()))
        pdf = PdfReader(BytesIO(generar_pdf_convenio(SimpleNamespace(pk=1, documento_principal=resultado.html))))
        self.assertEqual(len(pdf.pages), 2)
        self.assertIn('Primera hoja', pdf.pages[0].extract_text())
        self.assertIn('Segunda hoja', pdf.pages[1].extract_text())

    def test_convierte_word_real_y_tabla(self):
        resultado = importar_docx(word_prueba())
        self.assertIn('Contenido importado</p>', resultado.html)
        self.assertIn('<table ', resultado.html)

    def test_rechaza_archivos_falsos_extension_y_limites(self):
        for archivo in [SimpleUploadedFile('falso.docx', b'no es word'),
                        SimpleUploadedFile('antiguo.doc', b'word')]:
            with self.subTest(nombre=archivo.name), self.assertRaises(ValidationError):
                importar_docx(archivo)

    def test_sanea_scripts_enlaces_y_estilos(self):
        html = sanear_html('<script>alert(1)</script><p onclick="x()" style="text-align: center; position:fixed">Hola</p><a href="javascript:alert(1)">enlace</a><img src="x" onerror="x()">')
        for prohibido in ['<script', 'onclick', 'javascript:', 'src="x"', 'onerror', 'position']:
            self.assertNotIn(prohibido, html)
        self.assertIn('text-align:center', html)

    def test_limita_html(self):
        with self.assertRaises(ValidationError):
            sanear_html('a' * (8 * 1024 * 1024 + 1))

    def test_limita_zip_descomprimido(self):
        from unittest.mock import patch
        with patch('edicion_documental.servicios.importacion.MAX_UNCOMPRESSED_BYTES', 10):
            with self.assertRaises(ValidationError):
                importar_docx(word_prueba())

    def test_conserva_formato_heredado_directo_y_celdas_combinadas(self):
        from tinyhtml5 import parse
        stream = BytesIO()
        with ZipFile(stream, 'w') as archive:
            archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
            archive.writestr('word/styles.xml', '''<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                <w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:before="120" w:after="80"/></w:pPr><w:rPr><w:rFonts w:ascii="Arial"/><w:sz w:val="22"/></w:rPr></w:style>
                <w:style w:type="paragraph" w:styleId="Titulo"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:rPr><w:color w:val="1F4E79"/></w:rPr></w:style>
                </w:styles>''')
            archive.writestr('word/document.xml', '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
                <w:p><w:pPr><w:pStyle w:val="Titulo"/><w:jc w:val="center"/><w:spacing w:after="0"/></w:pPr><w:r><w:rPr><w:sz w:val="44"/><w:b/></w:rPr><w:t>Portada azul</w:t></w:r><w:r><w:t> texto heredado</w:t></w:r></w:p>
                <w:tbl><w:tblPr><w:tblBorders><w:insideV w:val="single" w:sz="8" w:color="234E52"/></w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="2000"/><w:gridCol w:w="2000"/></w:tblGrid><w:tr>
                <w:tc><w:tcPr><w:gridSpan w:val="2"/><w:shd w:fill="234E52"/><w:vAlign w:val="center"/></w:tcPr><w:p><w:r><w:rPr><w:color w:val="FFFFFF"/></w:rPr><w:t>Encabezado combinado</w:t></w:r></w:p></w:tc>
                </w:tr><w:tr><w:tc><w:tcPr><w:tcW w:w="2000" w:type="dxa"/><w:shd w:fill="F2F9F9"/></w:tcPr><w:p><w:r><w:t>Celda uno</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Celda dos</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
                </w:body></w:document>''')
        html = importar_docx(SimpleUploadedFile('estilos.docx', stream.getvalue())).html
        raiz = parse(html, namespace_html_elements=False)
        titulo = next(raiz.iter('h1'))
        self.assertIn('text-align:center', titulo.get('style'))
        self.assertIn('margin-top:6pt', titulo.get('style'))
        self.assertIn('margin-bottom:0pt', titulo.get('style'))
        self.assertIn('color:#1F4E79', titulo.get('style'))
        self.assertIn('font-size:22pt', next(titulo.iter('span')).get('style'))
        celdas = list(raiz.iter('td'))
        self.assertEqual(celdas[0].get('colspan'), '2')
        self.assertIn('background-color:#234E52', celdas[0].get('style'))
        self.assertIn('vertical-align:middle', celdas[0].get('style'))
        self.assertIn('color:#FFFFFF', next(celdas[0].iter('span')).get('style'))
        self.assertEqual([col.get('style') for col in raiz.iter('col')], ['width:50%', 'width:50%'])
        self.assertIn('background-color:#F2F9F9', celdas[1].get('style'))
        self.assertNotIn('sag', html)
        self.assertEqual(sanear_html(html), html)

    def test_no_permite_css_activo_al_ampliar_formatos(self):
        html = sanear_html('<p style="position:fixed; background-image:url(https://example.com/x); width:50%; font-weight:bold; margin-top:6pt" onclick="alert(1)">Texto</p>')
        self.assertNotIn('position', html)
        self.assertNotIn('url(', html)
        self.assertNotIn('onclick', html)
        self.assertIn('width:50%', html)
        self.assertIn('font-weight:bold', html)
