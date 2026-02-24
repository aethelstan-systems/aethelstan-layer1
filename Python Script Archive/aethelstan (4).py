import requests
import json
import sys
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urldefrag

ENGINE_VERSION = "4.0"

WEIGHTS = {
    "ENTITY EXPLICITNESS": 0.25,
    "IDENTIFIER STABILITY": 0.15,
    "STRUCTURAL GRAPH INTEGRITY": 0.15,
    "HIERARCHICAL CLARITY": 0.10,
    "SURFACE COHERENCE": 0.10,
    "ENTITY RESOLUTION INTENSITY": 0.25,
}
if len(sys.argv) > 1:
    DOMAIN = sys.argv[1]
else:
    DOMAIN = input("Enter URL to analyse: ").strip()

    if not DOMAIN:
        print("No URL provided. Exiting.")
        sys.exit()

    if not DOMAIN.startswith(("http://", "https://")):
        DOMAIN = "https://" + DOMAIN

# ---------------------------------------
# LIVE SITE LOADER
# ---------------------------------------

def load_live_site(max_pages=50):
    pages = {}
    crawl_graph = {}
    visited = set()
    to_visit = [(DOMAIN, 0)]

    domain_host = urlparse(DOMAIN).netloc.lower()

    while to_visit and len(visited) < max_pages:
        url, depth = to_visit.pop(0)

        if url in visited:
            continue

        normalized_url = normalize_url(url)

        print(f"Crawling ({len(visited)+1}/{max_pages}): {normalized_url}")

        try:
            r = requests.get(url, timeout=10)
            r.raise_for_status()
        except:
            continue

        visited.add(normalized_url)

        pages[normalized_url] = {
            "html": r.text,
            "depth": depth
        }

        soup = BeautifulSoup(r.text, "lxml")
        internal_links = []

        for a in soup.find_all("a", href=True):
            full = urljoin(url, a["href"])
            full, _ = urldefrag(full)

            parsed = urlparse(full)
            if parsed.netloc.lower() == domain_host:
                normalized = normalize_url(full)
                internal_links.append(normalized)

                if normalized not in visited:
                    to_visit.append((normalized, depth + 1))

        crawl_graph[normalized_url] = internal_links

    return pages, crawl_graph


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
# DIMENSION 5 — STRUCTURAL GRAPH INTEGRITY
# ---------------------------------------

def evaluate_structural_graph(site_pages, crawl_graph):
    orphan_pages = []
    deep_pages = []
    zero_outbound = []

    # Build reverse link map
    inbound_map = {url: 0 for url in site_pages.keys()}

    for source, targets in crawl_graph.items():
        for target in targets:
            if target in inbound_map:
                inbound_map[target] += 1

    for url, data in site_pages.items():

        # SG1 — Orphan detection (exclude homepage)
        if url != normalize_url(DOMAIN) and inbound_map.get(url, 0) == 0:
            orphan_pages.append(url)

        # SG2 — Depth threshold
        depth = data.get("depth", 0)
        if depth > 3:
            deep_pages.append((url, depth))

        # SG3 — Zero outbound links
        if len(crawl_graph.get(url, [])) == 0:
            zero_outbound.append(url)

    checks = {
        "SG1_NO_ORPHAN_PAGES": len(orphan_pages) == 0,
        "SG2_DEPTH_WITHIN_LIMIT": len(deep_pages) == 0,
        "SG3_NO_ISOLATED_PAGES": len(zero_outbound) == 0
    }

    score = round(sum(checks.values()) / len(checks) * 100, 2)

    issues = {
        "ORPHAN_PAGES": orphan_pages,
        "DEPTH_EXCEEDED": deep_pages,
        "ZERO_OUTBOUND_LINKS": zero_outbound
    }

    return score, checks, issues


# ---------------------------------------
# RUNNER
# ---------------------------------------

# ---------------------------------------
# STRUCTURAL CHECK — ORPHAN PAGES
# ---------------------------------------

def evaluate_orphan_pages(site_pages, crawl_graph):
    inbound_map = {url: 0 for url in site_pages.keys()}

    for source, targets in crawl_graph.items():
        for target in targets:
            if target in inbound_map:
                inbound_map[target] += 1

    orphan_pages = []

    homepage = normalize_url(DOMAIN)

    for url in site_pages.keys():
        if url != homepage and inbound_map.get(url, 0) == 0:
            orphan_pages.append(url)

    check = {
        "SG1_NO_ORPHAN_PAGES": len(orphan_pages) == 0
    }

    score = 100.0 if check["SG1_NO_ORPHAN_PAGES"] else 0.0

    return score, check, orphan_pages

