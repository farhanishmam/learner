"""Output formats: the single-file export (harness/export.py) and the recall deck as Anki / CSV (harness/recall.py).
Both are built from a page that already exists; neither runs an agent."""
from __future__ import annotations

import base64
import csv
import io
import json
import re
import shutil
from pathlib import Path

import pytest

from harness import recall
from harness.check import check_html
from harness.export import bundle, export, export_name, katex_css
from harness.render import md_to_html, render

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "harness" / "fixtures"


def _workdir(tmp: Path, kind: str) -> Path:
    wd = tmp / "work" / kind
    (wd / "figures").mkdir(parents=True)
    shutil.copy2(FIX / f"{kind}.json", wd / "page.json")
    (wd / "figures" / "fixture-fig.png").write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="))
    return wd


# --------------------------------------------------------------------------- single file
@pytest.mark.parametrize("kind", ["paper", "book"])
def test_export_is_self_contained_and_passes_the_html_audit(tmp_path: Path, kind: str):
    wd = _workdir(tmp_path, kind)
    out = tmp_path / "out"
    target = export(wd, out)
    assert target.parent == out / "export" and target.suffix == ".html"
    html = target.read_text(encoding="utf-8")
    assert "../../assets" not in html and 'src="figures/' not in html and '<link rel="stylesheet"' not in html
    assert html.count("<script>") >= 2 and "<style>" in html
    assert 'src="data:image/png;base64,' in html                                  # the figure is embedded
    assert 'href="data:text/plain' in html and 'href="data:text/csv' in html      # the deck downloads are embedded too
    assert 'href="../../index.html' not in html and "All chapters" not in html   # no site navigation in a file that travels alone
    assert "</script>" not in "".join(m.group(1) for m in re.finditer(r"<script>(.*?)</script>", html, re.S)).replace("<\\/script", "")
    issues: list = []
    check_html(target, issues)
    assert not [i for i in issues if i[0] == "error"], issues
    assert all("external resource data:" not in i[2] or i[0] != "error" for i in issues)


def test_bundle_embeds_only_what_the_page_uses():
    b = bundle("<p>plain</p>")
    assert b["uses"] == {"katex": False, "code": False, "mermaid": False} and len(b["scripts"]) == 1     # app.js only
    b = bundle('<span class="katex-src">x</span><pre class="mermaid">graph</pre><pre><code>x</code></pre>')
    assert b["uses"] == {"katex": True, "code": True, "mermaid": True} and len(b["scripts"]) == 4
    assert "@font-face" in str(b["css"]) and "url(data:font/woff2;base64," in str(b["css"])
    assert str(b["hljs_dark"]) and str(b["hljs_light"])


def test_katex_css_keeps_only_woff2_fonts():
    css = katex_css()
    assert "url(fonts/" not in css and 'format("woff")' not in css and 'format("truetype")' not in css
    assert css.count('format("woff2")') >= 20 and ",," not in css and ",}" not in css


def test_export_name_follows_the_site_file(tmp_path: Path):
    paper = json.loads((FIX / "paper.json").read_text())
    book = json.loads((FIX / "book.json").read_text())
    assert export_name(paper, Path("output")) == "fixture-paper.html"
    assert export_name(book, Path("output")) == "fixture-book-ch02-linear-algebra.html"


# --------------------------------------------------------------------------- the app switcher
def _switcher(html: str) -> list[tuple[str, str]]:
    nav = re.search(r'<nav class="app-switch".*?</nav>', html, re.S).group(0)
    return re.findall(r'<a href="([^"]*)"[^>]*>([^<]+)</a>', nav)


@pytest.mark.parametrize("kind", ["paper", "book"])
def test_rendered_pages_carry_the_three_app_switcher(tmp_path: Path, kind: str):
    from harness import config
    wd = _workdir(tmp_path, kind)
    out = tmp_path / "out"
    page = render(wd, out)
    links = _switcher(page.read_text(encoding="utf-8"))
    assert [name for _, name in links] == ["Research", "General", "Projects"]
    urls = config.app_urls()
    assert dict((n, h) for h, n in links)["General"] == urls["general"] and dict((n, h) for h, n in links)["Projects"] == urls["projects"]
    assert "uv run harness projects" in page.read_text(encoding="utf-8")                   # the link's title says how to start it
    inline = export(wd, out).read_text(encoding="utf-8")
    assert 'class="app-switch"' not in inline and ">Projects</a>" not in inline            # a single file has nowhere to switch to


def test_the_switcher_survives_a_broken_learner_toml(tmp_path: Path, monkeypatch):
    from harness import config
    def boom(*a, **k):
        raise ValueError("learner.toml is broken")
    monkeypatch.setattr(config, "load", boom)
    html = render(_workdir(tmp_path, "paper"), tmp_path / "out").read_text(encoding="utf-8")
    assert [n for _, n in _switcher(html)] == ["Research", "General", "Projects"]
    assert f'href="http://127.0.0.1:{config.PROJECTS_DEFAULTS["port"]}/"' in html


# --------------------------------------------------------------------------- the deck as Anki / CSV
def test_render_writes_the_deck_files_and_links_them(tmp_path: Path):
    wd = _workdir(tmp_path, "paper")
    out = tmp_path / "out"
    html_path = render(wd, out)
    page_dir = html_path.parent
    assert (page_dir / "recall.csv").exists() and (page_dir / "recall-anki.txt").exists()
    html = html_path.read_text(encoding="utf-8")
    assert 'href="recall-anki.txt" download="fixture-paper-recall-anki.txt"' in html
    assert 'href="recall.csv" download="fixture-paper-recall.csv"' in html
    wd_book = _workdir(tmp_path, "book")
    html_book = render(wd_book, out)
    assert (html_book.parent / f"{html_book.stem}-recall.csv").exists()


