import argparse
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urljoin, urlparse
import urllib.request

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}

SOURCE_CHOICES = ["cofacts", "gov_anti_fraud_pages", "ptt_public_posts"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect public anti-fraud/scam related text cases into data/raw_pool.jsonl."
    )
    parser.add_argument("--source", required=True, choices=SOURCE_CHOICES)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--output", default="data/raw_pool.jsonl")
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--ptt_boards", default="Lifeismoney,Stock,job")
    return parser.parse_args()


def fetch_text(url: str, timeout: int, extra_headers: dict[str, str] | None = None) -> str:
    headers = dict(HEADERS)
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        content_type = resp.headers.get("Content-Type", "").lower()
        raw = resp.read()

    charset = "utf-8"
    if "charset=" in content_type:
        charset = content_type.split("charset=")[-1].split(";")[0].strip()
    return raw.decode(charset, errors="ignore")


def strip_html(raw_html: str) -> str:
    text = re.sub(r"<script[\\s\\S]*?</script>", " ", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"<style[\\s\\S]*?</style>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def normalize_text(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def domain_only(url: str) -> str:
    parsed = urlparse(url)
    domain = parsed.netloc.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]
    return domain


def light_redact_text(text: str) -> str:
    text = re.sub(r"[A-Z][12]\\d{8}", "[TW_ID]", text, flags=re.IGNORECASE)
    text = re.sub(r"\\b\\d{17}[0-9Xx]\\b", "[CN_ID]", text)
    text = re.sub(r"\\b09\\d{2}[-\\s]?\\d{3}[-\\s]?\\d{3}\\b", "[PHONE]", text)
    text = re.sub(r"\\b(?:\\+?\\d{1,3}[-\\s]?)?(?:\\d{2,4}[-\\s]?\\d{6,8})\\b", "[PHONE_OR_ACCOUNT]", text)
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}", "[EMAIL]", text)

    def _url_mask(match: re.Match[str]) -> str:
        host = domain_only(match.group(0))
        return f"[LINK:{host}]" if host else "[LINK]"

    text = re.sub(r"https?://[^\\s]+", _url_mask, text)
    text = re.sub(
        r"\\b(line|telegram|tg|wechat|whatsapp)\\s*[:：]?\\s*[@A-Za-z0-9._-]{3,}\\b",
        "[CONTACT_ID]",
        text,
        flags=re.IGNORECASE,
    )
    return normalize_text(text)


