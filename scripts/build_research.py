#!/usr/bin/env python3
# Builds the THOR-SEC research record from scripts/research.json.
#
# Outputs (plain static files, committed to the repository):
#   research/<id>.html            one page per paper, with citation metadata
#   briefs/<id>.html              a one-page summary for each paper with a brief
#   index.html                    the "Latest research" list (between build markers)
#   research.html                 question index and papers list (between build markers)
#   feed.xml, sitemap.xml         rewritten in full
#   citations/                    one BibTeX and one RIS file per paper, plus one of each for all papers
#
# Rule: build tools may write static files; nothing they write runs in the browser.
# Usage: python3 scripts/build_research.py          write outputs
#        python3 scripts/build_research.py --check  fail if any output is out of date

from __future__ import annotations

from html import escape
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "scripts/research.json").read_text(encoding="utf-8"))
SITE = DATA["site"]
BASE = SITE["base"]
ENTRIES = DATA["entries"]
PAPERS = [e for e in ENTRIES if e["kind"] == "paper"]
CASE_DATA_PATH = ROOT / "scripts/case_studies.json"
CASE_DATA = json.loads(CASE_DATA_PATH.read_text(encoding="utf-8")) if CASE_DATA_PATH.exists() else {"entries": []}
CASE_STUDIES = CASE_DATA["entries"]
LATEST_KINDS = ("paper", "tool", "lab")
LATEST_COUNT = 4
BRIEF_WORDS = 370  # about what fits on one Letter or A4 sheet; print the page after changing its text
COLLECTION = "thor-sec"  # citations/thor-sec.bib and .ris hold every paper
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
SOCIAL_IMAGE = BASE + "assets/thor-sec-social-c0ac4343bc6f.png"
SOCIAL_ALT = "THOR-SEC. Independent security research by Thor Thor. Green wireframe on the black cover."


def h(text: str) -> str:
    # Attributes are always double-quoted, so apostrophes can stay readable.
    return escape(text, quote=False).replace('"', "&quot;")


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def heading(text: str) -> str:
    """Keep a number on the same line as the word before it, as in AirPods 4."""
    return re.sub(r" (?=\d)", "&nbsp;", h(text))


def day(date: str) -> str:
    """A machine-readable date with a short label, such as 15 Nov 2026."""
    return f'<time datetime="{date}">{int(date[8:])} {MONTHS[int(date[5:7]) - 1]} {date[:4]}</time>'


def paper_path(entry: dict) -> str:
    return f"research/{entry['id']}.html"


def brief_path(entry: dict) -> str:
    return f"briefs/{entry['id']}.html"


def doi_url(entry: dict) -> str:
    return f"https://doi.org/{entry['doi']}"


def version_value(e: dict) -> str:
    return str(e.get("version", "")).strip()


def plain_citation(e: dict) -> str:
    year = e["date"][:4]
    version = version_value(e)
    version_suffix = f" ({version})" if version else ""
    text = f"{SITE['author_citation'].split(',')[0]}, T. ({year}). {e['full_title']}{version_suffix}. {e['publisher']}. {doi_url(e)}"
    return text


def bibtex(e: dict) -> str:
    key = f"{SITE['author_citation'].split(',')[0].lower()}{e['date'][:4]}{e['id']}"
    lines = [
        f"@misc{{{key},",
        f"  author    = {{{SITE['author_citation']}}},",
        # Double braces keep the capitals in names such as RIFT and AirPods under every BibTeX style.
        f"  title     = {{{{{e['full_title']}}}}},",
        f"  year      = {{{e['date'][:4]}}},",
    ]
    if version_value(e):
        lines.append(f"  version   = {{{version_value(e)}}},")
    lines += [
        f"  publisher = {{{e['publisher']}}},",
        f"  doi       = {{{e['doi']}}},",
        f"  url       = {{{doi_url(e)}}}",
        "}",
    ]
    return "\n".join(lines)


