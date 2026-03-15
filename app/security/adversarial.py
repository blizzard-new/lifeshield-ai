from __future__ import annotations

import random
import re


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_NOISE_SYMBOLS = ["*", "#", "~", "|", ".", "!", "?", "_", "+"]
_EMOJIS = ["🚀", "💰", "🔥"]
_HOMOGLYPH_MAP = {
    "o": "0",
    "O": "0",
    "l": "1",
    "L": "1",
    "i": "!",
    "I": "!",
}


class AdversarialGenerator:
    def __init__(self, seed: int = 42) -> None:
        self.rng = random.Random(seed)

    def inject_noise(self, text: str) -> str:
        content = text or ""
        if not content:
            return ""

        output: list[str] = []
        for ch in content:
            output.append(ch)
            # Insert light noise so attack is realistic but not fully destructive.
            if self.rng.random() < 0.08:
                output.append(self.rng.choice(_NOISE_SYMBOLS))
            if self.rng.random() < 0.06:
                output.append(" ")
        attacked = "".join(output)
        return re.sub(r"\s{2,}", " ", attacked).strip()

    def homoglyph_attack(self, text: str) -> str:
        content = (text or "").replace("投資", "投💰資")
        if not content:
            return ""

        output: list[str] = []
        for ch in content:
            if ch in _HOMOGLYPH_MAP and self.rng.random() < 0.45:
                output.append(_HOMOGLYPH_MAP[ch])
            else:
                output.append(ch)
        return "".join(output)

    def spacing_attack(self, text: str) -> str:
        content = text or ""
        if not content:
            return ""

        chars = list(content)
        output: list[str] = []
        for idx, ch in enumerate(chars):
            output.append(ch)
            if idx + 1 >= len(chars):
                continue
            nxt = chars[idx + 1]
            if _CJK_RE.match(ch) and _CJK_RE.match(nxt) and self.rng.random() < 0.33:
                output.append(" ")
        return re.sub(r"\s{2,}", " ", "".join(output)).strip()

    def emoji_injection(self, text: str) -> str:
        content = text or ""
        if not content:
            return ""

        output: list[str] = []
        for ch in content:
            output.append(ch)
            if ch in {",", "，", "。", "!", "！"} and self.rng.random() < 0.4:
                output.append(self.rng.choice(_EMOJIS))
            elif self.rng.random() < 0.05:
                output.append(self.rng.choice(_EMOJIS))
        return "".join(output)

    def attack(self, text: str, mode: str) -> str:
        key = (mode or "").strip().lower()
        if key == "inject_noise":
            return self.inject_noise(text)
        if key == "homoglyph_attack":
            return self.homoglyph_attack(text)
        if key == "spacing_attack":
            return self.spacing_attack(text)
        if key == "emoji_injection":
            return self.emoji_injection(text)
        if key == "mixed":
            attacked = self.inject_noise(text)
            attacked = self.homoglyph_attack(attacked)
            attacked = self.spacing_attack(attacked)
            return self.emoji_injection(attacked)
        return text or ""
