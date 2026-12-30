#!/usr/bin/env python3
# Unit tests for the page checks in scripts/site_audit.py and the guard in scripts/live-guard.sh.
# Each rule has a passing case and negative controls. No network requests: the guard is
# tested around a harmless command, never by running a production script with its flag.
# Run: python3 scripts/test_site_audit.py

from __future__ import annotations

from pathlib import Path
import os
import pty
import re
import subprocess
import tempfile
import unittest
from unittest import mock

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


class ExternalSites(unittest.TestCase):
    def check(self, markup: str, rel: Path = OTHER) -> list[str]:
        return audit.check_external_sites(parse({rel: markup}), {rel: markup})

    def test_research_references_pass(self):
        for url in ("https://doi.org/10.5281/zenodo.1", "https://github.com/codethor0/rift", "https://orcid.org/0009-0001-6573-385X", "https://www.linkedin.com/in/x"):
            with self.subTest(url=url):
                self.assertEqual(self.check(f'<a href="{url}">x</a> See {url}.'), [])

    def test_local_and_email_links_pass(self):
        self.assertEqual(self.check('<a href="./work.html#request">x</a><a href="#top">x</a><a href="mailto:a@example.org">x</a>'), [])

    def test_unknown_payment_service_fails(self):
        for url in ("https://pay.example.org/x", "HTTPS://PAY.EXAMPLE.ORG/x", "https://github.com.example.org/x", "https://github.com@example.org/x",
                    "https://doi.org:8443/x", "https&#58;//pay.example.org/x", "https:\\\\pay.example.org\\x", " https://pay.example.org"):
            with self.subTest(url=url):
                self.assertTrue(any("not in EXTERNAL_SITES" in e for e in self.check(f'<a href="{url}">Give</a>')))

    def test_payment_scheme_fails(self):
        for value in ("bitcoin:bc1qexample", "ethereum:0x0", "tel:+15550100", "upi://pay?pa=x"):
            with self.subTest(value=value):
                self.assertTrue(any("scheme is not approved" in e for e in self.check(f'<a href="{value}">Give</a>')))

    def test_unlinked_address_and_redirect_fail(self):
        self.assertTrue(self.check("<p>Give at https://pay.example.org/x</p>"))
        self.assertTrue(self.check('<meta http-equiv="refresh" content="0;url=https://pay.example.org">'))

    def test_local_preview_address_is_for_the_readme_only(self):
        text = "Open http://127.0.0.1:8080 in your browser."
        self.assertEqual(audit.check_external_sites({}, {Path("README.md"): text}), [])
        self.assertTrue(audit.check_external_sites({}, {Path("ARCHITECTURE.md"): text}))


class BillingText(unittest.TestCase):
    @staticmethod
    def page(rel: Path) -> str:
        return "".join(f"<p>{text}</p>" for text in audit.BILLING_TEXT[rel])

    def check(self, rel: Path, markup: str) -> list[str]:
        return audit.check_billing_text(parse({rel: markup}))

    def test_approved_text_passes(self):
        for rel in audit.BILLING_TEXT:
            with self.subTest(page=str(rel)):
                self.assertEqual(self.check(rel, self.page(rel) + "<p>These are intended uses.</p>"), [])

    def test_inline_tags_do_not_hide_a_sentence(self):
        self.assertEqual(self.check(Path("sponsorship.html"), "<p>Give <strong>once</strong> or <a href='x'>monthly</a>.</p>"), [])

    def test_misleading_statement_fails_on_a_funding_page(self):
        for text in ("The monthly option is charged weekly.", "Billed yearly.", "Renews every two weeks.", "Your card is charged again after 30 days.", "Fully refundable.", "Cancels automatically after a year."):
            with self.subTest(text=text):
                self.assertTrue(any("billing text" in e for e in self.check(SUPPORT, self.page(SUPPORT) + f"<p>{text}</p>")))

    def test_misleading_statement_fails_on_any_page_and_in_attributes(self):
        self.assertTrue(self.check(OTHER, "<p>Supporters pay weekly.</p>"))
        self.assertTrue(self.check(OTHER, '<meta name="description" content="Sponsors are billed yearly.">'))
        self.assertTrue(self.check(OTHER, '<img src="./x.png" alt="Donate every week">'))

    def test_moved_repeated_or_missing_text_fails(self):
        texts = audit.BILLING_TEXT[SUPPORT]
        for wrong in (texts[::-1], (*texts, "Nothing recurs."), texts[:-1]):
            with self.subTest(count=len(wrong)):
                self.assertTrue(self.check(SUPPORT, "".join(f"<p>{text}</p>" for text in wrong)))

    def test_research_text_passes(self):
        for text in ("Every recurring state is retained.", "Median daily impressions rose.", "The lab ran each week for 12 weeks.", "An annual review of the evidence."):
            with self.subTest(text=text):
                self.assertEqual(self.check(OTHER, f"<p>{text}</p>"), [])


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


