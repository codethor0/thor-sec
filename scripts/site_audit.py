#!/usr/bin/env python3
# Fail-closed static security audit for the THOR-SEC public site.

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse
import json
import posixpath
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
HTML_FILES = [
    Path("index.html"),
    Path("research.html"),
    Path("case-studies.html"),
    Path("work.html"),
    Path("support.html"),
    Path("sponsorship.html"),
    Path("humanitarian.html"),
    Path("about.html"),
    Path("inventions.html"),
    Path("security.html"),
    Path("now.html"),
    Path("404.html"),
    Path("request-received.html"),
    # Paper pages built from scripts/research.json.
    *sorted(p.relative_to(ROOT) for p in (ROOT / "research").glob("*.html")),
    # One-page summaries of papers, built from the same file.
    *sorted(p.relative_to(ROOT) for p in (ROOT / "briefs").glob("*.html")),
    # Evidence-labeled case studies built from scripts/case_studies.json.
    *sorted(p.relative_to(ROOT) for p in (ROOT / "case-studies").glob("*.html")),
]
PAPER_META = (
    'name="citation_title"', 'name="citation_author"', 'name="citation_publication_date"',
    'name="citation_doi"', 'name="citation_pdf_url"',
)
REQUIRED_FILES = [
    *HTML_FILES,
    Path("styles.css"),
    Path("README.md"),
    Path("SECURITY.md"),
    Path("LICENSE"),
    Path("robots.txt"),
    Path("sitemap.xml"),
    Path("feed.xml"),
    Path(".nojekyll"),
    Path(".gitignore"),
    Path(".well-known/security.txt"),
    Path(".github/CODEOWNERS"),
    Path("_headers"),
    Path("wrangler.jsonc"),
    Path(".assetsignore"),
    Path("ARCHITECTURE.md"),
    Path("worker/intake.mjs"),
    Path("worker/intake.test.mjs"),
    Path("assets/fonts/InterVariable.woff2"),
    Path("assets/fonts/LICENSE-Inter.txt"),
    Path("assets/thor-sec-social-card.png"),
    Path("assets/favicon.png"),
    Path("assets/apple-touch-icon.png"),
    Path("scripts/test_site_audit.py"),
    Path("scripts/build_research.py"),
    Path("scripts/research.json"),
    Path("scripts/build_case_studies.py"),
    Path("scripts/case_studies.json"),
    Path("scripts/build_inventions.py"),
    Path("scripts/invention_publications.json"),
    Path("INVENTION-GATE.md"),
]
CANONICAL_BASE = "https://codethor0.github.io/thor-sec/"
SITE_PATH = "/thor-sec/"
NOT_FOUND_PAGE = Path("404.html")
REQUIRED_META = (
    'property="og:title"', 'property="og:description"', 'property="og:url"',
    'property="og:image"', 'property="og:image:alt"', 'property="og:image:width"',
    'property="og:image:height"', 'property="og:locale"', 'name="twitter:card"',
    'name="twitter:title"', 'name="twitter:description"', 'name="twitter:image"',
    'name="twitter:image:alt"', 'rel="icon"', 'rel="apple-touch-icon"', 'name="theme-color"',
)
PRINT_ADDRESS_PAGES = (Path("sponsorship.html"), Path("humanitarian.html"))
CITATION_COLLECTION = "thor-sec"  # must match COLLECTION in build_research.py
MISSION = "THOR-SEC finds hard security and infrastructure problems, develops original solutions, and publishes the evidence and its limits."
MISSION_PAGES = (Path("index.html"), Path("about.html"), Path("README.md"))
NAV_TARGETS = ("research.html", "case-studies.html", "humanitarian.html", "about.html", "support.html", "work.html")
FOOTER_TARGETS = ("research.html", "case-studies.html", "humanitarian.html", "work.html", "support.html", "sponsorship.html")
HOME_REQUEST_LINK = 'href="./work.html#request"'
HOME_ACTIONS = ("./research.html", "./work.html", "./support.html")
# The only payment destinations this site may link to. A change here is a change of
# recipient or billing frequency: check it against the payment account before editing.
SUPPORT_LINKS = {
    "monthly": "https://buy.stripe.com/7sY3cobB2bYEdMYa7R3Nm00",
    "one-time": "https://buy.stripe.com/00w6oA7kM4wc4co5RB3Nm01",
    "sponsors": "https://github.com/sponsors/codethor0",
}
SUPPORT_LINK_WORDS = {"monthly": "monthly", "one-time": "one-time", "sponsors": "github"}
SUPPORT_PAGES = (Path("index.html"), Path("support.html"))
# What support.html must say beside each payment link: (kind, heading, start of the description).
SUPPORT_CARDS = {
    "one-time": ("One-time", "$50, paid once", "A single payment through Stripe. Nothing recurs."),
    "monthly": ("Monthly", "$9 every month", "A recurring payment through Stripe that continues until it is canceled."),
    "sponsors": ("GitHub Sponsors", "An amount you choose", "Sponsor once or on a recurring basis with a GitHub account."),
}
# Every sentence that mentions a payment schedule or billing, page by page and in page order.
# Read a new sentence against checkout before adding it here.
BILLING_TEXT = {
    Path("index.html"): ("Support monthly One-time support Sponsor on GitHub",),
    Path("work.html"): ("Payment Once the proposal is agreed, payment is made through a Stripe invoice or payment link.",),
    Path("sponsorship.html"): ("Give once or monthly.",),
    Path("support.html"): (
        *["Support open security research with a one-time or monthly payment through Stripe, or an amount you choose on GitHub Sponsors."] * 3,
        "One-time", "$50, paid once", "Nothing recurs.", "Give one-time support",
        "Monthly", "$9 every month", "A recurring payment through Stripe that continues until it is canceled.",
        "To cancel, email codethor@gmail.com.", "Support monthly",
        "Sponsor once or on a recurring basis with a GitHub account.", "Manage or cancel it on GitHub.",
    ),
}
SCHEDULE_WORDS = re.compile(
    r"\b(?:once|one[- ]time|daily|(?:bi)?weekly|fortnight\w*|(?:bi)?monthly|quarterly|yearly|annual(?:ly)?|recur(?:s|ring|red)?|repeats?|"
    r"(?:per|every|each|a) (?:day|week|month|quarter|year)|every \w+ (?:days|weeks|months|years)|\d+ (?:days?|weeks?|months?|years?))\b", re.I)
