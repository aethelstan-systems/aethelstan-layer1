import requests
from bs4 import BeautifulSoup
import json
from urllib.parse import urljoin, urlparse

DOMAIN = "https://nealewelch.com"
PERSON_ID = DOMAIN + "/#person"
WEBSITE_ID = DOMAIN + "/#website"
WEBPAGE_ID = DOMAIN + "/#webpage"

def fetch_html(url):
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    return r.text

def extract_jsonld(soup):
    blocks = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string)
            blocks.append(data)
        except:
            continue
    return blocks

def extract_internal_links(soup, base):
    links = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        full = urljoin(base, href)
        parsed = urlparse(full)
        if parsed.netloc == urlparse(base).netloc:
            if full.endswith(".html") or full == base:
                links.add(full)
    return links

def extract_entities(block):
    entities = []
    if isinstance(block, dict):
        if "@graph" in block:
            for node in block["@graph"]:
                entities.append(node)
        else:
            entities.append(block)
    return entities

def analyze_page(url):
    html = fetch_html(url)
    soup = BeautifulSoup(html, "lxml")
    blocks = extract_jsonld(soup)

    entities = []
    for block in blocks:
        entities.extend(extract_entities(block))

    persons = [e for e in entities if e.get("@type") == "Person"]
    websites = [e for e in entities if e.get("@type") == "WebSite"]
    webpages = [e for e in entities if e.get("@type") == "WebPage"]

    result = {
        "url": url,
        "person_valid": False,
        "website_valid": False,
        "webpage_valid": False,
        "relationships_valid": False
    }

    if len(persons) == 1 and persons[0].get("@id") == PERSON_ID:
        result["person_valid"] = True

    if len(websites) == 1 and websites[0].get("@id") == WEBSITE_ID:
        result["website_valid"] = True

    if len(webpages) == 1 and webpages[0].get("@id") == WEBPAGE_ID:
        result["webpage_valid"] = True

    if result["person_valid"] and result["website_valid"] and result["webpage_valid"]:
        website = websites[0]
        webpage = webpages[0]

        publisher_ok = website.get("publisher", {}).get("@id") == PERSON_ID
        partof_ok = webpage.get("isPartOf", {}).get("@id") == WEBSITE_ID
        about_ok = webpage.get("about", {}).get("@id") == PERSON_ID

        if publisher_ok and partof_ok and about_ok:
            result["relationships_valid"] = True

    return result

def run_test():
    homepage = fetch_html(DOMAIN)
    soup = BeautifulSoup(homepage, "lxml")
    pages = extract_internal_links(soup, DOMAIN)
    pages.add(DOMAIN)

    print("\nRELATIONAL GRAPH INTEGRITY REPORT\n")

    for page in pages:
        r = analyze_page(page)
        print(r["url"])
        print("  Person valid:", r["person_valid"])
        print("  WebSite valid:", r["website_valid"])
        print("  WebPage valid:", r["webpage_valid"])
        print("  Relationships valid:", r["relationships_valid"])
        print("")

if __name__ == "__main__":
    run_test()