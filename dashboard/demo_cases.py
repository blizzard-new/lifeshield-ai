DEMO_CASES: list[dict[str, str]] = [
    {
        "id": "investment",
        "label": "投資群保證獲利",
        "text": "老師帶單保證獲利 20%，加入 VIP 投資群請先匯款到指定帳號。",
        "url": "https://vip-investment-top.xyz/login",
    },
    {
        "id": "phishing",
        "label": "帳號異常釣魚連結",
        "text": "帳號異常，請立即登入驗證 OTP，否則 24 小時內停權。",
        "url": "https://secure-login-verify.com/account/login?redirect=https://example.com",
    },
    {
        "id": "romance",
        "label": "交友借款求助",
        "text": "我真的很喜歡你，但我現在在海外急需醫療費，先借我 3 萬我回台就還你。",
        "url": "",
    },
    {
        "id": "job",
        "label": "高薪求職先繳費",
        "text": "在家高薪兼職，先繳保證金 20000 元就能上工，每天保底收入 5000。",
        "url": "",
    },
    {
        "id": "rumor",
        "label": "健康謠言查證",
        "text": "聽說喝鹽水可以預防新冠肺炎，這是真的嗎？",
        "url": "",
    },
    # ── Verifier Demo Case A：正常命中（謠言查核）────────────────────────────
    {
        "id": "verifier_rumor_hit",
        "label": "Verifier Demo A：謠言命中（鹽水防疫）",
        "text": (
            "網路上很多人說喝鹽水可以殺死新冠病毒，預防新冠肺炎感染，"
            "衛生署也推薦這個方法，請大家多多分享給親友。"
        ),
        "url": "",
    },
    # ── Verifier Demo Case B：空證據 / Fallback（觸發 key missing）──────────
    {
        "id": "verifier_empty_fallback",
        "label": "Verifier Demo B：空證據 / Fallback（無 Cofacts key）",
        "text": (
            "XYZ 量子能量儀能治療所有慢性病，衛福部已認證，"
            "限時特價只要 9800 元，匯款後三日內到貨。"
        ),
        "url": "",
    },
]