class LightPresentation(unittest.TestCase):
    CSS = (audit.ROOT / "styles.css").read_text(encoding="utf-8")
    PAGE = '<meta name="color-scheme" content="light"><meta name="theme-color" content="#ffffff">'

    def css(self, old: str = "", new: str = "") -> list[str]:
        if old:
            self.assertIn(old, self.CSS)
        return audit.check_light_presentation({INDEX: self.PAGE}, self.CSS.replace(old, new) if old else self.CSS + new)

    def test_published_stylesheet_and_light_page_pass(self):
        self.assertEqual(self.css(), [])

    def test_device_dependent_colors_fail(self):
        for query in ("dark", "light"):
            self.assertTrue(any("device color setting" in e for e in self.css(new=f"@media (prefers-color-scheme: {query}) {{ body {{ color: red; }} }}")), query)

    def test_missing_or_mixed_color_scheme_fails(self):
        for value in ("", "color-scheme: dark;", "color-scheme: light dark;"):
            self.assertTrue(any("color-scheme must be set once" in e for e in self.css("color-scheme: light;", value)), value)

    def test_comment_does_not_count_as_a_rule(self):
        self.assertTrue(any("color-scheme must be set once" in e for e in self.css("color-scheme: light;", "/* color-scheme: light; */")))

    def test_dark_page_background_fails(self):
        self.assertTrue(any("--bg must be #ffffff" in e for e in self.css("--bg: #ffffff;", "--bg: #0a0c0f;")))
        self.assertTrue(any("body must use" in e for e in self.css("background: var(--bg);", "background: var(--cover);")))

    def test_faint_text_and_field_borders_fail(self):
        for name, faint in (("copy", "#b8c2bc"), ("quiet", "#8a948e"), ("link", "#20f589"), ("cover-text", "#1a1f1c"), ("on-bright", "#c9f7dd"), ("field-border", "#d9e1dc")):
            value = audit.re.search(rf"--{name}: (#[0-9a-f]{{6}});", self.CSS).group(1)
            self.assertTrue(any(f"--{name} needs a contrast" in e for e in self.css(f"--{name}: {value};", f"--{name}: {faint};")), name)

    def test_blue_and_purple_fail(self):
        for color in ("#0645ad", "#551a8b"):
            self.assertTrue(any("blue or purple" in e for e in self.css("--link: #006838;", f"--link: {color};")), color)

    def test_later_rules_cannot_change_the_colors(self):
        for extra, message in (
            (":root { --bg: #0a0c0f; }", "--bg must be defined once"),
            ("@media (max-width: 78rem) { :root { --copy: #b8c2bc; } }", "--copy must be defined once"),
            (".note { --quiet: #c0c8c3; }", "--quiet must be defined once"),
            ("body { background: #0a0c0f; }", "may use only colors defined in :root"),
            ("main { background: black; }", "may use only colors defined in :root"),
            ("main { background: var(--cover); }", "not approved outside the cover"),
            ("html, .note { background: var(--wash); }", "must stay var(--bg)"),
            (".note { background: rgba(0, 0, 0, 0.9); }", "not approved outside the cover"),
            (".lead { color: #b8c2bc; }", "may use only colors defined in :root"),
            (".lead { color: hsl(140 8% 75%); }", "may use only colors defined in :root"),
            (".lead { color: var(--rule); }", "is not approved for this surface"),
            (".lead, .hero p { color: var(--cover-text); }", "is not approved for this surface"),
            (".note { color: var(--on-link); background: var(--tint); }", "is not approved for this surface"),
            ("a:visited { color: purple; }", "may use only colors defined in :root"),
            (":root { --accent: #0645ad; } .note { border-color: var(--accent); }", "may use only colors defined in :root"),
            (".note { --mark: rgb(6, 69, 173); outline: 2px solid var(--mark); }", "may use only colors defined in :root"),
            (".note { border-top: 1px solid var(--ruel); }", "may use only colors defined in :root"),
            (".note { color: var(--ink); background: var(--link); }", "is not approved for this surface"),
            (".hero-intro { color: var(--ink); }", "is not approved for this surface"),
            (".hero .btn-primary { color: var(--cover-text); background: var(--bright); }", "is not approved for this surface"),
            ("main > section { background: var(--link); }", "needs its own text color"),
            (".heroic { background: var(--cover); }", "not approved outside the cover"),
        ):
            self.assertTrue(any(message in e for e in self.css(new=extra)), extra)

    def test_color_must_be_a_plain_token(self):
        self.assertTrue(any("missing color --wash" in e for e in self.css("--wash: #f4f7f5;", "--wash: rgb(40, 44, 42);")))

    def test_field_border_must_stay_visible(self):
        self.assertTrue(any("--field-border color" in e for e in self.css("border: 1px solid var(--field-border);", "border: 1px solid var(--rule);")))

    def test_approved_additions_pass(self):
        for extra in (".new { color: var(--quiet); background: var(--wash); border: 1px solid var(--rule); }", ".hero .new { color: var(--bright); background: rgba(0, 0, 0, 0.4); }",
                      ".new { color: var(--on-link); background: var(--link); }", ".new { color: inherit; background: none; }",
                      ".new { border: 1px dashed var(--rule); text-decoration: line-through; background: var(--wash) no-repeat; }", ".new { color: var(--error); border-top: thin solid var(--error); }",
                      ".new { border-color: LinkText; box-shadow: 0 1px 2px rgba(0, 0, 0, 0.1); }"):
            self.assertEqual(self.css(new=extra), [], extra)

    def test_second_stylesheet_fails(self):
        for tag in ('<link rel="stylesheet" href="dark.css">', "<link href='assets/x.css' rel='alternate stylesheet'>"):
            self.assertTrue(any("only stylesheet" in e for e in audit.check_light_presentation({INDEX: self.PAGE + tag}, self.CSS)), tag)
        self.assertEqual(audit.check_light_presentation({INDEX: self.PAGE + '<link rel="stylesheet" href="../styles.css">'}, self.CSS), [])

    def test_page_tags(self):
        for page in ("", self.PAGE.replace('"light"', '"dark light"'), self.PAGE.replace("#ffffff", "#0a0c0f"), self.PAGE + self.PAGE, self.PAGE + '<meta content="dark" name="color-scheme">',
                     self.PAGE.replace('content="#ffffff"', 'content="#ffffff" media="(prefers-color-scheme: light)"')):
            self.assertNotEqual(audit.check_light_presentation({INDEX: page}, self.CSS), [], page)

    def test_contrast_matches_known_values(self):
        self.assertAlmostEqual(audit.contrast("#000000", "#ffffff"), 21, places=2)
        self.assertAlmostEqual(audit.contrast("#777777", "#ffffff"), 4.48, places=2)