BILLING_WORDS = re.compile(r"\b(?:charged?|charges|billed|billing|renew(?:s|ed|al)?|auto-?renew\w*|subscri\w+|instal?lments?|refund\w*|cancel\w*|free trial)\b", re.I)
MONEY_WORDS = re.compile(r"\b(?:pay\w*|paid|donat\w+|contribut(?:e|es|ion|ions)|gifts?|give|support(?:er|ers)?|sponsor\w*|stripe|checkout)\b", re.I)
FUNDING_FILE = "github: codethor0\ncustom: https://codethor0.github.io/thor-sec/support.html\n"
PAYMENT_HOSTS = (
    "stripe.com", "stripe.me", "paypal.com", "paypal.me", "ko-fi.com", "patreon.com", "buymeacoffee.com",
    "opencollective.com", "liberapay.com", "gofundme.com", "venmo.com", "cash.app", "square.link", "gumroad.com",
)
# Every outside site the pages, feed, and documents may name. A service that is not listed fails,
# so an unknown payment service cannot be added unnoticed. Add a site only after opening the link.
EXTERNAL_SITES = {
    "codethor0.github.io", "thor-sec.codethor0.workers.dev", "github.com",
    "doi.org", "zenodo.org", "orcid.org", "uniqueviolation.substack.com", "substack.com",
    "www.linkedin.com", "bsky.app", "www.credly.com", "www.coursera.org", "www.amazon.com",
    "buy.stripe.com",  # only the exact addresses in SUPPORT_LINKS
    "www.w3.org", "www.sitemaps.org",  # XML namespaces, not links
}
LOCAL_PREVIEW = "127.0.0.1:8080"  # README only
FORM_PAGE = Path("work.html")
HUMANITARIAN_PAGE = Path("humanitarian.html")
PROPOSAL_LABEL = "Proposal, not started"
# What each page must keep saying about humanitarian work, so supporters and funders are never misled.
HUMANITARIAN_TEXT = {
    Path("index.html"): ("Three larger projects are proposals that need partners.",),
    Path("sponsorship.html"): ("None has started, and each needs a qualified partner.",),
    Path("support.html"): ("Payments on this page support THOR-SEC research in general and are not set aside for humanitarian work.",),
    HUMANITARIAN_PAGE: (
        "It is not aid delivery, field monitoring, or an evaluation of a relief program, and it makes no claim of humanitarian results.",
        "None is funded and none has started.",
        "THOR-SEC is not a registered charity and does not collect charitable donations or relief funds.",
        "They are not set aside for humanitarian work, and you should not treat them as tax-deductible.",
    ),
}
# WhatsApp documents a 600 KB limit for link preview images.
MAX_CARD_BYTES = 600_000
# Every link preview image ever published. Shared posts keep asking for the old names, so add to this list and never remove from it.
PUBLISHED_CARDS = ("assets/thor-sec-social-card.png", "assets/thor-sec-social-c0ac4343bc6f.png")
PNG_END = b"\0\0\0\0IEND\xaeB`\x82"
FORM_ACTION = "https://thor-sec.codethor0.workers.dev/api/request"
FORM_ACTION_CSP = "form-action https://thor-sec.codethor0.workers.dev https://codethor0.github.io"
# name: maxlength (None for selects/checkboxes); must mirror worker/intake.mjs FIELDS.
FORM_FIELDS = {
    "category": None, "name": "120", "email": "254", "organization": "200", "question": "2500",
    "objective": "1500", "scope": "2000", "timeline": "200", "budget": "200",
    "notes": "2500", "authorization": None, "publication": None, "website": None, "confirm": None,
}
FORM_OPTIONS = {
    "category": {"", "commission", "sponsorship", "collaboration", "other"},
    "authorization": {"owner", "written", "planning", "other"},
    "publication": {"public", "delayed", "private", "unsure"},
}
REQUIRED_ASSET_IGNORES = (".git", ".github", ".wrangler", "scripts", "worker", "wrangler.jsonc", ".assetsignore", "ARCHITECTURE.md", "INVENTION-GATE.md", "README.md", "SECURITY.md")

REQUIRED_CSP_TOKENS = [
    "default-src 'self'",
    "base-uri 'self'",
    "object-src 'none'",
    "img-src 'self'",
    "style-src 'self'",
    "script-src 'none'",
    "connect-src 'none'",
    "frame-src 'none'",
    "worker-src 'none'",
]
FORBIDDEN_CSP_TOKENS = ["'unsafe-inline'", "'unsafe-eval'", "data:", "http:"]
FORBIDDEN_TAGS = {"script", "iframe", "object", "embed"}
INLINE_TAGS = {"a", "b", "br", "code", "em", "i", "small", "span", "strong", "wbr"}
TEXT_ATTRIBUTES = ("content", "title", "alt", "aria-label", "placeholder")
BAD_SCHEMES = {"javascript", "data", "vbscript", "file"}
SECRET_PATTERNS = {
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "generic private key": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
}
ATTRIBUTION_PATTERNS = [
    re.compile(r"co-authored-by:", re.I),
    re.compile(r"generated (?:by|with)", re.I),
    re.compile(r"assistant attribution", re.I),
    re.compile(r"tool attribution", re.I),
    re.compile(r"master prompt", re.I),
    re.compile(r"prompt artifact", re.I),
    re.compile(r"private build workflow", re.I),
]


# Every color of the site is one token in styles.css. Each pair below must keep at least this contrast.
CONTRAST_PAIRS = (
    *((text, surface, 4.5) for text in ("ink", "copy", "quiet", "link", "link-hover") for surface in ("bg", "wash", "tint")),
    ("ink", "selection", 4.5), ("error", "bg", 4.5), ("on-link", "link", 4.5), ("on-link", "link-hover", 4.5),
    ("cover-text", "cover", 4.5), ("cover-copy", "cover", 4.5), ("bright", "cover", 4.5),
    ("on-bright", "bright", 4.5), ("on-bright", "bright-hover", 4.5), ("on-bright", "cover-text", 4.5),
    ("field-border", "bg", 3.0),
)
PAGE_TEXT = {"ink", "copy", "quiet", "link", "link-hover", "error"}
COVER_TEXT = {"cover-text", "cover-copy", "bright"}
TEXT_ON = {"link": "on-link", "link-hover": "on-link", "bright": "on-bright", "bright-hover": "on-bright", "cover-text": "on-bright"}
PAGE_SURFACES = {"bg", "wash", "tint", "selection", "link", "link-hover"}
COVER_SURFACES = {"cover", "cover-text", "bright", "bright-hover"}
COLOR_PROPERTIES = re.compile(r"(?:.*-)?color|background(?:-image)?|border(?:-(?:top|right|bottom|left|block|inline)(?:-start|-end)?)?|outline|fill|stroke|(?:box|text)-shadow|text-decoration|column-rule")
PLAIN_VALUES = {
    "none", "solid", "dashed", "dotted", "double", "thin", "medium", "thick", "inset", "inherit", "currentcolor", "transparent", "linear-gradient",
    "underline", "overline", "line-through", "repeat", "no-repeat", "center", "top", "right", "bottom", "left",
    "buttontext", "buttonface", "canvas", "canvastext", "linktext", "highlight", "highlighttext",
}

# A drawing may use only these elements and attributes.
SVG_ELEMENTS = {"svg", "title", "desc", "defs", "g", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "pattern", "mask", "clipPath", "linearGradient", "radialGradient", "stop"}
SVG_ATTRIBUTES = {
    "id", "viewBox", "width", "height", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "d", "points", "offset", "transform",
    "patternUnits", "gradientUnits", "gradientTransform", "maskUnits", "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity",
    "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "stop-color", "stop-opacity", "opacity", "mask", "clip-path", "role", "aria-hidden", "aria-label", "aria-labelledby", "aria-describedby",
}


