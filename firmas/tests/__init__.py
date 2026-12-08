from io import BytesIO

from pypdf import PdfWriter


def pdf_prueba(*, rotacion=0):
    escritor = PdfWriter()
    pagina = escritor.add_blank_page(width=612, height=792)
    if rotacion:
        pagina.rotate(rotacion)
    salida = BytesIO()
    escritor.write(salida)
    return salida.getvalue()