class SubmissionSettings(unittest.TestCase):
    source = (audit.ROOT / audit.FORM_PAGE).read_text(encoding="utf-8")

    def errors(self, page):
        parsed = parse({audit.FORM_PAGE: page})
        return parsed[audit.FORM_PAGE].errors + audit.check_forms(parsed)

    def test_original_settings(self):
        self.assertEqual(self.errors(self.source), [])

    def test_form_and_control_submission_settings(self):
        for attribute in ("form", "formaction", "formmethod", "formenctype", "formnovalidate", "formtarget"):
            with self.subTest(attribute=attribute):
                changed = self.source.replace("<button ", f"<button {attribute} ", 1)
                self.assertIn("submission settings", " ".join(self.errors(changed)))
        for attribute in ("target", "novalidate"):
            changed = self.source.replace("<form ", f"<form {attribute} ", 1)
            self.assertIn("default navigation", " ".join(self.errors(changed)))

    def test_ambiguous_attributes_and_names(self):
        for original, changed, reason in (
            ("<form ", '<form METHOD="post" ', "duplicate attribute"),
            ("<button ", '<button TYPE="submit" ', "duplicate attribute"),
            ("</form>", '<input name="name"></form>', "duplicate form field"),
        ):
            self.assertIn(reason, " ".join(self.errors(self.source.replace(original, changed, 1))))

    def test_single_enabled_submit(self):
        button = re.search(r"<button .*?</button>", self.source, re.S).group(0)
        for replacement in ("", button + button, button.replace("<button ", "<button disabled "),
                            '<input type="submit">'):
            self.assertIn("submit button", " ".join(self.errors(self.source.replace(button, replacement, 1))))


class DisclosureRecord(unittest.TestCase):
    NOW = audit.datetime(2026, 6, 1, tzinfo=audit.timezone.utc)
    GOOD = ("Contact: mailto:codethor@gmail.com\n"
            "Canonical: https://codethor0.github.io/thor-sec/.well-known/security.txt\n"
            "Policy: https://codethor0.github.io/thor-sec/SECURITY.md\n"
            "Expires: 2026-12-29T00:00:00Z\n")

    def test_valid_record_allows_comments(self):
        self.assertEqual(audit.check_disclosure("# Reviewed\n" + self.GOOD, self.NOW), [])

    def test_contact_canonical_and_policy_are_pinned(self):
        for key in ("Contact", "Canonical", "Policy"):
            for pattern in ("# " + key, "other", key + ": wrong\n" + key.lower()):
                with self.subTest(key=key, pattern=pattern):
                    errors = audit.check_disclosure(self.GOOD.replace(key + ":", pattern + ":", 1), self.NOW)
                    self.assertTrue(any(key.lower() in message for message in errors))

    def test_duplicate_fields_are_rejected_even_if_case_differs(self):
        for line in self.GOOD.splitlines():
            self.assertTrue(audit.check_disclosure(self.GOOD + line.lower(), self.NOW), line)

    def test_expiry_must_be_present_valid_and_in_the_future(self):
        stamp = "2026-12-29T00:00:00Z"
        for invalid in ("", "2026-02-29T00:00:00Z", stamp[:-1], "2026-06-01T00:00:00Z",
                        "2026-05-31T23:59:59Z", stamp + " extra"):
            self.assertTrue(audit.check_disclosure(self.GOOD.replace(stamp, invalid), self.NOW), invalid)
        self.assertTrue(audit.check_disclosure(self.GOOD.split("Expires:")[0], self.NOW))

    def test_bad_line_is_a_controlled_failure(self):
        self.assertTrue(audit.check_disclosure(self.GOOD + "broken line", self.NOW))


class ReadingExperience(unittest.TestCase):
    def test_paper_font_preload_and_section_targets(self):
        for paper in (audit.ROOT / "research").glob("*.html"):
            text = paper.read_text(encoding="utf-8")
            self.assertEqual(text.count('rel="preload" href="../assets/fonts/InterVariable.woff2" as="font" type="font/woff2" crossorigin'), 1)
            self.assertEqual(text.count('id="limits-heading"'), 1)

    def test_archive_font_preload(self):
        text = (audit.ROOT / "research.html").read_text(encoding="utf-8")
        self.assertEqual(text.count('rel="preload" href="assets/fonts/InterVariable.woff2" as="font" type="font/woff2" crossorigin'), 1)

    def test_section_links_jump_at_once(self):
        # A glide that starts before the font arrives stops past the heading.
        css = (audit.ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"scroll-behavior\s*:\s*smooth")

    def test_a_revised_note_shows_both_dates(self):
        import json
        text = (audit.ROOT / "research.html").read_text(encoding="utf-8")
        entries = json.loads((audit.ROOT / "scripts/research.json").read_text(encoding="utf-8"))["entries"]
        for note in (e for e in entries if e["kind"] == "note" and e["updated"] != e["date"]):
            shown = text.split(f'id="{note["id"]}"', 1)[1].split('class="entry"', 1)[0]
            self.assertIn(f'<time datetime="{note["date"]}">', shown)
            self.assertIn(f'Correction, <time datetime="{note["updated"]}">', shown)

    def test_authorization_flow_has_a_text_alternative(self):
        text = (audit.ROOT / "research.html").read_text(encoding="utf-8")
        self.assertIn('<ol class="flow-steps">', text)
        steps = text.split('<ol class="flow-steps">', 1)[1].split('</ol>', 1)[0]
        for word in ("proposes", "identity", "policy", "allowed", "denied", "audit log"):
            self.assertIn(word, steps)

    def test_case_study_cards_each_have_one_destination(self):
        import build_case_studies as cases
        text = (audit.ROOT / "case-studies.html").read_text(encoding="utf-8")
        for study in cases.ENTRIES:
            target = f'href="./{cases.path_for(study)}"'
            self.assertEqual(text.count(target), 1)

    def test_book_format_labels_identify_the_book(self):
        from html.parser import HTMLParser

        labels = []

        class BookLinks(HTMLParser):
            def handle_starttag(self, tag, attrs):
                fields = dict(attrs)
                if tag == "a" and (fields.get("href") or "").startswith("https://www.amazon.com/dp/"):
                    labels.append(fields.get("aria-label") or "")

        parser = BookLinks()
        parser.feed((audit.ROOT / INDEX).read_text(encoding="utf-8"))
        parser.close()
        self.assertGreaterEqual(len(labels), 4)
        self.assertEqual(len(labels), len(set(labels)))
        for name in labels:
            self.assertRegex(name, r"^(Kindle|Paperback) edition of .+")


