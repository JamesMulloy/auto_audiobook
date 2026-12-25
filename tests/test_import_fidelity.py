"""Synthetic publications with several logical chapters or representations per file."""

from zipfile import ZipFile

import pytest

from studio.importer import import_book


def _epub(tmp_path, body, *, nav=None, ncx=None, include_nav=False):
    path = tmp_path / "story.epub"
    with ZipFile(path, "w") as book:
        book.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>',
        )
        manifest = '<item id="story" href="text/story.xhtml"/>'
        if ncx:
            manifest += '<item id="legacy" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
            book.writestr("toc.ncx", ncx)
        if nav:
            manifest += '<item id="map" href="nav.xhtml" properties="nav"/>'
            book.writestr("nav.xhtml", nav)
        front = '<itemref idref="map" linear="no"/>' if include_nav else ""
        book.writestr(
            "book.opf",
            f"<package><manifest>{manifest}</manifest>"
            f'<spine>{front}<itemref idref="story"/></spine></package>',
        )
        book.writestr("text/story.xhtml", f"<html><body>{body}</body></html>")
    return import_book(path)


_NCX = """<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>
<navPoint><navLabel><text>First</text></navLabel><content src="text/story.xhtml#a"/></navPoint>
<navPoint><navLabel><text>Second</text></navLabel><content src="text/story.xhtml#b"/></navPoint>
</navMap></ncx>"""


def test_epub_nav_separates_chapters_without_narrating_navigation(tmp_path):
    nav = """<html xmlns:epub="http://www.idpf.org/2007/ops"><body>
    <nav epub:type="page-list"><a href="text/story.xhtml#a">1</a></nav>
    <nav epub:type="landmarks"><a href="text/story.xhtml">Start reading</a></nav>
    <nav epub:type="toc"><h1>Contents</h1><ol>
    <li><a href="text/story.xhtml#a">La <em>rivière</em></a></li>
    <li><a href="text/story.xhtml#caf%C3%A9">The café</a></li>
    <li><a href="text/story.xhtml#c">Publisher label</a></li>
    </ol></nav></body></html>"""
    book = _epub(
        tmp_path,
        '<section id="a"><p>We rowed.</p><p id="b">We landed.</p></section>'
        '<a name="café"></a><p>We ate.</p><h2 id="c">Home</h2><p>We slept.</p>',
        nav=nav.encode("utf-16"),
        ncx=_NCX,
        include_nav=True,
    )
    assert [(c["title"], c["source"]) for c in book["chapters"]] == [
        ("La rivière", "We rowed.\nWe landed."),
        ("The café", "We ate."),
        ("Home", "Home\nWe slept."),
    ]
    assert any("navigation" in message for message in book["warnings"])


def test_epub_ncx_preserves_preface_and_inline_words(tmp_path):
    book = _epub(
        tmp_path,
        '<p>Opening words.</p><p id="a">The wa<span id="inside">ter</span> rose.</p>'
        '<div id="b"><p>We ran.</p></div>',
        ncx=_NCX.replace(
            "</navMap>",
            "<navPoint><navLabel><text>Inside</text></navLabel>"
            '<content src="text/story.xhtml#inside"/></navPoint></navMap>',
        ),
    )
    assert [(c["title"], c["source"]) for c in book["chapters"]] == [
        ("Section 1", "Opening words."),
        ("First", "The water rose."),
        ("Second", "We ran."),
    ]


def test_epub_retains_prose_in_navigation_document_and_unmarked_menus(tmp_path):
    book = _epub(
        tmp_path,
        "<nav>Where shall we go?</nav><p>North.</p>",
        nav='<body><p>Author’s note.</p><nav role="doc-toc">'
        '<a href="text/story.xhtml">Journey</a></nav></body>',
        include_nav=True,
    )
    assert [c["source"] for c in book["chapters"]] == ["Author’s note.", "Where shall we go?\nNorth."]
    assert book["chapters"][0]["segments"][0]["review"]
    assert book["chapters"][1]["title"] == "Journey"


def test_epub_bookmark_after_printed_heading_keeps_body_with_title(tmp_path):
    book = _epub(
        tmp_path,
        '<h1>River</h1><p id="a">We rowed.</p><h2>Shore</h2><p id="b">We landed.</p>',
        ncx=_NCX,
    )
    assert [(c["title"], c["source"]) for c in book["chapters"]] == [
        ("River", "River\nWe rowed."),
        ("Shore", "Shore\nWe landed."),
    ]