def ris(e: dict) -> str:
    """The same record for reference managers. GEN claims no journal and no peer review."""
    fields = [
        ("TY", "GEN"), ("AU", SITE["author_citation"]), ("TI", e["full_title"]), ("PY", e["date"][:4]),
        ("DA", e["date"].replace("-", "/") + "/"), ("PB", e["publisher"]), ("DO", e["doi"]), ("UR", doi_url(e)),
    ]
    if version_value(e):
        fields.append(("N1", f"Version {version_value(e)}"))
    return "".join(f"{tag}  - {value}\n" for tag, value in fields) + "ER  -\n"


def citation_files() -> dict[Path, str]:
    papers = sorted(PAPERS, key=lambda e: e["date"], reverse=True)
    result: dict[Path, str] = {}
    for e in papers:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", e["id"]) or e["id"] == COLLECTION or Path(f"citations/{e['id']}.bib") in result:
            raise ValueError(f"{e['id']}: paper id cannot name a citation file")
        for name in ("full_title", "publisher", "version", "doi"):
            # These characters change the meaning of a BibTeX or RIS line, so a value that needs one needs escaping first.
            if re.search(r"[\\{}%#$&~^_\x00-\x1f\x7f]", str(e.get(name, ""))):
                raise ValueError(f"{e['id']}: {name} needs escaping in citation files")
        result[Path(f"citations/{e['id']}.bib")] = bibtex(e) + "\n"
        result[Path(f"citations/{e['id']}.ris")] = ris(e)
    result[Path(f"citations/{COLLECTION}.bib")] = "\n".join(bibtex(e) + "\n" for e in papers)
    result[Path(f"citations/{COLLECTION}.ris")] = "\n".join(ris(e) for e in papers)
    return result


def replace_block(text: str, name: str, body: str, path: str) -> str:
    start = f"<!-- build:{name}:start -->"
    end = f"<!-- build:{name}:end -->"
    pattern = re.compile(re.escape(start) + r".*?" + r"([ \t]*)" + re.escape(end), re.S)
    match = pattern.search(text)
    if not match:
        raise SystemExit(f"{path}: build markers for '{name}' not found")
    indent = match.group(1)
    return text[:match.start()] + start + "\n" + body + indent + end + text[match.end():]


# ------------------------------------------------------------------ home page

def latest_block() -> str:
    items = sorted((e for e in ENTRIES if e["kind"] in LATEST_KINDS), key=lambda e: e["date"], reverse=True)[:LATEST_COUNT]
    out = []
    for e in items:
        paper = e["kind"] == "paper"
        target = f"./{paper_path(e)}" if paper else h(e["url"])
        out += [
            '          <li class="entry">',
            f'            <p class="entry-meta">{day(e["date"])} <span class="tag">{h(sentence(e["kind"]))}</span></p>',
            '            <div class="entry-body">',
            f'              <h3><a href="{target}">{h(e["title"])}</a></h3>',
            f'              <p>{h(e["home_summary"])}</p>',
            '            </div>',
        ]
        if paper:
            work_title = h(e["title"])
            source_label = h(e.get("source_label", "Source and reproduction"))
            out += [
                '            <ul class="inline-links">',
                f'              <li><a href="{h(e["pdf"])}" aria-label="Paper for {work_title}">Paper</a></li>',
                f'              <li><a href="{h(e["source"])}" aria-label="{source_label} for {work_title}">{source_label}</a></li>',
                f'              <li><a href="{doi_url(e)}" aria-label="DOI for {work_title}">DOI</a></li>',
                '            </ul>',
            ]
        out.append('          </li>')
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ research archive

def questions_block() -> str:
    out = []
    seen = set()
    for paper in PAPERS:
        for field in ("reader_question", "reader_evidence"):
            value = paper.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{paper['id']}: missing {field}")
        question = paper["reader_question"].strip()
        key = " ".join(question.casefold().split())
        if key in seen:
            raise ValueError(f"{paper['id']}: duplicate reader_question")
        seen.add(key)
        out += [
            '          <li>',
            f'            <a href="./{h(paper_path(paper))}">{h(question)}</a>',
            f'            <span class="sub">{h(paper["reader_evidence"].strip())}</span>',
            '          </li>',
        ]
    return "\n".join(out) + "\n"