class PageParser(HTMLParser):
    def __init__(self, path: Path):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.meta: dict[str, list[str]] = {}
        self.resources: dict[str, list[str]] = {}
        self.title = ""
        self._in_title = False
        self.ids: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.csp: str | None = None
        self.referrer: str | None = None
        self.errors: list[str] = []
        self.forms: list[dict[str, str | None]] = []
        self.controls: list[tuple[str, dict[str, str | None]]] = []
        self.options: dict[str, set[str]] = {}
        self._select: str | None = None
        self.anchors: list[tuple[str, str]] = []
        self.downloads: list[str] = []
        self._anchor: str | None = None
        self._anchor_text: list[str] = []
        self.blocks: list[list[str]] = [[]]

    def sentences(self) -> list[str]:
        """What a visitor or a search result can read, in page order."""
        out: list[str] = []
        for block in self.blocks:
            text = re.sub(r" (?=[.,;:?!](?: |$))", "", " ".join(" ".join(block).split()))
            out.extend(part for part in re.split(r"(?<=[.?!]) ", text) if part)
        return out

    def handle_data(self, data: str):
        self.blocks[-1].append(data)
        if self._in_title:
            self.title += data
        if self._anchor is not None:
            self._anchor_text.append(data)

    def handle_endtag(self, tag: str):
        if tag.lower() == "title":
            self._in_title = False
        if tag.lower() not in INLINE_TAGS:
            self.blocks.append([])
        if tag.lower() == "select":
            self._select = None
        if tag.lower() == "a" and self._anchor is not None:
            self.anchors.append((self._anchor, " ".join("".join(self._anchor_text).split())))
            self._anchor = None

    def handle_starttag(self, tag: str, attrs_list):
        tag = tag.lower()
        attrs = {k.lower(): v for k, v in attrs_list if k}
        if tag in ("form", "input", "button", "textarea", "select") and len(attrs) != len(attrs_list):
            self.errors.append(f"{self.path}: duplicate attribute on <{tag}>")
        if tag == "title" and not self.title:  # Diagrams have titles too. The page title comes first.
            self._in_title = True
        if tag not in INLINE_TAGS:
            self.blocks.append([])
        self.blocks[-1:-1] = [[attrs[key]] for key in TEXT_ATTRIBUTES if attrs.get(key)]

        if tag in FORBIDDEN_TAGS:
            self.errors.append(f"{self.path}: forbidden <{tag}> tag")

        for key in attrs:
            if key == "style":
                self.errors.append(f"{self.path}: inline style attribute is forbidden")
            if key.startswith("on"):
                self.errors.append(f"{self.path}: inline event handler {key}= is forbidden")

        if tag == "a":
            self._anchor, self._anchor_text = attrs.get("href") or "", []
            if "download" in attrs:
                self.downloads.append(attrs.get("href") or "")
        if tag == "form":
            self.forms.append(attrs)
        if tag in ("input", "textarea", "select", "button"):
            self.controls.append((tag, attrs))
        if tag == "select":
            self._select = attrs.get("name") or ""
        if tag == "option" and self._select is not None:
            self.options.setdefault(self._select, set()).add(attrs.get("value") or "")

        if "id" in attrs and attrs["id"]:
            self.ids.append(attrs["id"])

        for attr in ("href", "src"):
            value = attrs.get(attr)
            if value:
                self.links.append((attr, value))

        if tag == "source" and attrs.get("srcset"):
            self.links.append(("srcset", attrs["srcset"].split()[0]))

        if tag == "link":
            rel = (attrs.get("rel") or "").lower()
            self.resources.setdefault(rel, []).append(attrs.get("href") or "")

        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").lower()
            self.meta.setdefault(key, []).append(attrs.get("content") or "")
            http_equiv = (attrs.get("http-equiv") or "").lower()
            name = (attrs.get("name") or "").lower()
            if http_equiv == "content-security-policy":
                self.csp = attrs.get("content") or ""
            if name == "referrer":
                self.referrer = attrs.get("content") or ""


def resolve_local(base: Path, value: str) -> tuple[Path | None, str | None]:
    if value.startswith("#"):
        return base, value[1:]

    if value.startswith(CANONICAL_BASE):
        base, value = Path("index.html"), "./" + value[len(CANONICAL_BASE):]

    parsed = urlparse(value)
    if parsed.scheme:
        return None, None

    raw_path = unquote(parsed.path)
    fragment = parsed.fragment or None

    if raw_path in ("", "."):
        target = base
    elif raw_path in ("./", "/", SITE_PATH):
        target = Path("index.html")
    elif raw_path.startswith("/"):
        target = Path(raw_path.removeprefix(SITE_PATH).lstrip("/"))
    else:
        # Without this, "research/../page.html" is not recognized as a page and its #fragment goes unchecked.
        target = Path(posixpath.normpath((base.parent / raw_path).as_posix()))

    return target, fragment


def check_forms(pages: dict[Path, PageParser]) -> list[str]:
    errors: list[str] = []
    for rel, parser in pages.items():
        if rel != FORM_PAGE:
            if parser.forms or parser.controls:
                errors.append(f"{rel}: forms and form controls are only permitted on {FORM_PAGE}")
            continue
        if len(parser.forms) != 1:
            errors.append(f"{rel}: exactly one form is required, found {len(parser.forms)}")
            continue
        form = parser.forms[0]
        if (form.get("method") or "").lower() != "post" or form.get("action") != FORM_ACTION:
            errors.append(f"{rel}: form must POST to {FORM_ACTION}")
        if form.get("enctype") not in (None, "application/x-www-form-urlencoded"):
            errors.append(f"{rel}: form must use the default urlencoded encoding")
        if "novalidate" in form or "target" in form:
            errors.append(f"{rel}: form must keep validation and default navigation")
        named: dict[str, dict[str, str | None]] = {}
        submitters = 0
        for tag, attrs in parser.controls:
            if {"form", "formaction", "formmethod", "formenctype", "formnovalidate", "formtarget"} & attrs.keys():
                errors.append(f"{rel}: controls must use the form's submission settings")
            kind = (attrs.get("type") or "").lower()
            if kind in ("file", "password", "hidden"):
                errors.append(f"{rel}: <input type={kind}> is forbidden")
            if tag == "button" or (tag == "input" and kind in ("submit", "image")):
                submitters += 1
                if tag != "button" or kind != "submit" or "disabled" in attrs:
                    errors.append(f"{rel}: expected an enabled submit button")
            if attrs.get("name"):
                if attrs["name"] in named:
                    errors.append(f"{rel}: duplicate form field name")
                named[attrs["name"]] = attrs
        if submitters != 1:
            errors.append(f"{rel}: expected exactly one submit button")
        if set(named) != set(FORM_FIELDS):
            errors.append(f"{rel}: form fields must be exactly {sorted(FORM_FIELDS)}, found {sorted(named)}")
        for name, maxlength in FORM_FIELDS.items():
            if name in named and maxlength and named[name].get("maxlength") != maxlength:
                errors.append(f"{rel}: field {name} must have maxlength={maxlength}")
        for name in ("category", "name", "email", "question", "confirm"):
            if name in named and "required" not in named[name]:
                errors.append(f"{rel}: field {name} must be required")
        if named.get("confirm", {}).get("value") != "yes":
            errors.append(f"{rel}: confirm checkbox must submit value yes")
        if named.get("website", {}).get("tabindex") != "-1":
            errors.append(f"{rel}: honeypot field must not be focusable")
        for name, values in FORM_OPTIONS.items():
            if parser.options.get(name) != values:
                errors.append(f"{rel}: {name} options must be exactly {sorted(values)}")
    return errors


def is_payment_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in ("github.com", "www.github.com"):
        return parsed.path.lower().startswith("/sponsors")
    return any(host == h or host.endswith("." + h) for h in PAYMENT_HOSTS)


def check_support_links(pages: dict[Path, PageParser], texts: dict[Path, str]) -> list[str]:
    """Payment links must be exactly the approved ones, and their text must match what they charge."""
    errors: list[str] = []
    for rel, text in texts.items():
        for url in sorted(set(re.findall(r"https?://[^\s\"'<>)\]]+", text, re.I))):
            if is_payment_url(url) and url.rstrip(".,;") not in SUPPORT_LINKS.values():
                errors.append(f"{rel}: unapproved payment link: {url}")
    for rel, parser in pages.items():
        for href, label in parser.anchors:
            for kind, url in SUPPORT_LINKS.items():
                if href != url:
                    continue
                words = label.lower()
                others = [word for other, word in SUPPORT_LINK_WORDS.items() if other != kind]
                if SUPPORT_LINK_WORDS[kind] not in words or any(word in words for word in others):
                    errors.append(f"{rel}: link text {label!r} does not match the {kind} payment link")
    for rel in SUPPORT_PAGES:
        hrefs = {href for href, _ in pages[rel].anchors} if rel in pages else set()
        for kind, url in SUPPORT_LINKS.items():
            if url not in hrefs:
                errors.append(f"{rel}: missing the {kind} support link")
    return errors


def check_external_sites(pages: dict[Path, PageParser], texts: dict[Path, str]) -> list[str]:
    """Links may only be local, email, or https to an approved site."""
    errors: list[str] = []
    named = {rel: re.findall(r"https?:[^\s\"'<>)\]`]+", unescape(text), re.I) for rel, text in texts.items()}
    for rel, parser in pages.items():
        for _, value in parser.links:
            scheme = urlparse(value.strip()).scheme.lower()
            if scheme in ("http", "https"):
                named.setdefault(rel, []).append(value.strip())
            elif scheme not in ("", "mailto"):
                errors.append(f"{rel}: link scheme is not approved: {value}")
    for rel, urls in named.items():
        for url in sorted(set(urls)):
            site = urlparse(url).netloc.lower().rstrip(".,;:")
            if site not in EXTERNAL_SITES and not (rel == Path("README.md") and site == LOCAL_PREVIEW):
                errors.append(f"{rel}: outside site is not in EXTERNAL_SITES: {url}")
    return errors


