"""Offline tests for the crawler. Run from the project root: python -m pytest crawler/tests -q"""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import httpx
import pytest

from crawler.config import CrawlConfig
from crawler.crawl import Crawler, freshness_flags
from crawler.extract import extract
from crawler.sitemap import parse_sitemap
from crawler.urls import is_legacy, is_legacy_pdf, normalize, page_type

FIX = Path(__file__).parent / "fixtures"
BASE = "https://www.au.bank.in"


# ---------- URLs ----------

@pytest.mark.parametrize("raw,expected", [
    ("https://www.au.bank.in/content/aubank/in/en/personal-banking/savings-account.html",
     "https://www.au.bank.in/personal-banking/savings-account"),
    ("/Personal-Banking/Savings-Account/?utm=x#top", "https://www.au.bank.in/personal-banking/savings-account"),
    ("https://au.bank.in/blogs/x", "https://www.au.bank.in/blogs/x"),
    ("/content-fragmnets/pdf/service-fees/debit-card/Debit-Card-SOC.pdf",
     "https://www.au.bank.in/content-fragmnets/pdf/service-fees/debit-card/Debit-Card-SOC.pdf"),
    ("https://www.google.com/x", None),
    ("mailto:customercare@aubank.in", None),
])
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_page_types_and_legacy():
    assert page_type(BASE + "/blogs/x") == "blog"
    assert page_type(BASE + "/support/contact-us/retail/x") == "faq"
    assert page_type(BASE + "/interest-rates/fd") == "rates"
    assert page_type(BASE + "/interest-rate") == "rates"
    assert page_type(BASE + "/service-fee") == "fees"
    assert page_type(BASE + "/campaign/tnc/dec/25/fd") == "campaign"
    assert page_type(BASE + "/personal-banking/debit-cards/x") == "product"
    assert is_legacy_pdf(BASE + "/content-fragmnets/pdf/service-fees/old/x.pdf")
    assert is_legacy_pdf(BASE + "/content-fragmnets/pdf/service-fees/fincare/x.pdf")
    assert not is_legacy_pdf(BASE + "/content-fragmnets/pdf/service-fees/au-casa-service-fee.pdf")


# ---------- extraction ----------

def test_fee_table_keeps_product_and_accordion_labels():
    page = extract((FIX / "fee_accordion.html").read_text(), BASE + "/service-fee")
    tables = [b for b in page.blocks if b.kind == "table"]
    assert len(tables) == 2
    assert tables[0].context[-2:] == ["AU Value Savings Account", "Debit Card"]
    assert tables[1].context[-2:] == ["AU Shakti Savings Account", "Debit Card"]
    assert tables[0].headers == ["PARAMETERS", "PARTICULARS"]
    assert ["Annual Fees #", "INR 349"] in tables[0].rows
    # rowspan carried down, colspan repeated
    assert tables[1].rows[1] == ["Up to INR 1 lakh", "3.00%"]
    assert tables[1].rows[2] == ["Rates subject to change", "Rates subject to change"]
    md = page.markdown()
    assert "Header promo" not in md and "Footer links" not in md
    assert "Google Tag Manager" not in md
    assert page.pdf_links == [BASE + "/content-fragmnets/pdf/service-fees/au-casa-service-fee.pdf"]
    assert BASE + "/personal-banking/savings-account" in page.links
    assert page.canonical == BASE + "/service-fee"


def test_real_faq_page():
    url = BASE + "/support/contact-us/retail/accounts/balance-and-transactions-and-statement/how-can-i-check-my-account-balance"
    page = extract((FIX / "faq_balance.html").read_text(encoding="utf-8"), url)
    md = page.markdown()
    assert page.title == "How to Check Your Bank Account Balance Online"
    assert "# How can I check my account balance?" in md
    assert "AU 0101" in md
    assert "End Google Tag Manager" not in md
    # the 10,000+ characters of header navigation are gone
    assert len(md) < 3000


def test_real_product_page():
    page = extract((FIX / "rupay_classic.html").read_text(encoding="utf-8"), BASE + "/personal-banking/debit-cards/rupay-classic-debit-card")
    md = page.markdown()
    assert "existing Savings Account" in md
    assert "Image Card Type" not in md  # AEM template comments dropped
    assert len(md) < 8000


