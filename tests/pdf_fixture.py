"""Small synthetic PDF with ordinary Type1 text or a raster-only page."""

from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject as Name


def document(*texts, encrypted=False):
    writer = PdfWriter()
    font = DictionaryObject({
        Name("/Type"): Name("/Font"), Name("/Subtype"): Name("/Type1"),
        Name("/BaseFont"): Name("/Helvetica"),
    })
    for text in texts:
        page = writer.add_blank_page(240, 240)
        page[Name("/Resources")] = DictionaryObject({
            Name("/Font"): DictionaryObject({Name("/F1"): font})
        })
        stream = DecodedStreamObject()
        if text is None:
            stream.set_data(b"q 50 0 0 50 0 0 cm BI /W 1 /H 1 /CS /RGB /BPC 8 ID \xff\x00\x00 EI Q")
        else:
            stream.set_data(f"BT /F1 12 Tf 12 150 Td ({text}) Tj ET".encode())
        page[Name("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("synthetic")
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
