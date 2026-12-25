"""Local readers for novels, manuscripts and scans. No external resources are fetched."""

import codecs
import posixpath
import re
import threading
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile

from lxml import etree, html

from .parsing import MAX_TEXT, Block, is_heading, lines, make_book

_PDF_LOCK = threading.Lock()


def _check(text: str) -> None:
    if len(text) > MAX_TEXT:
        raise ValueError("This book is too long. Please import one volume at a time.")
    if "\0" in text:
        raise ValueError("This file looks like binary data. Save it as UTF-8 text and try again.")


def _decode(data: bytes, warnings: list[str]) -> str:
    try:
        if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            return data.decode("utf-32")
        if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return data.decode("utf-16")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            warnings.append(
                "Read text as Windows-1252. If punctuation looks wrong, import a UTF-8 copy."
            )
            return data.decode("cp1252")
    except UnicodeDecodeError as error:
        raise ValueError("Unknown text encoding. Save a UTF-8 copy and import it again.") from error


def _flow(blocks, profile):
    """Rejoin common hard wraps, retaining the exact line breaks in the source."""
    if profile in ("poetry", "experimental", "drama"):
        yield from blocks
        return
    pending = []
    for block in blocks:
        text = block.text.strip()
        if pending:
            last = pending[-1].text.strip()
            if (
                block.kind
                or not text
                or block.chapter
                or block.issue != pending[0].issue
                or text[0] in "“‘\"'«—–「『*#~•"
                or not (text[0].islower() or (len(last) >= 48 and last[-1] not in '.!?:;…。？！"”’»'))
            ):
                yield Block("\n".join(p.text for p in pending), issue=pending[0].issue)
                pending.clear()
        if text and not block.kind and not block.chapter and text[0] not in "*#~•":
            pending.append(block)
        else:
            yield block
    if pending:
        yield Block("\n".join(p.text for p in pending), issue=pending[0].issue)


def parse_text(text: str, *, profile: str = "fiction", paragraphs: bool = False) -> dict:
    _check(text)
    return make_book(_flow(lines(text, numbered=True), profile), profile=profile, paragraphs=paragraphs)


def _xml(data: bytes):
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    return etree.fromstring(data, parser=parser)


def _value(parent, name):
    return parent.findtext(".//{*}" + name, default="").strip()


def _resource(base: str, uri: str) -> str:
    url = urlsplit(uri)
    if url.scheme or url.netloc or not url.path:
        return ""
    path = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(url.path)))
    return path if not path.startswith(("/", "../")) else ""


class _Archive:
    """Read in place with a cumulative budget, including repeated spine references."""

    def __init__(self, archive):
        self.archive = archive
        self.remaining = 256 * 1024 * 1024
        if len(archive.infolist()) > 30_000:
            raise ValueError("Too many files inside this book. Try importing one volume at a time.")

    def __contains__(self, name):
        return name in self.archive.NameToInfo

    def read(self, name: str) -> bytes:
        if name not in self:
            raise ValueError(f"Missing part of the book ({name[:100]}). Try a fresh copy.")
        entry = self.archive.getinfo(name)
        self.remaining -= entry.file_size
        if self.remaining < 0 or entry.file_size > 48 * 1024 * 1024:
            raise ValueError("The expanded book is too large. Try a smaller edition.")
        if entry.flag_bits & 1:
            raise ValueError("The book is encrypted. Import an unlocked copy.")
        return self.archive.read(entry)


_BLOCKS = {
    "html",
    "body",
    "main",
    "article",
    "section",
    "blockquote",
    "aside",
    "header",
    "footer",
    "div",
    "p",
    "ul",
    "ol",
    "li",
    "dl",
    "dt",
    "dd",
    "pre",
    "address",
    "table",
    "thead",
    "tbody",
    "th",
    "tr",
    "td",
    "figure",
    "figcaption",
    "nav",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
}
_SKIP = {"head", "script", "style", "template", "noscript"}


