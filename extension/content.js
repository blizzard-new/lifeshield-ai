(function () {
  const MAX_SELECTED_TEXT = 2500;
  const MAX_VISIBLE_TEXT = 12000;
  const MAX_NODE_TEXT = 400;
  const NOISE_TAGS = new Set([
    "SCRIPT",
    "STYLE",
    "NOSCRIPT",
    "TEMPLATE",
    "SVG",
    "CANVAS",
    "HEADER",
    "FOOTER",
  ]);
  const NOISE_SELECTOR =
    "script,style,noscript,template,svg,canvas,header,footer,.sr-only,[aria-hidden='true'],[hidden],iframe";

  const SUSPICIOUS_WORDS = [
    "otp",
    "驗證碼",
    "一次性密碼",
    "銀行帳號",
    "信用卡",
    "cvv",
    "轉帳",
    "匯款",
    "私訊",
    "加line",
    "第三方付款",
    "外部付款",
    "payment link",
    "立即付款",
    "填寫表單",
    "forms.gle",
    "bit.ly",
  ];

  function cleanWhitespace(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function clip(value, limit) {
    const text = cleanWhitespace(value);
    if (text.length <= limit) {
      return text;
    }
    return text.slice(0, Math.max(1, limit - 3)) + "...";
  }

  function getSelectedText() {
    const selected = window.getSelection ? String(window.getSelection() || "") : "";
    return clip(selected, MAX_SELECTED_TEXT);
  }

  function isNodeVisible(element) {
    if (!element || !(element instanceof Element)) {
      return false;
    }
    const style = window.getComputedStyle(element);
    if (!style || style.display === "none" || style.visibility === "hidden") {
      return false;
    }
    if (element.getAttribute("aria-hidden") === "true" || element.hidden) {
      return false;
    }
    return true;
  }

  function shouldSkipParent(parent) {
    if (!parent || !(parent instanceof Element)) {
      return true;
    }
    if (NOISE_TAGS.has(parent.tagName)) {
      return true;
    }
    if (parent.closest(NOISE_SELECTOR)) {
      return true;
    }
    if (parent.classList?.contains("visually-hidden")) {
      return true;
    }
    return false;
  }

  function getVisibleText() {
    const body = document.body;
    if (!body) {
      return "";
    }

    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    const chunks = [];
    let totalLength = 0;
    let current;
    while ((current = walker.nextNode())) {
      const parent = current.parentElement;
      if (shouldSkipParent(parent) || !isNodeVisible(parent)) {
        continue;
      }
      const text = clip(current.textContent || "", MAX_NODE_TEXT);
      if (text.length < 2) {
        continue;
      }
      chunks.push(text);
      totalLength += text.length + 1;
      if (totalLength >= MAX_VISIBLE_TEXT) {
        break;
      }
    }
    return clip(chunks.join(" "), MAX_VISIBLE_TEXT);
  }

  function detectPageHints(url, title, text) {
    const source = `${url} ${title} ${text}`.toLowerCase();
    const hints = {
      is_chat: /chat|messenger|line|telegram|discord|whatsapp|私訊|聊天室/.test(source),
      is_marketplace: /marketplace|蝦皮|露天|拍賣|二手|carousell|fb marketplace|賣家|買家/.test(source),
      is_checkout: /checkout|payment|付款|結帳|信用卡|cvv|pay now/.test(source),
      is_form: /form|forms\.gle|typeform|jotform|填寫表單|登記/.test(source),
    };
    let platformHint = "general";
    if (hints.is_marketplace) {
      platformHint = "marketplace";
    } else if (hints.is_chat) {
      platformHint = "chat";
    } else if (hints.is_checkout) {
      platformHint = "checkout";
    } else if (hints.is_form) {
      platformHint = "form";
    }
    return { platformHint, hints };
  }

  function detectSuspiciousWords(text) {
    const lowered = String(text || "").toLowerCase();
    const hits = [];
    for (const word of SUSPICIOUS_WORDS) {
      if (lowered.includes(word.toLowerCase())) {
        hits.push(word);
      }
      if (hits.length >= 10) {
        break;
      }
    }
    return hits;
  }

  function buildPageSnapshot() {
    const url = String(window.location.href || "");
    const title = cleanWhitespace(document.title || "");
    const selectedText = getSelectedText();
    const visibleText = getVisibleText();
    const { platformHint, hints } = detectPageHints(url, title, `${selectedText} ${visibleText}`);
    const suspiciousWords = detectSuspiciousWords(`${title} ${selectedText} ${visibleText}`);

    return {
      url,
      title: clip(title, 300),
      selected_text: selectedText,
      visible_text: visibleText,
      meta: {
        platform_hint: platformHint,
        captured_at: new Date().toISOString(),
        page_flags: hints,
        suspicious_words: suspiciousWords,
      },
    };
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (!message || typeof message !== "object") {
      return false;
    }
    if (message.type === "LIFESHIELD_PING") {
      sendResponse({ ok: true });
      return true;
    }
    if (message.type === "LIFESHIELD_GET_PAGE_DATA") {
      try {
        sendResponse({ ok: true, data: buildPageSnapshot() });
      } catch (error) {
        sendResponse({
          ok: false,
          error: error instanceof Error ? error.message : "Failed to capture page.",
        });
      }
      return true;
    }
    return false;
  });
})();