class StaticDrawings(unittest.TestCase):
    SVG = '<svg xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="g"/></defs><path fill="url(#g)" d="M0 0"/>%s</svg>'

    def check(self, extra: str) -> list[str]:
        return audit.check_svg_assets({Path("assets/x.svg"): self.SVG % extra})

    def test_static_drawing_passes(self):
        for extra in ("<title>Surface</title>", '<path fill="url(\'#g\')"/>', '<path fill="url( #g )"/>', '<path fill="#24f48b" stroke="white"/>'):
            self.assertEqual(self.check(extra), [], extra)
        self.assertEqual(audit.check_svg_assets({Path("assets/x.svg"): '<?xml version="1.0" encoding="UTF-8"?>\n' + self.SVG % '<g aria-hidden="true"/>'}), [])

    def test_active_or_remote_content_fails(self):
        for extra in ("<script>1</script>", '<g onload="x()"/>', "<foreignObject/>", '<image href="https://example.org/a.png"/>', '<use xlink:href="#g"/>',
                      '<a href="https://example.org/">x</a>', '<animate attributeName="d"/>', "<style>path{fill:red}</style>", '<path fill="url(https://example.org/a)"/>',
                      '<path style="fill:red"/>', "<!-- note -->", "<g>", '<path fill="javascript:x"/>', '<x:script xmlns:x="http://www.w3.org/1999/xhtml"/>'):
            self.assertEqual(len(self.check(extra)), 1, extra)


class LiveGuard(unittest.TestCase):
    TARGET = "target.example"
    GUARD = audit.ROOT / "scripts/live-guard.sh"
    SCRIPTS = sorted(p for p in (audit.ROOT / "scripts").glob("*.sh") if p.name != "live-guard.sh")

    def run_guard(self, flag: str, typed: str, terminal_present: bool = True, **extra: str) -> tuple[int, bool]:
        """Run the guard in front of an echo. Without a terminal the text is piped in, as an automated run would do."""
        env = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS")} | extra
        command = ["bash", "-c", f'set -eu; . "$1"; require_live --live "$2" {self.TARGET} "test."; echo PROCEEDED', "guard", str(self.GUARD), flag]
        if not terminal_present:
            done = subprocess.run(command, env=env, input=typed + "\n", capture_output=True, text=True, timeout=20)
            return done.returncode, "PROCEEDED" in done.stdout
        terminal, person = pty.openpty()
        try:
            os.write(terminal, typed.encode() + b"\n")
            done = subprocess.run(command, env=env, stdin=person, stderr=person, stdout=subprocess.PIPE, text=True, timeout=20)
            return done.returncode, "PROCEEDED" in done.stdout
        finally:
            os.close(terminal)
            os.close(person)

    def test_flag_and_typed_name_together_pass(self):
        self.assertEqual(self.run_guard("--live", self.TARGET), (0, True))

    def test_missing_or_wrong_flag_stops(self):
        for flag in ("", "--liv", "--live --live", "-live"):
            with self.subTest(flag=flag):
                self.assertEqual(self.run_guard(flag, self.TARGET), (3, False))

    def test_flag_without_a_terminal_stops(self):
        for typed in ("", self.TARGET):
            with self.subTest(typed=typed):
                self.assertEqual(self.run_guard("--live", typed, terminal_present=False), (3, False))

    def test_wrong_name_stops(self):
        for typed in ("", "y", "yes", "target", self.TARGET + "x"):
            with self.subTest(typed=typed):
                self.assertEqual(self.run_guard("--live", typed), (3, False))

    def test_automated_checks_stop_even_with_both(self):
        for name in ("CI", "GITHUB_ACTIONS"):
            with self.subTest(name=name):
                self.assertEqual(self.run_guard("--live", self.TARGET, **{name: "true"}), (3, False))

    def test_mirror_check_includes_each_public_asset(self):
        script = (audit.ROOT / "scripts/cloudflare-staging-deploy.sh").read_text(encoding="utf-8")
        pages = re.search(r'^PAGES="([^"]+)"$', script, re.M)
        self.assertIsNotNone(pages)
        checked = set(pages[1].split())
        assets = {
            "/" + path.relative_to(audit.ROOT).as_posix()
            for path in (audit.ROOT / "assets").rglob("*")
            if path.is_file() and path.suffix in {".jpg", ".png", ".svg", ".webp", ".woff2", ".txt"}
        }
        self.assertIn("/assets/research-surface.svg", assets)
        self.assertEqual(assets - checked, set())

    def test_every_script_reaches_the_guard_before_any_network_tool(self):
        self.assertEqual([p.name for p in self.SCRIPTS], ["cloudflare-staging-deploy.sh", "intake-selftest.sh"])
        for script in self.SCRIPTS:
            with self.subTest(script=script.name):
                lines = [line for line in script.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]
                guard = max(i for i, line in enumerate(lines) if re.match(r"\s*require_live --", line))
                early = [line for line in lines[:guard] if re.search(r"\b(?:curl|gh|git|npx|wget|ssh)\s", line)]
                self.assertEqual(early, [])

    def test_selftest_runs_the_local_tests_by_default(self):
        with tempfile.TemporaryDirectory() as folder:
            node = Path(folder) / "node"
            node.write_text("#!/bin/sh\nprintf 'LOCAL %s\\n' \"$@\"\n", encoding="utf-8")
            node.chmod(0o755)
            done = subprocess.run(["bash", str(audit.ROOT / "scripts/intake-selftest.sh")], env={"PATH": f"{folder}:/usr/bin:/bin"}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0)
        # Inspect both arguments separately, including paths that contain spaces.
        args = [line[6:] for line in done.stdout.splitlines() if line.startswith("LOCAL ")]
        self.assertEqual(len(args), 2)
        self.assertEqual(args[0], "--test")
        self.assertEqual(Path(args[1]).resolve(), (audit.ROOT / "worker/intake.test.mjs").resolve())