def _navigation(node):
    types = node.get("epub:type", "").split()
    roles = node.get("role", "").split()
    if "toc" in types or "doc-toc" in roles:
        return "toc"
    if "page-list" in types or "landmarks" in types or "doc-pagelist" in roles:
        return "auxiliary"
    return ""


def _html_blocks(
    markup: str, warnings: list[str], *, labels: dict[str, str] | None = None, navigation=False
) -> list[Block]:
    """Walk inline runs together. Adding spaces around every span corrupts words."""
    if not markup.strip():
        return []
    parser = html.HTMLParser(encoding="utf-8", no_network=True)
    root = html.document_fromstring(markup.encode("utf-8"), parser=parser)
    if any(entry.level_name == "FATAL" for entry in parser.error_log):
        raise ValueError("The book contains incomplete or excessively nested HTML.")
    result, buffer = [], []
    chapter = ""

    def append(piece):
        if piece and (buffer or piece.strip()):
            buffer.append(piece)

    def flush(kind):
        nonlocal chapter
        text = " ".join("".join(buffer).split())
        buffer.clear()
        if text:
            if not kind and is_heading(text):
                kind = "heading"
            if kind == "thought" and not re.search(r"\b(?:thought|thinks)\b", text, re.IGNORECASE):
                kind = ""
            if chapter and kind == "heading":
                chapter = text
            elif chapter and result and result[-1].kind == "heading":
                # Some contents links land just below the printed title.
                chapter = ""
            result.append(Block(text, kind, chapter=chapter))
            chapter = ""

    def walk(node, kind=""):
        nonlocal chapter
        tag = node.tag
        if not isinstance(tag, str) or tag in _SKIP:
            return
        if navigation and tag == "nav" and _navigation(node) and node.find(".//a[@href]") is not None:
            flush(kind)
            warnings.append("EPUB navigation lists were left out of the script.")
            return
        if tag == "br":
            flush(kind)
            return
        if tag == "hr":
            flush(kind)
            result.append(Block("", "silence"))
            return
        if tag == "img":
            if alt := node.get("alt", "").strip():
                buffer.extend((" ", alt, " "))
            return
        outer = kind
        if tag in _BLOCKS:
            flush(outer)
            semantic = " ".join(node.get(a, "") for a in ("epub:type", "class", "role")).lower()
            if tag == "table":
                kind = "table"
            elif re.search(r"\b(?:footnote|endnote|doc-footnote)\b", semantic):
                kind = "footnote"
            elif tag in ("h1", "h2") and not kind:
                kind = "heading"
            elif re.search(r"\b(?:poem|poetry|verse|stanza|song|lyrics)\b", semantic):
                kind = "poetry"
            elif "letter" in semantic.split():
                kind = "letter"
            elif tag == "p" and not kind and node.find("em") is not None:
                kind = "thought"
        # Empty anchors before a paragraph point at the next readable block.
        # Never split a word or paragraph at an inline link target.
        if labels and not buffer and not chapter:
            anchor = node.get("id") or (node.get("name") if tag == "a" else None)
            if anchor:
                chapter = labels.get(anchor, "")
        append(node.text)
        for child in node:
            walk(child, kind)
            append(child.tail)
        if tag in _BLOCKS:
            flush(kind)

    walk(root)
    flush("")
    if root.find(".//img") is not None or root.find(".//svg") is not None:
        warnings.append("Artwork is not narrated. Check any captions, maps and image-only pages.")
    return result


