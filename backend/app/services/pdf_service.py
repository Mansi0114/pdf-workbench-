from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

import fitz
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from ..utils.parsing import parse_page_spec, parse_range_groups


PRESETS = {
    "keep_quality": {
        "label": "Keep quality",
        "description": "Preserve visual quality as much as possible and avoid aggressive shrinking.",
        "quality": 96,
        "scale": 1.0,
        "gs_profile": "/prepress",
    },
    "light": {
        "label": "Light",
        "description": "Keeps more visual detail and aims for a smaller cleanup only.",
        "quality": 88,
        "scale": 1.0,
        "gs_profile": "/printer",
    },
    "balanced": {
        "label": "Balanced",
        "description": "Good default for sharing and email-sized reductions.",
        "quality": 74,
        "scale": 0.82,
        "gs_profile": "/ebook",
    },
    "strong": {
        "label": "Strong",
        "description": "Reduces heavier image PDFs more aggressively.",
        "quality": 58,
        "scale": 0.68,
        "gs_profile": "/screen",
    },
    "maximum": {
        "label": "Maximum",
        "description": "Best chance of hitting a tight upload limit, with visible quality tradeoffs.",
        "quality": 44,
        "scale": 0.52,
        "gs_profile": "/screen",
    },
}


@dataclass
class DownloadResponse:
    stream: BytesIO
    filename: str
    mime_type: str