class PublicPreviewTests(unittest.TestCase):
    def home(self, before="", after=""):
        page = audit.PageParser(INDEX)
        source = (audit.ROOT / INDEX).read_text(encoding="utf-8")
        self.assertIn(before, source)
        page.feed(source.replace(before, after, 1) if before else source)
        return {INDEX: page}

    def test_published_references(self):
        self.assertEqual(audit.check_public_previews(self.home()), [])
        self.assertEqual(audit.check_public_contact(self.home()), [])

    def test_card_changes(self):
        for old, new in (("thor-sec-social-", "old-"), ('name="twitter:image"', 'name="old"'),
                         ('content="630"', 'content="640"'), ('content="1200"', 'content="600"'),
                         ('</head>', '<meta property="og:image" content="old"></head>'),
                         ('</head>', '<meta property="og:image:url" content="https://codethor0.github.io/other.png"></head>')):
            self.assertTrue(audit.check_public_previews(self.home(old, new)), old)

    def test_preview_text_belongs_to_the_page(self):
        for old in ('property="og:title" content="', 'name="twitter:title" content="', 'property="og:description" content="',
                    'name="twitter:description" content="', 'property="og:url" content="', "<title>"):
            errors = audit.check_public_previews(self.home(old, old + "Research "))
            self.assertTrue(any("must match the page" in e for e in errors), old)

    def test_card_file_mistakes(self):
        with mock.patch.object(audit, "PNG_END", b"another ending"):
            self.assertTrue(any("cut off" in e for e in audit.check_public_previews(self.home())))
        with mock.patch.object(audit, "PUBLISHED_CARDS", audit.PUBLISHED_CARDS + ("assets/earlier.png",)):
            self.assertTrue(any("missing: assets/earlier.png" in e for e in audit.check_public_previews(self.home())))
        with mock.patch.object(audit, "PUBLISHED_CARDS", ()):
            self.assertTrue(any("add assets/" in e for e in audit.check_public_previews(self.home())))

    def test_card_stays_small_enough_for_messaging_apps(self):
        size = (audit.ROOT / "assets/thor-sec-social-card.png").stat().st_size
        with mock.patch.object(audit, "MAX_CARD_BYTES", size):
            self.assertEqual(audit.check_public_previews(self.home()), [])
        with mock.patch.object(audit, "MAX_CARD_BYTES", size - 1):
            self.assertTrue(any("WhatsApp" in e for e in audit.check_public_previews(self.home())))

    def test_cache_versions(self):
        for name in ("styles.css", "favicon.png", "apple-touch-icon.png"):
            self.assertTrue(audit.check_public_previews(self.home(name + "?v=", name + "?old=")), name)

    def test_contact_shortcut(self):
        self.assertTrue(audit.check_public_contact(self.home("./#connect", "./#projects")))

    def test_contact_fallback(self):
        for old, new in (('mailto:codethor@gmail.com', 'mailto:other@example.org'),
                         ('?subject=', '?cc='), ('>codethor@gmail.com</a>', '>Email</a>')):
            self.assertTrue(audit.check_public_contact(self.home(old, new)), old)

    def test_contact_wording(self):
        old = ">codethor@gmail.com</a>"
        for new in (">Email codethor@gmail.com</a>", ">codethor@gmail.com.</a>"):
            self.assertEqual(audit.check_public_contact(self.home(old, new)), [], new)
        for new in (">Email other@example.org</a>", ">xcodethor@gmail.com</a>", ">codethor@gmail.com.example.org</a>",
                    ">codethor@gmailcom</a>", ">codethor @gmail.com</a>"):
            self.assertTrue(audit.check_public_contact(self.home(old, new)), new)


class HumanitarianPageTests(unittest.TestCase):
    def check(self, before="", after="", rel=audit.HUMANITARIAN_PAGE):
        source = (audit.ROOT / rel).read_text(encoding="utf-8")
        self.assertIn(before, source)
        source = source.replace(before, after, 1) if before else source
        page = audit.PageParser(rel)
        page.feed(source)
        errors = audit.check_humanitarian_text({rel: page})
        return errors + (audit.check_humanitarian_page(page, source) if rel == audit.HUMANITARIAN_PAGE else [])

    def test_published_pages(self):
        for rel in audit.HUMANITARIAN_TEXT:
            self.assertEqual(self.check(rel=rel), [], rel)

    def test_status_text_cannot_be_changed(self):
        for rel, lines in audit.HUMANITARIAN_TEXT.items():
            for line in lines:
                self.assertIn(f"{rel}: must state: {line}", self.check(line[:20], "", rel))
        for old, new in (("is not a registered charity", "is a registered charity"), ("None is funded", "One is funded"), ("They are not set aside", "They are set aside")):
            self.assertTrue(any("must state" in e for e in self.check(old, new)), old)

    def test_every_project_keeps_its_label(self):
        label = '<p class="card-kind">Proposal, not started</p>'
        card = '<ul class="card-grid"><li class="card">{}<h3>Fourth project</h3></li></ul>'
        for before, after in (
            (label, '<p class="card-kind">Active project</p>'), (label, ""), (label, '<p class="card-kind lead">Active project</p>'),
            ('<article class="brief" aria-labelledby="briefs-heading">\n          <div>\n            ' + label,
             '<article aria-labelledby="briefs-heading" class="brief wide"><div><p class="card-kind">Active project</p>'),
            ('<article class="brief"', card.format("") + '<article class="brief"'),
            ('<article class="brief"', card.format('<p class="card-kind">Active project</p>') + '<article class="brief"'),
            ('id="proposals"', 'id="projects"'),
        ):
            self.assertTrue(any("labeled" in e for e in self.check(before, after)), after)

    def test_no_payment_or_donation_links(self):
        for href, label, error in (
            ("https://buy.stripe.com/00w6oA7kM4wc4co5RB3Nm01", "Support", "payment links"),
            ("https://github.com/sponsors/codethor0", "Sponsor", "payment links"),
            ("./sponsorship.html", "Donate to South Sudan relief", "donation"),
            ("./support.html", "Fund this project", "only the menu"),
        ):
            self.assertTrue(any(error in e for e in self.check("</main>", f'<a href="{href}">{label}</a></main>')), label)
        essay = '<a href="https://uniqueviolation.substack.com/p/example">Relief After the Ceasefire</a></main>'
        self.assertEqual(self.check("</main>", essay), [])