def papers_block() -> str:
    out = []
    for e in sorted(PAPERS, key=lambda e: e["date"], reverse=True):
        cite = h(plain_citation(e))
        work_title = h(e["title"])
        out += [
            f'          <li class="entry" id="{e["id"]}">',
            f'            <p class="entry-meta">{day(e["date"])} <span class="tag">{h(sentence(e["status"]))}</span>'
            + (f' <span>Version {h(version_value(e))}</span>' if version_value(e) else "") + f' <span>{h(e["license"])}</span></p>',
            '            <div class="entry-body">',
            f'              <h3><a href="./{paper_path(e)}">{h(e["title"])}</a></h3>',
            f'              <p class="entry-subtitle">{h(e["subtitle"])}</p>',
            f'              <p>{h(e["archive_summary"])}</p>',
            '              <ul class="inline-links">',
            f'                <li><a href="./{paper_path(e)}" aria-label="Paper page for {work_title}">Paper page</a></li>',
            f'                <li><a href="{h(e["pdf"])}" aria-label="PDF for {work_title}">PDF</a></li>',
            f'                <li><a href="{h(e["source"])}" aria-label="Source for {work_title}">Source</a></li>',
            *([f'                <li><a href="{h(e["release"])}" aria-label="Release for {work_title}">Release</a></li>'] if e.get("release") else []),
            f'                <li><a href="{doi_url(e)}">DOI {h(e["doi"])}</a></li>',
            '              </ul>',
            '              <details>',
            f'                <summary aria-label="Cite this paper, {work_title}">Cite this paper</summary>',
            f'                <pre class="code-snippet citation"><code>{cite}</code></pre>',
            '                <ul class="inline-links">',
            f'                  <li><a href="./citations/{e["id"]}.bib" download aria-label="BibTeX for {work_title}">BibTeX</a></li>',
            f'                  <li><a href="./citations/{e["id"]}.ris" download aria-label="RIS for {work_title}">RIS</a></li>',
            '                </ul>',
            '              </details>',
            '            </div>',
            '          </li>',
        ]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ paper pages

def shared_chrome() -> tuple[str, str, str]:
    """Header, footer, and CSP are copied from research.html so every page shares one navigation."""
    src = (ROOT / "research.html").read_text(encoding="utf-8")
    csp = re.search(r'  <meta http-equiv="Content-Security-Policy"[^>]*>\n', src).group(0)
    header = re.search(r'  <header class="site-header">.*?</header>\n', src, re.S).group(0)
    footer = re.search(r'  <footer class="site-footer">.*?</footer>\n', src, re.S).group(0)
    header = header.replace(' aria-current="page"', "")

    def relink(block: str) -> str:
        return block.replace('href="./', 'href="../')

    return csp, relink(header), relink(footer)



def cover_section(e: dict) -> str:
    cover = e.get("cover")
    if cover is None:
        return ""
    path = cover["path"]
    if not re.fullmatch(r"assets/[A-Za-z0-9_-]+\.(?:png|jpg|webp)", path):
        raise ValueError(f"{e['id']}: cover must be a same-origin image in assets/")
    if not (ROOT / path).is_file():
        raise ValueError(f"{e['id']}: cover image is missing: {path}")
    for dimension in ("width", "height"):
        if type(cover[dimension]) is not int or cover[dimension] <= 0:
            raise ValueError(f"{e['id']}: cover {dimension} must be a positive integer")
    if not cover["alt"].strip():
        raise ValueError(f"{e['id']}: cover requires descriptive alternative text")
    return (
        '\n\n    <section aria-labelledby="preview-heading">\n'
        '      <div class="container split">\n'
        '        <h2 id="preview-heading">Paper preview</h2>\n'
        '        <figure class="paper-preview">\n'
        f'          <a href="../{h(path)}"><img src="../{h(path)}" width="{cover["width"]}" height="{cover["height"]}" alt="{h(cover["alt"])}" loading="lazy" decoding="async"></a>\n'
        f'          <figcaption>{h(cover["caption"])}</figcaption>\n'
        '        </figure>\n'
        '      </div>\n'
        '    </section>'
    )


