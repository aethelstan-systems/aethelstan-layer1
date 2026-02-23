import requests
import json
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urldefrag

ENGINE_VERSION = "3.1-live"
DOMAIN = "https://nealewelch.com"

# ---------------------------------------
# LIVE SITE LOADER
# ---------------------------------------

def load_live_site(max_pages=50):
    pages = {}
    visited = set()
    to_visit = [DOMAIN]

    domain_host = urlparse(DOMAIN).netloc.lower()

    while to_visit and len(visited) < max_pages:
        url = to_visit.pop(0)

        if url in visited:
            continue

        try:
            r = requests.get(url, timeout=10)
            r.raise_for_status()
        except:
            continue

        visited.add(url)
        pages[url] = {"html": r.text}

        soup = BeautifulSoup(r.text, "lxml")

        for a in soup.find_all("a", href=True):
            full = urljoin(url, a["href"])
            full, _ = urldefrag(full)
            parsed = urlparse(full)

            if parsed.netloc.lower() == domain_host:
                normalized = normalize_url(full)
                if normalized not in visited:
                    to_visit.append(normalized)

    return pages


# ---------------------------------------
# HELPERS
# ---------------------------------------

def normalize_url(u):
    u, _ = urldefrag(u)
    parsed = urlparse(u)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path

    if path in ["", "/"]:
        path = ""
    else:
        path = path.rstrip("/")

    return f"{scheme}://{netloc}{path}"


def extract_jsonld(soup):
    blocks = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            if tag.string:
                blocks.append(json.loads(tag.string))
        except:
            continue
    return blocks


def extract_entities(block):
    if isinstance(block, dict) and "@graph" in block:
        return block["@graph"]
    return [block]


# ---------------------------------------
# DIMENSION 1 — ENTITY EXPLICITNESS
# ---------------------------------------

def evaluate_entity_explicitness(site_pages):
    primary_entities = []
    entity_ids = []
    entity_names = set()

    for url, data in site_pages.items():
        soup = BeautifulSoup(data["html"], "lxml")

        for block in extract_jsonld(soup):
            for e in extract_entities(block):
                if e.get("@type") in ["Person", "Organization"]:
                    primary_entities.append(e)
                    if e.get("@id"):
                        entity_ids.append(e["@id"])
                    if e.get("name"):
                        entity_names.add(e["name"])

    checks = {
        "EE1_PRIMARY_ENTITY_PRESENT": len(primary_entities) >= 1,
        "EE2_STABLE_ENTITY_ID": len(set(entity_ids)) == 1 if entity_ids else False,
        "EE3_CONSISTENT_ENTITY_NAME": len(entity_names) == 1 if entity_names else False
    }

    score = round(sum(checks.values()) / len(checks) * 100, 2)
    return score, checks


# ---------------------------------------
# DIMENSION 2 — IDENTIFIER STABILITY
# ---------------------------------------

def evaluate_identifier_stability(site_pages):
    issues = {
        "canonical_missing": [],
        "canonical_wrong": [],
        "http_internal_links": []
    }

    domain_host = urlparse(DOMAIN).netloc.lower()

    for url, data in site_pages.items():
        soup = BeautifulSoup(data["html"], "lxml")

        canon = soup.find("link", rel="canonical")
        if not canon or not canon.get("href"):
            issues["canonical_missing"].append(url)
        else:
            expected = normalize_url(url)
            actual = normalize_url(urljoin(url, canon["href"]))
            if actual != expected:
                issues["canonical_wrong"].append((url, actual, expected))

        for a in soup.find_all("a", href=True):
            full = urljoin(url, a["href"])
            parsed = urlparse(full)

            if parsed.netloc.lower() == domain_host and parsed.scheme == "http":
                issues["http_internal_links"].append((url, a["href"]))

    checks = {
        "IS1_CANONICAL_PRESENT": len(issues["canonical_missing"]) == 0,
        "IS2_CANONICAL_CORRECT": len(issues["canonical_wrong"]) == 0,
        "IS3_NO_HTTP_INTERNAL_LINKS": len(issues["http_internal_links"]) == 0
    }

    score = round(sum(checks.values()) / len(checks) * 100, 2)
    return score, checks, issues


# ---------------------------------------
# DIMENSION 3 — HIERARCHICAL CLARITY
# ---------------------------------------

def evaluate_hierarchical_clarity(site_pages):
    h1_issues = []
    heading_skips = []

    for url, data in site_pages.items():
        soup = BeautifulSoup(data["html"], "lxml")

        if len(soup.find_all("h1")) != 1:
            h1_issues.append(url)

        headings = soup.find_all(["h1","h2","h3","h4","h5","h6"])
        prev = None
        for h in headings:
            level = int(h.name[1])
            if prev and level - prev > 1:
                heading_skips.append(url)
                break
            prev = level

    checks = {
        "HC1_SINGLE_H1": len(h1_issues) == 0,
        "HC2_NO_HEADING_SKIPS": len(heading_skips) == 0
    }

    score = round(sum(checks.values()) / len(checks) * 100, 2)
    return score, checks, {"H1_ISSUES": h1_issues, "HEADING_SKIPS": heading_skips}


# ---------------------------------------
# DIMENSION 4 — SURFACE COHERENCE
# ---------------------------------------

def evaluate_surface_coherence(site_pages):
    duplicate_titles = []
    missing_titles = []

    title_map = {}

    for url, data in site_pages.items():
        soup = BeautifulSoup(data["html"], "lxml")

        title = soup.title.string.strip() if soup.title and soup.title.string else None

        if not title:
            missing_titles.append(url)
        else:
            if title in title_map:
                duplicate_titles.append(url)
            else:
                title_map[title] = url

    checks = {
        "SC1_TITLE_PRESENT": len(missing_titles) == 0,
        "SC2_NO_DUPLICATE_TITLES": len(duplicate_titles) == 0
    }

    score = round(sum(checks.values()) / len(checks) * 100, 2)
    return score, checks, {
        "MISSING_TITLES": missing_titles,
        "DUPLICATE_TITLES": duplicate_titles
    }


# ---------------------------------------
# RUNNER
# ---------------------------------------

def run():
    print(f"\nSTRUCTURAL AMBIGUITY AUDIT v{ENGINE_VERSION}\n")

    site_pages = load_live_site()
    print("Pages Loaded:", len(site_pages))
    print("")

    for name, evaluator in [
        ("ENTITY EXPLICITNESS", evaluate_entity_explicitness),
        ("IDENTIFIER STABILITY", evaluate_identifier_stability),
        ("HIERARCHICAL CLARITY", evaluate_hierarchical_clarity),
        ("SURFACE COHERENCE", evaluate_surface_coherence)
    ]:

        result = evaluator(site_pages)

        if len(result) == 2:
            score, checks = result
            issues = {}
        else:
            score, checks, issues = result

        print(f"{name}: {score}%")
        for k, v in checks.items():
            print(" -", k, ":", v)

        if issues:
            for issue_key, issue_list in issues.items():
                if issue_list:
                    print(f"\n  {issue_key}:")
                    for item in issue_list:
                        print("   ", item)

        print("")


    print("Audit Complete.\n")


if __name__ == "__main__":
    run()