def test_freshness_flags():
    from datetime import datetime, timezone
    today = datetime(2026, 12, 14, tzinfo=timezone.utc)
    assert "mentions_old_year:2022" in freshness_flags(BASE + "/blogs/the-2022-golden-globe", "The 2022 Golden Globe", [2022], "blog", today)
    assert "campaign_from:2025" in freshness_flags(BASE + "/campaign/tnc/dec/25/fd", "Offer", [], "campaign", today)
    assert freshness_flags(BASE + "/personal-banking/x", "Savings", [], "product", today) == []


def test_sitemap_parse():
    idx = b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://www.au.bank.in/sitemap.xml</loc></sitemap></sitemapindex>'
    children, pages = parse_sitemap(idx)
    assert children == ["https://www.au.bank.in/sitemap.xml"] and pages == []


# ---------- end-to-end crawl against a fake site ----------

def _pdf_bytes() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    style = getSampleStyleSheet()["Normal"]
    doc.build([
        Paragraph("Schedule of Charges w.e.f. 5th April 2026", style),
        Table([["Service", "Charge"], ["Cheque book (25 leaves)", "INR 100"], ["Duplicate statement", "INR 150"]],
              style=TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)])),
    ])
    return buf.getvalue()


def _fake_site():
    fee_html = (FIX / "fee_accordion.html").read_text()
    sitemap = f"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>{BASE}/service-fee</loc><lastmod>2025-11-28T00:00:00Z</lastmod></url>
      <url><loc>{BASE}/service-fee-copy</loc></url>
      <url><loc>{BASE}/investment</loc></url>
      <url><loc>{BASE}/gone-page</loc></url>
      <url><loc>{BASE}/sample-homepage</loc></url>
    </urlset>"""
    pdf = _pdf_bytes()
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text=f"User-agent: *\nAllow: /\nDisallow: /sample-homepage\nSitemap: {BASE}/sitemap-index.xml\n")
        if path == "/sitemap-index.xml":
            return httpx.Response(200, text=f'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>{BASE}/sitemap.xml</loc></sitemap></sitemapindex>')
        if path == "/sitemap.xml":
            return httpx.Response(200, text=sitemap)
        if path in ("/service-fee", "/service-fee-copy"):
            if request.headers.get("if-none-match") == '"v1"':
                return httpx.Response(304)
            return httpx.Response(200, text=fee_html, headers={"etag": '"v1"', "content-type": "text/html"})
        if path == "/investment":
            return httpx.Response(301, headers={"location": BASE + "/"})
        if path == "/":
            return httpx.Response(200, text="<html><head><title>Home</title></head><body><main><h1>Home</h1></main></body></html>")
        if path.endswith(".pdf"):
            return httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})
        return httpx.Response(404, text="not found")

    return httpx.MockTransport(handler), calls


def test_end_to_end_crawl(tmp_path):
    transport, _ = _fake_site()
    cfg = CrawlConfig(rate_per_sec=1000, concurrency=2, data_dir=tmp_path)
    summary = asyncio.run(Crawler(cfg, transport=transport).run())
    c = summary["counts"]
    assert summary["discovery"]["sitemap_urls"] == 4  # sample-homepage excluded
    assert c["new"] == 2 and c["soft_404"] == 1 and c["removed"] == 1
    assert c["pdf_new"] == 1
    assert summary["duplicates"]["duplicate_urls"] == 1
    state = json.loads((tmp_path / "state.json").read_text())
    assert state[BASE + "/service-fee-copy"]["duplicate_of"] == BASE + "/service-fee"
    pdf_url = BASE + "/content-fragmnets/pdf/service-fees/au-casa-service-fee.pdf"
    assert state[pdf_url]["effective_date"].startswith("5th April 2026")
    doc = json.loads((tmp_path / "docs" / f"{state[pdf_url]['doc_id']}.json").read_text())
    tables = [b for b in doc["blocks"] if b["kind"] == "table"]
    assert tables and ["Cheque book (25 leaves)", "INR 100"] in tables[0]["rows"]

    # second run: conditional GET returns 304, nothing reprocessed
    summary2 = asyncio.run(Crawler(cfg, transport=transport).run())
    assert summary2["counts"].get("unchanged", 0) == 2
    assert (tmp_path / "latest_run.txt").read_text() == summary2["run_id"]


def test_resume_and_304_keep_pdf_links(tmp_path):
    cfg = CrawlConfig(rate_per_sec=1000, concurrency=2, data_dir=tmp_path)
    pdf_url = BASE + "/content-fragmnets/pdf/service-fees/au-casa-service-fee.pdf"

    def crawl(**kw):
        return asyncio.run(Crawler(cfg, transport=_fake_site()[0]).run(**kw))

    def forget_pdf():
        path = tmp_path / "state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        state.pop(pdf_url)
        path.write_text(json.dumps(state), encoding="utf-8")

    crawl()
    forget_pdf()  # as if the first run stopped before the PDF phase
    resumed = crawl(skip_fresh_hours=12)
    assert resumed["skipped_fresh"] == 3 and resumed["counts"]["pdf_new"] == 1
    # everything fresh now: the PDF is not requested again
    assert not any(k.startswith("pdf_") for k in crawl(skip_fresh_hours=12)["counts"])
    forget_pdf()
    again = crawl()  # pages answer 304
    assert again["counts"]["unchanged"] == 2 and again["counts"]["pdf_new"] == 1


# ---------- tables without <th> ----------

def _table(rows):
    html = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    page = extract(f"<html><body><main><table>{html}</table></main></body></html>", BASE + "/interest-rates/fd")
    return next(b for b in page.blocks if b.kind == "table")


def test_rates_table_first_row_becomes_header():
    t = _table([["Tenures", "Interest Rates (per annum)", "Annualized Yield"],
                ["7 Days to 1 Month 15 Days", "3.50%", "-"], ["12 Months 1 Day to 15 Months", "7.10%", "7.29%"]])
    assert t.headers == ["Tenures", "Interest Rates (per annum)", "Annualized Yield"]
    assert len(t.rows) == 2 and "Column 1" not in t.text
    assert _table([["Deposit period", "Rate"], ["1 year", "7.10%"]]).headers == ["Deposit period", "Rate"]


@pytest.mark.parametrize("rows", [
    [["Annual fee", "INR 100"], ["Cheque book", "INR 50"]],
    [["Annual fee", "Nil"], ["Cheque book", "INR 50"]],
    [["1", "Place of jurisdiction", "Jaipur"], ["2", "Address", "Plot 8"]],
    [["Our promise", "We reply quickly"], ["Our team", "We are friendly"]],
])
def test_data_rows_are_not_mistaken_for_headers(rows):
    t = _table(rows)
    assert t.headers is None and len(t.rows) == 2


# ---------- audit import ----------

def test_import_audit(tmp_path):
    from crawler.audit_import import SOURCE, import_audit
    audit, data = tmp_path / "audit", tmp_path / "data"
    for d in ("pages", "faq", "extra"):
        (audit / "raw" / d).mkdir(parents=True)
    page = "<html><head><title>T</title></head><body><main><h1>{}</h1></main></body></html>"
    (audit / "raw/pages/00.html").write_text(page.format("Loans"), encoding="utf-8")
    (audit / "raw/pages/01.html").write_text(page.format("Home"), encoding="utf-8")
    (audit / "raw/faq/000.html").write_text(page.format("Question"), encoding="utf-8")
    (audit / "raw/faq/001.html").write_text("<html><body></body></html>", encoding="utf-8")
    (audit / "raw/extra/0.html").write_text((FIX / "fee_accordion.html").read_text(), encoding="utf-8")
    (audit / "sample_results.json").write_text(json.dumps([
        {"url": BASE + "/loans", "final_url": BASE + "/loans"},
        {"url": BASE + "/investment", "final_url": BASE + "/"}]), encoding="utf-8")
    (audit / "au-faq.csv").write_text(
        "url,http_status,final_url\n"
        f"{BASE}/support/contact-us/q,200,\n{BASE}/support/contact-us/video,404,https://vbsr.au.bank.in/x\n", encoding="utf-8")
    urls = ["/loans", "/investment", "/support/contact-us/q", "/support/contact-us/video", "/service-fee",
            "/blogs/never-saved", "/sample-homepage"]
    (audit / "urls.csv").write_text("url,lastmod\n" + "".join(f"{BASE}{u},2026-12-01\n" for u in urls), encoding="utf-8")

    cfg = CrawlConfig(data_dir=data)
    summary = import_audit(cfg, audit)
    assert summary["counts"] == {"new": 3, "soft_404": 1, "failed": 1}
    assert summary["inventory_status"] == {"ok": 3, "soft_404": 1, "failed": 1, "known_not_fetched": 1, "excluded": 1}
    state = json.loads((data / "state.json").read_text(encoding="utf-8"))
    doc = json.loads((data / "docs" / f"{state[BASE + '/service-fee']['doc_id']}.json").read_text(encoding="utf-8"))
    assert doc["source"] == SOURCE and doc["verified_at"] == "2026-12-08" and doc["pdf_links"]
    assert state[BASE + "/support/contact-us/video"]["redirect_target"].startswith("https://vbsr")
    assert import_audit(cfg, audit)["counts"] == {"unchanged": 3, "soft_404": 1, "failed": 1}


# ---------- legacy content ----------

def test_legacy_pages():
    assert is_legacy(BASE + "/fincare-service-fee") and page_type(BASE + "/fincare-service-fee") == "fees"
    assert is_legacy(BASE + "/x/old/charges") and is_legacy(BASE + "/a/Old-SOC-2023.pdf")
    assert is_legacy(BASE + "/charges", "Old SOC for savings accounts")
    assert not is_legacy(BASE + "/service-fee", "Service Fees")
    assert not is_legacy(BASE + "/blogs/old-hindi-comedy-movies-to-watch-anytime")
    assert not is_legacy(BASE + "/cards", "Gold SOC")


def test_repeated_phone_number_is_kept():
    html = ("<main><h3>Call</h3><p>Banking</p><p>1800 1200 1200</p><p>Forex Card</p><p>1800 1200 1200</p>"
            "<p>Same sentence</p><p>Same sentence</p></main>")
    texts = [b.text for b in extract(html, BASE + "/x").blocks if b.kind == "text"]
    assert texts == ["Banking", "1800 1200 1200", "Forex Card", "1800 1200 1200", "Same sentence"]


def test_import_saved_pages(tmp_path):
    import json

    from crawler.config import CrawlConfig
    from crawler.manual_import import import_saved

    saved = tmp_path / "manual" / "A"
    (saved / "A01_files").mkdir(parents=True)
    page = ('<html><head><title>FD rates</title><link rel="canonical" href="https://www.au.bank.in/interest-rates/x"></head>'
            '<body><main><h1>FD rates</h1><p>The rate for 1 year is 6.35% a year for every customer of the bank.</p></main></body></html>')
    (saved / "A01.html").write_text(page, encoding="utf-8")
    (saved / "A01_files" / "script.html").write_text("<html></html>", encoding="utf-8")  # browser extras are ignored
    (saved / "A02.html").write_text(page, encoding="utf-8")  # the same page saved twice
    (saved / "A03.pdf").write_bytes(b"%PDF-1.4")
    pdf_map = tmp_path / "map.json"
    pdf_map.write_text(json.dumps({"A03": {"skip": "address not saved"}}), encoding="utf-8")

    cfg = CrawlConfig()
    cfg.data_dir = tmp_path / "data"
    summary = import_saved(cfg, tmp_path / "manual", pdf_map)
    assert summary["counts"] == {"new": 1, "repeat_file": 1, "skipped": 1}
    state = json.loads((cfg.data_dir / "state.json").read_text(encoding="utf-8"))
    entry = state["https://www.au.bank.in/interest-rates/x"]
    assert entry["status"] == "ok" and entry["source"].startswith("manual-save-")


def test_table_labels_are_one_line():
    from crawler.extract import extract

    html = ('<html><body><main><div><div>Account Type\n<span>AU Value Savings Account</span></div>'
            '<table><tr><th>Item</th><th>Charge</th></tr><tr><td>Annual fee</td><td>INR 349</td></tr></table></div></main></body></html>')
    tables = [b for b in extract(html, "https://www.au.bank.in/service-fee").blocks if b.kind == "table"]
    assert tables and all("\n" not in label for b in tables for label in b.context)


def test_crawl_command_refuses_until_au_authorises_crawling(monkeypatch, tmp_path, capsys):
    import crawler.__main__ as cli

    class MustNotRun:
        def __init__(self, *args, **kwargs):
            raise AssertionError("the crawler must not start")

    monkeypatch.setattr(cli, "Crawler", MustNotRun)
    for value in (None, "no", "off"):
        if value is None:
            monkeypatch.delenv("CRAWL_AUTHORISED", raising=False)
        else:
            monkeypatch.setenv("CRAWL_AUTHORISED", value)
        assert cli.main(["crawl", "--limit", "1", "--data-dir", str(tmp_path)]) == 3
        assert "not authorised" in capsys.readouterr().err


def test_crawl_switch_accepts_only_a_clear_yes(monkeypatch):
    from crawler.config import crawl_authorised

    for value, expected in (("yes", True), ("YES", True), ("true", True), ("1", True), ("no", False), ("", False), ("y", False)):
        monkeypatch.setenv("CRAWL_AUTHORISED", value)
        assert crawl_authorised() is expected
