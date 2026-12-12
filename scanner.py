#!/usr/bin/env python3
"""
AgentReady — Zero-Dependency AI Agent Readiness Scanner & llms.txt Generator
Checks any website for /llms.txt, /llms-full.txt, AI crawler rules in /robots.txt,
Schema.org JSON-LD structured data, and OpenGraph/meta completeness.
"""

import concurrent.futures
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser


AI_BOTS = ["GPTBot", "ClaudeBot", "PerplexityBot", "OAI-SearchBot", "Google-Extended"]
USER_AGENT = "AgentReadyScanner/1.0 (+https://rohit0mg.github.io/agentready/)"


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_title = False
        self.in_ld_json = False
        self.title = ""
        self.meta = {}
        self.ld_json_blocks = []
        self.current_ld = []
        self.links = []
        self.current_href = None
        self.current_link_text = []

    def handle_starttag(self, tag, attrs):
        attr_dict = {k.lower(): v for k, v in attrs if k}
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            name = (attr_dict.get("name") or attr_dict.get("property") or "").lower()
            content = attr_dict.get("content", "").strip()
            if name and content:
                self.meta[name] = content
        elif tag == "script" and attr_dict.get("type", "").lower() == "application/ld+json":
            self.in_ld_json = True
            self.current_ld = []
        elif tag == "a" and "href" in attr_dict:
            self.current_href = attr_dict["href"]
            self.current_link_text = []

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag == "script" and self.in_ld_json:
            self.in_ld_json = False
            raw = "".join(self.current_ld).strip()
            if raw:
                try:
                    self.ld_json_blocks.append(json.loads(raw))
                except Exception:
                    pass
        elif tag == "a" and self.current_href is not None:
            text = " ".join("".join(self.current_link_text).split())
            if text and len(text) <= 60:
                self.links.append((text, self.current_href))
            self.current_href = None

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_ld_json:
            self.current_ld.append(data)
        if self.current_href is not None:
            self.current_link_text.append(data)


def fetch_url(url, timeout=6):
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read(250_000)
            content_type = resp.headers.get("Content-Type", "")
            text = raw.decode("utf-8", errors="replace")
            return resp.status, text, content_type, resp.geturl()
    except urllib.error.HTTPError as e:
        return e.code, "", e.headers.get("Content-Type", "") if e.headers else "", url
    except Exception as e:
        return 0, str(e), "", url


def parse_robots(robots_text):
    rules = {bot: "unspecified" for bot in AI_BOTS}
    if not robots_text:
        return rules
    current_agents = []
    for line in robots_text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = [p.strip() for p in line.split(":", 1)]
        kl = key.lower()
        if kl == "user-agent":
            current_agents = [val]
        elif kl in ("disallow", "allow"):
            for bot in AI_BOTS:
                if any(a.lower() == bot.lower() for a in current_agents):
                    if kl == "disallow" and val == "/":
                        rules[bot] = "blocked"
                    elif kl == "allow" and val == "/":
                        rules[bot] = "allowed"
    return rules


def extract_ld_types(blocks):
    types = []
    for b in blocks:
        if isinstance(b, dict):
            if "@type" in b:
                t = b["@type"]
                types.extend(t if isinstance(t, list) else [str(t)])
            if "@graph" in b and isinstance(b["@graph"], list):
                for item in b["@graph"]:
                    if isinstance(item, dict) and "@type" in item:
                        t = item["@type"]
                        types.extend(t if isinstance(t, list) else [str(t)])
        elif isinstance(b, list):
            for item in b:
                if isinstance(item, dict) and "@type" in item:
                    t = item["@type"]
                    types.extend(t if isinstance(t, list) else [str(t)])
    return sorted(set(types))


