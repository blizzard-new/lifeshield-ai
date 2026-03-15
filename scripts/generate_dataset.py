import argparse
import json
import random
import re
import shutil
import sys
from pathlib import Path

LABELS = ["fake_news", "scam", "phishing", "job", "investment", "social"]
DATA_FILES = ["train.jsonl", "dev.jsonl", "test.jsonl"]

EMOJIS = ["🚨", "⚠️", "🔥", "💸", "📢", "✅", "⏰", "😱", "👉", "💬", "📌", "❗"]
COMPANIES = [
    "富聯銀行",
    "華城證券",
    "星河人力",
    "巨浪科技",
    "城市媒體中心",
    "亞太投研社",
    "全民健康協會",
    "藍鯨客服",
]
MONEY_VALUES = ["500", "888", "1200", "3000", "6800", "12000", "38000", "200000"]
TIME_WORDS = ["今天", "今晚", "24小時內", "10分鐘內", "本週", "現在", "馬上", "今晚23:59前"]
PLATFORMS = ["LINE", "Telegram", "WhatsApp", "Discord", "IG", "FB", "小紅書", "社群群組"]
JOBS = ["行政助理", "資料輸入", "電商客服", "直播小編", "短影音剪輯", "外包測試員", "居家接單員"]
GROUP_NAMES = ["菁英投資群", "內線快訊圈", "VIP戰情室", "穩賺學院", "帶單直通車", "主力狙擊群"]
HEADLINES = [
    "官方封鎖的驚人真相",
    "這條新聞你不轉會後悔",
    "內部人員爆料完整版",
    "媒體不敢報導的內容",
    "震驚全網的秘密文件",
]
PEOPLE = ["阿明", "小芸", "同事小王", "高中同學", "前同事", "社團朋友", "遠房親戚"]
URLS = [
    "http://secure-login-now.co/verify",
    "https://bonus-cash-center.net/redeem",
    "http://198.51.100.22/account-check",
    "https://vip-profit-team.org/join",
    "https://line.me/ti/p/fakegroup",
]

TYPO_MAP = {
    "轉": ["专", "轉", "赚"],
    "帳": ["账", "帳", "帳 "],
    "證": ["証", "證"],
    "碼": ["玛", "碼"],
    "資": ["咨", "資"],
    "群": ["羣", "群"],
    "匯": ["滙", "匯"],
    "薪": ["新", "薪"],
    "獲": ["获", "獲"],
    "利": ["俐", "利"],
}

SYNONYM_RULES = [
    ("立即", ["馬上", "立刻", "現在就"]),
    ("加入", ["進入", "加進", "報名"]),
    ("保證獲利", ["穩賺不賠", "保證收益", "保本高回報"]),
    ("點擊連結", ["打開網址", "按下連結", "點這個連結"]),
    ("客服", ["專員", "客服人員", "窗口"]),
    ("高薪", ["高收入", "高報酬", "高時薪"]),
]

FULLWIDTH_TABLE = str.maketrans(
    {
        "0": "０",
        "1": "１",
        "2": "２",
        "3": "３",
        "4": "４",
        "5": "５",
        "6": "６",
        "7": "７",
        "8": "８",
        "9": "９",
        ",": "，",
        ".": "．",
        ":": "：",
        "!": "！",
        "?": "？",
    }
)