class ResearchBriefs(unittest.TestCase):
    """A brief is a page someone may forward on its own, so it has to carry its own limits."""

    def setUp(self):
        import build_research as build
        self.build = build
        self.papers = [paper for paper in build.PAPERS if paper.get("brief")]

    def test_miam_brief_says_what_has_not_been_done(self):
        text = audit.plain((audit.ROOT / "briefs/miam.html").read_text(encoding="utf-8"))
        for statement in ("a design not yet tested", "Design proposal, no measurements", "The paper has no experimental data.",
                          "the central idea is wrong", "The study has not started.", "not replace them"):
            self.assertIn(statement, text)

    def test_every_brief_matches_its_paper_and_is_linked_from_it(self):
        self.assertIn("miam", [paper["id"] for paper in self.papers])
        for paper in self.papers:
            brief = (audit.ROOT / self.build.brief_path(paper)).read_text(encoding="utf-8")
            page = (audit.ROOT / self.build.paper_path(paper)).read_text(encoding="utf-8")
            self.assertIn(f'<h1>{self.build.h(paper["reader_question"])}</h1>', brief)
            self.assertIn(self.build.plain_citation(paper), audit.plain(brief))
            self.assertIn(f'Version {paper["version"]}, ', audit.plain(brief))
            self.assertIn(f'href="{paper["pdf"]}"', brief)
            self.assertIn(f'href="../research/{paper["id"]}.html"', brief)
            self.assertIn(f'href="../briefs/{paper["id"]}.html"', page)
            self.assertNotIn("citation_title", brief)  # reference managers should find the paper, not the summary

    def test_brief_has_no_payment_link(self):
        for paper in self.papers:
            brief = (audit.ROOT / self.build.brief_path(paper)).read_text(encoding="utf-8")
            self.assertFalse([url for url in audit.SUPPORT_LINKS.values() if url in brief])

    def test_brief_text_is_required_escaped_and_short(self):
        paper = self.papers[0]
        def built(**changes):
            return self.build.brief_page(dict(paper, brief=dict(paper["brief"], **changes)))
        self.assertIn("A &lt;B&gt; &amp; C", built(idea="A <B> & C"))
        for changes in (dict(limits=" "), dict(unknown=None), dict(arms=[["Restart", ""]])):
            with self.assertRaisesRegex(ValueError, "every part of a brief needs text"):
                built(**changes)
        with self.assertRaisesRegex(ValueError, "will not print on one sheet"):
            built(idea="word " * self.build.BRIEF_WORDS)


class MirrorPageListTests(unittest.TestCase):
    def test_every_page_is_checked_on_the_mirror(self):
        script = (audit.ROOT / "scripts/cloudflare-staging-deploy.sh").read_text(encoding="utf-8")
        self.assertEqual(audit.check_mirror_page_list(script), [])
        first = script.replace(" /humanitarian.html", "", 1)
        head, tail = script.rsplit(" /humanitarian.html", 1)
        for changed in (first, head + tail, script.replace("/work.html", "/wrok.html"), ""):
            self.assertTrue(audit.check_mirror_page_list(changed))


