SCAM_IMAGE_KEYWORDS = [
    "\u6295\u8cc7\u6536\u76ca",
    "\u5831\u916c\u7387",
    "\u8f49\u5e33\u6210\u529f",
    "\u5c0d\u5e33\u55ae",
    "\u5ba2\u670d",
    "\u9ede\u6211\u9818\u53d6",
    "\u9650\u6642",
    "\u4fdd\u8b49\u7372\u5229",
    "roi",
    "vip",
    "login",
    "otp",
]


def extract_image_signals(ocr_text: str) -> dict[str, object]:
    content = (ocr_text or "").lower()
    matched: list[str] = []
    seen: set[str] = set()
    for keyword in SCAM_IMAGE_KEYWORDS:
        if keyword.lower() not in content:
            continue
        if keyword in seen:
            continue
        seen.add(keyword)
        matched.append(keyword)

    hit = len(matched) > 0
    if hit:
        evidence = "Image signal: suspicious screenshot cues detected: " + ", ".join(matched[:5])
    else:
        evidence = "Image signal: no high-risk screenshot cues."
    return {
        "hit": hit,
        "matched_keywords": matched[:10],
        "evidence_text": evidence,
    }
