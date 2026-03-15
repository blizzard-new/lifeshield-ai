import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlparse


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="De-identify raw case pool.")
    parser.add_argument("--input", default="data/raw_pool.jsonl")
    parser.add_argument("--output", default="data/sanitized_pool.jsonl")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    rows: list[dict] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def extract_domain(url: str) -> str:
    parsed = urlparse(url)
    domain = parsed.netloc.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]
    return domain


def sanitize_url(url: str) -> str:
    domain = extract_domain(url)
    if not domain:
        return ""
    return f"https://{domain}/"


def sanitize_text(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u200b", "")

    text = re.sub(r"[A-Z][12]\\d{8}", "[TW_ID]", text, flags=re.IGNORECASE)
    text = re.sub(r"\\b\\d{17}[0-9Xx]\\b", "[CN_ID]", text)
    text = re.sub(r"\\b(?:\\+?\\d{1,3}[-\\s]?)?(?:09\\d{2}[-\\s]?\\d{3}[-\\s]?\\d{3})\\b", "[PHONE]", text)
    text = re.sub(r"\\b(?:\\+?\\d{1,3}[-\\s]?)?(?:\\d{2,4}[-\\s]?\\d{6,8})\\b", "[PHONE_OR_ACCOUNT]", text)
    text = re.sub(r"\\b\\d{8,16}\\b", "[ACCOUNT]", text)
    text = re.sub(r"\\b\\d{4}[- ]?\\d{4}[- ]?\\d{4}[- ]?\\d{4}\\b", "[CARD]", text)
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}", "[EMAIL]", text)
    text = re.sub(
        r"\\b(line|telegram|tg|wechat|whatsapp)\\s*[:：]?\\s*[@A-Za-z0-9._-]{3,}\\b",
        "[CONTACT_ID]",
        text,
        flags=re.IGNORECASE,
    )

    def _url_repl(match: re.Match[str]) -> str:
        domain = extract_domain(match.group(0))
        if domain:
            return f"[LINK:{domain}]"
        return "[LINK]"

    text = re.sub(r"https?://[^\\s]+", _url_repl, text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)

    rows = read_jsonl(input_path)
    sanitized: list[dict] = []
    for row in rows:
        text = sanitize_text(str(row.get("text", "")))
        if not text:
            continue
        sanitized.append(
            {
                "source": str(row.get("source", "")),
                "url": sanitize_url(str(row.get("url", ""))),
                "fetched_at": str(row.get("fetched_at", "")),
                "text": text,
            }
        )

    write_jsonl(output_path, sanitized)
    print(f"input_rows={len(rows)}")
    print(f"output_rows={len(sanitized)}")
    print(f"output={output_path}")


if __name__ == "__main__":
    main()