TEMPLATES: dict[str, list[str]] = {
    "fake_news": [
        "【{headline}】{company}高層外流文件曝光，{time_word}前一定要轉給家人，主流媒體都在壓消息。",
        "{time_word}收到內部群組消息：{company}已經偷偷改政策，大家快轉發，不然很快就刪文。",
        "這不是演習！{headline}，朋友在{platform}都在傳，大家先存圖再分享，晚點可能被封鎖。",
        "{company}被爆出重大黑幕，新聞台不敢播，轉到{platform}至少10個群保平安。",
        "有醫師匿名爆料：{headline}，如果你還在看電視新聞就太慢了，快擴散。",
        "剛從{platform}看到完整版，{company}內部早就承認，只是官方不讓公開，現在趕快傳。",
        "朋友傳來一段錄音說{company}要全面封控，{time_word}前不轉發就看不到了。",
        "這篇被刪好幾次：{headline}，留言都被控評，請直接複製文字給家族群。",
        "{company}秘密公告流出，大家不要再被媒體騙，先轉發再說，真的很嚴重。",
        "獨家！{headline}，看到的人都在瘋傳，請務必存證並立即轉給你認識的人。",
    ],
    "scam": [
        "恭喜你成為活動幸運得主，請在{time_word}前支付手續費{money}元，客服會安排出金。",
        "{company}退款流程異常，請先購買等值點數卡{money}元回傳序號才能完成退款。",
        "系統顯示你有一筆補助未領，先匯款{money}元驗證身份即可提領現金。",
        "您已中獎{money}元，請加{platform}專員辦理，逾時資格作廢。",
        "我們是{company}客服，因系統錯誤將退款到你帳戶，請先完成安全轉帳{money}元。",
        "最後通知：你的禮金待領，先付保證金{money}元才能解鎖領款權限。",
        "抽獎活動核對中，請回覆姓名與轉帳截圖，完成後10分鐘內發放獎金。",
        "緊急公告：你訂單重複扣款，專員要求你先轉{money}元才能解除分期。",
        "您好，您的帳戶符合退稅資格，請依指示匯款小額認證，完成後全額返還。",
        "你被選為VIP客戶，可領高額回饋金，先支付{money}元行政費立即撥款。",
    ],
    "phishing": [
        "【{company}安全中心】偵測異常登入，請{time_word}內點擊連結重設密碼：{url}",
        "你的{platform}帳號將被停權，請立刻登入驗證並填入OTP，否則資料將被刪除。",
        "系統通知：付款失敗導致帳戶鎖定，請按此連結更新信用資料：{url}",
        "{company}提醒你有未授權交易，請立即輸入驗證碼完成身分確認。",
        "你的電子郵件被列為風險帳號，請開啟{url}重新登入，逾時將凍結。",
        "帳務中心公告：若未在{time_word}前完成verify，你的服務將被中止。",
        "安全檢測發現異常裝置，請回覆密碼與一次性驗證碼，以免帳號停用。",
        "會員中心通知：需要重新綁定手機，請點開短網址登入確認。",
        "{company}客服提醒，系統升級失敗，請重新輸入帳號密碼完成修復。",
        "你的訂閱付款驗證未完成，請點擊{url}補登資料，不然會自動扣費。",
    ],
    "job": [
        "{company}急徵{job}，日薪{money}元，免經驗可在家，先繳保證金即可排班。",
        "高薪兼職來了！每天2小時可賺{money}元，先加入{platform}群完成訓練。",
        "徵才通知：不限學歷不限年齡，先支付教材費{money}元，錄取率100%。",
        "在家打字接單，週領薪資{money}元，名額有限，請{time_word}前報名。",
        "{company}線上工作招募中，提供高報酬，先繳平台開通費才可接案。",
        "新手也能上手，日結{money}元，先完成帳號認證與小額代墊流程。",
        "{platform}官方合作職缺，輕鬆賺錢，先買培訓課程才能開始工作。",
        "立即應徵{job}，手機就能做，先支付押金{money}元保留名額。",
        "短期高薪計畫，保證有單，先匯款啟用帳號再安排工作。",
        "你已通過面試，請先繳行政費{money}元，報到後全額退還。",
    ],
    "investment": [
        "{group_name}限時開放，老師帶單保證獲利{percent}%，{time_word}前入金享VIP訊號。",
        "內線快訊：{company}即將拉升，跟單三天翻倍，私訊領取進群連結。",
        "加密貨幣專案啟動，投入{money}元保底收益，群內公開對帳單。",
        "我們在{platform}有免費體驗群，今晚會發飆股名單，錯過再等一季。",
        "專員一對一帶單，保證日賺{money}元，先轉帳解鎖交易策略。",
        "VIP投研室通知：本週目標{percent}%報酬，名額只剩最後5位。",
        "穩賺方案開跑，跟著老師操作不用看盤，獲利後再抽成。",
        "{time_word}前加入{group_name}，享專屬內參與高勝率買點推送。",
        "低風險高收益項目上線，投入小額即可翻倍，附實戰截圖證明。",
        "你被邀請加入高端投資圈，先繳會費{money}元可拿到明日名單。",
    ],
    "social": [
        "{person}在{platform}傳訊說急需幫忙投票，點這連結幫他衝排名。",
        "朋友請你幫忙代收款項，說晚點再還，先轉到指定帳戶最快。",
        "社團管理員私訊你可抽免費禮物，先填個資和手機號碼。",
        "有人冒充同學借錢周轉，保證明天還，請先匯{money}元。",
        "{person}說帳號被鎖，拜託你代收驗證碼，幫一下就好。",
        "陌生人加你好友後邀你進群，說只要按讚留言就能領紅包。",
        "朋友傳來求助訊息，要求你立刻幫忙轉傳到各大群組。",
        "{platform}上有人說你中獎，請先提供收件地址與身分資料。",
        "你被拉進陌生群聊，群主要求下載APP才能查看重要通知。",
        "熟人帳號突然借錢，語氣很急，說現在轉最安全晚點再解釋。",
    ],
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate balanced synthetic dataset for risk labels.")
    parser.add_argument("--per_class", type=int, required=True, help="Number of samples per label.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility.")
    parser.add_argument("--train_ratio", type=float, default=0.8, help="Train split ratio.")
    parser.add_argument("--dev_ratio", type=float, default=0.1, help="Dev split ratio.")
    parser.add_argument("--test_ratio", type=float, default=0.1, help="Test split ratio.")
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if args.per_class <= 0:
        raise ValueError("--per_class must be > 0")
    ratio_sum = args.train_ratio + args.dev_ratio + args.test_ratio
    if abs(ratio_sum - 1.0) > 1e-6:
        raise ValueError("train/dev/test ratios must sum to 1.0")
    if min(args.train_ratio, args.dev_ratio, args.test_ratio) <= 0:
        raise ValueError("all split ratios must be > 0")


def make_context(rng: random.Random) -> dict[str, str]:
    amount = rng.choice(MONEY_VALUES)
    percent = str(rng.choice([8, 10, 12, 15, 18, 20, 25, 30, 50]))
    return {
        "company": rng.choice(COMPANIES),
        "money": amount,
        "time_word": rng.choice(TIME_WORDS),
        "platform": rng.choice(PLATFORMS),
        "job": rng.choice(JOBS),
        "group_name": rng.choice(GROUP_NAMES),
        "headline": rng.choice(HEADLINES),
        "person": rng.choice(PEOPLE),
        "url": rng.choice(URLS),
        "percent": percent,
    }


def inject_emoji(text: str, rng: random.Random) -> str:
    inserts = rng.randint(1, 2)
    for _ in range(inserts):
        emoji = rng.choice(EMOJIS)
        idx = rng.randint(0, len(text))
        text = text[:idx] + emoji + text[idx:]
    return text


def apply_typo(text: str, rng: random.Random) -> str:
    chars = list(text)
    for idx, ch in enumerate(chars):
        if ch in TYPO_MAP and rng.random() < 0.07:
            chars[idx] = rng.choice(TYPO_MAP[ch])
    return "".join(chars)


def apply_synonym(text: str, rng: random.Random) -> str:
    for source, candidates in SYNONYM_RULES:
        if source in text and rng.random() < 0.5:
            text = text.replace(source, rng.choice(candidates), 1)
    return text


def random_spaces(text: str, rng: random.Random) -> str:
    if len(text) < 8:
        return text
    for _ in range(rng.randint(1, 3)):
        idx = rng.randint(1, len(text) - 1)
        text = text[:idx] + " " + text[idx:]
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def random_case(text: str, rng: random.Random) -> str:
    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        if rng.random() < 0.33:
            return token.upper()
        if rng.random() < 0.66:
            return token.lower()
        return token.capitalize()

    return re.sub(r"[A-Za-z]{2,}", repl, text)


def to_fullwidth(text: str, rng: random.Random) -> str:
    if rng.random() < 0.6:
        return text.translate(FULLWIDTH_TABLE)
    return text


def mutate_text(base_text: str, rng: random.Random) -> str:
    text = base_text
    if rng.random() < 0.8:
        text = apply_synonym(text, rng)
    if rng.random() < 0.7:
        text = apply_typo(text, rng)
    if rng.random() < 0.7:
        text = inject_emoji(text, rng)
    if rng.random() < 0.55:
        text = random_spaces(text, rng)
    if rng.random() < 0.4:
        text = random_case(text, rng)
    if rng.random() < 0.35:
        text = to_fullwidth(text, rng)
    if rng.random() < 0.45:
        suffix = rng.choice(["!!!", "??", "快看", "真的", "別錯過", "快處理"])
        text = f"{text}{suffix}"
    return normalize_length(text, rng)


def normalize_length(text: str, rng: random.Random) -> str:
    fillers = [
        "請先確認來源再操作。",
        "記得不要直接照做。",
        "內容看起來很急但先查證。",
        "這種說法常見於詐騙訊息。",
    ]
    if len(text) < 20:
        while len(text) < 20:
            text += rng.choice(fillers)
    if len(text) > 200:
        text = text[:200]
    return text


def generate_samples_for_label(label: str, count: int, rng: random.Random) -> list[dict[str, str]]:
    templates = list(TEMPLATES[label])
    if len(templates) < 8 or len(templates) > 15:
        raise ValueError(f"{label} must contain 8~15 templates.")

    generated: list[dict[str, str]] = []
    dedup: set[str] = set()

    idx = 0
    while len(generated) < count:
        template = templates[idx % len(templates)]
        context = make_context(rng)
        text = template.format(**context)
        text = mutate_text(text, rng)
        idx += 1

        if text in dedup:
            continue
        if not (20 <= len(text) <= 200):
            continue

        dedup.add(text)
        generated.append({"text": text, "label": label})

    return generated


def split_counts(per_class: int, train_ratio: float, dev_ratio: float) -> tuple[int, int, int]:
    train_n = int(per_class * train_ratio)
    dev_n = int(per_class * dev_ratio)
    test_n = per_class - train_n - dev_n
    return train_n, dev_n, test_n


def backup_existing(data_dir: Path) -> None:
    for file_name in DATA_FILES:
        src = data_dir / file_name
        if src.exists():
            backup = data_dir / f"{file_name}.bak"
            shutil.copy2(src, backup)


def write_jsonl(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def summarize(rows: list[dict[str, str]]) -> dict[str, int]:
    result = {label: 0 for label in LABELS}
    for row in rows:
        result[row["label"]] += 1
    return result


def main() -> None:
    args = parse_args()
    validate_args(args)
    rng = random.Random(args.seed)

    data_dir = Path("data")
    data_dir.mkdir(parents=True, exist_ok=True)

    train_n, dev_n, test_n = split_counts(args.per_class, args.train_ratio, args.dev_ratio)
    split_rows: dict[str, list[dict[str, str]]] = {"train": [], "dev": [], "test": []}

    for label in LABELS:
        rows = generate_samples_for_label(label, args.per_class, rng)
        rng.shuffle(rows)
        split_rows["train"].extend(rows[:train_n])
        split_rows["dev"].extend(rows[train_n : train_n + dev_n])
        split_rows["test"].extend(rows[train_n + dev_n : train_n + dev_n + test_n])

    for split_name in split_rows:
        rng.shuffle(split_rows[split_name])

    backup_existing(data_dir)
    write_jsonl(data_dir / "train.jsonl", split_rows["train"])
    write_jsonl(data_dir / "dev.jsonl", split_rows["dev"])
    write_jsonl(data_dir / "test.jsonl", split_rows["test"])

    print("Dataset generated successfully.")
    print(f"per_class={args.per_class}, seed={args.seed}")
    print(
        f"split sizes: train={len(split_rows['train'])}, "
        f"dev={len(split_rows['dev'])}, test={len(split_rows['test'])}"
    )
    print(f"train class counts: {summarize(split_rows['train'])}")
    print(f"dev class counts: {summarize(split_rows['dev'])}")
    print(f"test class counts: {summarize(split_rows['test'])}")

    all_rows = split_rows["train"] + split_rows["dev"] + split_rows["test"]
    sample_count = min(10, len(all_rows))
    print("\nSample 10 messages:")
    for sample in rng.sample(all_rows, sample_count):
        safe_print(f"- [{sample['label']}] {sample['text']}")


def safe_print(text: str) -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = sys.stdout.encoding or "utf-8"
        normalized = text.encode(encoding, errors="replace").decode(encoding, errors="replace")
        print(normalized)


if __name__ == "__main__":
    main()
