from __future__ import annotations

from pathlib import Path
from statistics import pstdev

import fitz
from PIL import Image


def compute_score(pdf_path: str, all_version_paths: list[str]) -> dict:
    pdf_file = Path(pdf_path)
    result = {
        "compression_efficiency": 0,
        "blank_space_waste": 0,
        "content_density_balance": 0,
        "version_bloat_index": 0.0,
        "overall": 0,
    }

    try:
        document = fitz.open(pdf_path)
    except Exception:
        return result

    try:
        page_count = len(document)

        try:
            raw_size = 0
            for page in document:
                pixmap = page.get_pixmap(dpi=48, alpha=False)
                raw_size += len(pixmap.samples)
            actual_file_size = pdf_file.stat().st_size
            ratio = 1 - (actual_file_size / max(raw_size, 1))
            result["compression_efficiency"] = _clamp_percent(int(100 * ratio))
        except Exception:
            result["compression_efficiency"] = 0

        try:
            blank_count = 0
            for page in document:
                if _page_has_visible_content(page):
                    continue

                pixmap = page.get_pixmap(dpi=48, colorspace=fitz.csGRAY, alpha=False)
                image = Image.frombytes("L", [pixmap.width, pixmap.height], pixmap.samples)
                image = _downsample_grayscale(image)
                white_pixels = sum(1 for value in image.getdata() if value > 240)
                white_ratio = white_pixels / max(image.width * image.height, 1)
                if white_ratio > 0.92:
                    blank_count += 1
            result["blank_space_waste"] = _clamp_percent(int(100 * (1 - (blank_count / max(page_count, 1)))))
        except Exception:
            result["blank_space_waste"] = 0

        try:
            coverage_ratios = []
            for page in document:
                page_area = max(page.rect.width * page.rect.height, 1)
                covered = 0.0
                for block in page.get_text("blocks"):
                    x0, y0, x1, y1 = block[:4]
                    covered += max(0.0, (x1 - x0) * (y1 - y0))
                coverage_ratios.append(covered / page_area)
            deviation = pstdev(coverage_ratios) if len(coverage_ratios) > 1 else 0.0
            result["content_density_balance"] = _clamp_percent(int(100 * max(0, 1 - deviation * 3)))
        except Exception:
            result["content_density_balance"] = 0

        try:
            version_sizes = [Path(path).stat().st_size for path in all_version_paths if Path(path).exists()]
            if version_sizes:
                result["version_bloat_index"] = round(sum(version_sizes) / max(version_sizes[0], 1), 2)
        except Exception:
            result["version_bloat_index"] = 0.0

        result["overall"] = _clamp_percent(
            int(
                result["compression_efficiency"] * 0.4
                + result["blank_space_waste"] * 0.35
                + result["content_density_balance"] * 0.25
            )
        )
        return result
    finally:
        document.close()


def _clamp_percent(value: int) -> int:
    return max(0, min(100, value))


def _page_has_visible_content(page) -> bool:
    try:
        if page.get_text("text").strip():
            return True
        if page.get_images(full=True):
            return True
        if page.get_drawings():
            return True
    except Exception:
        return False
    return False


def _downsample_grayscale(image: Image.Image, max_dimension: int = 220) -> Image.Image:
    if max(image.size) <= max_dimension:
        return image

    scale = max_dimension / max(image.size)
    resized = (
        max(1, int(image.width * scale)),
        max(1, int(image.height * scale)),
    )
    return image.resize(resized, Image.Resampling.BILINEAR)
