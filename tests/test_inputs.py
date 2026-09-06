"""Inputs beyond PDF: Markdown / text files converted by harness/inputs.py, e-books laid out by PyMuPDF — both must land in
the same work/ layout, so `slice` and `chunk` (and every agent after them) never learn the difference."""
from __future__ import annotations

import base64
import json
import zipfile
from pathlib import Path

import pytest

from harness import inputs
from harness.chunk import chunk
from harness.ingest import ingest
from harness.slice import slice_chapter

PNG_1PX = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==")

MD_PAPER = """---
title: A Small Theory of Tests
author: Ada Example, Bob Sample
---

Some preamble before any heading, with $x^2$ inline maths.

## 1 Introduction

Paragraph one of the introduction. It mentions **bold** things and `code`.

![The pipeline, end to end](fig-pipeline.png)

## 2 Method

```python
# not a heading, even though it starts with a hash
def f(x):
    return x ** 2
```

Text after the code.

### 2.1 Details

More text.

Figure 3: a caption-style line is just a paragraph here.

![Figure 7: a numbered image](missing.png)

## References

[1] Something.
"""


def write_epub(path: Path, chapters: int = 3) -> Path:
    """A tiny EPUB 3 with a nav: chapters '1 Title' .. and, in chapter 2, two sections and a figure."""
    def xhtml(n: int, title: str) -> str:
        body = f"<h1 id='c{n}'>{n} {title}</h1><p>" + f"Chapter {n} opening sentence. " * 40 + "</p>"
        if n == 2:
            body += "<h2 id='s21'>2.1 Vectors</h2><p>" + "A vector is an element of a vector space. " * 60 + "</p>"
            body += "<figure><img src='fig.png' alt='fig'/><figcaption>Figure 2.1: The first figure.</figcaption></figure>"
            body += "<h2 id='s22'>2.2 Matrices</h2><p>" + "A matrix is a rectangular array of numbers. " * 80 + "</p>"
        return (f"<?xml version='1.0' encoding='utf-8'?><html xmlns='http://www.w3.org/1999/xhtml'><head><title>{title}</title></head>"
                f"<body>{body}</body></html>")
    titles = {1: "Introduction", 2: "Linear Algebra", 3: "Analytic Geometry", 4: "Probability"}
    nav = ("<?xml version='1.0' encoding='utf-8'?><html xmlns='http://www.w3.org/1999/xhtml' xmlns:epub='http://www.idpf.org/2007/ops'>"
           "<body><nav epub:type='toc'><ol>" + "".join(
               f"<li><a href='ch{n}.xhtml#c{n}'>{n} {titles[n]}</a>"
               + ("<ol><li><a href='ch2.xhtml#s21'>2.1 Vectors</a></li><li><a href='ch2.xhtml#s22'>2.2 Matrices</a></li></ol>" if n == 2 else "")
               + "</li>" for n in range(1, chapters + 1)) + "</ol></nav></body></html>")
    opf = ("<?xml version='1.0' encoding='utf-8'?><package xmlns='http://www.idpf.org/2007/opf' version='3.0' unique-identifier='id'>"
           "<metadata xmlns:dc='http://purl.org/dc/elements/1.1/'><dc:identifier id='id'>x</dc:identifier><dc:title>Mathematics for Testing</dc:title>"
           "<dc:creator>A. Author</dc:creator><dc:language>en</dc:language></metadata><manifest>"
           "<item id='nav' href='nav.xhtml' media-type='application/xhtml+xml' properties='nav'/><item id='fig' href='fig.png' media-type='image/png'/>"
           + "".join(f"<item id='ch{n}' href='ch{n}.xhtml' media-type='application/xhtml+xml'/>" for n in range(1, chapters + 1))
           + "</manifest><spine>" + "".join(f"<itemref idref='ch{n}'/>" for n in range(1, chapters + 1)) + "</spine></package>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", "<?xml version='1.0'?><container version='1.0' xmlns='urn:oasis:names:tc:opendocument:xmlns:container'>"
                   "<rootfiles><rootfile full-path='OEBPS/content.opf' media-type='application/oebps-package+xml'/></rootfiles></container>")
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/nav.xhtml", nav)
        z.writestr("OEBPS/fig.png", PNG_1PX)
        for n in range(1, chapters + 1):
            z.writestr(f"OEBPS/ch{n}.xhtml", xhtml(n, titles[n]))
    return path


# --------------------------------------------------------------------------- detection
def test_kind_of_by_suffix_and_by_content(tmp_path: Path):
    assert inputs.kind_of("x.PDF") == "pdf" and inputs.kind_of("x.epub") == "ebook" and inputs.kind_of("notes.md") == "markdown"
    (tmp_path / "a").write_bytes(b"%PDF-1.7 ...")
    (tmp_path / "b").write_bytes(b"PK\x03\x04zip")
    (tmp_path / "c").write_text("# just text")
    (tmp_path / "d").write_bytes(b"\x00\xff\xfe binary")
    assert inputs.kind_of(tmp_path / "a") == "pdf" and inputs.kind_of(tmp_path / "b") == "ebook" and inputs.kind_of(tmp_path / "c") == "markdown"
    with pytest.raises(ValueError, match="not a PDF"):
        inputs.kind_of(tmp_path / "d")