def evidence_sections(e: dict) -> str:
    out = []
    for key, title in (("methods", "Methods"), ("observations", "Key observations")):
        if not e.get(key):
            continue
        items = "\n".join(f"          <li>{h(item)}</li>" for item in e[key])
        out.append(
            f'\n\n    <section aria-labelledby="{key}-heading">\n'
            '      <div class="container split">\n'
            f'        <h2 id="{key}-heading">{title}</h2>\n'
            '        <ul class="bullet-list prose">\n'
            f'{items}\n'
            '        </ul>\n'
            '      </div>\n'
            '    </section>'
        )
    return "".join(out)


def paper_links(e: dict) -> str:
    links = [("abstract", "Abstract")]
    if e.get("methods"):
        links.append(("methods", "Methods"))
    if e.get("observations"):
        links.append(("observations", "Observations"))
    links.extend([("limits", "Limitations"), ("artifacts", "Artifacts"), ("cite", "Cite")])
    if e.get("versions"):
        links.append(("versions", "Versions"))
    return "\n".join(
        f'              <li><a href="#{key}-heading">{label}</a></li>' for key, label in links
    )


def related_paper(e: dict) -> str:
    """One sentence for a reader who picked a neighboring paper, with a direct link to the other paper's limits."""
    related = e.get("related")
    if related is None:
        return ""
    other = next((p for p in PAPERS if p["id"] == related["id"] and p["id"] != e["id"]), None)
    if other is None or not related["need"].strip():
        raise ValueError(f"{e['id']}: related must name another paper and the need it serves")
    page = f"./{h(other['id'])}.html"
    note = f' {h(related["note"].strip())}' if related.get("note") else ""
    return (
        f'\n          <p>{h(related["need"].strip())}, see <a href="{page}">{h(other["title"])}</a> '
        f'and <a href="{page}#limits-heading">its limitations</a>.{note}</p>'
    )


def page_start(title: str, desc: str, url: str, csp: str, extra: str = "") -> str:
    """Everything above the header. The stylesheet and image versions are written once, here."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
{csp.rstrip()}
  <meta name="referrer" content="no-referrer">
  <meta name="color-scheme" content="light">
  <meta name="author" content="{h(SITE['author'])}">
  <meta name="robots" content="index,follow">
  <title>{h(title)}</title>
  <meta name="description" content="{h(desc)}">
  <link rel="canonical" href="{url}">
  <link rel="author" href="https://orcid.org/{SITE['orcid']}">
  <link rel="alternate" type="application/atom+xml" title="THOR-SEC Research" href="{BASE}feed.xml">
{extra}  <meta property="og:type" content="article">
  <meta property="og:site_name" content="THOR-SEC">
  <meta property="og:title" content="{h(title)}">
  <meta property="og:description" content="{h(desc)}">
  <meta property="og:url" content="{url}">
  <meta property="og:image" content="{SOCIAL_IMAGE}">
  <meta property="og:image:type" content="image/png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="{SOCIAL_ALT}">
  <meta property="og:locale" content="en_US">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{h(title)}">
  <meta name="twitter:description" content="{h(desc)}">
  <meta name="twitter:image" content="{SOCIAL_IMAGE}">
  <meta name="twitter:image:alt" content="{SOCIAL_ALT}">
  <link rel="preload" href="../assets/fonts/InterVariable.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="stylesheet" href="../styles.css?v=3944bcd09902">
  <link rel="icon" type="image/png" sizes="96x96" href="../assets/favicon.png?v=661722c85ee0">
  <link rel="apple-touch-icon" href="../assets/apple-touch-icon.png?v=d96f14a2013b">
  <meta name="theme-color" content="#ffffff">
</head>
<body>
  <a class="skip-link" href="#main">Skip to main content</a>
"""


