#!/usr/bin/env python3
# Unit tests for the page checks in scripts/site_audit.py.
# Each rule has a passing case and negative controls. No network requests.
# Run: python3 scripts/test_site_audit.py

from __future__ import annotations

from pathlib import Path
import unittest

import site_audit as audit

MONTHLY = audit.SUPPORT_LINKS["monthly"]
ONE_TIME = audit.SUPPORT_LINKS["one-time"]
SPONSORS = audit.SUPPORT_LINKS["sponsors"]
INDEX = Path("index.html")
SUPPORT = Path("support.html")
OTHER = Path("about.html")

LINKS = (
    f'<a href="{MONTHLY}">Support monthly</a>'
    f'<a href="{ONE_TIME}">One-time support</a>'
    f'<a href="{SPONSORS}">Sponsor on GitHub</a>'
)
NAV = '<nav aria-label="Primary"><a href="./research.html">Research</a><a href="./support.html">Support</a></nav>'
FOOTER = '<footer><a href="./research.html">Research</a></footer>'


def parse(pages: dict[Path, str]) -> dict[Path, audit.PageParser]:
    out = {}
    for rel, text in pages.items():
        parser = audit.PageParser(rel)
        parser.feed(text)
        out[rel] = parser
    return out


class SupportLinks(unittest.TestCase):
    def check(self, texts: dict[Path, str]) -> list[str]:
        pages = {INDEX: LINKS, SUPPORT: LINKS, **texts}
        return audit.check_support_links(parse(pages), pages)

    def test_approved_links_pass(self):
        self.assertEqual(self.check({}), [])

    def test_changed_stripe_link_fails(self):
        changed = LINKS.replace(MONTHLY, MONTHLY[:-1] + "9")
        self.assertTrue(any("unapproved payment link" in e for e in self.check({SUPPORT: changed})))

    def test_changed_sponsors_recipient_fails(self):
        for recipient in ("someone-else", "codethor", "codethor00"):
            changed = LINKS.replace(SPONSORS, f"https://github.com/sponsors/{recipient}")
            self.assertTrue(any("unapproved payment link" in e for e in self.check({SUPPORT: changed})), recipient)

    def test_swapped_frequency_fails(self):
        swapped = LINKS.replace(MONTHLY, "TMP").replace(ONE_TIME, MONTHLY).replace("TMP", ONE_TIME)
        errors = self.check({SUPPORT: swapped})
        self.assertEqual(len([e for e in errors if "link text" in e]), 2, errors)

    def test_missing_link_fails(self):
        missing = LINKS.replace(f'<a href="{ONE_TIME}">One-time support</a>', "")
        self.assertTrue(any("missing the one-time support link" in e for e in self.check({SUPPORT: missing})))

    def test_link_with_tracking_or_prefill_parameters_fails(self):
        changed = LINKS.replace(MONTHLY, MONTHLY + "?utm_source=x")
        self.assertTrue(any("unapproved payment link" in e for e in self.check({SUPPORT: changed})))

    def test_other_payment_services_fail_on_any_page(self):
        for url in (
            "https://www.paypal.com/donate?x=1",
            "https://checkout.stripe.com/c/pay/x",
            "https://ko-fi.com/x",
            "https://BUY.stripe.com/other",
        ):
            errors = self.check({OTHER: f'<a href="{url}">Support</a>'})
            self.assertTrue(any("unapproved payment link" in e for e in errors), url)

    def test_payment_url_in_plain_text_fails(self):
        errors = self.check({Path("README.md"): "Pay at https://buy.stripe.com/other today."})
        self.assertTrue(any("README.md: unapproved payment link" in e for e in errors))

    def test_plain_stripe_mentions_are_allowed(self):
        self.assertEqual(self.check({OTHER: "<p>Payment is made through Stripe.</p>"}), [])


class SupportCards(unittest.TestCase):
    """Deliberate changes to the real support page. Each one must be caught."""

    page = (audit.ROOT / SUPPORT).read_text(encoding="utf-8")

    def check(self, old: str = "", new: str = "", **extra: str) -> list[str]:
        self.assertIn(old, self.page)
        return audit.check_support_cards({SUPPORT: self.page.replace(old, new) if old else self.page, **{Path(f"{k}.html"): v for k, v in extra.items()}})

    def test_published_page_passes(self):
        self.assertEqual(self.check(), [])

    def test_wrong_amount_fails(self):
        for old, new in (("$50, paid once", "$500, paid once"), ("$9 every month", "$90 every month"), ("$9 every month", "9 dollars every month")):
            self.assertTrue(any("must read" in e for e in self.check(old, new)), new)

    def test_wrong_schedule_fails(self):
        for old, new in (
            ("$9 every month", "$9, paid once"),
            ("$50, paid once", "$50 every month"),
            ('card-kind">Monthly', 'card-kind">One-time'),
            ("Nothing recurs.", "Renews every year."),
            ("A recurring payment through Stripe", "A single payment through Stripe"),
        ):
            self.assertTrue(any("must read" in e for e in self.check(old, new)), new)

    def test_swapped_destinations_fail_even_if_the_link_text_moves_too(self):
        one = f'href="{ONE_TIME}">Give one-time support'
        month = f'href="{MONTHLY}">Support monthly'
        swapped = self.page.replace(one, "TMP").replace(month, one).replace("TMP", month)
        self.assertEqual(len([e for e in audit.check_support_cards({SUPPORT: swapped}) if "must read" in e]), 2)

    def test_second_payment_link_in_a_card_fails(self):
        extra = f'<a href="{MONTHLY}">Support monthly</a></div>'
        errors = self.check('Give one-time support</a>\n            </div>', f"Give one-time support</a>{extra}")
        self.assertTrue(any("several payment links" in e for e in errors), errors)

    def test_removed_card_fails(self):
        self.assertTrue(any("monthly card is missing" in e for e in self.check(MONTHLY, "https://example.org/")))

    def test_amount_elsewhere_fails(self):
        self.assertTrue(any("amount outside" in e for e in self.check(work="<p>Reviews start at $750.</p>")))
        self.assertTrue(any("amount outside" in e for e in self.check(work="<p>Reviews start at &#36;750.</p>")))
        self.assertTrue(any("amount outside" in e for e in self.check("Nothing recurs.", "Nothing recurs. A $5 fee applies.")))


