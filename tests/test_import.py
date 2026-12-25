"""Small, generated books exercise the import boundary without network access."""

import re
from zipfile import ZipFile

import pytest
from PIL import Image, ImageDraw, ImageFont

from studio.importer import import_book, parse_text
from studio.parsing import MAX_SEGMENT


def _script(book):
    return [s for c in book["chapters"] for s in c["segments"]]


def _spoken(book):
    return [s for s in _script(book) if s["kind"] == "dialogue"]


def _assert_preserved(book):
    for chapter in book["chapters"]:
        joined = "".join(x["text"] for x in chapter["segments"])
        assert "".join(chapter["source"].split()) == "".join(joined.split())
        for segment in chapter["segments"]:
            assert segment["text"] or segment["kind"] == "silence"
            assert 0 <= segment["confidence"] <= 1
            assert segment["pause"] >= 0
            assert segment["scene"] >= 1
            assert len(segment["text"]) <= MAX_SEGMENT


def test_paragraph_mode_groups_only_narration_and_preserves_source(tmp_path):
    source = (
        "Chapter One\n"
        "The gate opened.  The rain stopped.  “Wait. Stay here,” whispered Nell. “It’s dark. Listen!”\n"
        "“Fine. I’ll wait,” said June. The branches cracked. A fox ran.\n\n"
        "Another day came. Nothing stirred.\n***\nDr. May stood up. Nobody moved.\n"
        "Chapter Two\nThe tide rose. They ran.\n"
    )
    path = tmp_path / "Gate.txt"
    path.write_text(source, encoding="utf-8")
    default = import_book(path)
    assert default == import_book(path, paragraphs=False)
    assert default["chapters"] == parse_text(source)["chapters"]
    assert [s["text"] for s in _script(default)[1:3]] == ["The gate opened.", "The rain stopped."]

    grouped = import_book(path, paragraphs=True)
    assert grouped["chapters"] == parse_text(source, paragraphs=True)["chapters"]
    assert "\n".join(c["source"] for c in grouped["chapters"]) == source
    assert _spoken(grouped) == _spoken(default)
    assert [s["speaker"] for s in _spoken(grouped)] == ["Nell"] * 4 + ["June"] * 2
    narration = [s for s in _script(grouped) if s["kind"] == "narration"]
    assert [(s["scene"], s["text"]) for s in narration] == [
        (1, "The gate opened.  The rain stopped."),
        (1, "whispered Nell."),
        (1, "said June. The branches cracked. A fox ran."),
        (1, "Another day came. Nothing stirred."),
        (2, "Dr. May stood up. Nobody moved."),
        (1, "The tide rose. They ran."),
    ]
    assert narration[2]["pause"] > narration[3]["pause"]  # Keep the blank line's longer pause.
    _assert_preserved(grouped)


@pytest.mark.parametrize("ending", ["dusk.", "night"])
def test_grouping_preserves_an_exact_fit_after_a_sentence_boundary(tmp_path, ending):
    # The separator before the second take stays in the source, not in the take's budget.
    tail = ("Leaf " * MAX_SEGMENT)[: MAX_SEGMENT - len(ending)] + ending
    source = "Intro.  " + tail
    path = tmp_path / "Boundary.txt"
    path.write_text(source, encoding="utf-8")
    grouped = import_book(path, paragraphs=True)
    assert grouped["chapters"][0]["source"] == source
    assert [s["text"] for s in _script(grouped)] == ["Intro.", tail]
    _assert_preserved(grouped)


