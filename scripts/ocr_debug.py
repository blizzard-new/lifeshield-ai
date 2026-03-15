import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.ocr_pipeline import extract_text_from_image_bytes


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OCR debug tool")
    parser.add_argument("image_path", help="Path to image file")
    parser.add_argument(
        "--engine",
        choices=["tesseract", "paddle"],
        default="tesseract",
        help="OCR engine to test",
    )
    parser.add_argument("--outdir", default="artifacts/ocr_debug", help="Output directory")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    image_path = Path(args.image_path)
    if not image_path.exists() or not image_path.is_file():
        raise FileNotFoundError(f"Image not found: {image_path}")

    outdir = (ROOT / args.outdir).resolve() if not Path(args.outdir).is_absolute() else Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    image_bytes = image_path.read_bytes()
    result = extract_text_from_image_bytes(image_bytes)
    text = str(result.get("text", ""))
    confidence = float(result.get("confidence", 0.0) or 0.0)
    low_quality = bool(result.get("low_quality", True))
    debug_info = result.get("debug", {})

    out_stem = f"{image_path.stem}_{args.engine}"
    text_path = outdir / f"{out_stem}_text.txt"
    debug_path = outdir / f"{out_stem}_debug.json"
    text_path.write_text(text, encoding="utf-8")
    debug_path.write_text(json.dumps(debug_info, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"engine={debug_info.get('engine', args.engine)}")
    print(f"text_path={text_path}")
    print(f"debug_path={debug_path}")
    print(f"confidence={confidence}")
    print(f"low_quality={low_quality}")
    print(f"debug={json.dumps(debug_info, ensure_ascii=False)}")
    print(f"preview={text[:300]}")


if __name__ == "__main__":
    main()