def generate_llms_txt(base_url, title, description, links):
    clean_title = " ".join(title.split()) or urllib.parse.urlparse(base_url).netloc
    clean_desc = " ".join(description.split()) or f"Official website for {clean_title}."
    seen = set()
    useful_links = []
    keywords = ("pricing", "docs", "doc", "api", "feature", "about", "contact", "faq", "blog", "product", "demo")
    for text, href in links:
        full = urllib.parse.urljoin(base_url, href)
        parsed = urllib.parse.urlparse(full)
        if parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc != urllib.parse.urlparse(base_url).netloc:
            continue
        if full in seen or full.rstrip("/") == base_url.rstrip("/"):
            continue
        if any(k in full.lower() or k in text.lower() for k in keywords) or len(useful_links) < 6:
            seen.add(full)
            useful_links.append((text, full))
        if len(useful_links) >= 8:
            break

    lines = [
        f"# {clean_title}",
        "",
        f"> {clean_desc}",
        "",
        "## Key Pages",
    ]
    if useful_links:
        for text, full in useful_links:
            lines.append(f"- [{text}]({full})")
    else:
        lines.append(f"- [Homepage]({base_url})")
    lines.append("")
    return "\n".join(lines)


def scan_site(raw_url):
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url
    parsed = urllib.parse.urlparse(raw_url)
    base_url = f"{parsed.scheme}://{parsed.netloc}"

    home_status, home_html, _, final_url = fetch_url(base_url + "/", timeout=6)
    if home_status == 0:
        return {"url": base_url, "error": home_html, "score": 0}

    final_parsed = urllib.parse.urlparse(final_url)
    base_url = f"{final_parsed.scheme}://{final_parsed.netloc}"

    parser = PageParser()
    try:
        parser.feed(home_html)
    except Exception:
        pass

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        f_llms = ex.submit(fetch_url, base_url + "/llms.txt", 5)
        f_full = ex.submit(fetch_url, base_url + "/llms-full.txt", 5)
        f_rob = ex.submit(fetch_url, base_url + "/robots.txt", 5)
        llms_status, llms_text, llms_ct, _ = f_llms.result()
        llms_full_status, llms_full_text, llms_full_ct, _ = f_full.result()
        robots_status, robots_text, _, _ = f_rob.result()

    llms_valid = (
        llms_status == 200
        and len(llms_text.strip()) > 20
        and "<html" not in llms_text.lower()[:300]
        and "text/html" not in llms_ct.lower()
    )

    llms_full_valid = (
        llms_full_status == 200
        and len(llms_full_text.strip()) > 20
        and "<html" not in llms_full_text.lower()[:300]
        and "text/html" not in llms_full_ct.lower()
    )

    robots_rules = parse_robots(robots_text if robots_status == 200 else "")
    ld_types = extract_ld_types(parser.ld_json_blocks)
    title = " ".join(parser.title.split())
    desc = parser.meta.get("description") or parser.meta.get("og:description") or ""
    has_og = bool(parser.meta.get("og:title") and parser.meta.get("og:description"))

    score = 0
    if llms_valid:
        score += 35
    if llms_full_valid:
        score += 15
    if ld_types:
        score += 25
    if title and desc:
        score += 10
    if has_og:
        score += 5
    blocked_bots = [b for b, st in robots_rules.items() if st == "blocked"]
    if not blocked_bots:
        score += 10

    draft_llms = "" if llms_valid else generate_llms_txt(base_url, title, desc, parser.links)

    return {
        "url": base_url,
        "home_status": home_status,
        "title": title[:120],
        "description": desc[:220],
        "llms_txt": {"status": llms_status, "valid": llms_valid},
        "llms_full_txt": {"status": llms_full_status, "valid": llms_full_valid},
        "robots_txt_status": robots_status,
        "ai_bots": robots_rules,
        "blocked_ai_bots": blocked_bots,
        "json_ld_types": ld_types,
        "has_og": has_og,
        "score": score,
        "draft_llms_txt": draft_llms,
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 scanner.py <url1> [url2 ...]")
        sys.exit(1)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(scan_site, sys.argv[1:]))
    print(json.dumps(results, indent=2, ensure_ascii=False))