def test_grouping_prefers_whole_sentences_and_bounds_overlong_text(tmp_path):
    sentence = "The water rose. "
    first = (sentence * (MAX_SEGMENT // len(sentence))).rstrip()
    second = "The river overflowed its banks. We ran."
    source = first + " " + second + "\n\n" + "Long, " * 100 + "end.\n\n" + "x" * (MAX_SEGMENT * 2 + 1)
    path = tmp_path / "Water.txt"
    path.write_text(source, encoding="utf-8")
    grouped = import_book(path, paragraphs=True)
    assert [s["text"] for s in _script(grouped)[:2]] == [first, second]
    assert grouped["chapters"][0]["source"] == source
    _assert_preserved(grouped)


def test_grouped_takes_can_fill_the_limit_after_a_break():
    full = "x" * (MAX_SEGMENT - 1) + "."
    ending = " A bell rang."
    after = "y" * (MAX_SEGMENT - len(ending) - 1) + "." + ending
    source = full + "  " + after
    grouped = parse_text(source, paragraphs=True)
    assert [s["text"] for s in _script(grouped)] == [full, after]
    _assert_preserved(grouped)


@pytest.mark.parametrize(
    ("profile", "text"),
    [
        ("fantasy", "The minstrels sang. They raised their eyes."),
        ("letters", "Dear June. We will meet again."),
        ("drama", "MARA: Listen. Can you hear it?"),
        ("poetry", "A pale sky. A still pond.\nThe water shines. The moon rises."),
    ],
)
def test_paragraph_mode_keeps_flagged_and_special_passages_separate(tmp_path, profile, text):
    path = tmp_path / "Passage.txt"
    path.write_text(text, encoding="utf-8")
    ordinary = import_book(path, profile=profile)
    assert any(s["review"] for s in _script(ordinary))
    assert import_book(path, profile=profile, paragraphs=True) == ordinary


def test_chapters_dialogue_and_review():
    source = """Chapter I — Lanterns

Dr. River peered over the edge. Mira whispered, “It's too dark.”
“Where is the moon?” asked Léa.
“Somewhere under the horizon.”
* * *
“Who said that?”

Chapter Twenty-Two: Rain
“Look,” said Nell, “over there.”
The girl’s mother stood upon the stairs."""
    book = parse_text(source)
    assert len(book["chapters"]) == 2
    assert "\n".join(c["source"] for c in book["chapters"]) == source
    assert _script(book)[1]["text"] == "Dr. River peered over the edge."
    first, second, guessed, unknown, *last = _spoken(book)
    assert first["speaker"] == "Mira"
    assert first["delivery"] == "whisper"
    assert second["speaker"] == "Léa"
    assert second["emotion"] == "curious"
    assert guessed["speaker"] == "Mira" and guessed["review"]
    assert unknown["speaker"] == "Unknown" and unknown["review"]
    assert unknown["scene"] == 2
    assert [s["speaker"] for s in last] == ["Nell", "Nell"]
    assert _script(book)[-1]["kind"] == "narration"
    _assert_preserved(book)


def test_nested_multiline_and_ambiguous_speech():
    book = parse_text(
        "“I remember what the captain said.\n"
        "“He said, ‘Don’t look back,’ as he left,” said Arthur.\n"
        "‘I can’t,’ she whispered. ‘I just can’t.’\n"
        "The bell rang.\n“An unclosed quotation\nAn entirely new idea."
    )
    lines = _spoken(book)
    assert [s["speaker"] for s in lines[:2]] == ["Arthur", "Arthur"]
    assert "inside" in lines[1]["review"]
    assert lines[2]["text"] == "‘I can’t,’" and lines[2]["review"]
    assert lines[-1]["review"]
    assert _script(book)[-1]["kind"] == "narration"
    _assert_preserved(book)


def test_interrupted_speech_does_not_alternate_twice():
    book = parse_text(
        "“What?” Vera asked.\n“No,” said Theo.\n“Run!”\n“I can't,” he whispered. “Wait for me.”"
    )
    assert [s["speaker"] for s in _spoken(book)] == ["Vera", "Theo", "Vera", "Theo", "Theo"]
    assert all(s["review"] for s in _spoken(book)[2:])


def test_unicode_quotes_dialogue_and_sentence_boundaries():
    source = "« Allons-y ! » dit Luc.\n„Komm!“ sagte Marie.\n「待って。行くよ！」\n'Hello,' said Éva."
    book = parse_text(source)
    assert [s["speaker"] for s in _spoken(book)] == ["Luc", "Marie", "Luc", "Luc", "Éva"]
    assert _spoken(book)[2]["review"]
    _assert_preserved(book)


@pytest.mark.parametrize(
    ("profile", "source", "kind", "speaker", "flag"),
    [
        ("poetry", "In small clear pools\nof lingering snow", "poetry", "Narrator", True),
        ("nonfiction", "“Quoted words,” said Eva.", "narration", "Narrator", False),
        ("letters", "Dear Rowan,", "letter", "Narrator", True),
        ("drama", "Simon: Get out!", "dialogue", "Simon", False),
        ("experimental", "Only a note.", "narration", "Narrator", True),
        ("fantasy", "The company sang at dawn.", "narration", "Narrator", True),
        ("scifi", "<Where is everyone?>", "narration", "Narrator", True),
        ("detective", "“Hi,” said May.\n“Go,” said Ben.\n“Who?”", "dialogue", "Unknown", True),
        ("firstperson", "I said, “I understand.”", "dialogue", "Narrator", False),
    ],
)
def test_profile(profile, source, kind, speaker, flag):
    book = parse_text(source, profile=profile)
    last = _script(book)[-1]
    assert last["kind"] == kind
    assert last["speaker"] == speaker
    assert bool(last["review"]) is flag
    _assert_preserved(book)


def test_breaks_and_overlong_lines_never_drop_content():
    text = (
        "One two three four five six seven eight nine ten eleven twelve\n"
        "more words.\n\n" + "x" * 3001 + "!\n" + "Body, " * 300 + "the end."
    )
    book = parse_text(text)
    assert "twelve more words" in _script(book)[0]["text"]
    assert book["chapters"][0]["source"] == text
    _assert_preserved(book)


def test_numbered_chapters_and_punctuation_only_spans():
    book = parse_text("I\nThe bell rang.\n\nII\n(“Wait,” said Neil.)")
    assert [c["title"] for c in book["chapters"]] == ["I", "II"]
    assert _spoken(book)[0]["speaker"] == "Neil"
    assert all(s["kind"] == "silence" or re.search(r"\w", s["text"]) for s in _script(book))
    _assert_preserved(book)


def test_text_encodings_and_unreadable_files(tmp_path):
    path = tmp_path / "Candle.TXT"
    source = "Chapter 1\n“Too late,” said Claire."
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        path.write_bytes(source.encode(encoding))
        book = import_book(path)
        assert book["title"] == "Candle"
        assert book["chapters"][0]["source"] == source
        assert bool(book["warnings"]) == (encoding == "cp1252")
        _assert_preserved(book)
    for invalid in ("  \n\n ", "binary\0data"):
        with pytest.raises(ValueError):
            parse_text(invalid)
    with pytest.raises(ValueError):
        import_book(path.with_suffix(".zip"))
    path = path.with_suffix(".docx")
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError):
        import_book(path)


def test_markdown_tables_thoughts_and_dividers(tmp_path):
    path = tmp_path / "The river.md"
    path.write_text(
        "# Chapter 1\n## Day one\n\nWill**ow** Creek\n\n"
        "*Where am I?* he thought.\n\n---\n\n"
        '"Home," said [Maya](https://example.invalid).\n\n'
        "| Name | Number |\n|---|---|\n| Fort | 21 |\n\n"
        "# Day two\n\nNobody answered.",
        encoding="utf-8",
    )
    book = import_book(path)
    assert [c["title"] for c in book["chapters"]] == ["Chapter 1 — Day one", "Day two"]
    rows = _script(book)
    assert rows[2]["text"] == "Willow Creek"
    assert rows[3]["kind"] == "thought" and rows[3]["review"]
    assert _spoken(book)[0]["speaker"] == "Maya" and _spoken(book)[0]["scene"] == 2
    assert any(s["kind"] == "table" and s["review"] for s in rows)
    assert "https" not in book["chapters"][0]["source"]
    _assert_preserved(book)


def _epub(path, encrypted=False):
    with ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>',
        )
        z.writestr(
            "OPS/book.opf",
            """<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">
            <metadata><dc:title>Pebble</dc:title><dc:creator>B. Text</dc:creator></metadata>
            <manifest>
            <item id="ii" href="Text/ii.xhtml"/><item id="i" href="Text/part%201.xhtml"/>
            <item id="map" href="nav.xhtml" properties="nav"/>
            <item id="art" href="../art.jpg" properties="cover-image"/>
            </manifest>
            <spine><itemref idref="i"/><itemref idref="ii"/></spine></package>""",
        )
        z.writestr(
            "OPS/nav.xhtml",
            '<html><body><nav><a href="Text/ii.xhtml">The crossing</a></nav></body></html>',
        )
        z.writestr("art.jpg", b"cover fixture")
        z.writestr(
            "OPS/Text/part 1.xhtml",
            """<html><head><title>Ignore</title></head>
            <body><h1>Stone</h1><p>“Hello,” said <b>Jo</b>an.</p>
            <div class="poem"><p>The rain<br/>in Spain</p></div>
            <script src="file:///never.js">ignore()</script></body></html>""",
        )
        z.writestr("OPS/Text/ii.xhtml", "<html><body><p>Then they went.</p></body></html>")
        if encrypted:
            z.writestr(
                "META-INF/encryption.xml",
                '<encryption><CipherReference URI="OPS/Text/part%201.xhtml"/></encryption>',
            )