class ReaderNavigation(unittest.TestCase):
    def test_every_question_has_one_paper_and_context(self):
        import build_research as build
        block = build.questions_block()
        self.assertEqual(block.count("<li>"), len(build.PAPERS))
        for paper in build.PAPERS:
            link = f'<a href="./research/{paper["id"]}.html">{build.h(paper["reader_question"].strip())}</a>'
            self.assertEqual(block.count(link), 1)
            self.assertIn(build.h(paper["reader_evidence"].strip()), block)

    def test_question_fields_are_required_and_escaped(self):
        import build_research as build
        paper = dict(id="sample", reader_question="What is <A>?", reader_evidence="A & B")
        with mock.patch.object(build, "PAPERS", [paper]):
            text = build.questions_block()
            self.assertIn("What is &lt;A&gt;?", text)
            self.assertIn("A &amp; B", text)
            for key in ("reader_question", "reader_evidence"):
                for invalid in ("  ", None, []):
                    with mock.patch.dict(paper, {key: invalid}), self.assertRaisesRegex(ValueError, key):
                        build.questions_block()

    def test_two_papers_cannot_share_a_question(self):
        import build_research as build
        paper = dict(id="a", reader_question="What happened?", reader_evidence="One observation.")
        other = dict(paper, id="b", reader_question="  What  HAPPENED? ")
        with mock.patch.object(build, "PAPERS", [paper, other]), self.assertRaisesRegex(ValueError, "duplicate"):
            build.questions_block()

    def test_section_links_are_exact_and_resolve(self):
        import build_research as build
        for paper in build.PAPERS:
            text = (audit.ROOT / build.paper_path(paper)).read_text(encoding="utf-8")
            self.assertIn(f'href="../research.html#{paper["id"]}"', text)
            block = text.split('<nav class="actions" aria-label="On this page">', 1)[1].split("</nav>", 1)[0]
            expected = ["abstract", "limits", "artifacts", "cite"]
            expected += [key for key in ("methods", "observations", "versions") if paper.get(key)]
            self.assertCountEqual(re.findall(r'href="#([a-z]+)-heading"', block), expected)
            for key in expected:
                self.assertEqual(text.count(f'id="{key}-heading"'), 1)

    def test_review_questions_and_corrections_path(self):
        import build_research as build
        archive = (audit.ROOT / "research.html").read_text(encoding="utf-8")
        section = archive.split('id="corrections"', 1)[1].split("</section>", 1)[0]
        for target in ("./work.html#request", "./security.html#disclosure"):
            self.assertIn(f'href="{target}"', section)
        leave_out = section.split("Leave out", 1)[1].split(".", 1)[0]
        for private in ("personal records", "credentials", "private logs", "unpublished inventions"):
            self.assertIn(private, leave_out)
        form = (audit.ROOT / "work.html").read_text(encoding="utf-8")
        label = re.search(r'<option value="other">([^<]+)</option>', form).group(1)
        self.assertIn(f"<strong>{label}</strong>", section)
        for paper in build.PAPERS:
            text = (audit.ROOT / build.paper_path(paper)).read_text(encoding="utf-8")
            limits = text.split('id="limits-heading"', 1)[1].split("</section>", 1)[0]
            self.assertIn(build.h(paper["review_question"].strip()), limits)
            self.assertEqual(limits.count('href="../research.html#corrections"'), 1)

    def test_review_question_is_required_and_escaped(self):
        import build_research as build
        paper = build.PAPERS[0]
        for invalid in (" ", None, []):
            with self.assertRaisesRegex(ValueError, "review_question"):
                build.paper_page(dict(paper, review_question=invalid))
        self.assertIn("Why &lt;X&gt; &amp; Y?", build.paper_page(dict(paper, review_question="Why <X> & Y?")))

    # Dates readers have already cited, and words that tie each question to its own paper.
    # Add a line for a new paper; never edit a date to make a test pass.
    PUBLISHED = {
        "linkedin-restrictions": ("2026-12-30", "account restriction"),
        "gpc": ("2026-11-15", "logs and backups"),
        "rift": ("2026-11-14", "proposed change"),
        "echo-trace": ("2026-11-08", "firmware update"),
        "ascp": ("2026-10-04", "AI agent"),
        "meci": ("2026-10-02", "protected memory"),
        "miam": ("2026-09-27", "service layout"),
    }

    def test_published_papers_keep_their_dates_and_questions(self):
        import build_research as build
        self.assertEqual({p["id"]: p["date"] for p in build.PAPERS}, {k: v[0] for k, v in self.PUBLISHED.items()})
        for paper in build.PAPERS:
            self.assertIn(self.PUBLISHED[paper["id"]][1], paper["reader_question"])

    def test_archive_keeps_the_anchors_readers_have_saved(self):
        text = (audit.ROOT / "research.html").read_text(encoding="utf-8")
        for anchor in ("papers-heading", "tools-heading", "notes-heading", *self.PUBLISHED):
            self.assertEqual(text.count(f'id="{anchor}"'), 1, anchor)

    def test_sitemap_feed_date_is_not_older_than_the_feed(self):
        import build_research as build
        newest = max(e["updated"] for e in build.ENTRIES if e.get("feed_summary"))
        listed = {p["path"]: p["lastmod"] for p in build.DATA["sitemap"]}
        self.assertGreaterEqual(listed["feed.xml"], newest)

    def test_reader_entry_points(self):
        import build_research as build
        home = (audit.ROOT / "index.html").read_text(encoding="utf-8")
        latest = home.split('id="latest-heading"', 1)[1].split("</section>", 1)[0]
        self.assertIn('href="./research.html#questions"', latest)
        archive = (audit.ROOT / "research.html").read_text(encoding="utf-8")
        follow = archive.split('id="follow"', 1)[1].split("</section>", 1)[0]
        self.assertIn(f"<code>{build.BASE}feed.xml</code>", follow)
        self.assertIn('href="./now.html#changes"', follow)

    def test_related_paper_must_exist_and_differ(self):
        import build_research as build
        paper = next(p for p in build.PAPERS if p["id"] == "gpc")
        self.assertIn('href="./rift.html#limits-heading"', build.related_paper(paper))
        self.assertEqual(build.related_paper({"id": "sample"}), "")
        for wrong in ({"id": "gpc", "need": "To compare"}, {"id": "missing", "need": "To compare"}, {"id": "rift", "need": " "}):
            with self.assertRaisesRegex(ValueError, "related"):
                build.related_paper(dict(paper, related=wrong))

    def test_optional_paper_links_are_independent(self):
        import build_research as build
        keys = ("methods", "observations", "versions")
        for mask in range(8):
            entry = {k: ["item"] for i, k in enumerate(keys) if mask & (1 << i)}
            links = build.paper_links(entry)
            for k in keys:
                self.assertEqual(f'href="#{k}-heading"' in links, k in entry)


