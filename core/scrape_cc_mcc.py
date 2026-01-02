#!/usr/bin/env python3
"""
Scrape official CC and MCC ICD-10-CM code lists from CMS HTML pages.
"""

import re
import csv
import urllib.request
import urllib.parse
from pathlib import Path


BASE_URL = "https://www.cms.gov/icd10m/FY2026-fr-v43-fullcode-cms/fullcode_cms/"

# MCC page (Appendix H Part 1) - P0036.html links to P0405.html
MCC_START_PAGE = "P0405.html"

# CC page (Appendix G) - P0035.html links to P0404.html  
CC_START_PAGE = "P0404.html"


def normalize_code(code: str) -> str:
    """Normalize code: uppercase, remove dots."""
    return code.upper().replace(".", "").strip()


def extract_codes_from_page(html_content: str) -> set:
    """
    Extract ICD-10-CM codes from a CMS HTML page.
    
    Args:
        html_content: HTML content of the page
    
    Returns:
        Set of normalized ICD-10-CM codes
    """
    codes = set()
    
    # Find all <td class="code"> elements using regex
    # Pattern: <td nowrap class=code>CODE</td> or <td class="code">CODE</td>
    # Handle both quoted and unquoted class attributes
    code_pattern = r'<td[^>]*class=["\']?code["\']?[^>]*>([^<]+)</td>'
    matches = re.findall(code_pattern, html_content, re.IGNORECASE)
    
    for code_text in matches:
        code_text = code_text.strip()
        # Match ICD-10-CM code pattern: letter followed by 2-7 digits
        # May have dots that we'll remove
        match = re.match(r'^([A-Z]\d{2,7}(?:\.\d+)?)', code_text)
        if match:
            code = normalize_code(match.group(1))
            # Validate: ICD-10-CM codes are 3-7 characters after normalization
            if 3 <= len(code) <= 7:
                codes.add(code)
    
    return codes


def get_next_page_url(html_content: str, current_url: str) -> str:
    """
    Get the next page URL from navigation links.
    
    Args:
        html_content: HTML content of current page
        current_url: Current page URL
    
    Returns:
        Next page URL or None if no next page
    """
    # Find next page link (accesskey="n")
    # Pattern: <a accesskey="n" ... href="PAGE.html">
    next_pattern = r'<a[^>]*accesskey=["\']n["\'][^>]*href=["\']([^"\']+)["\']'
    match = re.search(next_pattern, html_content)
    
    if match:
        next_href = match.group(1)
        # Handle relative URLs
        if not next_href.startswith('http'):
            # Get base URL
            parsed = urllib.parse.urlparse(current_url)
            base_url = f"{parsed.scheme}://{parsed.netloc}{'/'.join(parsed.path.split('/')[:-1])}/"
            next_url = urllib.parse.urljoin(base_url, next_href)
        else:
            next_url = next_href
        return next_url
    
    return None


def scrape_all_pages(start_page: str) -> set:
    """
    Scrape all pages starting from start_page.
    
    Args:
        start_page: Starting page filename (e.g., "P0405.html")
    
    Returns:
        Set of all normalized ICD-10-CM codes
    """
    all_codes = set()
    current_url = urllib.parse.urljoin(BASE_URL, start_page)
    visited = set()
    
    print(f"Scraping starting from: {current_url}")
    
    while current_url and current_url not in visited:
        visited.add(current_url)
        print(f"  Fetching: {current_url}")
        
        try:
            req = urllib.request.Request(current_url)
            req.add_header('User-Agent', 'Mozilla/5.0')
            with urllib.request.urlopen(req, timeout=30) as response:
                html_content = response.read().decode('utf-8')
            
            # Extract codes from this page
            page_codes = extract_codes_from_page(html_content)
            if page_codes:
                all_codes.update(page_codes)
                print(f"    Found {len(page_codes)} codes on this page (total: {len(all_codes)})")
            else:
                # If no codes found, might be a navigation/index page - skip but continue
                print(f"    No codes found (might be index page)")
            
            # Get next page URL
            next_url = get_next_page_url(html_content, current_url)
            if next_url:
                # Check if next page is still in the same section
                # (don't follow links to other appendices)
                parsed_current = urllib.parse.urlparse(current_url)
                parsed_next = urllib.parse.urlparse(next_url)
                
                # Only follow if same base path and not going backwards
                if (parsed_current.path.startswith('/icd10m/FY2026-fr-v43-fullcode-cms/fullcode_cms/') and
                    parsed_next.path.startswith('/icd10m/FY2026-fr-v43-fullcode-cms/fullcode_cms/')):
                    # Don't loop infinitely - check if we've seen this URL pattern
                    if next_url not in visited:
                        current_url = next_url
                    else:
                        break
                else:
                    break
            else:
                break
                
        except Exception as e:
            print(f"  Error fetching {current_url}: {e}")
            break
    
    return all_codes


def write_csv(codes: set, output_path: str):
    """
    Write codes to CSV file.
    
    Args:
        codes: Set of normalized codes
        output_path: Output CSV file path
    """
    # Sort codes for consistent output
    sorted_codes = sorted(codes)
    
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['icd10_cm_code'])  # Header
        for code in sorted_codes:
            writer.writerow([code])


def main():
    """Main function."""
    print("=" * 80)
    print("SCRAPING CMS CC AND MCC LISTS")
    print("=" * 80)
    
    # Scrape MCC list
    print("\n" + "-" * 80)
    print("MCC LIST (Appendix H Part 1)")
    print("-" * 80)
    mcc_codes = scrape_all_pages(MCC_START_PAGE)
    
    # Scrape CC list
    print("\n" + "-" * 80)
    print("CC LIST (Appendix G)")
    print("-" * 80)
    cc_codes = scrape_all_pages(CC_START_PAGE)
    
    # Write CSV files
    output_dir = Path("normalized_tables")
    output_dir.mkdir(exist_ok=True)
    
    mcc_output = output_dir / "mcc_list.csv"
    cc_output = output_dir / "cc_list.csv"
    
    print("\n" + "=" * 80)
    print("WRITING CSV FILES")
    print("=" * 80)
    
    write_csv(mcc_codes, str(mcc_output))
    print(f"\nMCC list written to: {mcc_output}")
    print(f"  Total codes: {len(mcc_codes)}")
    
    write_csv(cc_codes, str(cc_output))
    print(f"\nCC list written to: {cc_output}")
    print(f"  Total codes: {len(cc_codes)}")
    
    # Validation
    print("\n" + "=" * 80)
    print("VALIDATION")
    print("=" * 80)
    
    overlap = mcc_codes & cc_codes
    if overlap:
        print(f"\n⚠️  WARNING: {len(overlap)} codes appear in both MCC and CC lists!")
        print(f"   Overlapping codes: {sorted(list(overlap))[:10]}...")
    else:
        print("\n✅ MCC and CC lists do NOT overlap")
    
    # Preview
    print("\n" + "=" * 80)
    print("PREVIEW - MCC LIST (first 10 rows)")
    print("=" * 80)
    print("icd10_cm_code")
    print("-" * 15)
    for code in sorted(mcc_codes)[:10]:
        print(code)
    
    print("\n" + "=" * 80)
    print("PREVIEW - CC LIST (first 10 rows)")
    print("=" * 80)
    print("icd10_cm_code")
    print("-" * 15)
    for code in sorted(cc_codes)[:10]:
        print(code)
    
    print("\n" + "=" * 80)
    print("COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    main()

