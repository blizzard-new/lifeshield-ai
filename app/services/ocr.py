from typing import Any

from app.services.ocr_pipeline import extract_text_from_image_bytes


def ocr_image_bytes_with_debug(image_bytes: bytes) -> tuple[str, dict[str, Any]]:
    result = extract_text_from_image_bytes(image_bytes)
    return str(result.get("text", "")), dict(result.get("debug", {}))


def ocr_image_bytes(image_bytes: bytes) -> str:
    result = extract_text_from_image_bytes(image_bytes)
    return str(result.get("text", ""))