class CitationFiles(unittest.TestCase):
    def setUp(self):
        self.script = (audit.ROOT / "scripts/cloudflare-staging-deploy.sh").read_text(encoding="utf-8")
        self.papers = sorted(p.stem for p in (audit.ROOT / "research").glob("*.html"))
        self.found = {p.relative_to(audit.ROOT).as_posix() for p in (audit.ROOT / "citations").iterdir()}
        self.texts = {rel: (audit.ROOT / rel).read_text(encoding="utf-8") for rel in (Path("research.html"), Path("research/gpc.html"), INDEX)}

    def check(self, texts=None, script=None, found=None):
        return audit.check_citation_files(parse(texts or self.texts), script or self.script, self.papers, self.found if found is None else found)

    def test_published_files_pass(self):
        self.assertEqual(self.check(), [])

    def test_missing_and_unexpected_files_fail(self):
        for found in (self.found - {"citations/gpc.ris"}, self.found | {"citations/notes.txt"}, set()):
            self.assertTrue(self.check(found=found))

    def test_mirror_lists_must_match(self):
        for changed in (self.script.replace("|./citations/gpc.ris", ""), self.script.replace(" /citations/gpc.ris", ""),
                        self.script.replace("|./citations/gpc.ris", "|./citations/*"),
                        self.script.replace("./assets/*.svg)", "./assets/*.svg|./citations/*)"),
                        self.script.replace("./assets/*.svg)", "./assets/*.svg|./citations*)")):
            self.assertNotEqual(changed, self.script)
            self.assertTrue(self.check(script=changed))

    def test_links_must_exist_and_download(self):
        page = Path("research/gpc.html")
        for old, new in (("../citations/gpc.bib", "../citations/rift.bib"), ('gpc.ris" download', 'gpc.ris"')):
            changed = self.texts[page].replace(old, new)
            self.assertNotEqual(changed, self.texts[page])
            self.assertTrue(self.check(texts={**self.texts, page: changed}))
        self.assertTrue(self.check(texts={**self.texts, INDEX: '<a href="./citations/gpc.bib" download>BibTeX</a>'}))
        archive = Path("research.html")
        swapped = self.texts[archive].replace("thor-sec.bib", "x").replace("thor-sec.ris", "thor-sec.bib").replace("x\"", "thor-sec.ris\"", 1)
        self.assertTrue(any("does not match" in e for e in self.check(texts={**self.texts, archive: swapped})))

    def test_records_agree_with_the_page_and_each_other(self):
        for name in self.papers:
            with self.subTest(paper=name):
                bib = (audit.ROOT / f"citations/{name}.bib").read_text(encoding="utf-8")
                self.assertIn(bib.strip(), (audit.ROOT / f"research/{name}.html").read_text(encoding="utf-8"))
                fields = dict(re.findall(r"^  (\w+) += \{(.*)\},?$", bib, re.M))
                ris = dict(line.split("  - ", 1) for line in (audit.ROOT / f"citations/{name}.ris").read_text(encoding="utf-8").splitlines() if "  - " in line)
                self.assertRegex(fields["title"], r"^\{.+\}$")  # the inner braces keep capitals
                fields["title"] = fields["title"][1:-1]
                self.assertEqual([fields[k] for k in ("author", "title", "year", "publisher", "doi", "url")], [ris[k] for k in ("AU", "TI", "PY", "PB", "DO", "UR")])
                self.assertEqual(ris["TY"], "GEN")
        for kind, mark in (("bib", "@misc{"), ("ris", "TY  - ")):
            every = (audit.ROOT / f"citations/{audit.CITATION_COLLECTION}.{kind}").read_text(encoding="utf-8")
            self.assertEqual(every.count(mark), len(self.papers))
            for name in self.papers:
                self.assertIn((audit.ROOT / f"citations/{name}.{kind}").read_text(encoding="utf-8"), every)


class ReaderJourneys(unittest.TestCase):
    def test_home_topics_have_destinations(self):
        source = (audit.ROOT / INDEX).read_text(encoding="utf-8")
        areas = source.split('id="areas"', 1)[1].split("</section>", 1)[0]
        links = parse({INDEX: areas})[INDEX].anchors
        self.assertEqual(len(links), areas.count("<li>"))
        self.assertGreaterEqual(len({href for href, _ in links}), 6)
        for href, label in links:
            self.assertTrue(label.strip())
            self.assertTrue(href.startswith(("./", "#")), href)

    def test_evidence_links_to_the_right_proposal(self):
        for path, target in (("research/gpc.html", "gpc-heading"),
                             ("research/miam.html", "miam-heading"),
                             ("case-studies/miam.html", "miam-heading"),
                             ("case-studies/llm-agent-control-plane.html", "lacp-heading")):
            with self.subTest(path=path):
                source = (audit.ROOT / path).read_text(encoding="utf-8")
                self.assertIn(f'href="../sponsorship.html#{target}"', source)

    def test_links_from_folders_are_checked_with_their_anchor(self):
        for base in (Path("research/gpc.html"), Path("case-studies/miam.html")):
            self.assertEqual(audit.resolve_local(base, "../sponsorship.html#gpc-heading"), (Path("sponsorship.html"), "gpc-heading"))

    def test_printed_pages_name_their_address_and_contact(self):
        page = Path("sponsorship.html")
        text = (audit.ROOT / page).read_text(encoding="utf-8")
        self.assertEqual(audit.check_print_address({page: text}), [])
        for changed in (text.replace("Contact: codethor@", "Contact: other@"), text.replace("sponsorship.html. Contact", "support.html. Contact"), text.replace("print-only", "gone")):
            self.assertNotEqual(changed, text)
            self.assertTrue(audit.check_print_address({page: changed}))

    def test_funding_scope_precedes_checkout_links(self):
        source = (audit.ROOT / SUPPORT).read_text(encoding="utf-8")
        disclosure = audit.HUMANITARIAN_TEXT[SUPPORT][0]
        for url in audit.SUPPORT_LINKS.values():
            self.assertLess(source.index(disclosure), source.index(f'href="{url}"'))

    def test_message_size_and_visible_limits(self):
        source = (audit.ROOT / audit.FORM_PAGE).read_text(encoding="utf-8")
        page = parse({audit.FORM_PAGE: source})[audit.FORM_PAGE]
        areas = [attrs for tag, attrs in page.controls if tag == "textarea"]
        self.assertEqual({a["name"] for a in areas}, {"question", "objective", "scope", "notes"})
        for area in areas:
            description = area["aria-describedby"]
            with self.subTest(field=area["name"]):
                self.assertEqual(page.ids.count(description), 1)
                self.assertIn(f'id="{description}">Up to {int(area["maxlength"]):,} characters.', source)
                self.assertGreaterEqual(int(area["rows"]), 4)
        self.assertRegex((audit.ROOT / "styles.css").read_text(encoding="utf-8"),
                         r"\.field textarea\s*\{[^}]*resize:\s*vertical")

    def test_collapsed_section_never_hides_a_required_control(self):
        source = (audit.ROOT / audit.FORM_PAGE).read_text(encoding="utf-8")
        group = source.split('<details id="commission-details">', 1)[1].split("</details>", 1)[0]
        controls = parse({audit.FORM_PAGE: group})[audit.FORM_PAGE].controls
        self.assertIn("authorization", [attrs.get("name") for _, attrs in controls])
        self.assertFalse(any("required" in attrs or "disabled" in attrs for _, attrs in controls))
        self.assertIn('<summary>', group)
        self.assertIn("Answers in that section are sent even when it is closed.", source.split("</details>", 1)[1])


if __name__ == "__main__":
    unittest.main()