def _toc(archive, manifest, warnings):
    """Recover human titles even when chapter text starts without a heading."""
    labels, legacy = {}, {}
    for name, item in manifest.values():
        if not name or name not in archive:
            continue
        try:
            if "nav" in item.get("properties", "").split():
                data = archive.read(name)
                try:
                    markup = _decode(data, warnings)
                except ValueError:
                    warnings.append(
                        "The table of contents could not be decoded. Check the chapter names."
                    )
                    continue
                nav = html.document_fromstring(
                    markup.encode("utf-8"),
                    parser=html.HTMLParser(encoding="utf-8", no_network=True),
                )
                menus = nav.findall(".//nav")
                contents = [menu for menu in menus if _navigation(menu) == "toc"]
                if not contents:
                    contents = [menu for menu in menus if not _navigation(menu)]
                entries = [
                    (a.get("href", ""), a.text_content())
                    for menu in contents
                    for a in menu.findall(".//a")
                ]
                target = labels
            elif item.get("media-type") == "application/x-dtbncx+xml":
                ncx = _xml(archive.read(name))
                target = legacy
                entries = [
                    (point.find("./{*}content").get("src", ""), _value(point, "text"))
                    for point in ncx.findall(".//{*}navPoint")
                    if point.find("./{*}content") is not None
                ]
            else:
                continue
            for href, text in entries:
                try:
                    reference = name if href.startswith("#") else _resource(name, href)
                except ValueError:
                    warnings.append("An invalid table of contents link was ignored.")
                    continue
                if reference and text.strip():
                    fragment = unquote(urlsplit(href).fragment)
                    target.setdefault(reference, {}).setdefault(fragment, " ".join(text.split())[:200])
        except etree.LxmlError:
            warnings.append("The table of contents could not be read. Check the chapter names.")
    return legacy | labels


def _epub(archive, progress, warnings):
    container = _xml(archive.read("META-INF/container.xml"))
    root = container.find(".//{*}rootfile")
    if root is None:
        raise ValueError("This EPUB has no book manifest.")
    opf = root.get("full-path", "")
    package = _xml(archive.read(opf))
    manifest = {
        item.get("id"): (_resource(opf, item.get("href", "")), item)
        for item in package.findall(".//{*}manifest/{*}item")
    }
    encrypted = set()
    if "META-INF/encryption.xml" in archive:
        encryption = _xml(archive.read("META-INF/encryption.xml"))
        encrypted = {unquote(e.get("URI", "")) for e in encryption.findall(".//{*}CipherReference")}
    cover_id = next(
        (meta.get("content") for meta in package.findall(".//{*}meta") if meta.get("name") == "cover"),
        "",
    )
    cover = None
    for id_, (name, item) in manifest.items():
        props = item.get("properties", "").split()
        if (
            id_ == cover_id
            or "cover-image" in props
            or (
                id_
                and id_.casefold() in ("cover", "cover-image")
                and item.get("media-type", "").startswith("image/")
            )
        ):
            if name in archive and name not in encrypted:
                cover = archive.read(name)
            break
    spine = package.findall(".//{*}spine/{*}itemref")
    if not spine:
        raise ValueError("The EPUB is missing its reading order. Try another edition.")
    labels = _toc(archive, manifest, warnings)
    blocks, section = [], 0
    for index, ref in enumerate(spine, 1):
        if progress:
            progress(index, len(spine), f"Reading section {index} of {len(spine)}")
        if ref.get("idref") not in manifest:
            raise ValueError("A section of this EPUB is missing. Try a fresh copy.")
        name, item = manifest[ref.get("idref")]
        if name in encrypted:
            raise ValueError("This EPUB contains protected text. Import a DRM-free edition.")
        if not name or item.get("media-type", "").startswith(("image/", "audio/", "video/")):
            warnings.append(
                f"Section {index} contains media or external content. Check the original EPUB."
            )
            continue
        navigation = "nav" in item.get("properties", "").split()
        titles = labels.get(name, {})
        content = _html_blocks(
            _decode(archive.read(name), warnings), warnings, labels=titles, navigation=navigation
        )
        if not content:
            if not navigation:
                warnings.append(
                    f"Section {index} has no readable text. Check for images or a blank page."
                )
            continue
        section += 1
        first = content[0]
        if first.kind == "heading":
            first.chapter = first.text
        elif not first.chapter:
            # A single broken bookmark can still supply a file-level title.
            if len(titles) == 1 and not any(block.chapter for block in content):
                first.chapter = next(iter(titles.values()))
            else:
                first.chapter = titles.get("", f"Section {section}")
        if navigation or ref.get("linear") == "no":
            content[0].issue = "Check whether to read this supplementary section"
        blocks.extend(content)
    return blocks, _value(package, "title"), _value(package, "creator"), cover