def test_epub_bad_link_does_not_hide_a_usable_file_label(tmp_path):
    book = _epub(
        tmp_path,
        "<p>The door shut.</p>",
        nav='<nav><a href="https://[broken">External</a>'
        '<a href="text/story.xhtml#missing">The visitor</a></nav>',
    )
    assert book["chapters"][0]["title"] == "The visitor"
    assert any("invalid table of contents link" in message for message in book["warnings"])


def _word(tmp_path, body, **options):
    path = tmp_path / "story.docx"
    with ZipFile(path, "w") as book:
        book.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            f"<w:body>{body}</w:body></w:document>",
        )
    return import_book(path, **options)


@pytest.mark.parametrize("markup", ['<w:br w:type="page"/>', "<w:br/>", "<w:cr/>"])
def test_word_breaks_keep_dialogue_and_prose_together(tmp_path, markup):
    book = _word(
        tmp_path,
        f"<w:p><w:r><w:t>Alice said, ‘Stay</w:t>{markup}<w:t>with me.’</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>She saw</w:t>{markup}<w:t>Bob leave.</w:t></w:r></w:p>",
    )
    (chapter,) = book["chapters"]
    assert chapter["source"] == "Alice said, ‘Stay\nwith me.’\nShe saw\nBob leave."
    assert [(s["kind"], s["speaker"], s["text"]) for s in chapter["segments"]] == [
        ("narration", "Narrator", "Alice said,"),
        ("dialogue", "Alice", "‘Stay with me.’"),
        ("narration", "Narrator", "She saw Bob leave."),
    ]
    assert not chapter["segments"][1]["review"]


def test_word_poetry_profile_preserves_unstyled_lines(tmp_path):
    book = _word(
        tmp_path,
        "<w:p><w:r><w:t>Soft rain</w:t><w:br/><w:t>at night</w:t></w:r></w:p>",
        profile="poetry",
    )
    assert [s["text"] for s in book["chapters"][0]["segments"]] == ["Soft rain", "at night"]


@pytest.mark.parametrize("modern", [True, False])
def test_word_alternate_drawings_read_one_text_box_in_order(tmp_path, modern):
    box = (
        "<w:txbxContent><w:p><w:r><w:t>First line.</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Last line.</w:t></w:r></w:p></w:txbxContent>"
    )
    book = _word(
        tmp_path,
        "<w:p><w:r><w:t>Before.</w:t><mc:AlternateContent>"
        f"<mc:Choice><w:drawing>{box if modern else '<w:t/>'}</w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict>{box}</w:pict></mc:Fallback>"
        "</mc:AlternateContent><w:t>After.</w:t></w:r></w:p>",
    )
    assert book["chapters"][0]["source"] == "Before.\nFirst line.\nLast line.\nAfter."


def test_word_breaks_and_current_revision(tmp_path):
    book = _word(
        tmp_path,
        '<w:p><w:pPr><w:tabs><w:tab w:val="left"/></w:tabs></w:pPr>'
        '<w:r><w:t>Opening.</w:t><w:br w:type="page"/><w:t>Chapter Two</w:t><w:cr/></w:r>'
        "<w:del><w:r><w:delText>Old.</w:delText><w:br/></w:r></w:del>"
        "<w:moveFrom><w:r><w:t>Moved.</w:t></w:r></w:moveFrom>"
        "<w:ins><w:r><w:t>Well</w:t><w:noBreakHyphen/><w:t>lit.</w:t></w:r></w:ins></w:p>"
        "<w:p><w:moveTo><w:r><w:t>Moved.</w:t></w:r></w:moveTo></w:p>"
        '<w:p><w:pPr><w:pStyle w:val="Verse"/></w:pPr>'
        "<w:r><w:t>Soft rain</w:t><w:br/><w:t>at night</w:t></w:r></w:p>",
    )
    first, second = book["chapters"]
    assert first["source"] == "Opening."
    assert second["title"] == "Chapter Two"
    assert second["source"] == "Chapter Two\nWell‑lit.\nMoved.\nSoft rain\nat night"
    assert [s["text"] for s in second["segments"] if s["kind"] == "poetry"] == ["Soft rain", "at night"]
    assert any("Tracked changes" in message for message in book["warnings"])