# --------------------------------------------------------------------------- markdown
def test_parse_markdown_title_levels_pages_and_figures():
    doc = inputs.parse_markdown(MD_PAPER, Path("small-theory.md"))
    assert doc["title"] == "A Small Theory of Tests" and doc["authors"] == ["Ada Example", "Bob Sample"]
    assert [(e["level"], e["title"]) for e in doc["toc"]] == [(1, "1 Introduction"), (1, "2 Method"), (2, "2.1 Details"), (1, "References")]
    src = "\n".join(doc["lines"])
    assert src.startswith("# A Small Theory of Tests\n\n[[page 1]]")
    assert "\n## 1 Introduction\n" in src and "\n### 2.1 Details\n" in src        # one level under the title, like a PDF's bookmarks
    assert "# not a heading" in src and "[[page" not in src.split("```")[1]     # the fence survives untouched, no page break inside it
    assert doc["page_count"] == len(doc["toc"]) + 1                              # a new page at every heading (+ the preamble)
    assert [e["page"] for e in doc["toc"]] == [2, 3, 4, 5]
    assert [(f["id"], f["number"], f["caption"]) for f in doc["figures"]] == \
        [("fig1", "1", "Figure 1: The pipeline, end to end"), ("fig7", "7", "Figure 7: a numbered image")]
    assert "[[figure fig1 p.2: Figure 1: The pipeline, end to end]]" in src


def test_markdown_without_title_h1_keeps_h1s_as_chapters():
    doc = inputs.parse_markdown("# 1 First\n\ntext\n\n# 2 Second\n\nmore\n\n## 2.1 Sub\n\nx\n", Path("my_book.md"))
    assert doc["title"] == "my book"
    assert [(e["level"], e["title"]) for e in doc["toc"]] == [(1, "1 First"), (1, "2 Second"), (2, "2.1 Sub")]
    assert "\n## 1 First\n" in "\n".join(doc["lines"])


def test_long_markdown_breaks_pages_at_paragraphs():
    text = "# T\n\n" + "\n\n".join("word " * 300 for _ in range(9))                # nine 1.5k paragraphs, no headings after the title
    doc = inputs.parse_markdown(text, Path("t.md"))
    assert doc["page_count"] == 3                                                  # a break at the first blank line past PAGE_CHARS
    src = "\n".join(doc["lines"])
    assert src.count("[[page") == 3 and "word\n[[page" not in src                  # never inside a paragraph


def test_ingest_markdown_writes_the_pdf_layout_and_chunks(tmp_path: Path):
    src = tmp_path / "small-theory.md"
    src.write_text(MD_PAPER, encoding="utf-8")
    (tmp_path / "fig-pipeline.png").write_bytes(PNG_1PX)
    wd = ingest(src, "paper", tmp_path / "work")
    assert wd == tmp_path / "work" / "paper" / "small-theory"
    assert {p.name for p in wd.iterdir()} >= {"source.md", "toc.json", "figures.json", "meta.json", "figures", "parts", "diagrams"}
    meta = json.loads((wd / "meta.json").read_text())
    assert meta["source_kind"] == "markdown" and meta["pages"] == "synthetic" and meta["title"] == "A Small Theory of Tests"
    assert meta["page_count"] == 5 and meta["has_bookmarks"] and meta["figure_count"] == 1 and meta["authors"] == ["Ada Example", "Bob Sample"]
    figs = json.loads((wd / "figures.json").read_text())
    assert figs[0]["path"] == "figures/fig1.png" and (wd / figs[0]["path"]).exists() and figs[1]["path"] is None
    toc = json.loads((wd / "toc.json").read_text())
    assert toc["source"] == "headings" and toc["chapter_level"] == 1
    info = chunk(wd)
    assert info["count"] >= 2 and info["chunks"][-1]["title"] == "References"
    assert ingest(src, "paper", tmp_path / "work") == wd                           # cached


# --------------------------------------------------------------------------- e-books
def test_epub_ingest_slice_and_chunk(tmp_path: Path):
    epub = write_epub(tmp_path / "Maths For Testing.epub")
    info = inputs.describe(epub)
    assert info["kind"] == "ebook" and info["pages_are"] == "reflowed" and info["title"] == "Mathematics for Testing"
    assert [c["chapter"] for c in info["chapters"]] == ["1", "2", "3"]
    book = ingest(epub, "book", tmp_path / "work")
    assert book.name == "maths-for-testing"
    meta = json.loads((book / "meta.json").read_text())
    assert meta["source_kind"] == "ebook" and meta["pages"] == "reflowed" and meta["has_bookmarks"] and meta["page_count"] >= 3
    source = (book / "source.md").read_text()
    assert "## 2 Linear Algebra" in source and "### 2.1 Vectors" in source and "[[figure fig2-1" in source
    wd = slice_chapter(book, "2")
    assert wd == book / "chapters" / "ch02"
    sec = json.loads((wd / "sections.json").read_text())
    assert sec["chapter_title"] == "Linear Algebra" and [s["id"] for s in sec["sections"]] == ["2.1", "2.2"]
    assert [f["id"] for f in sec["figures"]] == ["fig2-1"]
    chunks = chunk(wd)
    assert [c["section_id"] for c in chunks["chunks"]] == ["2.1", "2.2"]
    with pytest.raises(SystemExit, match="not found"):
        slice_chapter(book, "9")


def test_describe_reads_a_markdown_file_too(tmp_path: Path):
    src = tmp_path / "book.md"
    src.write_text("# 1 One\n\ntext\n\n# 2 Two\n\ntext\n", encoding="utf-8")
    info = inputs.describe(src)
    assert info["kind"] == "markdown" and info["pages_are"] == "synthetic" and info["pages"] == 2   # the first heading opens page 1
    assert [c["chapter"] for c in info["chapters"]] == ["1", "2"]