def check_billing_text(pages: dict[Path, PageParser]) -> list[str]:
    """Statements about payment schedules must be exactly the approved ones, in the approved order."""
    errors: list[str] = []
    for rel, parser in pages.items():
        approved = list(BILLING_TEXT.get(rel, ()))
        found = [
            s for s in parser.sentences()
            if (SCHEDULE_WORDS.search(s) or BILLING_WORDS.search(s)) and (rel in BILLING_TEXT or MONEY_WORDS.search(s))
        ]
        if found != approved:
            extra = [s for s in found if s not in approved] or ["the approved sentences are missing, repeated, or moved"]
            errors.append(f"{rel}: billing text is not in BILLING_TEXT: {extra[0]!r}")
    return errors


def plain(markup: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def check_support_cards(texts: dict[Path, str]) -> list[str]:
    """The amount and schedule shown beside a payment link must match the approved ones."""
    errors: list[str] = []
    page = Path("support.html")
    seen: set[str] = set()
    for card in re.findall(r'<li class="card">.*?</li>', texts.get(page, ""), re.S):
        kinds = [kind for kind, url in SUPPORT_LINKS.items() if f'href="{url}"' in card]
        if len(kinds) > 1:
            errors.append(f"{page}: one card holds several payment links: {', '.join(kinds)}")
        for kind in kinds:
            seen.add(kind)
            parts = [plain(m) for m in re.findall(r'<(?:p|h3)\b[^>]*>(.*?)</(?:p|h3)>', card, re.S)]
            wanted = SUPPORT_CARDS[kind]
            if parts[:2] != list(wanted[:2]) or len(parts) != 3 or not parts[2].startswith(wanted[2]):
                errors.append(f"{page}: the {kind} card must read {' / '.join(wanted)!r}")
    for kind in SUPPORT_CARDS.keys() - seen:
        errors.append(f"{page}: the {kind} card is missing")
    approved = sorted(a for _, heading, _ in SUPPORT_CARDS.values() for a in re.findall(r"\$\d[\d,.]*\d|\$\d", heading))
    for rel, text in texts.items():
        amounts = sorted(re.findall(r"\$\s?\d[\d,.]*\d|\$\s?\d", unescape(text)))
        if amounts != (approved if rel == page else []):
            errors.append(f"{rel}: amount outside the approved support cards: {', '.join(amounts) or 'none found'}")
    return errors


def check_shared_chrome(texts: dict[Path, str]) -> list[str]:
    """Navigation and footer are repeated in every static page, so every copy must match the home page."""
    def block(text: str, tag: str) -> str:
        m = re.search(rf"<{tag}\b.*?</{tag}>", text, re.S)
        return m.group(0).replace(' aria-current="page"', "").replace('"../', '"./').replace(f'"{CANONICAL_BASE}', '"./') if m else ""

    errors: list[str] = []
    home = texts[Path("index.html")]
    for rel, text in texts.items():
        for tag in ("nav", "footer"):
            if block(text, tag) != block(home, tag):
                errors.append(f"{rel}: {tag} differs from index.html")
    return errors


def check_path_style(pages: dict[Path, PageParser]) -> list[str]:
    """Pages use relative paths, which work on both hosts. The 404 page is served at any depth, so it cannot."""
    errors: list[str] = []
    for rel, parser in pages.items():
        values = [value for _, value in parser.links]
        if rel == NOT_FOUND_PAGE:
            errors.extend(
                f"{rel}: relative path breaks inside folders: {value}"
                for value in values if not value.startswith(("#", "/", "https://", "mailto:"))
            )
            errors.extend(f"{rel}: missing stylesheet {css}" for css in (SITE_PATH + "styles.css", "/styles.css") if css not in {urlparse(value).path for value in values})
        else:
            errors.extend(f"{rel}: root path works on one host only: {value}" for value in values if re.match(r"/(?!/)", value))
    return errors


def check_public_contact(pages: dict[Path, PageParser]) -> list[str]:
    errors = []
    address = "codethor@gmail.com"
    for rel, page in pages.items():
        if rel != NOT_FOUND_PAGE:
            base = "../" * (len(rel.parts) - 1) or "./"
        else:
            base = CANONICAL_BASE
        if (base + "#connect", "Contact & profiles") not in page.anchors:
            errors.append(f"{rel}: contact shortcut missing")
        readable = False
        for href, label in page.anchors:
            url = urlparse(href)
            if url.scheme != "mailto":
                continue
            headers = parse_qsl(url.query, keep_blank_values=True)
            if (not href.startswith("mailto:" + address) or url.path != address or url.fragment
                    or any(key not in {"subject", "body"} for key, value in headers)):
                errors.append(f"{rel}: unexpected email destination or header")
            shown = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", label)
            if any(found != address for found in shown) or ("@" in label and not shown):
                errors.append(f"{rel}: visible email and destination must agree")
            readable |= address in shown
        if rel in {Path("index.html"), Path("about.html"), FORM_PAGE} and not readable:
            errors.append(f"{rel}: show the email fallback as link text")
    return errors


def check_print_address(texts: dict[Path, str]) -> list[str]:
    """The line that only appears on paper names the page it was printed from and the real contact."""
    errors = []
    for rel, text in texts.items():
        lines = [plain(line) for line in re.findall(r'<p class="[^"]*\bprint-only\b[^"]*">(.*?)</p>', text, re.S)]
        required = rel in PRINT_ADDRESS_PAGES or rel.parts[0] in ("research", "briefs", "case-studies")
        if lines != ([f"Online: {CANONICAL_BASE}{rel.as_posix()}. Contact: codethor@gmail.com."] if required else []):
            errors.append(f"{rel}: the printed address line is missing, changed, or unexpected")
    return errors


def check_public_previews(pages: dict[Path, PageParser]) -> list[str]:
    """Compare rendered-page references to the files that will ship."""
    errors = []
    legacy = ROOT / "assets/thor-sec-social-card.png"
    if not legacy.is_file():
        return ["missing social card"]
    data = legacy.read_bytes()
    if data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or data[16:24] != b"\0\0\x04\xb0\0\0\x02\x76":
        errors.append("social card must be a 1200 by 630 PNG")
    if not data.endswith(PNG_END):
        errors.append("social card is cut off: the PNG has no ending")
    if len(data) > MAX_CARD_BYTES:
        errors.append(f"social card is {len(data)} bytes, and WhatsApp shows no picture above {MAX_CARD_BYTES}")
    name = f"assets/thor-sec-social-{sha256(data).hexdigest()[:12]}.png"
    asset = ROOT / name
    if not asset.is_file() or asset.read_bytes() != data:
        errors.append(f"refresh {name} from the social card")
    if name not in PUBLISHED_CARDS:
        errors.append(f"add {name} to PUBLISHED_CARDS")
    errors.extend(f"published link preview image is missing: {card}" for card in PUBLISHED_CARDS if not (ROOT / card).is_file())
    expected = {
        "og:image": CANONICAL_BASE + name, "twitter:image": CANONICAL_BASE + name,
        "og:image:type": "image/png", "og:image:width": "1200", "og:image:height": "630",
        "twitter:card": "summary_large_image",
    }
    resources = {"stylesheet": "styles.css", "icon": "assets/favicon.png", "apple-touch-icon": "assets/apple-touch-icon.png"}
    for rel, page in pages.items():
        for key, value in expected.items():
            if page.meta.get(key) != [value]:
                errors.append(f"{rel}: unexpected or duplicate {key}")
        allowed = {"og:image", "og:image:type", "og:image:width", "og:image:height", "og:image:alt", "twitter:image", "twitter:image:alt"}
        errors.extend(f"{rel}: second preview image in {key}" for key in page.meta if key.startswith(("og:image", "twitter:image")) and key not in allowed)
        for key, others, value in (
            ("title", ("og:title", "twitter:title"), page.title.strip()),
            ("description", ("og:description", "twitter:description"), "".join(page.meta.get("description", []))),
            ("canonical address", ("og:url",), "".join(page.resources.get("canonical", []))),
        ):
            errors.extend(f"{rel}: {other} must match the page {key}" for other in others if not value or page.meta.get(other) != [value])
        for key in ("og:image:alt", "twitter:image:alt"):
            descriptions = page.meta.get(key, [])
            if len(descriptions) != 1 or not descriptions[0].strip():
                errors.append(f"{rel}: expected one description for {key}")
        for kind, path in resources.items():
            if not (ROOT / path).is_file():
                errors.append(f"missing resource {path}")
                continue
            version = sha256((ROOT / path).read_bytes()).hexdigest()[:12]
            prefixes = ["../" * (len(rel.parts) - 1)]
            if rel == NOT_FOUND_PAGE:
                prefixes = [SITE_PATH, "/"] if kind == "stylesheet" else [SITE_PATH]
            if page.resources.get(kind) != [f"{prefix}{path}?v={version}" for prefix in prefixes]:
                errors.append(f"{rel}: stale or unexpected {kind} reference, expected {path}?v={version}")
    return errors


def check_humanitarian_text(pages: dict[Path, PageParser]) -> list[str]:
    return [
        f"{rel}: must state: {line}" for rel, lines in HUMANITARIAN_TEXT.items() if rel in pages
        for line in lines if line not in pages[rel].sentences()
    ]


def check_humanitarian_page(page: PageParser, text: str) -> list[str]:
    """Every project keeps its proposal label, and the page never asks for a donation or a payment."""
    rel, errors = HUMANITARIAN_PAGE, []
    section = re.search(r'<section\b[^>]*\bid="proposals".*?</section>', text, re.S)
    projects = re.findall(r"<h3\b", section.group(0)) if section else []
    labels = re.findall(r'<p\b[^>]*\bclass="[^"]*\bcard-kind\b[^"]*"[^>]*>(.*?)</p>', section.group(0), re.S) if section else []
    if not projects or labels != [PROPOSAL_LABEL] * len(projects):
        errors.append(f"{rel}: every project must be labeled {PROPOSAL_LABEL!r}")
    for href, label in page.anchors:
        url = urlparse(href)
        if (url.hostname or "").endswith(PAYMENT_HOSTS) or url.path.startswith("/sponsors/"):
            errors.append(f"{rel}: payment links belong on support.html: {href}")
        if not url.hostname and re.search(r"\bdonate\b", label, re.I):
            errors.append(f"{rel}: a link must not ask for a donation: {label!r}")
    support = [" ".join(label.split()) for href, label in page.anchors if urlparse(href).path.endswith("support.html")]
    if support != ["Support", "support page", "Support THOR-SEC"]:
        errors.append(f"{rel}: only the menu, the funding note, and the footer may link to support.html, found {support}")
    return errors


def check_mirror_page_list(script: str) -> list[str]:
    """The mirror check visits every page except the 404 page, in both of its lists."""
    wanted = {"/" if rel == Path("index.html") else f"/{rel.as_posix()}" for rel in HTML_FILES} - {"/404.html"}
    lists = [{p for p in m.split() if p.endswith(("/", ".html"))} for m in re.findall(r'(?:^PAGES="|^for p in )(/ [^";]+)', script, re.M)]
    if len(lists) != 2:
        return ["cloudflare-staging-deploy.sh: expected two page lists"]
    return [f"cloudflare-staging-deploy.sh: page list differs from HTML_FILES: {sorted(wanted ^ found)}" for found in lists if found != wanted]


def check_citation_files(pages: dict[Path, PageParser], script: str, papers: list[str], found: set[str]) -> list[str]:
    """Citation downloads are exactly one pair per paper plus one pair for all, linked where readers need them and listed for the mirror."""
    errors: list[str] = []
    wanted = {f"citations/{name}.{kind}" for name in (*papers, CITATION_COLLECTION) for kind in ("bib", "ris")}
    if found != wanted:
        errors.append(f"citations: expected one BibTeX and one RIS file per paper, and one of each for all: {sorted(wanted ^ found)}")
    named = set(re.findall(r"""[^\s"'|()]*citations[^\s"'|()]*""", script))
    if named - {f"./{name}" for name in wanted} - {f"/{name}" for name in wanted}:
        errors.append("cloudflare-staging-deploy.sh: name each citation file exactly, with no pattern or folder")
    allowed = {p.removeprefix("./") for line in re.findall(r"^ *(\./citations/\S+)\) ;;$", script, re.M) for p in line.split("|")}
    listed = re.search(r'^PAGES="([^"]+)"', script, re.M)
    visited = {p[1:] for p in (listed.group(1).split() if listed else []) if p.startswith("/citations/")}
    for label, names in (("export list", allowed), ("page list", visited)):
        if names != wanted:
            errors.append(f"cloudflare-staging-deploy.sh: {label} differs from the citation files: {sorted(wanted ^ names)}")
    for rel, page in pages.items():
        links = set(page.downloads)
        expected = {f"./{name}" for name in wanted} if rel == Path("research.html") else (
            {f"../citations/{rel.stem}.{kind}" for kind in ("bib", "ris")} if rel.parts[0] == "research" else set())
        if links != expected:
            errors.append(f"{rel}: citation download links differ from the citation files: {sorted(expected ^ links)}")
        for href, label in page.anchors:
            if "citations/" in href and href not in links:
                errors.append(f"{rel}: a citation link needs the download attribute: {href}")
            if "citations/" in href and label != {".bib": "BibTeX", ".ris": "RIS"}.get(Path(href).suffix):
                errors.append(f"{rel}: citation link text {label!r} does not match {href}")
    return errors


def check_inventory(texts: dict[Path, str], found: set[Path], locs: set[str]) -> list[str]:
    """Every published page is audited, and the sitemap lists exactly the indexable ones."""
    errors = [f"{rel}: page is not covered by this audit (add it to HTML_FILES)" for rel in sorted(found - set(texts))]
    for rel, text in texts.items():
        loc = CANONICAL_BASE + ("" if rel == Path("index.html") else rel.as_posix())
        hidden = bool(re.search(r'<meta name="robots" content="[^"]*noindex', text))
        if hidden and loc in locs:
            errors.append(f"sitemap.xml: {rel} is noindex but listed")
        if not hidden and loc not in locs:
            errors.append(f"sitemap.xml: {rel} is indexable but not listed")
    return errors


def contrast(first: str, second: str) -> float:
    """WCAG contrast ratio of two #rrggbb colors."""
    def luminance(color: str) -> float:
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def check_light_presentation(texts: dict[Path, str], css: str) -> list[str]:
    """Every visitor gets the same white pages with readable text, whatever the device setting."""
    errors: list[str] = []
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    if "prefers-color-scheme" in css:
        errors.append("styles.css: the presentation must not change with the device color setting")
    rules = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        pairs = [d.split(":", 1) for d in body.split(";") if ":" in d]
        rules.append((" ".join(selector.split()), [(k.strip().lower(), " ".join(v.replace("!important", "").split())) for k, v in pairs]))

    if [v for _, body in rules for k, v in body if k == "color-scheme"] != ["light"]:
        errors.append("styles.css: color-scheme must be set once, to light")
    root = next((body for selector, body in rules if selector == ":root"), [])
    tokens = {k[2:]: v.lower() for k, v in root if re.fullmatch(r"#[0-9a-fA-F]{6}", v)}
    if tokens.get("bg") != "#ffffff":
        errors.append("styles.css: the page background --bg must be #ffffff")
    for name, value in tokens.items():
        if int(value[5:7], 16) > int(value[3:5], 16):
            errors.append(f"styles.css: --{name} is a blue or purple color")
        if sum(k == f"--{name}" for _, body in rules for k, _ in body) != 1:
            errors.append(f"styles.css: --{name} must be defined once")
    for text, surface, least in CONTRAST_PAIRS:
        for name in (text, surface):
            if name not in tokens:
                errors.append(f"styles.css: missing color --{name}, written as #rrggbb in the first :root")
        if text in tokens and surface in tokens and contrast(tokens[text], tokens[surface]) < least:
            errors.append(f"styles.css: --{text} needs a contrast of at least {least} on --{surface}")

    for selector, body in rules:
        cover = all(re.match(r"\.hero(?:-[\w-]+)?(?![\w-])", part.strip()) for part in selector.split(","))
        surfaces = {name for k, v in body if k.startswith("background") for name in re.findall(r"var\(--([\w-]+)\)", v)}
        for name, value in body:
            if name.startswith("--") or not COLOR_PROPERTIES.fullmatch(name):
                continue
            rest = re.sub(r"var\(--[\w-]+\)|rgba\(0, 0, 0, [\d.]+\)|url\(\S+\)", " ", value)
            words = set(re.findall(r"#\w+|[a-z][\w-]*", re.sub(r"[\d.]+(?:px|r?em|deg|vw)?", " ", rest.lower())))
            used = set(re.findall(r"var\(--([\w-]+)\)", value))
            if "#" in rest or words - PLAIN_VALUES or used - set(tokens):
                errors.append(f"styles.css: {selector}: {name} may use only colors defined in :root and plain keywords, found {value}")
            if name == "color":
                # Text on a filled surface must match that surface. Otherwise it follows the page or the cover.
                approved = {TEXT_ON[s] for s in surfaces if s in TEXT_ON} or (COVER_TEXT if cover and not surfaces - {"cover"} else PAGE_TEXT)
                if used - approved:
                    errors.append(f"styles.css: {selector}: text color {value} is not approved for this surface")
            if name.startswith("background") and used & set(TEXT_ON) and "color" not in dict(body) and not selector.endswith(":hover"):
                errors.append(f"styles.css: {selector}: a filled background needs its own text color")
            if name.startswith("background") and (used - (PAGE_SURFACES | (COVER_SURFACES if cover else set())) or ("rgba" in value and not cover)):
                errors.append(f"styles.css: {selector}: background {value} is not approved outside the cover")
            if name.startswith("background") and any(re.search(r"(?:^|[\s>])(?:html|body|main|:root)$", part.strip()) for part in selector.split(",")) and value not in ("var(--bg)", "none"):
                errors.append(f"styles.css: {selector}: the page background must stay var(--bg)")
    if ("background", "var(--bg)") not in next((body for selector, body in rules if selector == "body"), []):
        errors.append("styles.css: body must use the --bg background")
    fields = next((dict(body) for selector, body in rules if selector.startswith('.field input[type="text"]')), {})
    if "var(--field-border)" not in fields.get("border", ""):
        errors.append("styles.css: form fields must use the --field-border color")

    for rel, text in texts.items():
        for name, expected in (("color-scheme", "light"), ("theme-color", "#ffffff")):
            tags = re.findall(rf"<meta\b[^>]*\bname=[\"']?{name}\b[^>]*>", text, re.I)
            if tags != [f'<meta name="{name}" content="{expected}">']:
                errors.append(f"{rel}: must have one {name} tag, set to {expected}")
        for tag in re.findall(r"<link\b[^>]*\brel=[\"']?[^\"'>]*stylesheet[^>]*>", text, re.I):
            href = re.search(r"\bhref=[\"']?([^\"'\s>]+)", tag, re.I)
            if not href or not re.fullmatch(r"styles\.css(?:\?v=[0-9a-f]{12})?", href.group(1).split("/")[-1]):
                errors.append(f"{rel}: styles.css must be the only stylesheet")
    return errors


def check_svg_assets(files: dict[Path, str]) -> list[str]:
    """Drawings are static: known shapes and colors only, with no way to run code or load a file."""
    errors: list[str] = []
    for rel, text in files.items():
        text = re.sub(r"\A\s*<\?xml [^>]*\?>", "", text)
        if "<!" in text or "<?" in text:
            errors.append(f"{rel}: SVG files must not contain comments, document types, or processing instructions")
            continue
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            errors.append(f"{rel}: invalid SVG: {exc}")
            continue
        found = set()
        for node in root.iter():
            space, _, element = node.tag.rpartition("}")
            if space != "{http://www.w3.org/2000/svg" or element not in SVG_ELEMENTS:
                found.add(f"<{element}>")
            for name, value in node.attrib.items():
                if name not in SVG_ATTRIBUTES or (re.search(r"url|:", value, re.I) and not re.fullmatch(r"url\(\s*([\"']?)#[\w-]+\1\s*\)", value)):
                    found.add(f'{name}="{value[:40]}"')
        if found:
            errors.append(f"{rel}: SVG files must be static shapes, found {', '.join(sorted(found))}")
    return errors


def check_disclosure(text: str, now: datetime) -> list[str]:
    """Keep the site's single approved disclosure route and an unambiguous expiry."""
    fields: dict[str, list[str]] = {}
    errors = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, sep, value = line.partition(":")
        if not sep or not re.fullmatch(r"[A-Za-z0-9-]+", name) or not value.startswith((" ", "\t")):
            errors.append("security.txt: malformed field")
            continue
        fields.setdefault(name.lower(), []).append(value.strip())
    for key, value in {
        "contact": "mailto:codethor@gmail.com",
        "canonical": CANONICAL_BASE + ".well-known/security.txt",
        "policy": CANONICAL_BASE + "SECURITY.md",
    }.items():
        if fields.get(key) != [value]:
            errors.append(f"security.txt: expected one approved {key} field")
    stamps = fields.get("expires", [])
    if len(stamps) != 1:
        errors.append("security.txt: expected one Expires field")
    else:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamps[0]):
                raise ValueError
            expires = datetime.fromisoformat(stamps[0][:-1] + "+00:00")
            if expires <= now:
                errors.append("security.txt: Expires value is not in the future")
        except ValueError:
            errors.append("security.txt: use a valid UTC timestamp in YYYY-MM-DDTHH:MM:SSZ format")
    return errors


