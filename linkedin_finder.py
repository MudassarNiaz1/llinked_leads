"""
LinkedIn Company URL Scraper
-----------------------------
Reads a CSV of company websites, scrapes each site's HTML
(homepage + common sub-pages) to find their LinkedIn company page URL,
and writes results to a new CSV.

Usage:
    python linkedin_finder.py input.csv [output.csv]

CSV Requirements:
    Must contain a column named one of: website, url, domain, site, link
    All other columns are preserved in the output.

Output:
    A copy of the input CSV with an extra column "LinkedIn URL".
    Sites where no LinkedIn URL was found get "Not Found".
"""

import csv
import random
import re
import sys
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# ── Rotating User-Agents (mimics real browser variety) ──────────────────────
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

# ── LinkedIn URL pattern ─────────────────────────────────────────────────────
LINKEDIN_PATTERN = re.compile(
    r'https?://(www\.)?linkedin\.com/company/[A-Za-z0-9\-_%]+/?',
    re.IGNORECASE,
)


# ────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────

def get_headers() -> dict:
    """Return browser-like request headers with a random User-Agent."""
    return {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Cache-Control": "max-age=0",
        "DNT": "1",
    }


def normalize_url(url: str) -> str:
    """Ensure the URL has an https:// scheme."""
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def extract_linkedin_from_html(html: str, base_url: str) -> str | None:
    """
    Parse HTML and return the first LinkedIn company URL found.
    Checks (in order):
      1. <a href> tags
      2. Any element's data-* or other string attributes
      3. Raw HTML text (catches JS-rendered or inline JSON references)
    """
    soup = BeautifulSoup(html, "html.parser")

    # 1. Anchor tags
    for tag in soup.find_all("a", href=True):
        href = tag["href"].strip()
        full = urljoin(base_url, href)
        match = LINKEDIN_PATTERN.match(full)
        if match:
            return match.group(0).rstrip("/")

    # 2. All other string attributes (data-href, data-url, etc.)
    for tag in soup.find_all(True):
        for val in tag.attrs.values():
            if isinstance(val, str):
                match = LINKEDIN_PATTERN.search(val)
                if match:
                    return match.group(0).rstrip("/")

    # 3. Raw HTML fallback (catches inline JSON / script blocks)
    match = LINKEDIN_PATTERN.search(html)
    if match:
        return match.group(0).rstrip("/")

    return None


def fetch_page(url: str, timeout: int = 15, retries: int = 2) -> str | None:
    """
    Fetch a URL and return its HTML text.
    Uses a session so cookies set on the homepage carry over to sub-pages.
    Returns None on failure (blocked, timeout, network error).
    """
    for attempt in range(retries + 1):
        try:
            session = requests.Session()

            # Warm up the session with a homepage hit (gets cookies, looks human)
            origin = "{uri.scheme}://{uri.netloc}".format(uri=urlparse(url))
            if url != origin:
                try:
                    session.get(origin, headers=get_headers(), timeout=10, allow_redirects=True)
                    time.sleep(random.uniform(0.5, 1.5))
                except Exception:
                    pass

            resp = session.get(url, headers=get_headers(), timeout=timeout, allow_redirects=True)

            if resp.status_code == 200:
                return resp.text
            elif resp.status_code == 403:
                print(f"      [403 Blocked] {url}  ← site uses bot-protection (Cloudflare/etc)")
                return None
            elif resp.status_code == 404:
                return None  # page just doesn't exist, move on silently
            else:
                print(f"      [HTTP {resp.status_code}] {url}")
                if attempt < retries:
                    time.sleep(2 ** attempt)

        except requests.exceptions.Timeout:
            print(f"      [Timeout] {url}")
            if attempt < retries:
                time.sleep(2)
        except Exception as e:
            print(f"      [Error] {url}: {e}")
            if attempt < retries:
                time.sleep(2)

    return None


# ────────────────────────────────────────────────────────────────────────────
# Core logic
# ────────────────────────────────────────────────────────────────────────────

def find_linkedin_for_site(website: str) -> str:
    """
    Try the homepage and several common sub-pages of a company website
    to find a LinkedIn company URL.
    Returns the URL string, or "Not Found".
    """
    base = normalize_url(website)
    origin = "{uri.scheme}://{uri.netloc}".format(uri=urlparse(base))

    pages_to_try = [
        base,
        urljoin(origin, "/contact"),
        urljoin(origin, "/contact-us"),
        urljoin(origin, "/about"),
        urljoin(origin, "/about-us"),
        urljoin(origin, "/company"),
        urljoin(origin, "/team"),
        urljoin(origin, "/social"),
    ]

    for page_url in pages_to_try:
        print(f"    → {page_url}")
        html = fetch_page(page_url)
        if html:
            linkedin = extract_linkedin_from_html(html, page_url)
            if linkedin:
                print(f"    ✓ Found: {linkedin}")
                return linkedin
        time.sleep(random.uniform(1.5, 3.5))   # polite crawl delay

    print(f"    ✗ LinkedIn URL not found on any page")
    return "Not Found"


# ────────────────────────────────────────────────────────────────────────────
# CSV processing
# ────────────────────────────────────────────────────────────────────────────

def process_csv(input_path: str, output_path: str) -> None:
    """Read websites from a CSV, find LinkedIn URLs, write enriched CSV."""

    with open(input_path, newline="", encoding="utf-8") as f:
        # Auto-detect delimiter (tab or comma)
        sample = f.read(2048)
        f.seek(0)
        delimiter = "\t" if "\t" in sample else ","
        reader = csv.DictReader(f, delimiter=delimiter)
        fieldnames = reader.fieldnames or []
        print(f"  Delimiter: {'TAB' if delimiter == chr(9) else 'COMMA'}")

        # Auto-detect the website column (case-insensitive)
        website_col = next(
            (c for c in fieldnames if c.strip().lower() in ("website", "url", "domain", "site", "link")),
            fieldnames[0] if fieldnames else None,
        )
        if not website_col:
            print("ERROR: Could not detect a website/URL column.")
            print(f"  Found columns: {fieldnames}")
            print("  Rename your website column to one of: website, url, domain, site, link")
            sys.exit(1)

        rows = list(reader)

    total = len(rows)
    print(f"\n{'═'*60}")
    print(f"  LinkedIn Scraper  |  {total} companies  |  column: '{website_col}'")
    print(f"{'═'*60}\n")

    results = []
    for i, row in enumerate(rows, 1):
        website = row.get(website_col, "").strip()
        if not website:
            results.append({**row, "LinkedIn URL": "Skipped (no URL)"})
            continue

        # Show company name — matches your exact column names
        label = (
            row.get("Business Name") or row.get("business name") or
            row.get("company") or row.get("Company") or
            row.get("name") or row.get("Name") or website
        )
        print(f"[{i}/{total}]  {label}")

        linkedin_url = find_linkedin_for_site(website)
        results.append({**row, "LinkedIn URL": linkedin_url})
        print()

    # Write output CSV
    out_fields = list(rows[0].keys()) + ["LinkedIn URL"]
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=out_fields, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(results)

    found = sum(1 for r in results if r["LinkedIn URL"] not in ("Not Found", "Skipped (no URL)"))

    print(f"{'═'*60}")
    print(f"  ✓ {found} / {total} LinkedIn URLs found")
    print(f"  Output saved → {output_path}")
    print(f"{'═'*60}\n")


# ────────────────────────────────────────────────────────────────────────────
# Entry point
# ────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)

    input_csv = sys.argv[1]
    output_csv = sys.argv[2] if len(sys.argv) > 2 else "linkedin_results.csv"
    process_csv(input_csv, output_csv)