def _word_content(tree, warnings):
    """Keep the current revision and one readable representation of each drawing."""
    revisions = list(tree.iterdescendants("{*}del", "{*}moveFrom"))
    if revisions:
        warnings.append("Tracked changes were found. Deleted text was left out of the script.")
    for node in revisions:
        node.getparent().remove(node)
    for alternate in reversed(tree.findall(".//{*}AlternateContent")):
        branches = alternate.findall("./{*}Choice") + alternate.findall("./{*}Fallback")
        if branches:
            selected = next(
                (b for b in branches if any((t.text or "").strip() for t in b.iter("{*}t"))),
                branches[0],
            )
            for branch in branches:
                if branch is not selected:
                    alternate.remove(branch)


def _word_paragraphs(paragraph, warnings):
    text = []
    for event, child in etree.iterwalk(paragraph, events=("start", "end")):
        if not isinstance(child.tag, str):
            continue
        tag = etree.QName(child).localname
        if tag == "p" and child is not paragraph:
            # A text box can have multiple paragraphs inside a single drawing run.
            if text:
                yield "".join(text)
                text.clear()
        elif event == "start":
            if tag == "t":
                text.append(child.text or "")
            elif tag == "tab" and etree.QName(child.getparent()).localname == "r":
                text.append("\t")
            elif tag == "noBreakHyphen":
                text.append("‑")
            elif tag in ("br", "cr"):
                text.append("\n")
            elif tag == "drawing":
                warnings.append("Check embedded illustrations and text boxes in the original document.")
    if text or paragraph.find(".//{*}p") is None:
        yield "".join(text)


def _word_blocks(body, hint, profile):
    # Keep layout breaks in the source, but parse quotations across them.
    prose = []
    for block in lines(body):
        if hint and block.text.strip():
            block.kind = hint
        if not block.kind and block.text.strip() and profile not in ("poetry", "experimental", "drama"):
            prose.append(block.text)
            continue
        if prose:
            yield Block("\n".join(prose))
            prose.clear()
        yield block
    if prose:
        yield Block("\n".join(prose))


def _docx(archive, warnings, profile):
    document = _xml(archive.read("word/document.xml"))
    title = author = ""
    if "docProps/core.xml" in archive:
        props = _xml(archive.read("docProps/core.xml"))
        title, author = _value(props, "title"), _value(props, "creator")

    def paragraphs(tree, kind=""):
        _word_content(tree, warnings)
        for paragraph in tree.iter("{*}p"):
            if next(paragraph.iterancestors("{*}p"), None) is not None:
                continue
            style = paragraph.find("./{*}pPr/{*}pStyle")
            style_id = next(iter(style.attrib.values()), "").lower() if style is not None else ""
            hint = kind
            if not hint:
                if next(paragraph.iterancestors("{*}tbl"), None) is not None:
                    hint = "table"
                elif style_id in ("heading1", "heading2"):
                    hint = "heading"
                elif "verse" in style_id or "poem" in style_id:
                    hint = "poetry"
            for body in _word_paragraphs(paragraph, warnings):
                yield from _word_blocks(body, hint, profile)

    blocks = list(paragraphs(document))
    for name in ("word/footnotes.xml", "word/endnotes.xml"):
        if name in archive:
            notes = [b for b in paragraphs(_xml(archive.read(name)), "footnote") if b.text.strip()]
            if notes:
                notes[0].chapter = "Notes"
                blocks.extend(notes)
    return blocks, title, author, None