def paper_page(e: dict) -> str:
    review = e.get("review_question")
    if not isinstance(review, str) or not review.strip():
        raise ValueError(f"{e['id']}: missing review_question")
    csp, header, footer = shared_chrome()
    follow_up = {
        "linkedin-restrictions": '<a href="https://zenodo.org/records/25808741/files/Creator_Guide_to_LinkedIn_Restrictions.pdf?download=1">Read the two-page guide for restricted accounts (PDF)</a>',
        "gpc": '<a href="../sponsorship.html#gpc-heading">See the proposed lab study and how to help</a>',
        "ascp": '<a href="../case-studies/llm-agent-control-plane.html">Read a case study of a related reference implementation</a>',
        "miam": '<a href="../case-studies/miam.html">Read the case study</a> or <a href="../sponsorship.html#miam-heading">review the proposed experiment</a>',
    }.get(e["id"])
    next_step = f'\n          <p>{follow_up}.</p>' if follow_up else ""
    if e.get("brief"):
        next_step += f'\n          <p><a href="../{brief_path(e)}">Read the one-page brief</a>.</p>'
    url = BASE + paper_path(e)
    title = f"{e['title']} | THOR-SEC"
    desc = e["description"]
    assert len(desc) <= 160, f"{e['id']}: description over 160 characters"
    date_slash = e["date"].replace("-", "/")
    abstract = "\n".join(f"          <p>{h(p)}</p>" for p in e["abstract"])
    limits = "\n".join(f"          <li>{h(item)}</li>" for item in e["limitations"])
    versions = "\n".join(
        f'          <li>Version {h(v["version"])}<span class="sub">{day(v["date"])} &middot; {h(v["note"])}</span></li>'
        for v in e.get("versions", [])
    )
    versions_section = ""
    if versions:
        versions_section = (
            '\n\n    <section aria-labelledby="versions-heading">\n'
            '      <div class="container split">\n'
            '        <h2 id="versions-heading">Version history</h2>\n'
            '        <ul class="plain-list">\n'
            f'{versions}\n'
            '        </ul>\n'
            '      </div>\n'
            '    </section>'
        )
    paper_label = "PDF" + ((", version " + h(version_value(e))) if version_value(e) else "")
    version_fact = f'          <dt>Version</dt>\n          <dd>{h(version_value(e))}</dd>\n' if version_value(e) else ""
    release_artifact = ""
    if e.get("release"):
        release_artifact = (
            f'          <li><span>Release</span><a href="{h(e["release"])}">'
            f'Version {h(version_value(e))}</a></li>\n'
        )
    defensive = ""
    if e.get("defensive_publication"):
        defensive = (
            '\n\n    <section aria-labelledby="disclosure-heading">\n'
            '      <div class="container split">\n'
            '        <h2 id="disclosure-heading">Disclosure status</h2>\n'
            '        <p class="prose">Appendix A of the paper is a reference claim set released as a defensive publication. '
            'It places the mechanism in the public record as prior art. No patent or filing status is claimed. '
            'See <a href="../inventions.html">Inventions</a>.</p>\n'
            '      </div>\n'
            '    </section>'
        )

    citation_meta = f"""  <meta name="citation_title" content="{h(e['full_title'])}">
  <meta name="citation_author" content="{h(SITE['author_citation'])}">
  <meta name="citation_publication_date" content="{date_slash}">
  <meta name="citation_publisher" content="{h(e['publisher'])}">
  <meta name="citation_doi" content="{h(e['doi'])}">
  <meta name="citation_pdf_url" content="{h(e['pdf'])}">
  <meta name="citation_abstract_html_url" content="{url}">
  <meta name="citation_language" content="en">
"""
    return page_start(title, desc, url, csp, citation_meta) + f"""{header}
  <main id="main">
    <div class="page-head">
      <div class="container record-head">
        <div>
          <p class="eyebrow">Research paper &middot; <a href="../research.html#{h(e['id'])}">Research archive</a></p>
          <h1>{heading(e['title'])}</h1>
          <p class="lead">{h(e['subtitle'])}</p>
          <div class="actions">
            <a class="btn btn-primary" href="{h(e['pdf'])}">Read the paper (PDF)</a>
            <a class="btn btn-secondary" href="{doi_url(e)}">DOI record</a>
          </div>
          <nav class="actions" aria-label="On this page">
            <ul class="inline-links">
{paper_links(e)}
            </ul>
          </nav>
        </div>
        <dl class="fact-list">
          <dt>Author</dt>
          <dd>{h(SITE['author'])}</dd>
          <dt>Published</dt>
          <dd>{day(e['date'])}</dd>
          <dt>Type</dt>
          <dd>{h(sentence(e['status']))}</dd>
{version_fact}          <dt>License</dt>
          <dd>{h(e['license'])}</dd>
          <dt>DOI</dt>
          <dd><a href="{doi_url(e)}">{h(e['doi'])}</a></dd>
        </dl>
      </div>
    </div>

    <section aria-labelledby="status-heading">
      <div class="container split">
        <h2 id="status-heading">Research status</h2>
        <p class="prose">{h(e['status_note'])}</p>
      </div>
    </section>{cover_section(e)}

    <section aria-labelledby="abstract-heading">
      <div class="container split">
        <h2 id="abstract-heading">Abstract</h2>
        <div class="prose">
{abstract}
        </div>
      </div>
    </section>{evidence_sections(e)}

    <section aria-labelledby="limits-heading">
      <div class="container split">
        <h2 id="limits-heading">Known limitations</h2>
        <ul class="bullet-list prose">
{limits}
        </ul>
        <p class="note">Summarized from the paper. Read the paper for the full discussion of its limits.</p>
        <div class="prose">
          <h3>Question for reviewers</h3>
          <p>{h(review.strip())}</p>
          <p><a href="../research.html#corrections">Send an answer or a correction</a>.</p>{next_step}{related_paper(e)}
        </div>
      </div>
    </section>

    <section aria-labelledby="artifacts-heading">
      <div class="container split">
        <h2 id="artifacts-heading">Artifacts</h2>
        <ul class="contact-grid">
          <li><span>DOI</span><a href="{doi_url(e)}">{h(e['doi'])}</a></li>
          <li><span>Paper</span><a href="{h(e['pdf'])}">{paper_label}</a></li>
          <li><span>Source</span><a href="{h(e['source'])}">Paper source and reproducibility artifacts</a></li>
{release_artifact}          <li><span>Archive</span><a href="{h(e['record'])}">{h(e['publisher'])} record</a></li>
          <li><span>Author</span><a href="https://orcid.org/{SITE['orcid']}">ORCID {SITE['orcid']}</a></li>
        </ul>
      </div>
    </section>

    <section aria-labelledby="cite-heading">
      <div class="container split">
        <h2 id="cite-heading">Cite this work</h2>
        <p class="code-label">Plain text</p>
        <pre class="code-snippet citation"><code>{h(plain_citation(e))}</code></pre>
        <p class="code-label">BibTeX</p>
        <pre class="code-snippet citation"><code>{h(bibtex(e))}</code></pre>
        <p class="prose">For a reference manager, download <a href="../citations/{e['id']}.bib" download>BibTeX</a> or <a href="../citations/{e['id']}.ris" download>RIS</a>. Import one, not both.</p>
      </div>
    </section>

{versions_section}{defensive}
    <p class="container print-only">Online: {url}. Contact: codethor@gmail.com.</p>
  </main>

{footer}</body>
</html>
"""


