from __future__ import annotations

from datetime import datetime, UTC
from io import BytesIO
from pathlib import Path
import shutil

from flask import Blueprint, current_app, jsonify, request, send_file

from ..scoring import compute_score
from ..utils.parsing import parse_page_spec, parse_positive_float


api_bp = Blueprint("api", __name__)


def _store():
    return current_app.extensions["document_store"]


def _pdf():
    return current_app.extensions["pdf_service"]


def _versions():
    return current_app.extensions["version_store"]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _version_operation_color(operation: str) -> str:
    return {
        "merge": "green",
        "split": "blue",
        "compress": "indigo",
        "rotate": "purple",
        "watermark": "orange",
        "remove-blank": "red",
        "delete-pages": "red",
        "rearrange": "yellow",
        "restore": "gray",
        "upload": "gray",
    }.get(operation, "gray")


def _record_document_upload(record):
    details = _pdf().inspect_document(record.path, record.original_name, record.size_bytes)
    score = _safe_score(record.document_id, record.path, include_candidate=False)
    version = _versions().ensure_initial_version(
        document_id=record.document_id,
        file_path=record.path,
        created_at=_utc_now(),
        file_size=record.size_bytes,
        page_count=details["pageCount"],
        score=score,
    )
    return {**record.to_dict(), **details, "currentVersionNumber": version["versionNumber"], "currentScore": version["score"]}


def _safe_score(document_id: str, file_path: str, include_candidate: bool = True) -> dict | None:
    try:
        existing_paths = _versions().get_version_paths(document_id)
        all_paths = [*existing_paths, file_path] if include_candidate else existing_paths or [file_path]
        return compute_score(file_path, all_paths)
    except Exception:
        return None


def _register_new_version(record, pdf_bytes: bytes, operation: str, note: str | None):
    next_version = _versions().next_version_number(record.document_id)
    output_path = _pdf().write_output_file(
        document_id=record.document_id,
        source_name=record.original_name,
        version_number=next_version,
        operation=operation,
        pdf_bytes=pdf_bytes,
    )
    file_size = Path(output_path).stat().st_size
    page_count = _pdf().count_pages(output_path)
    score = _safe_score(record.document_id, output_path)
    version = _versions().create_version(
        document_id=record.document_id,
        version_number=next_version,
        file_path=output_path,
        operation=operation,
        note=note or "",
        created_at=_utc_now(),
        file_size=file_size,
        page_count=page_count,
        score=score,
    )
    updated = _store().update_current_file(record.document_id, output_path)
    details = _pdf().inspect_document(output_path, record.original_name, file_size, page_count=page_count)
    return {
        "document": {
            **updated.to_dict(),
            **details,
            "currentVersionNumber": version["versionNumber"],
            "currentScore": version["score"],
        },
        "version": _decorate_version(version),
        "outputPath": output_path,
        "pageCount": page_count,
    }


def _send_pdf_download(pdf_bytes: bytes, source_name: str, suffix: str):
    filename = f"{Path(source_name).stem}-{suffix}.pdf"
    return send_file(
        BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


def _decorate_version(version: dict) -> dict:
    return {
        **version,
        "operationColor": _version_operation_color(version["operation"]),
    }


@api_bp.get("/health")
def health():
    return jsonify({"ok": True})


@api_bp.post("/documents")
def upload_document():
    file = request.files.get("pdf")
    if not file:
        return jsonify({"error": "Upload a PDF file first."}), 400

    try:
        record = _store().save(file)
        document = _record_document_upload(record)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"document": document})


@api_bp.get("/documents/<document_id>/score")
def get_document_score(document_id: str):
    record = _store().get(document_id)
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    raw_version = request.args.get("version")
    try:
        version_number = int(raw_version) if raw_version else _versions().get_latest_version(document_id)["versionNumber"]
    except Exception:
        return jsonify({"error": "Choose a valid version number."}), 400

    version = _versions().get_version(document_id, version_number)
    if not version:
        return jsonify({"error": "That version could not be found."}), 404

    if version["score"] is None:
        score = _safe_score(document_id, version["filePath"], include_candidate=False)
        version = _versions().update_score(document_id, version_number, score)

    return jsonify({"score": version["score"]})


@api_bp.post("/merge")
def merge_documents():
    files = request.files.getlist("pdfs")
    if len(files) < 2:
        return jsonify({"error": "Upload at least two PDF files to merge."}), 400

    response = _pdf().merge_documents(files)
    return send_file(
        response.stream,
        mimetype=response.mime_type,
        as_attachment=True,
        download_name=response.filename,
    )


