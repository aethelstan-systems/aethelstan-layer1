import requests
from bs4 import BeautifulSoup
import json
from urllib.parse import urljoin, urlparse
import os
from datetime import datetime, timezone

ENGINE_VERSION = "1.2"

DOMAIN = "https://nealewelch.com"
PERSON_ID = DOMAIN + "/#person"
WEBSITE_ID = DOMAIN + "/#website"
WEBPAGE_ID = DOMAIN + "/#webpage"

SNAPSHOT_DIR = "identity_snapshots"

if not os.path.exists(SNAPSHOT_DIR):
    os.makedirs(SNAPSHOT_DIR)

RULES = [
    ("PERSON_SINGLETON", 20),
    ("PERSON_ID_MATCH", 20),
    ("WEBSITE_SINGLETON", 15),
    ("WEBPAGE_SINGLETON", 15),
    ("WEBSITE_PUBLISHER_LINK", 10),
    ("WEBPAGE_ISPARTOF_LINK", 10),
    ("WEBPAGE_ABOUT_LINK", 10)
]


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


def extract_entities(block):
    if isinstance(block, dict) and "@graph" in block:
        return block["@graph"]
    return [block]


def get_pages():
    homepage = fetch_html(DOMAIN)
    soup = BeautifulSoup(homepage, "lxml")

    pages = set()
    for a in soup.find_all("a", href=True):
        full = urljoin(DOMAIN, a["href"])
        parsed = urlparse(full)
        if parsed.netloc == urlparse(DOMAIN).netloc:
            if full.endswith(".html") or full == DOMAIN:
                pages.add(full)

    pages.add(DOMAIN)
    return pages


def evaluate_page(url):
    html = fetch_html(url)
    soup = BeautifulSoup(html, "lxml")
    blocks = extract_jsonld(soup)

    entities = []
    for block in blocks:
        entities.extend(extract_entities(block))

    persons = [e for e in entities if e.get("@type") == "Person"]
    websites = [e for e in entities if e.get("@type") == "WebSite"]
    webpages = [e for e in entities if e.get("@type") == "WebPage"]

    checks = {}

    checks["PERSON_SINGLETON"] = len(persons) == 1
    checks["PERSON_ID_MATCH"] = (
        len(persons) == 1 and persons[0].get("@id") == PERSON_ID
    )
    checks["WEBSITE_SINGLETON"] = len(websites) == 1
    checks["WEBPAGE_SINGLETON"] = len(webpages) == 1

    if len(websites) == 1:
        checks["WEBSITE_PUBLISHER_LINK"] = (
            websites[0].get("publisher", {}).get("@id") == PERSON_ID
        )
    else:
        checks["WEBSITE_PUBLISHER_LINK"] = False

    if len(webpages) == 1:
        checks["WEBPAGE_ISPARTOF_LINK"] = (
            webpages[0].get("isPartOf", {}).get("@id") == WEBSITE_ID
        )
        checks["WEBPAGE_ABOUT_LINK"] = (
            webpages[0].get("about", {}).get("@id") == PERSON_ID
        )
    else:
        checks["WEBPAGE_ISPARTOF_LINK"] = False
        checks["WEBPAGE_ABOUT_LINK"] = False

    score = 0
    for rule, weight in RULES:
        if checks.get(rule):
            score += weight

    return checks, score


def load_previous_snapshot():
    files = sorted(os.listdir(SNAPSHOT_DIR))
    if len(files) < 1:
        return None

    latest_file = os.path.join(SNAPSHOT_DIR, files[-1])
    with open(latest_file, "r", encoding="utf-8") as f:
        return json.load(f)


def run_engine():
    pages = get_pages()
    total_score = 0
    results_store = {}

    print(f"\nIDENTITY ENGINE v{ENGINE_VERSION}\n")

    for page in pages:
        checks, score = evaluate_page(page)
        total_score += score

        results_store[page] = {
            "score": score,
            "checks": checks
        }

        print(page)
        print(f"  Integrity Score: {score}/100")

        for rule, weight in RULES:
            print(f"   - {rule}: {checks[rule]}")
        print("")

    site_average = round(total_score / len(pages), 2)
    print(f"\nSITE AVERAGE INTEGRITY: {site_average}/100\n")

    previous_snapshot = load_previous_snapshot()

    snapshot = {
        "engine_version": ENGINE_VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "site_average": site_average,
        "pages": results_store
    }

    timestamp_str = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    snapshot_path = os.path.join(SNAPSHOT_DIR, f"{timestamp_str}.json")

    with open(snapshot_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2)

    print(f"Snapshot saved: {snapshot_path}")

    # Drift detection
    if previous_snapshot:
        print("\nDRIFT REPORT\n")

        if previous_snapshot["site_average"] != site_average:
            print(f"Site average changed: {previous_snapshot['site_average']} → {site_average}")
        else:
            print("Site average unchanged.")

        for page in results_store:
            if page in previous_snapshot["pages"]:
                old_score = previous_snapshot["pages"][page]["score"]
                new_score = results_store[page]["score"]

                if old_score != new_score:
                    print(f"Score changed on {page}: {old_score} → {new_score}")

                old_checks = previous_snapshot["pages"][page]["checks"]
                new_checks = results_store[page]["checks"]

                for rule in new_checks:
                    if old_checks.get(rule) != new_checks.get(rule):
                        print(f"Rule drift on {page}: {rule} changed from {old_checks.get(rule)} to {new_checks.get(rule)}")
            else:
                print(f"New page detected: {page}")

        print("")


if __name__ == "__main__":
    run_engine()