def read_existing_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def merge_rows(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = list(existing)
    seen = {
        (
            str(row.get("source", "")),
            str(row.get("url", "")),
            str(row.get("text", "")),
        )
        for row in existing
    }
    for row in incoming:
        key = (str(row["source"]), str(row["url"]), str(row["text"]))
        if key in seen:
            continue
        seen.add(key)
        merged.append(row)
    return merged


def collect_cofacts(limit: int, timeout: int) -> list[dict[str, Any]]:
    endpoint = "https://api.cofacts.tw/graphql"
    query = """
    query($first:Int){
      ListArticles(first:$first){
        edges{
          node{
            id
            text
            createdAt
            hyperlinks{
              normalizedUrl
              url
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"first": limit}}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="ignore")

    data = json.loads(body)
    edges = data.get("data", {}).get("ListArticles", {}).get("edges", [])
    now = datetime.now(timezone.utc).isoformat()

    rows: list[dict[str, Any]] = []
    for edge in edges:
        node = edge.get("node", {})
        raw_text = str(node.get("text") or "").strip()
        if not raw_text:
            continue

        links = node.get("hyperlinks") or []
        first_link = ""
        for item in links:
            candidate = item.get("normalizedUrl") or item.get("url")
            if candidate:
                first_link = str(candidate)
                break

        fallback_url = f"https://cofacts.tw/article/{node.get('id', '')}"
        cleaned_text = light_redact_text(raw_text)
        if len(cleaned_text) < 20:
            continue

        rows.append(
            {
                "source": "cofacts",
                "url": first_link or fallback_url,
                "fetched_at": str(node.get("createdAt") or now),
                "text": cleaned_text,
            }
        )

    return rows[:limit]


def extract_links(base_url: str, html_text: str, pattern: str) -> list[str]:
    links = re.findall(pattern, html_text, flags=re.IGNORECASE)
    deduped: list[str] = []
    seen: set[str] = set()
    for link in links:
        full = urljoin(base_url, link)
        if full in seen:
            continue
        seen.add(full)
        deduped.append(full)
    return deduped


def collect_gov_anti_fraud_pages(limit: int, timeout: int) -> list[dict[str, Any]]:
    seed_pages = [
        "https://consumer.ftc.gov/consumer-alerts",
        "https://www.usa.gov/scams-and-fraud",
        "https://www.usa.gov/identity-theft",
    ]
    candidate_urls: list[str] = list(seed_pages)

    try:
        listing_html = fetch_text("https://consumer.ftc.gov/consumer-alerts", timeout=timeout)
        candidate_urls.extend(
            extract_links(
                "https://consumer.ftc.gov/consumer-alerts",
                listing_html,
                r'href="(/consumer-alerts/[^"#?]+)"',
            )
        )
    except Exception:
        pass

    rows: list[dict[str, Any]] = []
    visited: set[str] = set()
    now = datetime.now(timezone.utc).isoformat()

    for url in candidate_urls:
        if len(rows) >= limit:
            break
        if url in visited:
            continue
        visited.add(url)
        try:
            page_html = fetch_text(url, timeout=timeout)
            text = light_redact_text(strip_html(page_html))
            if len(text) < 80:
                continue
            rows.append(
                {
                    "source": "gov_anti_fraud_pages",
                    "url": url,
                    "fetched_at": now,
                    "text": text[:4000],
                }
            )
        except Exception:
            continue

    return rows[:limit]


def ptt_index_links(board: str, max_pages: int, timeout: int) -> list[str]:
    links: list[str] = []
    index_url = f"https://www.ptt.cc/bbs/{board}/index.html"
    visited_pages: set[str] = set()

    for _ in range(max_pages):
        if index_url in visited_pages:
            break
        visited_pages.add(index_url)

        try:
            html_text = fetch_text(index_url, timeout=timeout, extra_headers={"Cookie": "over18=1"})
        except Exception:
            break

        page_links = re.findall(rf'href="(/bbs/{re.escape(board)}/M\.[^"]+\.html)"', html_text)
        for rel in page_links:
            full = f"https://www.ptt.cc{rel}"
            if full not in links:
                links.append(full)

        prev_match = re.search(rf'href="(/bbs/{re.escape(board)}/index\d+\.html)"', html_text)
        if not prev_match:
            break
        index_url = f"https://www.ptt.cc{prev_match.group(1)}"

    return links


def extract_ptt_article_text(html_text: str) -> str:
    block_match = re.search(r'<div id="main-content"[\\s\\S]*?</div>\\s*<div class="push', html_text)
    block = block_match.group(0) if block_match else html_text

    block = re.sub(r'<div class="article-metaline[\\s\\S]*?</div>', " ", block)
    block = re.sub(r'<div class="article-metaline-right[\\s\\S]*?</div>', " ", block)
    block = re.sub(r'<span class="f2">[\\s\\S]*?</span>', " ", block)
    block = strip_html(block)

    metadata_prefixes = ("作者", "看板", "標題", "時間", "發信站")
    lines: list[str] = []
    for line in block.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(metadata_prefixes):
            continue
        if line.startswith(("※", "--")):
            continue
        if "批踢踢實業坊" in line:
            continue
        lines.append(line)

    return normalize_text("\n".join(lines))


def collect_ptt_public_posts(limit: int, timeout: int, boards: list[str]) -> list[dict[str, Any]]:
    article_urls: list[str] = []
    for board in boards:
        article_urls.extend(ptt_index_links(board=board, max_pages=3, timeout=timeout))
        if len(article_urls) >= limit * 3:
            break

    rows: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc).isoformat()

    for url in article_urls:
        if len(rows) >= limit:
            break
        try:
            html_text = fetch_text(url, timeout=timeout, extra_headers={"Cookie": "over18=1"})
            text = light_redact_text(extract_ptt_article_text(html_text))
            if len(text) < 30:
                continue
            rows.append(
                {
                    "source": "ptt_public_posts",
                    "url": url,
                    "fetched_at": now,
                    "text": text[:4000],
                }
            )
        except Exception:
            continue

    return rows[:limit]


def main() -> None:
    args = parse_args()
    if args.limit <= 0:
        raise ValueError("--limit must be > 0")

    if args.source == "cofacts":
        new_rows = collect_cofacts(limit=args.limit, timeout=args.timeout)
    elif args.source == "gov_anti_fraud_pages":
        new_rows = collect_gov_anti_fraud_pages(limit=args.limit, timeout=args.timeout)
    else:
        boards = [item.strip() for item in args.ptt_boards.split(",") if item.strip()]
        if not boards:
            raise ValueError("--ptt_boards must include at least one board name")
        new_rows = collect_ptt_public_posts(limit=args.limit, timeout=args.timeout, boards=boards)

    output_path = Path(args.output)
    existing = read_existing_rows(output_path)
    merged = merge_rows(existing, new_rows)
    write_rows(output_path, merged)

    print(f"source={args.source}")
    print(f"new_rows={len(new_rows)}")
    print(f"existing_rows={len(existing)}")
    print(f"total_rows={len(merged)}")
    print(f"output={output_path}")


if __name__ == "__main__":
    main()