# ------------------------------------------------------------------ one-page briefs

def brief_page(e: dict) -> str:
    """The question, what is known, what is not, and one study that could change the answer."""
    b = e["brief"]
    texts = [b[key] for key in ("lead", "status", "idea", "known", "unknown", "study", "refute", "limits")]
    texts += [text for row in (*b["arms"], *b["help"]) for text in row]
    if not all(isinstance(text, str) and text.strip() for text in texts):
        raise ValueError(f"{e['id']}: every part of a brief needs text")
    words = sum(len(text.split()) for text in texts)
    if words > BRIEF_WORDS:
        raise ValueError(f"{e['id']}: the brief has {words} words; more than {BRIEF_WORDS} will not print on one sheet")
    csp, header, footer = shared_chrome()
    url = BASE + brief_path(e)
    name = re.search(r"\(([^)]+)\)$", e["title"])
    title = f"{name.group(1) if name else e['title']} research brief | THOR-SEC"
    assert len(b["description"]) <= 160, f"{e['id']}: brief description over 160 characters"
    arms = "\n".join(f"            <dt>{h(label)}</dt>\n            <dd>{h(text)}</dd>" for label, text in b["arms"])
    ways = "\n".join(
        f'          <dt>{h(label)}</dt>\n          <dd>{h(text)} <a href="{h(href)}">{h(link)}</a>.</dd>'
        for label, text, href, link in b["help"]
    )
    sections = "\n\n".join(
        f"""    <section aria-labelledby="{key}-heading">
      <div class="container split">
        <h2 id="{key}-heading">{label}</h2>
        <p class="prose">{h(b[key])}</p>
      </div>
    </section>"""
        for key, label in (("idea", "The idea"), ("known", "What is known"), ("unknown", "What is not known"))
    )
    return page_start(title, b["description"], url, csp) + f"""{header}
  <main id="main" class="one-page">
    <div class="page-head">
      <div class="container record-head">
        <div>
          <p class="eyebrow">Research brief &middot; <a href="../{paper_path(e)}">Paper page</a></p>
          <h1>{h(e['reader_question'])}</h1>
          <p class="lead">{h(b['lead'])}</p>
          <div class="actions">
            <a class="btn btn-primary" href="{h(e['pdf'])}">Read the paper (PDF)</a>
            <a class="btn btn-secondary" href="#help-heading">Ways to help</a>
          </div>
        </div>
        <dl class="fact-list">
          <dt>Status</dt>
          <dd>{h(b['status'])}</dd>
          <dt>Author</dt>
          <dd>{h(SITE['author'])}</dd>
          <dt>Paper</dt>
          <dd>Version {h(version_value(e))}, {day(e['date'])}</dd>
          <dt>Brief</dt>
          <dd>{day(b['updated'])}</dd>
        </dl>
      </div>
    </div>

{sections}

    <section aria-labelledby="study-heading">
      <div class="container split">
        <h2 id="study-heading">The proposed study</h2>
        <div class="prose">
          <p>{h(b['study'])}</p>
          <dl class="fact-list">
{arms}
          </dl>
          <p>{h(b['refute'])}</p>
        </div>
      </div>
    </section>

    <section aria-labelledby="limits-heading">
      <div class="container split">
        <h2 id="limits-heading">Limits of the idea</h2>
        <p class="prose">{h(b['limits'])}</p>
      </div>
    </section>

    <section aria-labelledby="help-heading">
      <div class="container split">
        <h2 id="help-heading">Ways to help</h2>
        <dl class="fact-list">
{ways}
        </dl>
      </div>
    </section>

    <section aria-labelledby="cite-heading">
      <div class="container split">
        <h2 id="cite-heading">Cite the paper</h2>
        <p class="prose">{h(plain_citation(e)).replace(doi_url(e), f'<a href="{doi_url(e)}">{doi_url(e)}</a>')}</p>
      </div>
    </section>
    <p class="container print-only">Online: {url}. Contact: codethor@gmail.com.</p>
  </main>

{footer}</body>
</html>
"""


