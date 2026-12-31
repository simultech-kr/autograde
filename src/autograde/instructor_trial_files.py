"""Reproducible inputs for the two-seat exercise. Never consult the live roster."""
from io import BytesIO
from zipfile import ZipFile, ZipInfo


STUDENTS = ("990001", "990002")
_MARKS = ((72, "SEAT_ALPHA"), (98, "SEAT_BRAVO"))


def _archive(files: dict[str, bytes]) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, data in files.items():
            entry = ZipInfo(name)  # Fixed 1980 timestamp and stored bytes, independent of zlib.
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, data)
    return output.getvalue()


def _pdf(student: str) -> bytes:
    """Match the single-page PDFs used by the installed shared-seat trials."""
    if student not in STUDENTS:
        raise ValueError("Only the two synthetic seats are supported")
    stream = f"BT /F1 18 Tf 40 240 Td (Seat {student}) Tj ET\n".encode()
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 360 300] /Contents 4 0 R "
         b"/Resources << /Font << /F1 5 0 R >> >> >>"),
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    )
    body = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(body))
        body.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(body)
    size = len(objects) + 1
    body.extend(f"xref\n0 {size}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        body.extend(f"{offset:010d} 00000 n \n".encode())
    body.extend(f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(body)


def _grades() -> bytes:
    """A fixed, single-sheet XLSX with inline IDs, numeric scores and no author or clock metadata."""
    package = "http://schemas.openxmlformats.org/package/2006"
    document = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    sheet = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    content = "application/vnd.openxmlformats-officedocument.spreadsheetml"

    def relationship(kind, target):
        return (f'<Relationships xmlns="{package}/relationships">'
                f'<Relationship Id="rId1" Type="{document}/{kind}" Target="{target}"/>'
                '</Relationships>').encode()

    rows = [("학번", "중간고사", "개인 확인 문구", "교수자 메모")]
    rows.extend((student, mark, marker, "FACULTY_ONLY")
                for student, (mark, marker) in zip(STUDENTS, _MARKS, strict=True))
    cells = []
    for number, values in enumerate(rows, 1):
        cells.append(f'<row r="{number}">')
        for column, value in zip("ABCD", values, strict=True):
            ref = f"{column}{number}"
            if isinstance(value, int):
                cells.append(f'<c r="{ref}" t="n"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>')
        cells.append("</row>")

    return _archive({
        "[Content_Types].xml": (
            f'<Types xmlns="{package}/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{content}.sheet.main+xml"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{content}.worksheet+xml"/>'
            '</Types>').encode(),
        "_rels/.rels": relationship("officeDocument", "xl/workbook.xml"),
        "xl/workbook.xml": (
            f'<workbook xmlns="{sheet}" xmlns:r="{document}">'
            '<sheets><sheet name="성적" sheetId="1" r:id="rId1"/></sheets></workbook>').encode(),
        "xl/_rels/workbook.xml.rels": relationship("worksheet", "worksheets/sheet1.xml"),
        "xl/worksheets/sheet1.xml": (
            f'<worksheet xmlns="{sheet}"><dimension ref="A1:D3"/>'
            '<cols><col min="1" max="4" width="21" customWidth="1"/></cols>'
            f'<sheetData>{"".join(cells)}</sheetData></worksheet>').encode(),
    })


def build_files() -> dict[str, bytes]:
    """Return separate uploads for the roster, batch materials and gradebook screens."""
    return {
        "roster.csv": ("\r\n".join(("학번", *STUDENTS, ""))).encode("utf-8-sig"),
        "materials.zip": _archive({f"{student}.pdf": _pdf(student) for student in STUDENTS}),
        "grades.xlsx": _grades(),
    }
