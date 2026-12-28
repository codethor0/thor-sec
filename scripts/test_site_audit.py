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
            node.write_text('#!/bin/sh\necho "LOCAL $*"\n', encoding="utf-8")
            node.chmod(0o755)
            done = subprocess.run(["bash", str(audit.ROOT / "scripts/intake-selftest.sh")], env={"PATH": f"{folder}:/usr/bin:/bin"}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0)
        self.assertRegex(done.stdout, r"LOCAL --test \S*worker/intake\.test\.mjs")


if __name__ == "__main__":
    unittest.main()