# ------------------------------------------------------------------ feed and sitemap

def feed() -> str:
    items = sorted((e for e in ENTRIES if e.get("feed_summary")), key=lambda e: (e["updated"], e["date"]), reverse=True)
    updated = max(e["updated"] for e in items)
    out = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        f"  <title>{h(SITE['feed_title'])}</title>",
        f'  <link href="{BASE}" rel="alternate"/>',
        f'  <link href="{BASE}feed.xml" rel="self"/>',
        f"  <id>{BASE}feed.xml</id>",
        f"  <updated>{updated}T00:00:00Z</updated>",
        "  <author>",
        f"    <name>{h(SITE['author'])}</name>",
        f"    <uri>https://orcid.org/{SITE['orcid']}</uri>",
        "  </author>",
    ]
    for e in items:
        link = BASE + paper_path(e) if e["kind"] == "paper" else e["url"]
        entry_id = e.get("feed_id", link)
        out += [
            "",
            "  <entry>",
            f"    <title>{h(e['title'])}</title>",
            f'    <link href="{h(link)}" rel="alternate"/>',
            f"    <id>{h(entry_id)}</id>",
            f"    <updated>{e['updated']}T00:00:00Z</updated>",
            f"    <published>{e['date']}T00:00:00Z</published>",
            f"    <summary>{h(e['feed_summary'])}</summary>",
            "  </entry>",
        ]
    out.append("</feed>")
    return "\n".join(out) + "\n"