def evaluate_resolution_intensity(site_pages):
    entity_name = None
    reinforcement_pages = []
    weak_pages = []

    # Detect primary entity name from JSON-LD
    for url, data in site_pages.items():
        soup = BeautifulSoup(data["html"], "lxml")
        for block in extract_jsonld(soup):
            for e in extract_entities(block):
                if e.get("@type") in ["Person", "Organization"] and e.get("name"):
                    entity_name = e["name"]
                    break
            if entity_name:
                break
        if entity_name:
            break

    if not entity_name:
        return 0.0, {"RI1_ENTITY_DISCOVERED": False}, {}

    for url, data in site_pages.items():
        soup = BeautifulSoup(data["html"], "lxml")
        text = soup.get_text(separator=" ").lower()
        first_chunk = " ".join(text.split()[:250])

        if entity_name.lower() in first_chunk:
            reinforcement_pages.append(url)
        else:
            weak_pages.append(url)

    coverage_ratio = len(reinforcement_pages) / len(site_pages)
    coverage_ratio_percent = round(coverage_ratio * 100, 2)

    # Continuous scoring
    entity_score = 50.0  # entity discovered = 50%
    reinforcement_score = coverage_ratio_percent * 0.5  # other 50% proportional

    score = round(entity_score + reinforcement_score, 2)

    checks = {
    "RI1_ENTITY_DISCOVERED": True,
    "RI2_REINFORCEMENT_COVERAGE_PERCENT": coverage_ratio_percent
}

    issues = {
    "WEAK_ENTITY_REINFORCEMENT": weak_pages
}

    return score, checks, issues

def run():
    print(f"\nAETHELSTAN — STRUCTURAL RESOLUTION DIAGNOSTIC v{ENGINE_VERSION}\n")

    site_pages, crawl_graph = load_live_site()

    if len(site_pages) == 0:
        print("Crawl blocked or insufficient access. Structural analysis incomplete.")
        return

    print(f"Pages Loaded: {len(site_pages)}")

    results = {}

    for name, evaluator in [
        ("ENTITY EXPLICITNESS", evaluate_entity_explicitness),
        ("IDENTIFIER STABILITY", evaluate_identifier_stability),
        ("STRUCTURAL GRAPH INTEGRITY", lambda pages: evaluate_structural_graph(pages, crawl_graph)),
        ("HIERARCHICAL CLARITY", evaluate_hierarchical_clarity),
        ("SURFACE COHERENCE", evaluate_surface_coherence),
        ("ENTITY RESOLUTION INTENSITY", evaluate_resolution_intensity),
    ]:
        result = evaluator(site_pages)

        if len(result) == 2:
            score, checks = result
            issues = {}
        else:
            score, checks, issues = result

        results[name] = {
            "score": score,
            "checks": checks,
            "issues": issues
        }

    composite = 0.0
    for dimension, data in results.items():
        weight = WEIGHTS[dimension]
        composite += data["score"] * weight

    composite = round(composite, 1)

    if composite >= 75:
        band = "Strong"
    elif composite >= 50:
        band = "Moderate"
    else:
        band = "Weak"

    print(f"\nSTRUCTURAL RESOLUTION SCORE: {composite}% — {band}\n")
    print("Dimensional Breakdown:\n")

    for dimension in [
        "ENTITY EXPLICITNESS",
        "IDENTIFIER STABILITY",
        "STRUCTURAL GRAPH INTEGRITY",
        "HIERARCHICAL CLARITY",
        "SURFACE COHERENCE",
        "ENTITY RESOLUTION INTENSITY",
    ]:
        score = results[dimension]["score"]
        weight = WEIGHTS[dimension]
        contribution = round(score * weight, 1)
        print(f"{dimension.title()}: {score}% (×{weight:.2f} → {contribution})")

    print("\nDetailed Findings:\n")

    issues_found = False

    for dimension in [
        "ENTITY EXPLICITNESS",
        "IDENTIFIER STABILITY",
        "STRUCTURAL GRAPH INTEGRITY",
        "HIERARCHICAL CLARITY",
        "SURFACE COHERENCE",
        "ENTITY RESOLUTION INTENSITY",
    ]:
        data = results[dimension]

        if data["score"] < 100.0:
            issues_found = True
            print(f"{dimension.title()}:")

            for check, value in data["checks"].items():
                print(f"  - {check}: {value}")

            if data["issues"]:
                for issue_type, issue_list in data["issues"].items():
                    if issue_list:
                        print(f"    {issue_type}:")
                        for item in issue_list[:5]:
                            print(f"      - {item}")

            print("")

    if not issues_found:
        print("No structural anomalies detected.\n")

    print("\nAudit Complete.\n")


if __name__ == "__main__":
    run()