class PdfService:
    def __init__(self, output_root: Path):
        self.output_root = Path(output_root)
        self.output_root.mkdir(parents=True, exist_ok=True)
        self._compression_cache: dict[str, list[dict]] = {}
        self._page_count_cache: dict[str, int] = {}
        self._ghostscript_path = self._find_ghostscript()

    def inspect_document(self, file_path: str, source_name: str, size_bytes: int, page_count: int | None = None) -> dict:
        page_count = page_count if page_count is not None else self.count_pages(file_path)
        return {
            "fileName": source_name,
            "sizeBytes": size_bytes,
            "pageCount": page_count,
            "pageLabels": [f"Page {index}" for index in range(1, page_count + 1)],
        }

    def merge_documents(self, files: list[FileStorage]) -> DownloadResponse:
        merged = fitz.open()
        base_name = "merged-document.pdf"

        try:
            for file in files:
                safe_name = secure_filename(file.filename or "document.pdf")
                if base_name == "merged-document.pdf":
                    base_name = f"{Path(safe_name).stem}-merged.pdf"

                file.stream.seek(0)
                source = fitz.open(stream=file.stream.read(), filetype="pdf")
                try:
                    merged.insert_pdf(source)
                finally:
                    source.close()

            output = BytesIO(merged.tobytes(deflate=True, garbage=3))
            output.seek(0)
            return DownloadResponse(output, base_name, "application/pdf")
        finally:
            merged.close()

    def build_split_plan(
        self,
        file_path: str,
        mode: str,
        page_numbers: str,
        remove_pages: str,
        custom_ranges: str,
    ) -> dict:
        page_count = self.count_pages(file_path)

        outputs = []
        if mode == "all_pages":
            outputs = [
                self._plan_item(f"page-{index}", f"Page {index}", [index])
                for index in range(1, page_count + 1)
            ]
        elif mode == "selected_pages":
            pages = parse_page_spec(page_numbers, page_count)
            outputs = [self._plan_item(f"pick-{page}", f"Page {page}", [page]) for page in pages]
        elif mode == "remove_pages":
            removed = set(parse_page_spec(remove_pages, page_count))
            kept = [page for page in range(1, page_count + 1) if page not in removed]
            if not kept:
                raise ValueError("Removing every page would leave you with an empty PDF.")
            outputs = [self._plan_item("remaining-pages", "Document without removed pages", kept)]
        elif mode == "custom_ranges":
            groups = parse_range_groups(custom_ranges, page_count)
            outputs = [
                self._plan_item(
                    f"range-{index}",
                    f"Pages {group[0]}-{group[-1]}" if len(group) > 1 else f"Page {group[0]}",
                    group,
                )
                for index, group in enumerate(groups, start=1)
            ]
        else:
            raise ValueError("Unsupported split mode.")

        return {
            "mode": mode,
            "totalOutputs": len(outputs),
            "outputs": outputs,
        }

    def download_split_outputs(
        self,
        file_path: str,
        source_name: str,
        mode: str,
        page_numbers: str,
        remove_pages: str,
        custom_ranges: str,
        selected_ids: list[str],
    ) -> DownloadResponse:
        plan = self.build_split_plan(file_path, mode, page_numbers, remove_pages, custom_ranges)
        outputs = plan["outputs"]
        if selected_ids:
            selected = [item for item in outputs if item["id"] in set(selected_ids)]
        else:
            selected = outputs

        if not selected:
            raise ValueError("Select at least one split file to download.")

        source_document = fitz.open(file_path)
        stem = Path(source_name).stem

        try:
            if len(selected) == 1:
                item = selected[0]
                pdf_bytes = self._pages_to_pdf_bytes(source_document, item["pages"])
                return DownloadResponse(
                    BytesIO(pdf_bytes),
                    f"{stem}-{item['id']}.pdf",
                    "application/pdf",
                )

            archive_stream = BytesIO()
            with ZipFile(archive_stream, "w", ZIP_DEFLATED) as archive:
                for item in selected:
                    archive.writestr(
                        f"{stem}-{item['id']}.pdf",
                        self._pages_to_pdf_bytes(source_document, item["pages"]),
                    )
            archive_stream.seek(0)
            return DownloadResponse(archive_stream, f"{stem}-split.zip", "application/zip")
        finally:
            source_document.close()

    def analyze_compression(self, file_path: str, source_name: str, target_size_mb: float | None) -> dict:
        original_bytes = Path(file_path).read_bytes()
        variants = self._get_compression_variants(file_path, original_bytes)
        preset_summaries = [
            {
                "key": item["key"],
                "label": item["label"],
                "description": item["description"],
                "estimatedSizeBytes": item["estimatedSizeBytes"],
                "reductionPercent": item["reductionPercent"],
            }
            for item in variants
        ]

        recommendation = self._choose_preset(preset_summaries, target_size_mb)
        target_status = self._describe_target(
            original_size_bytes=len(original_bytes),
            variants=preset_summaries,
            target_size_mb=target_size_mb,
        )
        return {
            "fileName": source_name,
            "originalSizeBytes": len(original_bytes),
            "targetSizeMb": target_size_mb,
            "presets": preset_summaries,
            "recommendedPreset": recommendation["key"],
            "recommendationReason": recommendation["reason"],
            "note": self._combine_notes(recommendation.get("note", "")),
            "targetStatus": target_status["status"],
            "targetMessage": target_status["message"],
            "compressionEngine": "ghostscript" if self._ghostscript_path else "python",
        }

    def download_compressed_document(
        self,
        file_path: str,
        source_name: str,
        preset_key: str,
        target_size_mb: float | None,
    ) -> DownloadResponse:
        selected = self.select_compression_variant(file_path, preset_key, target_size_mb)
        filename = f"{Path(source_name).stem}-compressed.pdf"
        return DownloadResponse(BytesIO(selected["bytes"]), filename, "application/pdf")

    def select_compression_variant(self, file_path: str, preset_key: str, target_size_mb: float | None) -> dict:
        if preset_key not in PRESETS:
            raise ValueError("Choose a valid compression preset.")

        original_bytes = Path(file_path).read_bytes()
        variants = self._get_compression_variants(file_path, original_bytes)
        selected = next(item for item in variants if item["key"] == preset_key)
        if target_size_mb is not None:
            target_bytes = int(target_size_mb * 1024 * 1024)
            meeting = [item for item in variants if item["estimatedSizeBytes"] <= target_bytes]
            if meeting:
                selected = sorted(meeting, key=lambda item: item["estimatedSizeBytes"], reverse=True)[0]
            else:
                selected = min(variants, key=lambda item: item["estimatedSizeBytes"])
        return selected

    def rotate_pages(self, file_path: str, pages: list[int], angle: int) -> bytes:
        if angle not in {90, 180, 270}:
            raise ValueError("Angle must be 90, 180, or 270.")
        document = fitz.open(file_path)
        try:
            page_count = len(document)
            for page_number in pages:
                if page_number < 1 or page_number > page_count:
                    raise ValueError(f"Pages must stay between 1 and {page_count}.")
                document[page_number - 1].set_rotation(angle)
            return document.tobytes(deflate=True, garbage=3)
        finally:
            document.close()

    def apply_watermark(self, file_path: str, text: str, opacity: float, position: str) -> bytes:
        if not text.strip():
            raise ValueError("Enter watermark text first.")
        if position not in {"diagonal", "center"}:
            raise ValueError("Position must be diagonal or center.")

        reader = PdfReader(file_path)
        writer = PdfWriter()
        for page in reader.pages:
            overlay_pdf = self._build_watermark_overlay(
                width=float(page.mediabox.width),
                height=float(page.mediabox.height),
                text=text.strip(),
                opacity=opacity,
                position=position,
            )
            overlay_reader = PdfReader(BytesIO(overlay_pdf))
            page.merge_page(overlay_reader.pages[0])
            writer.add_page(page)

        buffer = BytesIO()
        writer.write(buffer)
        return buffer.getvalue()

    def preview_blank_pages(self, file_path: str, threshold: float) -> dict:
        if threshold <= 0 or threshold > 1:
            raise ValueError("Threshold must stay between 0 and 1.")

        document = fitz.open(file_path)
        blank_pages: list[int] = []
        whitespace_percentages: dict[str, float] = {}
        try:
            for index, page in enumerate(document, start=1):
                if self._page_has_visible_content(page):
                    continue

                pixmap = page.get_pixmap(dpi=48, colorspace=fitz.csGRAY, alpha=False)
                image = Image.frombytes("L", [pixmap.width, pixmap.height], pixmap.samples)
                image = self._downsample_grayscale(image)
                white_pixels = sum(1 for value in image.getdata() if value > 240)
                total_pixels = max(image.width * image.height, 1)
                white_ratio = white_pixels / total_pixels
                if white_ratio >= threshold:
                    blank_pages.append(index)
                    whitespace_percentages[str(index)] = round(white_ratio * 100, 1)
            return {
                "blank_pages": blank_pages,
                "whitespace_percentages": whitespace_percentages,
            }
        finally:
            document.close()

    def remove_pages(self, file_path: str, pages_to_remove: list[int]) -> tuple[bytes, int]:
        document = fitz.open(file_path)
        try:
            page_count = len(document)
            remove_set = set(pages_to_remove)
            if not remove_set:
                raise ValueError("Select at least one page to remove.")
            if min(remove_set) < 1 or max(remove_set) > page_count:
                raise ValueError(f"Pages must stay between 1 and {page_count}.")

            keep_pages = [index for index in range(page_count) if (index + 1) not in remove_set]
            if not keep_pages:
                raise ValueError("Removing every page would leave you with an empty PDF.")

            document.select(keep_pages)
            return document.tobytes(deflate=True, garbage=3), len(keep_pages)
        finally:
            document.close()

    def rearrange_pages(self, file_path: str, page_order: list[int]) -> bytes:
        document = fitz.open(file_path)
        try:
            page_count = len(document)
            expected = set(range(1, page_count + 1))
            if set(page_order) != expected or len(page_order) != page_count:
                raise ValueError("Page order must contain every page exactly once.")

            document.select([page_number - 1 for page_number in page_order])
            return document.tobytes(deflate=True, garbage=3)
        finally:
            document.close()

    def write_output_file(self, document_id: str, source_name: str, version_number: int, operation: str, pdf_bytes: bytes) -> str:
        target_dir = self.output_root / document_id
        target_dir.mkdir(parents=True, exist_ok=True)
        stem = secure_filename(Path(source_name).stem) or "document"
        filename = f"v{version_number}-{operation}-{stem}.pdf"
        destination = target_dir / filename
        destination.write_bytes(pdf_bytes)
        return str(destination)

    def count_pages(self, file_path: str) -> int:
        cache_key = self._document_cache_key(file_path)
        cached = self._page_count_cache.get(cache_key)
        if cached is not None:
            return cached

        with fitz.open(file_path) as document:
            page_count = len(document)
        self._page_count_cache = {cache_key: page_count}
        return page_count

    def _compress_bytes(self, original_bytes: bytes, preset: dict) -> bytes:
        if self._ghostscript_path:
            ghostscript_bytes = self._compress_with_ghostscript(original_bytes, preset)
            if ghostscript_bytes is not None:
                return ghostscript_bytes if len(ghostscript_bytes) < len(original_bytes) else original_bytes

        return self._compress_with_python(original_bytes, preset)

    def _compress_with_python(self, original_bytes: bytes, preset: dict) -> bytes:
        reader = PdfReader(BytesIO(original_bytes))
        writer = PdfWriter()

        for page in reader.pages:
            try:
                page.compress_content_streams()
            except Exception:
                pass

            self._compress_page_images(page, preset["quality"], preset["scale"])
            writer.add_page(page)

        if hasattr(writer, "compress_identical_objects"):
            try:
                writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
            except Exception:
                pass

        writer.add_metadata(
            {
                "/Producer": "PDF Workbench",
                "/Creator": "PDF Workbench",
                "/Title": "",
                "/Author": "",
                "/Subject": "",
            }
        )

        output = BytesIO()
        writer.write(output)
        result = output.getvalue()
        return result if len(result) < len(original_bytes) else original_bytes

    def _compress_with_ghostscript(self, original_bytes: bytes, preset: dict) -> bytes | None:
        profile = preset.get("gs_profile")
        if not profile or not self._ghostscript_path:
            return None

        with tempfile.TemporaryDirectory(prefix="pdfwb-gs-") as temp_dir:
            input_path = Path(temp_dir) / "input.pdf"
            output_path = Path(temp_dir) / "output.pdf"
            input_path.write_bytes(original_bytes)

            command = [
                self._ghostscript_path,
                "-sDEVICE=pdfwrite",
                "-dCompatibilityLevel=1.4",
                "-dNOPAUSE",
                "-dQUIET",
                "-dBATCH",
                f"-dPDFSETTINGS={profile}",
                "-dDetectDuplicateImages=true",
                "-dCompressFonts=true",
                "-dSubsetFonts=true",
                f"-sOutputFile={output_path}",
                str(input_path),
            ]

            try:
                subprocess.run(command, check=True, capture_output=True, timeout=240)
            except Exception:
                return None

            if not output_path.exists():
                return None

            return output_path.read_bytes()

    def _get_compression_variants(self, file_path: str, original_bytes: bytes) -> list[dict]:
        stat = Path(file_path).stat()
        cache_key = f"{file_path}:{stat.st_mtime_ns}:{stat.st_size}"
        cached = self._compression_cache.get(cache_key)
        if cached is not None:
            return cached

        variants = []
        for key in PRESETS:
            compressed = self._compress_bytes(original_bytes, PRESETS[key])
            size_bytes = len(compressed)
            variants.append(
                {
                    "key": key,
                    "label": PRESETS[key]["label"],
                    "description": PRESETS[key]["description"],
                    "estimatedSizeBytes": size_bytes,
                    "reductionPercent": round(max(0, 1 - (size_bytes / len(original_bytes))) * 100, 1),
                    "bytes": compressed,
                }
            )

        self._compression_cache = {cache_key: variants}
        return variants

    def _compress_page_images(self, page, quality: int, scale: float) -> None:
        try:
            images = list(page.images)
        except Exception:
            return

        for image_file in images:
            try:
                pil_image = image_file.image
                pil_image.load()
                if pil_image.mode not in ("RGB", "L"):
                    pil_image = pil_image.convert("RGB")
                if scale < 1.0:
                    width = max(1, int(pil_image.width * scale))
                    height = max(1, int(pil_image.height * scale))
                    pil_image = pil_image.resize((width, height), Image.Resampling.LANCZOS)
                image_file.replace(pil_image, quality=quality, optimize=True)
            except Exception:
                continue

    def _page_has_visible_content(self, page) -> bool:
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

    def _downsample_grayscale(self, image: Image.Image, max_dimension: int = 220) -> Image.Image:
        if max(image.size) <= max_dimension:
            return image

        scale = max_dimension / max(image.size)
        resized = (
            max(1, int(image.width * scale)),
            max(1, int(image.height * scale)),
        )
        return image.resize(resized, Image.Resampling.BILINEAR)

    def _choose_preset(self, variants: list[dict], target_size_mb: float | None) -> dict:
        if target_size_mb is not None:
            target_bytes = int(target_size_mb * 1024 * 1024)
            below_target = [variant for variant in variants if variant["estimatedSizeBytes"] <= target_bytes]
            if below_target:
                winner = sorted(below_target, key=lambda item: item["estimatedSizeBytes"], reverse=True)[0]
                return {
                    "key": winner["key"],
                    "reason": f"Estimated to stay under the {target_size_mb:g} MB target without over-compressing more than needed.",
                }

            smallest = min(variants, key=lambda item: item["estimatedSizeBytes"])
            return {
                "key": smallest["key"],
                "reason": "The target looks aggressive, so the smallest available result is the safest starting point.",
            }

        balanced = next(item for item in variants if item["key"] == "balanced")
        if all(item["reductionPercent"] <= 0 for item in variants):
            return {
                "key": "keep_quality",
                "reason": "This PDF already looks fairly optimized, so the safest option is a mild rewrite only.",
                "note": "If you need much smaller files, scanned or image-heavy PDFs may need stronger native compression tooling later.",
            }
        return {
            "key": balanced["key"],
            "reason": "Balanced usually gives the best tradeoff between readability and file size.",
        }

    def _combine_notes(self, existing_note: str) -> str:
        notes = []
        if existing_note:
            notes.append(existing_note)
        if not self._ghostscript_path:
            notes.append(
                "Ghostscript is not installed, so this machine is using the lighter Python compressor. "
                "Installing Ghostscript will usually give stronger real-world PDF compression."
            )
        return " ".join(notes)

    def _find_ghostscript(self) -> str | None:
        env_path = os.getenv("GHOSTSCRIPT_PATH")
        if env_path and Path(env_path).exists():
            return env_path

        for name in ("gswin64c", "gswin32c", "gs"):
            resolved = shutil.which(name)
            if resolved:
                return resolved
        return None

    def _describe_target(self, original_size_bytes: int, variants: list[dict], target_size_mb: float | None) -> dict:
        if target_size_mb is None:
            return {"status": "none", "message": ""}

        target_bytes = int(target_size_mb * 1024 * 1024)
        if original_size_bytes <= target_bytes:
            return {
                "status": "already-under",
                "message": f"This PDF is already under {target_size_mb:g} MB, so heavy compression is not necessary.",
            }

        below_target = [variant for variant in variants if variant["estimatedSizeBytes"] <= target_bytes]
        if below_target:
            best = sorted(below_target, key=lambda item: item["estimatedSizeBytes"], reverse=True)[0]
            return {
                "status": "reachable",
                "message": f"The {best['label']} preset is estimated to stay under your {target_size_mb:g} MB target.",
            }

        smallest = min(variants, key=lambda item: item["estimatedSizeBytes"])
        return {
            "status": "unreachable",
            "message": (
                f"With the current local compressor, this file is not estimated to reach {target_size_mb:g} MB. "
                f"The smallest estimated result is {smallest['estimatedSizeBytes'] / (1024 * 1024):.1f} MB."
            ),
        }

    def _plan_item(self, identifier: str, label: str, pages: list[int]) -> dict:
        return {
            "id": identifier,
            "label": label,
            "pages": pages,
            "pageCount": len(pages),
            "pageSummary": ", ".join(str(page) for page in pages[:8]) + ("..." if len(pages) > 8 else ""),
        }

    def _pages_to_pdf_bytes(self, source_document: fitz.Document, pages: list[int]) -> bytes:
        subset = fitz.open()
        try:
            for page_number in pages:
                subset.insert_pdf(source_document, from_page=page_number - 1, to_page=page_number - 1)
            return subset.tobytes(deflate=True, garbage=3)
        finally:
            subset.close()

    def _document_cache_key(self, file_path: str) -> str:
        stat = Path(file_path).stat()
        return f"{file_path}:{stat.st_mtime_ns}:{stat.st_size}"

    def _build_watermark_overlay(self, width: float, height: float, text: str, opacity: float, position: str) -> bytes:
        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=(width, height))
        pdf.setFillGray(0.7)
        try:
            pdf.setFillAlpha(opacity)
        except AttributeError:
            pass
        pdf.setFont("Helvetica-Bold", 48)

        if position == "diagonal":
            pdf.saveState()
            pdf.translate(width / 2, height / 2)
            pdf.rotate(45)
            pdf.drawCentredString(0, 0, text)
            pdf.restoreState()
        else:
            pdf.drawCentredString(width / 2, height / 2, text)

        pdf.save()
        return buffer.getvalue()
