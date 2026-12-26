"""Local text extraction. No network access, session lookup or Office process."""

from contextlib import closing

import read_session


def _docx_blocks(path):
    """Use python-docx's element classes without loading media or building the whole tree."""
    from docx import Document
    from docx.table import Table
    from docx.oxml.ns import qn

    run, text, ppr, rpr = map(qn, ("w:r", "w:t", "w:pPr", "w:rPr"))

    def paragraph_text(element):
        # Avoid per-run XPath for plain text. Keep python-docx semantics for
        # hyperlinks, tabs, field codes, revisions, breaks and drawings.
        pieces = []
        for node in element._p:
            if node.tag == ppr:
                continue
            if node.tag != run:
                return element.text
            for child in node:
                if child.tag == text:
                    pieces.append(child.text or "")
                elif child.tag != rpr:
                    return element.text
        return "".join(pieces)

    def lines(element):
        if isinstance(element, Table):
            for row in element.rows:
                yield "\t".join(c.text for c in row.cells)
        else:
            yield paragraph_text(element)

    # An older XML parser or non-standard package may need the complete OPC loader.
    # Only fall back before emitting any blocks, so a retry cannot duplicate a prefix.
    started = False
    try:
        with closing(_main_story(path)) as blocks:
            for element in blocks:
                started = True
                yield from lines(element)
        return
    except (ImportError, AttributeError, TypeError, KeyError, ValueError):
        if started:
            raise
    for element in Document(path).iter_inner_content():
        yield from lines(element)


def _main_story(path):
    from zipfile import ZipFile
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from docx.oxml.parser import element_class_lookup
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from lxml import etree

    paragraph, table, body, document = map(qn, ("w:p", "w:tbl", "w:body", "w:document"))
    with ZipFile(path) as package:
        links = parse_xml(package.read("_rels/.rels"))
        parts = [r.get("Target") for r in links if r.get("Type") == RT.OFFICE_DOCUMENT]
        if len(parts) != 1 or not parts[0]:
            raise ValueError("DOCX 未找到唯一主文档")
        with package.open(PackURI.from_rel_ref("/", parts[0]).membername) as stream:
            blocks = etree.iterparse(
                stream, tag=(paragraph, table, body), remove_blank_text=True, resolve_entities=False
            )
            blocks.set_element_class_lookup(element_class_lookup)
            for _, element in blocks:
                parent = element.getparent()
                if element.tag == body and parent.tag == document:
                    return
                # Document.iter_inner_content() selects only ./w:body/w:p | ./w:body/w:tbl.
                if parent.tag != body or parent.getparent().tag != document:
                    continue
                yield Table(element, None) if element.tag == table else Paragraph(element, None)
                element.clear()
                while element.getprevious() is not None:
                    del parent[0]
            raise ValueError("未能识别 DOCX 正文")


def extract(p):
    ext = p.suffix.lower()
    if ext == ".docx":
        yield from _docx_blocks(p)
    elif ext == ".pdf":
        from pypdf import PdfReader

        with p.open("rb") as stream:
            for j, page in enumerate(PdfReader(stream).pages, 1):
                yield f"第{j}页\n" + (page.extract_text() or "[本页无文本层]")
    elif ext in (".xlsx", ".xlsm"):
        import openpyxl

        book = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            for sheet in book:
                yield f"【{sheet.title}】"
                for row in sheet.values:
                    yield "\t".join("" if x is None else str(x) for x in row).rstrip()
        finally:
            book.close()
    else:
        raise ValueError("该格式请使用 download_file")


def blocks(path):
    if path.suffix.lower() in (".txt", ".md", ".csv"):
        # A byte or line split must not change the old read_text() character offsets.
        encoding = "utf-8-sig"
        try:
            with path.open(encoding=encoding) as stream:
                while stream.read(65536):
                    pass
        except UnicodeDecodeError:
            encoding = "gb18030"
        with path.open(encoding=encoding) as stream:
            while block := stream.read(65536):
                yield block
        yield "\n"
    else:
        lines = extract(path)
        try:
            for line in lines:
                yield line + "\n"
        finally:
            lines.close()


def window(path, offset, count):
    remaining = count + 1
    skip = offset
    chunks = []
    stream = blocks(path)
    try:
        for block in stream:
            if skip >= len(block):
                skip -= len(block)
                continue
            piece = block[skip : skip + remaining]
            chunks.append(piece)
            remaining -= len(piece)
            skip = 0
            if not remaining:
                break
    finally:
        stream.close()
    return read_session.Window(offset, "".join(chunks)[:count], remaining > 0)