def main() -> None:
    errors: list[str] = []

    for rel in REQUIRED_FILES:
        if not (ROOT / rel).exists():
            errors.append(f"missing required file: {rel}")

    pages: dict[Path, PageParser] = {}

    for rel in HTML_FILES:
        full = ROOT / rel
        if not full.exists():
            continue

        text = full.read_text(encoding="utf-8")
        parser = PageParser(rel)
        parser.feed(text)
        pages[rel] = parser
        errors.extend(parser.errors)

        duplicates = sorted({item for item in parser.ids if parser.ids.count(item) > 1})
        if duplicates:
            errors.append(f"{rel}: duplicate id(s): {', '.join(duplicates)}")

        if True:
            if not parser.csp:
                errors.append(f"{rel}: missing Content-Security-Policy meta tag")
            else:
                for token in REQUIRED_CSP_TOKENS:
                    if token not in parser.csp:
                        errors.append(f"{rel}: CSP missing {token}")
                expected_fa = FORM_ACTION_CSP if rel == FORM_PAGE else "form-action 'none'"
                if expected_fa + ";" not in parser.csp:
                    errors.append(f"{rel}: CSP must contain exactly {expected_fa}")
                for token in FORBIDDEN_CSP_TOKENS:
                    if token in parser.csp:
                        errors.append(f"{rel}: CSP contains forbidden token {token}")

            # Browsers send `Origin: null` on form posts from a no-referrer page, and the
            # intake Worker rejects that. The form page sends its bare origin instead.
            expected_referrer = "strict-origin" if rel == FORM_PAGE else "no-referrer"
            if parser.referrer != expected_referrer:
                errors.append(f"{rel}: referrer policy must be {expected_referrer}")

    errors.extend(check_forms(pages))
    errors.extend(check_public_contact(pages))
    errors.extend(check_public_previews(pages))
    errors.extend(check_humanitarian_text(pages))
    errors.extend(check_mirror_page_list((ROOT / "scripts/cloudflare-staging-deploy.sh").read_text(encoding="utf-8")))
    research = json.loads((ROOT / "scripts/research.json").read_text(encoding="utf-8"))
    papers = [e["id"] for e in research["entries"] if e["kind"] == "paper"]
    citations = list((ROOT / "citations").glob("**/*"))
    errors.extend(f"{p.relative_to(ROOT)}: must be a regular file" for p in citations if p.is_symlink() or not p.is_file())
    if (ROOT / "citations").is_symlink():
        errors.append("citations: must be a regular folder")
    errors.extend(check_citation_files(pages, (ROOT / "scripts/cloudflare-staging-deploy.sh").read_text(encoding="utf-8"), papers, {p.relative_to(ROOT).as_posix() for p in citations}))
    if HUMANITARIAN_PAGE in pages:
        errors.extend(check_humanitarian_page(pages[HUMANITARIAN_PAGE], (ROOT / HUMANITARIAN_PAGE).read_text(encoding="utf-8")))
    cover = {("src", "assets/thor-sec-cover.jpg"), ("src", "assets/research-surface.svg")}
    if Path("index.html") not in pages or not cover.issubset(pages[Path("index.html")].links):
        errors.append("index.html: cover photograph and research surface must be present")

    texts = {rel: (ROOT / rel).read_text(encoding="utf-8") for rel in pages}
    records = ("README.md", "ARCHITECTURE.md", "SECURITY.md", "feed.xml", "scripts/research.json", "scripts/case_studies.json")
    everything = {**texts, **{Path(r): (ROOT / r).read_text(encoding="utf-8") for r in records}}
    errors.extend(check_support_links(pages, everything))
    errors.extend(check_external_sites(pages, everything))
    errors.extend(check_billing_text(pages))
    errors.extend(check_support_cards(texts))
    errors.extend(check_shared_chrome(texts))
    errors.extend(check_print_address(texts))
    errors.extend(check_path_style(pages))
    # Hidden folders and dependencies are never published as pages.
    found = {p for p in (f.relative_to(ROOT) for f in ROOT.rglob("*.html")) if not any(part.startswith(".") or part == "node_modules" for part in p.parts)}
    locs = set(re.findall(r"<loc>([^<]+)</loc>", (ROOT / "sitemap.xml").read_text(encoding="utf-8")))
    errors.extend(check_inventory(texts, found, locs))
    if (ROOT / ".github/FUNDING.yml").read_text(encoding="utf-8") != FUNDING_FILE:
        errors.append(".github/FUNDING.yml: funding destinations changed")

    id_maps = {rel: set(parser.ids) for rel, parser in pages.items()}

    for rel, parser in pages.items():
        for attr, value in parser.links:
            parsed = urlparse(value)

            if parsed.scheme.lower() in BAD_SCHEMES:
                errors.append(f"{rel}: forbidden URL scheme in {attr}: {value}")
                continue

            if parsed.scheme == "http":
                errors.append(f"{rel}: insecure external URL: {value}")
                continue

            if parsed.scheme in ("https", "mailto") and not value.startswith(CANONICAL_BASE):
                continue

            if value.startswith("//"):
                errors.append(f"{rel}: protocol-relative URL forbidden: {value}")
                continue

            target, fragment = resolve_local(rel, value)
            if target is None:
                continue

            full_target = ROOT / target
            if not full_target.exists():
                errors.append(f"{rel}: broken local reference {value} -> {target}")
                continue

            if fragment and target.suffix.lower() == ".html":
                if target in id_maps and fragment not in id_maps[target]:
                    errors.append(f"{rel}: missing fragment #{fragment} in {target}")

    for rel in (Path("feed.xml"), Path("sitemap.xml")):
        try:
            ET.parse(ROOT / rel)
        except Exception as exc:
            errors.append(f"{rel}: invalid XML: {exc}")

    security_txt = (ROOT / ".well-known/security.txt").read_text(encoding="utf-8")
    errors.extend(check_disclosure(security_txt, datetime.now(timezone.utc)))

    headers_path = ROOT / "_headers"
    if headers_path.exists():
        headers_text = headers_path.read_text(encoding="utf-8")
        required_headers = (
            "Content-Security-Policy:",
            "frame-ancestors 'none'",
            "Referrer-Policy: no-referrer",
            "X-Content-Type-Options: nosniff",
            "X-Frame-Options: DENY",
            "Permissions-Policy:",
            "Cross-Origin-Opener-Policy: same-origin",
            "X-Permitted-Cross-Domain-Policies: none",
        )
        for required_header in required_headers:
            if required_header not in headers_text:
                errors.append(f"_headers: required policy missing: {required_header}")
        if "X-Robots-Tag: noindex" not in headers_text:
            errors.append("_headers: Cloudflare mirror must send X-Robots-Tag: noindex")
        if FORM_ACTION_CSP + ";" not in headers_text:
            errors.append(f"_headers: CSP must contain exactly {FORM_ACTION_CSP}")
        if "Strict-Transport-Security:" in headers_text:
            errors.append("_headers: HSTS must not be enabled before the Cloudflare custom domain is verified")

    ignore_path = ROOT / ".assetsignore"
    if ignore_path.exists():
        ignore_entries = {
            line.strip().strip("/")
            for line in ignore_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        for entry in REQUIRED_ASSET_IGNORES:
            if entry not in ignore_entries:
                errors.append(f".assetsignore: required exclusion missing: {entry}")

    wrangler_path = ROOT / "wrangler.jsonc"
    if wrangler_path.exists():
        wrangler_text = wrangler_path.read_text(encoding="utf-8")
        mains = re.findall(r'"main"\s*:\s*"([^"]*)"', wrangler_text)
        if mains != ["worker/intake.mjs"]:
            errors.append("wrangler.jsonc: the only permitted Worker entry point is worker/intake.mjs")
        if not re.search(r'"run_worker_first"\s*:\s*\[\s*"/api/request"\s*\]', wrangler_text):
            errors.append("wrangler.jsonc: Worker code must run first only for /api/request")
        if re.search(r'"observability"\s*:\s*\{\s*"enabled"\s*:\s*true', wrangler_text):
            errors.append("wrangler.jsonc: observability must stay disabled")
        if re.search(r'"(vars|secrets)"\s*:', wrangler_text):
            errors.append("wrangler.jsonc: secrets and vars must not be committed")
        if re.search(r'"account_id"\s*:', wrangler_text):
            errors.append("wrangler.jsonc: account_id must not be committed")
        if '"assets"' not in wrangler_text or '"404-page"' not in wrangler_text:
            errors.append("wrangler.jsonc: assets block with 404-page handling is required")

    for rel in HTML_FILES:
        page = (ROOT / rel).read_text(encoding="utf-8")
        for needle in REQUIRED_META:
            if needle not in page:
                errors.append(f"{rel}: missing metadata {needle}")
        for m in re.finditer(r'<link rel="canonical" href="([^"]+)"', page):
            if not m.group(1).startswith(CANONICAL_BASE):
                errors.append(f"{rel}: canonical must stay on GitHub Pages: {m.group(1)}")
        if re.search(r"fonts\.(googleapis|gstatic)\.com|@import\s", page):
            errors.append(f"{rel}: remote font or CSS import is forbidden")
    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    if re.search(r"@import|url\(\s*[\"']?(https?:)?//", css):
        errors.append("styles.css: remote CSS or font URLs are forbidden")
    if 'url("assets/fonts/InterVariable.woff2")' not in css:
        errors.append("styles.css: self-hosted Inter @font-face missing")
    errors.extend(check_light_presentation(texts, css))
    public = [p for p in sorted(ROOT.rglob("*")) if p.is_file() and not any(part.startswith(".") or part == "node_modules" for part in p.relative_to(ROOT).parts)]
    errors.extend(check_svg_assets({p.relative_to(ROOT): p.read_text(encoding="utf-8") for p in public if p.suffix.lower() == ".svg"}))
    errors.extend(f"{p.relative_to(ROOT)}: styles.css must be the only stylesheet" for p in public if p.suffix.lower() == ".css" and p != ROOT / "styles.css")
    if "theme-toggle" in css:
        errors.append("styles.css: stateful theme toggle styles must not return")

    research_pages = [rel for rel in HTML_FILES if rel.parts[0] == "research"]
    if not research_pages:
        errors.append("research/: at least one paper page is required")
    for rel in research_pages:
        page = (ROOT / rel).read_text(encoding="utf-8")
        for needle in PAPER_META:
            if needle not in page:
                errors.append(f"{rel}: missing citation metadata {needle}")
        if f'<link rel="canonical" href="{CANONICAL_BASE}{rel.as_posix()}">' not in page:
            errors.append(f"{rel}: canonical URL must be {CANONICAL_BASE}{rel.as_posix()}")
        if rel.as_posix() not in (ROOT / "sitemap.xml").read_text(encoding="utf-8"):
            errors.append(f"sitemap.xml: {rel} must be listed")

    case_pages = [rel for rel in HTML_FILES if rel.parts[0] == "case-studies"]
    if len(case_pages) < 3:
        errors.append("case-studies/: three generated case-study pages are required")
    allowed_case_status = {"formal-design", "implemented-and-tested", "prototype", "empirical"}
    for rel in case_pages:
        page = (ROOT / rel).read_text(encoding="utf-8")
        m = re.search(r'<meta name="thor-sec:evidence-status" content="([^"]+)">', page)
        if not m or m.group(1) not in allowed_case_status:
            errors.append(f"{rel}: missing or invalid thor-sec:evidence-status")
        if 'id="limitations-heading"' not in page:
            errors.append(f"{rel}: limitations section is required")
        if 'id="status-heading"' not in page:
            errors.append(f"{rel}: current status section is required")
        if f'<link rel="canonical" href="{CANONICAL_BASE}{rel.as_posix()}">' not in page:
            errors.append(f"{rel}: canonical URL must be {CANONICAL_BASE}{rel.as_posix()}")
        if rel.as_posix() not in (ROOT / "sitemap.xml").read_text(encoding="utf-8"):
            errors.append(f"sitemap.xml: {rel} must be listed")
    if "case-studies.html" not in (ROOT / "sitemap.xml").read_text(encoding="utf-8"):
        errors.append("sitemap.xml: case-studies.html must be listed")

    # Navigation and mission must not silently regress on any page.
    for rel in HTML_FILES:
        text = (ROOT / rel).read_text(encoding="utf-8")
        for block, targets in (("nav", NAV_TARGETS), ("footer", FOOTER_TARGETS)):
            m = re.search(rf"<{block}\b.*?</{block}>", text, re.S)
            if not m:
                errors.append(f"{rel}: missing <{block}>")
                continue
            hrefs = {h.split("#")[0].removeprefix(CANONICAL_BASE).lstrip("./") for h in re.findall(r'href="([^"]+)"', m.group(0))}
            for target in targets:
                if target not in hrefs:
                    errors.append(f"{rel}: {block} must link to {target}")
    for rel in MISSION_PAGES:
        if MISSION not in (ROOT / rel).read_text(encoding="utf-8"):
            errors.append(f"{rel}: mission statement missing or changed")
    if HOME_REQUEST_LINK not in (ROOT / "index.html").read_text(encoding="utf-8"):
        errors.append("index.html: commission call to action must link to work.html#request")
    hero = re.search(r'<section class="hero".*?</section>', (ROOT / "index.html").read_text(encoding="utf-8"), re.S)
    hero_actions = tuple(re.findall(r'<a class="btn [^"]*" href="([^"]+)"', hero.group(0))) if hero else ()
    if hero_actions != HOME_ACTIONS:
        errors.append(f"index.html: hero actions must be {HOME_ACTIONS}, found {hero_actions}")

    invention_data = ROOT / "scripts/invention_publications.json"
    if invention_data.exists():
        try:
            public_disclosures = json.loads(invention_data.read_text(encoding="utf-8")).get("entries", [])
        except Exception as exc:
            errors.append(f"scripts/invention_publications.json: invalid JSON: {exc}")
            public_disclosures = []
        if not public_disclosures:
            errors.append("scripts/invention_publications.json: at least one intentional public disclosure is required")
        for item in public_disclosures:
            item_id = item.get("id", "<unknown>")
            if item.get("decision") != "publish-intentionally":
                errors.append(f"scripts/invention_publications.json: {item_id} is not publish-intentionally")
        inventions_page = (ROOT / "inventions.html").read_text(encoding="utf-8")
        if "<!-- build:public-disclosures:start -->" not in inventions_page or "<!-- build:public-disclosures:end -->" not in inventions_page:
            errors.append("inventions.html: public disclosure build markers are required")
        for item in public_disclosures:
            item_id = item.get("id", "")
            if item_id and f'data-disclosure-id="{item_id}"' not in inventions_page:
                errors.append(f"inventions.html: disclosure {item_id} is missing from generated page")

    public_suffixes = {".html", ".md", ".css", ".xml", ".txt", ".py", ".yml", ".yaml", ".sh", ".jsonc", ".js", ".mjs"}
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or path.suffix.lower() not in public_suffixes:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(ROOT)
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                errors.append(f"{rel}: possible {label} detected")
        if rel.parts and rel.parts[0] in ("node_modules", ".wrangler"):
            continue
        if rel != Path("scripts/site_audit.py"):
            for pattern in ATTRIBUTION_PATTERNS:
                if pattern.search(text):
                    errors.append(f"{rel}: private-build attribution marker detected")

    received = (ROOT / "request-received.html").read_text(encoding="utf-8")
    if '<meta name="robots" content="noindex' not in received:
        errors.append("request-received.html: must be noindex")
    if "request-received" in (ROOT / "sitemap.xml").read_text(encoding="utf-8"):
        errors.append("sitemap.xml: request-received.html must not be listed")
    if 'mailto:codethor@gmail.com' not in (ROOT / FORM_PAGE).read_text(encoding="utf-8"):
        errors.append(f"{FORM_PAGE}: mailto fallback for research requests is required")

    home = (ROOT / "index.html").read_text(encoding="utf-8")
    for required in (
        "0009-0001-6573-385X",
        "10.5281/zenodo.24056722",
        "ECHO TRACE: AirPods 4 ANC Firmware-Update Observability",
        "10.5281/zenodo.24267416",
        "Ghost Portal Cartographer",
        "RIFT: Reach-Invariant Firewall for Trust",
        "Mission-Invariant Architecture Morphing (MIAM)",
        "Model Identity Verifier",
        "Impact Forecast Algorithm (IFA)",
        "Security Stack Engineering (SSE)",
        "./research.html",
        "./security.html",
        "./inventions.html",
    ):
        if required not in home:
            errors.append(f"index.html: required public record missing: {required}")

    if errors:
        print("STATIC SITE AUDIT FAILED")
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)

    print("STATIC SITE AUDIT PASSED")
    print(f"HTML pages checked: {len(pages)}")
    print("Active content: none (one POST form on work.html)")
    print("Inline event handlers/styles: none")
    print("Local references: OK")
    print("Social previews, versions and email destinations: OK")
    print("CSP/referrer policy: OK")
    print("XML: OK")
    print("security.txt: OK")
    print("Cloudflare asset exclusions: OK")
    print("Public identity/research records: OK")
    print(f"Paper pages with citation metadata: {len([r for r in HTML_FILES if r.parts[0] == 'research'])}")
    print(f"Case-study pages with evidence labels: {len([r for r in HTML_FILES if r.parts[0] == 'case-studies'])}")
    print("Citation downloads: OK")
    print("Invention publication gate: OK")
    print("Navigation and mission: OK")
    print("Light presentation and static drawings: OK")
    print("Support links, billing text, outside sites, shared navigation, and page inventory: OK")


if __name__ == "__main__":
    main()