class SharedChrome(unittest.TestCase):
    def test_same_chrome_passes_across_depth_and_current_page(self):
        nested = (NAV + FOOTER).replace("./", "../").replace("<a href", '<a aria-current="page" href', 1)
        self.assertEqual(audit.check_shared_chrome({INDEX: NAV + FOOTER, Path("research/x.html"): nested}), [])

    def test_different_navigation_fails(self):
        changed = NAV.replace('<a href="./support.html">Support</a>', "") + FOOTER
        self.assertTrue(any("nav differs" in e for e in audit.check_shared_chrome({INDEX: NAV + FOOTER, OTHER: changed})))

    def test_different_footer_fails(self):
        changed = NAV + FOOTER.replace("Research", "Papers")
        self.assertTrue(any("footer differs" in e for e in audit.check_shared_chrome({INDEX: NAV + FOOTER, OTHER: changed})))


    def test_canonical_addresses_on_the_404_page_match(self):
        absolute = (NAV + FOOTER).replace("./", audit.CANONICAL_BASE)
        self.assertEqual(audit.check_shared_chrome({INDEX: NAV + FOOTER, audit.NOT_FOUND_PAGE: absolute}), [])


class PathStyle(unittest.TestCase):
    STYLES = '<link rel="stylesheet" href="/thor-sec/styles.css"><link rel="stylesheet" href="/styles.css">'
    LINK = f'<a href="#main">Skip</a><a href="{audit.CANONICAL_BASE}research.html">Research</a>'

    def check(self, rel: Path, text: str) -> list[str]:
        return audit.check_path_style(parse({rel: text}))

    def test_depth_safe_404_page_passes(self):
        self.assertEqual(self.check(audit.NOT_FOUND_PAGE, self.STYLES + self.LINK), [])

    def test_relative_path_on_404_page_fails(self):
        for value in ("./research.html", "styles.css", "../"):
            errors = self.check(audit.NOT_FOUND_PAGE, self.STYLES + f'<a href="{value}">x</a>')
            self.assertTrue(any("relative path breaks" in e for e in errors), value)

    def test_404_page_needs_a_stylesheet_for_each_host(self):
        errors = self.check(audit.NOT_FOUND_PAGE, self.LINK)
        self.assertEqual(len([e for e in errors if "missing stylesheet" in e]), 2, errors)

    def test_root_path_on_other_pages_fails(self):
        self.assertTrue(any("one host only" in e for e in self.check(OTHER, '<a href="/research.html">x</a>')))
        self.assertEqual(self.check(OTHER, '<a href="./research.html">x</a>'), [])


class LocalReferences(unittest.TestCase):
    def test_every_spelling_resolves_to_the_same_file(self):
        nested = Path("research/x.html")
        for value in ("../work.html#request", "/work.html#request", "/thor-sec/work.html#request", audit.CANONICAL_BASE + "work.html#request"):
            target, fragment = audit.resolve_local(nested, value)
            self.assertEqual(((audit.ROOT / target).resolve(), fragment), ((audit.ROOT / "work.html").resolve(), "request"), value)
        self.assertEqual(audit.resolve_local(nested, audit.CANONICAL_BASE)[0], INDEX)

    def test_other_sites_are_not_local(self):
        self.assertEqual(audit.resolve_local(OTHER, "https://example.org/work.html"), (None, None))


class PageInventory(unittest.TestCase):
    INDEXED = '<meta name="robots" content="index,follow">'
    HIDDEN = '<meta name="robots" content="noindex,follow">'
    BASE = audit.CANONICAL_BASE

    def test_listed_pages_pass(self):
        texts = {INDEX: self.INDEXED, OTHER: self.INDEXED, Path("404.html"): self.HIDDEN}
        locs = {self.BASE, self.BASE + "about.html"}
        self.assertEqual(audit.check_inventory(texts, set(texts), locs), [])

    def test_unaudited_page_fails(self):
        found = {INDEX, Path("draft.html")}
        errors = audit.check_inventory({INDEX: self.INDEXED}, found, {self.BASE})
        self.assertTrue(any("draft.html: page is not covered" in e for e in errors))

    def test_indexable_page_missing_from_sitemap_fails(self):
        errors = audit.check_inventory({OTHER: self.INDEXED}, {OTHER}, set())
        self.assertTrue(any("about.html is indexable but not listed" in e for e in errors))

    def test_noindex_page_in_sitemap_fails(self):
        page = Path("404.html")
        errors = audit.check_inventory({page: self.HIDDEN}, {page}, {self.BASE + "404.html"})
        self.assertTrue(any("404.html is noindex but listed" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