def test_csv_has_one_row_per_card_with_markdown_as_written():
    page = json.loads((FIX / "paper.json").read_text())
    rows = list(csv.DictReader(io.StringIO(recall.to_csv(page))))
    assert len(rows) == len(page["recall"]["cards"]) and list(rows[0]) == list(recall.CSV_COLUMNS)
    first = rows[0]
    assert first["id"] == "attn-formula" and first["kind"] == "formula" and first["answer"].startswith("$\\mathrm{Attention}")
    assert first["taught_in"] == "Scaled dot-product attention" and first["hint"]


def test_anki_file_has_headers_guids_mathjax_and_tags():
    page = json.loads((FIX / "paper.json").read_text())
    text = recall.to_anki(page, md_to_html)
    head, rows = text.split("#columns:guid\tfront\tback\ttags\n")
    assert head.startswith("#separator:tab\n#html:true\n#guid column:1\n#tags column:4\n#notetype:Basic\n#deck:Learner::")
    lines = rows.strip("\n").split("\n")
    assert len(lines) == len(page["recall"]["cards"])
    guid, front, back, tags = lines[0].split("\t")
    assert guid == "fixture-paper::attn-formula" and "\n" not in front and "\n" not in back
    assert "\\(" in back and "katex-src" not in back and "$" not in back.replace("\\$", "")
    assert "<details" in front and "Hint" in front                                 # the hint travels on the front, folded
    assert "Taught in: Scaled dot-product attention" in back
    assert tags.split(" ")[:3] == ["learner", "fixture-paper", "kind::formula"] and "ref::concept::scaled-dot-product-attention" in tags
    assert all(len(l.split("\t")) == 4 for l in lines)                            # no stray tabs from the card text


def test_anki_deck_name_and_guid_prefix_for_a_chapter():
    page = json.loads((FIX / "book.json").read_text())
    assert recall.deck_name(page).startswith("Learner::") and "::Ch. " in recall.deck_name(page)
    assert recall.note_prefix(page) == f"{page['meta']['slug']}-{page['meta']['tag']}"


def test_recall_export_cli_writes_next_to_the_page_or_where_asked(tmp_path: Path, capsys):
    wd = _workdir(tmp_path, "paper")
    out = tmp_path / "out"
    p = recall.export(wd, "anki", None, out)
    assert p == out / "paper" / "fixture-paper" / "recall-anki.txt" and p.read_text().startswith("#separator:tab")
    p = recall.export(wd, "csv", tmp_path / "deck.csv", out)
    assert p == tmp_path / "deck.csv" and p.read_text().startswith("id,kind,prompt")
    page = json.loads((wd / "page.json").read_text())
    page.pop("recall")
    (wd / "page.json").write_text(json.dumps(page))
    assert recall.export(wd, "csv", None, out) is None
    assert "no recall deck" in capsys.readouterr().out


def test_callout_titles_escape_raw_html_on_research_pages_too():
    """Titles render inline Markdown ($maths$, `code`), but raw HTML in a title stays text, as it was before titles were
    Markdown: `vector<int>` must not become an unknown element the browser hides (the body keeps the page's html=True)."""
    out = str(md_to_html(":::example Using vector<int> with $v$ and <b>bold</b>\nbody <b>kept</b>\n:::"))
    title = out.split('<span class="t">', 1)[1].split("</div>", 1)[0]
    assert "vector&lt;int&gt;" in title and "&lt;b&gt;bold&lt;/b&gt;" in title and '<span class="katex-src" data-display="0">v</span>' in title
    assert "<p>body <b>kept</b></p>" in out
    assert "&lt;x&gt;" in str(md_to_html(":::hidden Show <x>\nhi\n:::"))


def test_plots_are_drawn_in_the_theme_s_ink_and_greys():
    from harness.diagrams import PLOT_PROLOGUE
    from harness.render import mono_plot
    assert "#2f6fdf" not in PLOT_PROLOGUE and "linestyle=" in PLOT_PROLOGUE        # greys told apart by line style
    svg = ('<svg viewBox="0 0 9 9"><path style="fill: none; stroke: #2F6FDF; stroke-width: 1.5"/>'
           '<path style="stroke: #d9480f"/><path style="fill: #7a7f87"/><path style="stroke: #8b939e"/>'
           '<path style="stroke: #111111"/><path style="stroke: #b42318"/><path fill="#2f6fdf"/></svg>')
    out = mono_plot(svg)
    assert "stroke: var(--plot-1); stroke-width: 1.5" in out and "stroke: var(--plot-2)" in out
    assert "fill: var(--plot-text)" in out and "stroke: var(--plot-axis)" in out and out.count("var(--plot-1)") == 2
    assert "stroke: #b42318" in out and 'fill="#2f6fdf"' in out          # an unknown colour, and attributes (var() cannot work there), untouched
    css = (ROOT / "harness" / "assets" / "style.css").read_text(encoding="utf-8")
    assert all(f"--plot-{i}:" in css for i in range(1, 7)) and "--plot-text:" in css and "--plot-axis:" in css
