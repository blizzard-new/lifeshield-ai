from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agents.memory_store import get_memory_store


def _seed_demo() -> None:
    store = get_memory_store()
    samples = [
        {
            "text": "老師帶單保證獲利，請先匯款到私人帳戶。",
            "metadata": {
                "source": "seed_demo",
                "domain": "vip-investment.example",
                "risk_label": "investment",
                "score": 95.0,
                "tags": ["investment", "transfer"],
            },
        },
        {
            "text": "帳號異常，請點擊短網址重新登入並提供 OTP。",
            "metadata": {
                "source": "seed_demo",
                "domain": "secure-login.example",
                "risk_label": "phishing",
                "score": 93.0,
                "tags": ["otp", "link"],
            },
        },
        {
            "text": "165 公告提醒：要求先付款再領高薪工作多為詐騙。",
            "metadata": {
                "source": "seed_demo",
                "domain": "165.npa.gov.tw",
                "risk_label": "job",
                "score": 88.0,
                "tags": ["job", "anti-fraud"],
            },
        },
    ]
    for row in samples:
        result = store.add_case(text=row["text"], metadata=row["metadata"], item_type="scam_case")
        print(f"[seed] id={result.item.id} case_id={result.item.case_id} version={result.item.version}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Clear/rebuild local memory database.")
    parser.add_argument("--clear", action="store_true", help="Clear memory jsonl + chroma persist dir")
    parser.add_argument("--seed-demo", action="store_true", help="Insert demo memory samples")
    args = parser.parse_args()

    store = get_memory_store()
    if args.clear:
        store.clear(clear_chroma=True)
        print("[ok] memory storage cleared.")
    if args.seed_demo:
        _seed_demo()
    if not args.clear and not args.seed_demo:
        parser.print_help()


if __name__ == "__main__":
    main()