def test_epub_spine_navigation_inline_text_and_encryption(tmp_path):
    path = tmp_path / "random.epub"
    _epub(path)
    progress = []
    book = import_book(path, progress=lambda done, total, message: progress.append((done, total)))
    assert progress == [(1, 2), (2, 2)]
    assert book["title"] == "Pebble" and book["author"] == "B. Text"
    assert book["cover"] == b"cover fixture"
    assert [c["title"] for c in book["chapters"]] == ["Stone", "The crossing"]
    assert _spoken(book)[0]["speaker"] == "Joan"
    assert not re.search("ignore", book["chapters"][0]["source"], re.IGNORECASE)
    assert len([x for x in _script(book) if x["kind"] == "poetry"]) == 2
    _assert_preserved(book)
    _epub(path, encrypted=True)
    with pytest.raises(ValueError, match="DRM"):
        import_book(path)


def test_docx_metadata_inline_runs_tables_and_footnotes(tmp_path):
    path = tmp_path / "random.docx"
    with ZipFile(path, "w") as z:
        z.writestr(
            "word/document.xml",
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
            <w:body>
            <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Moonlight</w:t></w:r></w:p>
            <w:p><w:r><w:t>“Hello,” said Ja</w:t></w:r><w:r><w:t>net.</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Number</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
            </w:body></w:document>""",
        )
        z.writestr(
            "word/footnotes.xml",
            "<footnotes><footnote><p><r><t>Source note.</t></r></p></footnote></footnotes>",
        )
        z.writestr(
            "docProps/core.xml", "<properties><title>Night</title><creator>Jo S.</creator></properties>"
        )
    book = import_book(path)
    assert book["title"] == "Night" and book["author"] == "Jo S."
    assert [c["title"] for c in book["chapters"]] == ["Moonlight", "Notes"]
    assert _spoken(book)[0]["speaker"] == "Janet"
    assert [x["kind"] for x in _script(book)[-2:]] == ["table", "footnote"]
    _assert_preserved(book)


def test_pdf_text(tmp_path):
    # Generate one text-only page with a standard built-in PDF font.
    stream = b"BT /F1 24 Tf 44 730 Td (Chapter 1) Tj 0 -48 Td (Sunlight filled the room.) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
            b"<< /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    pdf = b"%PDF-1.4\n"
    table = b"xref\n0 6\n0000000000 65535 f \n"
    for n, obj in enumerate(objects, 1):
        table += b"%010d 00000 n \n" % len(pdf)
        pdf += b"%d 0 obj\n%s\nendobj\n" % (n, obj)
    path = tmp_path / "Morning.pdf"
    path.write_bytes(
        pdf + table + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % len(pdf)
    )
    book = import_book(path)
    assert _script(book)[0]["kind"] == "heading"
    assert _script(book)[1]["text"] == "Sunlight filled the room."
    assert not any("OCR" in w for w in book["warnings"])
    _assert_preserved(book)


def test_pdf_scan_offline_ocr(tmp_path):
    path = tmp_path / "scan.pdf"
    image = Image.new("RGB", (950, 1120), "white")
    draw = ImageDraw.Draw(image)
    draw.multiline_text(
        (60, 60),
        "Chapter 1\n\nThe lighthouse flooded.\nNobody saw her.",
        fill="black",
        font=ImageFont.load_default(size=36),
    )
    image.save(path, dpi=(130, 130))
    book = import_book(path)
    assert "lighthouse" in book["chapters"][0]["source"].lower()
    assert any("OCR" in warning for warning in book["warnings"])
    assert all(s["review"] for s in _script(book))
    _assert_preserved(book)
