# Ingestion: from AU's website to the search index

Code: `crawler/` and `indexer/`. Commands: `python -m crawler crawl` and then `python -m indexer build`.

## Discovery
- Reads `robots.txt` and follows its rules, then reads the sitemaps it lists. That gave **3,398 known URLs**, split into
  blogs 2,062, products 523, FAQs 327, campaigns 230, corporate pages 59 and others.
- Each page gets a type from its address (product, FAQ, rates, fees, blog, campaign, …). The type is used for ranking and on the dashboard.
- PDFs linked from pages, such as fee schedules, are recorded and read with `pdfplumber` (tables kept as tables). 6 are indexed so far, from browser saves; the rest wait for the crawler.

## Politeness and the Cloudflare block
- About **1 request per second**, 2 connections at most, 30-second timeout, 3 retries with back-off. The user agent names
  us: `AUSaathiHackathonBot/0.1 (AUreka hackathon prototype)`.
- After **10 blocked answers in a row** (HTTP 403 or 429), the crawl stops by itself instead of pressing on.
- On 14 Dec 2026 Cloudflare refused our crawler (HTTP 403, `data/runs/20261214T163853Z`). We stopped at once. We did not
  try to get around the check in any way: no browser automation, no changed headers, no proxies.
  We raised the issue with the organisers and are waiting for AU to allow the crawler.
- Re-check on 16 Dec 2026, with the owner's approval: three single requests from `curl` with our crawler's name got 200, with no
  Cloudflare challenge. The crawler itself, a moment later, got 403 for the sitemap on all four tries (`data/runs/20261216T114938Z`),
  so we stopped it again. Cloudflare evidently tells the two programs apart by more than their name. Making the crawler imitate
  another program would be getting around the check, so we won't; the fix is for AU to allow our crawler.
- Meanwhile the index uses pages saved before the block or by a person in a browser, never fetched by us around the block:
  - **247 pages** from the site audit of 8 Dec 2026: 208 of the 327 FAQs, the fee and interest rate pages, and some product and blog pages.
  - **52 pages and 6 PDFs** saved from a browser on 16 Dec 2026 (Ctrl+S), imported with `python -m crawler import-saved <folder>`
    (`crawler/manual_import.py`): all rate pages, savings, current account, deposit, card and app pages, loan FAQs, and the
    debit card, locker, home loan, credit card and resident savings fee PDFs.
  - Each saved HTML page names its own address in its canonical link. A saved PDF does not, so `crawler/manual_pdfs.json` records
    where each one is linked from. A PDF whose address we could not confirm, or that is out of date (old press releases, a 2022
    rate sheet, a fee notice already replaced), is skipped, so nothing is cited to an address we cannot show.
  - Total: **303 documents, 1,386 passages, 3,502 table facts**. The dashboard shows this coverage and the block clearly.
- **Freshness in practice:** the fixed deposit rate page saved on 16 Dec says "w.e.f. 16th December, 2026", and several rates changed
  since 8 Dec (3 years: 7.40% to 7.25%; the highest regular rate moved to 24 to 30 months at 7.60%). The import recorded the page as
  changed, the index picked the new rates up, and the benchmark answers were updated to match (see [evaluation.md](evaluation.md)).

## Cleaning and extraction
- Removes menus, footers, cookie banners and other repeated blocks. A block counts as boilerplate when it appears on at
  least 30% of pages of the same type.
- Keeps headings, so each passage carries its trail ("Service Fees > AU Value Savings Account > Debit Card").
- Reads tables inside collapsed accordions and tabs, which are already in the page's HTML, and labels each with its
  accordion or tab title. That is how the fee tables behind "Select your account type" get their account names.
- Tables are kept as tables, and each row is also stored as a **fact** (`facts.jsonl`, 2,474 rows) with its headers and section.
- Pages that redirect to the home page are recorded as soft 404s, and identical pages as duplicates.

## Chunking and indexing
- Text passages of 1,200 to 2,000 characters, cut at section boundaries. Tables are cut at 1,400 characters and repeat their header row.
- **746 passages** are embedded with `Qwen/Qwen3-Embedding-8B` (hosted) and stored in LanceDB, with a keyword index next to it.
  `intfloat/multilingual-e5-base` is an offline fallback.
- Each index build is a new version folder, and a `CURRENT` pointer moves only when the build has finished.
  Rolling back means pointing `CURRENT` at the previous folder.

## Refresh
- Each page's content hash is stored. A refresh fetches pages again (using ETag and Last-Modified where the server
  supports them) and records each page as new, changed, unchanged, failed or removed.
- Every run is saved in `data/runs/<time>/` with a summary. The admin dashboard shows the last successful run and its
  failures, and can start a refresh in the background.
- Planned schedule once the crawler is allowed: rates and fee pages daily, everything else weekly.

## Stale and conflicting content
- **Legacy pages** (old fee schedules, archived pages) are marked and kept out of answers.
- **Old years:** a page whose title names a past year is flagged. 88 campaign pages from past years are still in the sitemap.
- **Conflicts:** the dashboard compares the same product and charge across documents. Today there are none to compare,
  because all account fees come from the single `/service-fee` page. It also lists 3 debit cards whose annual fee differs by
  account, which may well be intended.
- Every answer shows the date its source page was checked.