def sitemap() -> str:
    rows = [(BASE + p["path"], p["lastmod"]) for p in DATA["sitemap"]]
    rows += [(BASE + paper_path(e), e["updated"]) for e in PAPERS]
    rows += [(BASE + brief_path(e), e["brief"]["updated"]) for e in PAPERS if e.get("brief")]
    if CASE_STUDIES:
        rows += [(BASE + "case-studies.html", max(e.get("updated", "2026-09-28") for e in CASE_STUDIES))]
        rows += [(BASE + f"case-studies/{e['id']}.html", e.get("updated", "2026-09-28")) for e in CASE_STUDIES]
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod in rows:
        out += ["  <url>", f"    <loc>{h(loc)}</loc>", f"    <lastmod>{lastmod}</lastmod>", "  </url>"]
    out.append("</urlset>")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ main

def outputs() -> dict[Path, str]:
    result: dict[Path, str] = {}
    home = (ROOT / "index.html").read_text(encoding="utf-8")
    result[Path("index.html")] = replace_block(home, "latest", latest_block(), "index.html")
    archive = (ROOT / "research.html").read_text(encoding="utf-8")
    archive = replace_block(archive, "questions", questions_block(), "research.html")
    result[Path("research.html")] = replace_block(archive, "papers", papers_block(), "research.html")
    for e in PAPERS:
        result[Path(paper_path(e))] = paper_page(e)
        if e.get("brief"):
            result[Path(brief_path(e))] = brief_page(e)
    result[Path("feed.xml")] = feed()
    result[Path("sitemap.xml")] = sitemap()
    result.update(citation_files())
    return result


def main() -> None:
    check = "--check" in sys.argv[1:]
    expected = outputs()
    stale = []
    built = [*(ROOT / "research").glob("*.html"), *(ROOT / "briefs").glob("*"), *(ROOT / "citations").glob("*")]
    orphans = sorted(p.relative_to(ROOT) for p in built if p.relative_to(ROOT) not in expected)
    for rel, text in expected.items():
        target = ROOT / rel
        current = target.read_text(encoding="utf-8") if target.exists() else None
        if current == text:
            continue
        stale.append(rel)
        if not check:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    if check:
        if stale or orphans:
            print("RESEARCH BUILD OUT OF DATE")
            for rel in stale:
                print(f"- {rel} does not match scripts/research.json (run python3 scripts/build_research.py)")
            for rel in orphans:
                print(f"- {rel} has no entry in scripts/research.json")
            raise SystemExit(1)
        print(f"RESEARCH BUILD UP TO DATE ({len(expected)} outputs, {len(PAPERS)} paper page(s))")
        return
    if orphans:
        print("Warning: pages with no entry in scripts/research.json: " + ", ".join(map(str, orphans)))
    print(f"Wrote {len(stale)} file(s): " + (", ".join(map(str, stale)) if stale else "none (already up to date)"))


if __name__ == "__main__":
    main()