def _pdf(path: Path, progress, warnings):
    import pypdfium2 as pdf

    blocks, ocr = [], None
    with closing(pdf.PdfDocument(path)) as document:
        metadata = document.get_metadata_dict()
        if len(document) > 20_000:
            raise ValueError("Too many pages. Try importing one volume at a time.")
        length = 0
        for index in range(len(document)):
            page_no = index + 1
            if progress:
                progress(page_no, len(document), f"Reading page {page_no} of {len(document)}")
            with closing(document[index]) as page, closing(page.get_textpage()) as text_page:
                text = text_page.get_text_bounded()
                issue = ""
                width, height = page.get_size()
                if not text.strip() or (len(text.strip()) < 50 and _has_scan(page, width * height)):
                    if progress:
                        progress(page_no, len(document), f"Recognizing text on page {page_no}")
                    if ocr is None:
                        from rapidocr_onnxruntime import RapidOCR

                        ocr = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1)
                    scale = min(3, 1950 / max(width, height, 1))
                    with closing(page.render(scale=scale)) as bitmap:
                        result, _ = ocr(bitmap.to_pil(), text_score=0.25)
                    if result:
                        issue = f"Check scanned text on page {page_no}"
                        text = "\n".join(row[1] for row in result)
                    elif not text.strip():
                        warnings.append(f"No readable text on page {page_no}. Check the original PDF.")
                length += len(text)
                if length > MAX_TEXT:
                    raise ValueError("This PDF is too long. Try importing one volume at a time.")
                for block in lines(text):
                    block.issue = issue
                    blocks.append(block)
    warnings.append("Check PDF reading order, repeated headers, page numbers and any columns.")
    if ocr is not None:
        warnings.append(
            "Scanned pages were read locally with OCR. Check names, punctuation and missed text."
        )
    return blocks, metadata.get("Title", ""), metadata.get("Author", ""), None


def _has_scan(page, area):
    from pypdfium2.raw import FPDF_PAGEOBJ_IMAGE

    for image in page.get_objects(filter=[FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = image.get_bounds()
        if abs((right - left) * (top - bottom)) > 0.5 * area:
            return True
    return False


def import_book(path: Path, *, profile: str = "fiction", progress=None, paragraphs=False) -> dict:
    path = Path(path)
    suffix = path.suffix.lower()
    warnings, cover = [], None
    title = author = ""
    if suffix in (".txt", ".md", ".markdown"):
        if path.stat().st_size > MAX_TEXT * 4:
            raise ValueError("This book is too long. Please import one volume at a time.")
        text = _decode(path.read_bytes(), warnings)
        _check(text)
        if suffix == ".txt":
            blocks = _flow(lines(text, numbered=True), profile)
        else:
            from markdown_it import MarkdownIt

            markup = MarkdownIt("commonmark", {"breaks": True}).enable("table").render(text)
            blocks = _html_blocks(markup, warnings)
    elif suffix in (".epub", ".docx"):
        try:
            with ZipFile(path) as raw:
                archive = _Archive(raw)
                if suffix == ".epub":
                    blocks, title, author, cover = _epub(archive, progress, warnings)
                else:
                    blocks, title, author, cover = _docx(archive, warnings, profile)
        except (BadZipFile, etree.LxmlError) as error:
            raise ValueError("This book appears damaged. Try a fresh, unlocked copy.") from error
    elif suffix == ".pdf":
        import pypdfium2 as pdf

        try:
            # PDFium cannot safely load multiple books on different threads.
            with _PDF_LOCK:
                blocks, title, author, cover = _pdf(path, progress, warnings)
        except pdf.PdfiumError as error:
            raise ValueError(
                "Cannot read this PDF. Try an unlocked PDF with selectable text."
            ) from error
        blocks = _flow(blocks, profile)
    else:
        raise ValueError("Choose an EPUB, TXT, Markdown, DOCX or PDF file.")
    return make_book(
        blocks,
        title=title.strip() or path.stem,
        author=author,
        cover=cover,
        warnings=list(dict.fromkeys(warnings)),
        profile=profile,
        paragraphs=paragraphs,
    )