@api_bp.post("/split/plan")
def split_plan():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        plan = _pdf().build_split_plan(
            record.path,
            mode=payload.get("mode", "all_pages"),
            page_numbers=payload.get("pageNumbers", ""),
            remove_pages=payload.get("removePages", ""),
            custom_ranges=payload.get("customRanges", ""),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({"plan": plan})


@api_bp.post("/split/download")
def split_download():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        response = _pdf().download_split_outputs(
            record.path,
            source_name=record.original_name,
            mode=payload.get("mode", "all_pages"),
            page_numbers=payload.get("pageNumbers", ""),
            remove_pages=payload.get("removePages", ""),
            custom_ranges=payload.get("customRanges", ""),
            selected_ids=payload.get("selectedIds") or [],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return send_file(
        response.stream,
        mimetype=response.mime_type,
        as_attachment=True,
        download_name=response.filename,
    )


@api_bp.post("/compress/analyze")
def compress_analyze():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        target_size_mb = parse_positive_float(payload.get("targetSizeMb"))
        result = _pdf().analyze_compression(record.path, record.original_name, target_size_mb)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@api_bp.post("/compress/download")
def compress_download():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        target_size_mb = parse_positive_float(payload.get("targetSizeMb"))
        preset = payload.get("preset", "balanced")
        response = _pdf().download_compressed_document(
            record.path,
            source_name=record.original_name,
            preset_key=preset,
            target_size_mb=target_size_mb,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return send_file(
        response.stream,
        mimetype=response.mime_type,
        as_attachment=True,
        download_name=response.filename,
    )


@api_bp.post("/operations/compress")
def compress_operation():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        target_size_mb = parse_positive_float(payload.get("targetSizeMb"))
        selected = _pdf().select_compression_variant(record.path, payload.get("preset", "balanced"), target_size_mb)
        result = _register_new_version(record, selected["bytes"], "compress", payload.get("note"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(result)


@api_bp.post("/operations/rotate")
def rotate_operation():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        pages = payload.get("pages") or parse_page_spec(payload.get("pageSpec", ""), _pdf().count_pages(record.path))
        angle = int(payload.get("angle", 0))
        pdf_bytes = _pdf().rotate_pages(record.path, pages, angle)
        result = _register_new_version(record, pdf_bytes, "rotate", payload.get("note"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(result)


@api_bp.post("/operations/rotate/download")
def rotate_download():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        pages = payload.get("pages") or parse_page_spec(payload.get("pageSpec", ""), _pdf().count_pages(record.path))
        angle = int(payload.get("angle", 0))
        pdf_bytes = _pdf().rotate_pages(record.path, pages, angle)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return _send_pdf_download(pdf_bytes, record.original_name, "rotated")


@api_bp.post("/operations/watermark")
def watermark_operation():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        text = payload.get("text", "")
        opacity = float(payload.get("opacity", 0.3))
        position = payload.get("position", "diagonal")
        pdf_bytes = _pdf().apply_watermark(record.path, text, opacity, position)
        result = _register_new_version(record, pdf_bytes, "watermark", payload.get("note"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(result)


@api_bp.post("/operations/watermark/download")
def watermark_download():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        text = payload.get("text", "")
        opacity = float(payload.get("opacity", 0.3))
        position = payload.get("position", "diagonal")
        pdf_bytes = _pdf().apply_watermark(record.path, text, opacity, position)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return _send_pdf_download(pdf_bytes, record.original_name, "watermarked")


@api_bp.post("/operations/remove-blank/preview")
def remove_blank_preview():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        threshold = float(payload.get("threshold", 0.95))
        result = _pdf().preview_blank_pages(record.path, threshold)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(result)


@api_bp.post("/operations/remove-blank")
def remove_blank_operation():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        pages_to_remove = [int(page) for page in (payload.get("pagesToRemove") or [])]
        pdf_bytes, new_page_count = _pdf().remove_pages(record.path, pages_to_remove)
        result = _register_new_version(record, pdf_bytes, "remove-blank", payload.get("note"))
        result["pagesRemoved"] = len(pages_to_remove)
        result["newPageCount"] = new_page_count
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(result)


@api_bp.post("/operations/remove-blank/download")
def remove_blank_download():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        pages_to_remove = [int(page) for page in (payload.get("pagesToRemove") or [])]
        pdf_bytes, _ = _pdf().remove_pages(record.path, pages_to_remove)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return _send_pdf_download(pdf_bytes, record.original_name, "blank-pages-removed")


@api_bp.post("/operations/delete-pages")
def delete_pages_operation():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        pages = payload.get("pages")
        if isinstance(pages, str):
            pages = parse_page_spec(pages, _pdf().count_pages(record.path))
        else:
            pages = [int(page) for page in (pages or [])]
        pdf_bytes, new_page_count = _pdf().remove_pages(record.path, pages)
        result = _register_new_version(record, pdf_bytes, "delete-pages", payload.get("note"))
        result["newPageCount"] = new_page_count
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(result)


@api_bp.post("/operations/delete-pages/download")
def delete_pages_download():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        pages = payload.get("pages")
        if isinstance(pages, str):
            pages = parse_page_spec(pages, _pdf().count_pages(record.path))
        else:
            pages = [int(page) for page in (pages or [])]
        pdf_bytes, _ = _pdf().remove_pages(record.path, pages)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return _send_pdf_download(pdf_bytes, record.original_name, "pages-deleted")


@api_bp.post("/operations/rearrange")
def rearrange_operation():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        page_order = [int(page) for page in (payload.get("pageOrder") or [])]
        pdf_bytes = _pdf().rearrange_pages(record.path, page_order)
        result = _register_new_version(record, pdf_bytes, "rearrange", payload.get("note"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(result)


@api_bp.post("/operations/rearrange/download")
def rearrange_download():
    payload = request.get_json(silent=True) or {}
    record = _store().get(payload.get("documentId"))
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    try:
        page_order = [int(page) for page in (payload.get("pageOrder") or [])]
        pdf_bytes = _pdf().rearrange_pages(record.path, page_order)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return _send_pdf_download(pdf_bytes, record.original_name, "rearranged")


@api_bp.get("/versions/<document_id>")
def get_versions(document_id: str):
    if not _store().get(document_id):
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404
    versions = [_decorate_version(version) for version in _versions().list_versions(document_id)]
    return jsonify({"versions": versions})


@api_bp.get("/versions/<document_id>/<int:version_number>/file")
def get_version_file(document_id: str, version_number: int):
    version = _versions().get_version(document_id, version_number)
    if not version:
        return jsonify({"error": "That version could not be found."}), 404
    return send_file(version["filePath"], mimetype="application/pdf", as_attachment=False)


@api_bp.post("/versions/<document_id>/<int:version_number>/restore")
def restore_version(document_id: str, version_number: int):
    record = _store().get(document_id)
    if not record:
        return jsonify({"error": "That uploaded document is no longer available. Please upload it again."}), 404

    source_version = _versions().get_version(document_id, version_number)
    if not source_version:
        return jsonify({"error": "That version could not be found."}), 404

    try:
        next_version = _versions().next_version_number(document_id)
        output_path = Path(
            _pdf().write_output_file(
                document_id=document_id,
                source_name=record.original_name,
                version_number=next_version,
                operation="restore",
                pdf_bytes=Path(source_version["filePath"]).read_bytes(),
            )
        )
        version = _versions().create_version(
            document_id=document_id,
            version_number=next_version,
            file_path=str(output_path),
            operation="restore",
            note=f"Restored from version {version_number}",
            created_at=_utc_now(),
            file_size=output_path.stat().st_size,
            page_count=_pdf().count_pages(str(output_path)),
            score=_safe_score(document_id, str(output_path)),
        )
        updated = _store().update_current_file(document_id, str(output_path))
        details = _pdf().inspect_document(
            str(output_path),
            record.original_name,
            output_path.stat().st_size,
            page_count=version["pageCount"],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(
        {
            "document": {
                **updated.to_dict(),
                **details,
                "currentVersionNumber": version["versionNumber"],
                "currentScore": version["score"],
            },
            "version": _decorate_version(version),
        }
    )


@api_bp.post("/versions/<document_id>/<int:version_number>/note")
def update_version_note(document_id: str, version_number: int):
    payload = request.get_json(silent=True) or {}
    version = _versions().update_note(document_id, version_number, (payload.get("note") or "").strip())
    if not version:
        return jsonify({"error": "That version could not be found."}), 404
    return jsonify({"version": _decorate_version(version)})
