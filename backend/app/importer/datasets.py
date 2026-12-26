"""Streaming dataset discovery, inspection, compatibility, and preview."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import PurePosixPath
from typing import Any, Iterator

from app.core.errors import AppError
from app.importer.scanner import SourceAccess

TEXT_FIELD_CANDIDATES = (
    "text",
    "content",
    "document",
    "sentence",
    "prompt",
    "completion",
    "body",
    "input",
)
SPLIT_VALUES = ("train", "validation", "test")
SUPPORTED_DATASET_FORMATS = ("jsonl", "json", "txt", "csv")
PREVIEW_BATCH_SIZE = 256


def sanitize_identifier(value: str, *, prefix: str = "imported", max_length: int = 40) -> str:
    raw = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
    if not raw:
        raw = prefix
    if not raw[0].isalnum():
        raw = f"{prefix}-{raw}"
    raw = raw[:max_length].rstrip("-")
    return raw or prefix


def sanitize_version(value: Any, *, default: str = "v1") -> str:
    if value is None:
        return default
    text = str(value).strip()
    if not text:
        return default
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip(".-_")
    if not cleaned or not cleaned[0].isalnum():
        cleaned = f"v{cleaned}" if cleaned else default
    return cleaned[:24]


def infer_split(rel_path: str) -> str | None:
    parts = [part.lower() for part in PurePosixPath(rel_path).parts]
    tokens: list[str] = []
    for part in parts:
        tokens.extend(piece for piece in re.split(r"[^a-z0-9]+", part) if piece)
    joined = set(tokens)
    if joined & {"validation", "valid", "val", "dev"}:
        return "validation"
    if joined & {"test", "eval"}:
        return "test"
    if "train" in joined or "training" in joined:
        return "train"
    return None


def _pick_text(obj: Any, text_field: str | None) -> tuple[str | None, str | None, str | None]:
    """Return (text, split, error_message)."""

    if isinstance(obj, str):
        return obj, None, None
    if not isinstance(obj, dict):
        return None, None, "Record is not a string or JSON object."
    split_value = obj.get("split")
    if split_value is None and isinstance(obj.get("metadata"), dict):
        split_value = obj["metadata"].get("split")
    split = str(split_value).strip().lower() if isinstance(split_value, str) else None
    if split not in SPLIT_VALUES:
        split = None
    if text_field:
        if text_field not in obj:
            return None, split, f"Configured text field '{text_field}' is missing."
        value = obj.get(text_field)
    else:
        value = None
        for candidate in TEXT_FIELD_CANDIDATES:
            if candidate in obj and isinstance(obj[candidate], str):
                value = obj[candidate]
                break
        if value is None:
            return None, split, "No supported text field was found in the record."
    if not isinstance(value, str):
        return None, split, "Text field is not a string."
    return value, split, None


def _record(line_no: int, text: str | None, split: str | None, error: str | None) -> dict[str, Any]:
    if error is not None:
        return {"line_no": line_no, "text": None, "split": split, "error": error, "empty": False}
    if text is None or not text.strip():
        return {"line_no": line_no, "text": None, "split": split, "error": None, "empty": True}
    return {"line_no": line_no, "text": text, "split": split, "error": None, "empty": False}


class DatasetReadError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _iter_text_lines(access: SourceAccess, rel_path: str) -> Iterator[str]:
    with access.open_binary(rel_path) as handle:
        wrapper = io.TextIOWrapper(handle, encoding="utf-8", errors="strict", newline="")
        try:
            for line in wrapper:
                yield line
        finally:
            try:
                wrapper.detach()
            except Exception:
                pass


def iter_dataset_records(
    access: SourceAccess,
    rel_path: str,
    fmt: str,
    *,
    text_field: str | None = None,
    default_split: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield parsed records one at a time. Original data is never changed."""

    fmt = fmt.lower()
    if fmt == "txt":
        try:
            for line_no, line in enumerate(_iter_text_lines(access, rel_path), start=1):
                yield _record(line_no, line.rstrip("\r\n"), default_split, None)
        except UnicodeDecodeError:
            raise DatasetReadError("The TXT dataset is not valid UTF-8 text.") from None
        return
    if fmt == "jsonl":
        line_no = 0
        try:
            for raw_line in _iter_text_lines(access, rel_path):
                line_no += 1
                stripped = raw_line.strip()
                if not stripped:
                    yield _record(line_no, None, default_split, None)
                    yield {"_empty": True, "line_no": line_no}
                    continue
                try:
                    obj = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    yield {
                        "line_no": line_no,
                        "text": None,
                        "split": default_split,
                        "error": f"Invalid JSON on line {line_no}: {exc.msg}.",
                        "empty": False,
                    }
                    continue
                text, split, error = _pick_text(obj, text_field)
                yield _record(line_no, text, split or default_split, error)
        except UnicodeDecodeError:
            raise DatasetReadError("The JSONL dataset is not valid UTF-8 text.") from None
        return
    if fmt == "csv":
        try:
            with access.open_binary(rel_path) as handle:
                wrapper = io.TextIOWrapper(handle, encoding="utf-8", errors="strict", newline="")
                try:
                    reader = csv.DictReader(wrapper)
                    fieldnames = reader.fieldnames or []
                    selected = text_field
                    if selected is None:
                        selected = next((name for name in TEXT_FIELD_CANDIDATES if name in fieldnames), None)
                    if not selected or selected not in fieldnames:
                        raise DatasetReadError(
                            "CSV dataset has no supported text column. Provide dataset metadata text_field."
                        )
                    for index, row in enumerate(reader, start=2):
                        if row is None:
                            continue
                        value = row.get(selected)
                        split_raw = (row.get("split") or "").strip().lower() if isinstance(row.get("split"), str) else ""
                        split = split_raw if split_raw in SPLIT_VALUES else default_split
                        if value is None or not isinstance(value, str):
                            yield {
                                "line_no": index,
                                "text": None,
                                "split": split,
                                "error": f"Row {index} has no value for text column '{selected}'.",
                                "empty": False,
                            }
                            continue
                        yield _record(index, value, split, None)
                finally:
                    try:
                        wrapper.detach()
                    except Exception:
                        pass
        except UnicodeDecodeError:
            raise DatasetReadError("The CSV dataset is not valid UTF-8 text.") from None
        return
    if fmt == "json":
        data = access.read_bytes(rel_path)
        try:
            payload = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DatasetReadError(f"The JSON dataset is not valid UTF-8 JSON ({exc}).") from None
        items: list[Any]
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            collection = None
            for key in ("records", "documents", "data", "examples"):
                if isinstance(payload.get(key), list):
                    collection = payload[key]
                    break
            if collection is not None:
                items = collection
            elif any(key in payload for key in TEXT_FIELD_CANDIDATES) or text_field:
                items = [payload]
            else:
                raise DatasetReadError(
                    "The JSON dataset object has no records/documents/data array and no supported text field."
                )
        else:
            raise DatasetReadError("The JSON dataset must be an array or object of records.")
        for index, item in enumerate(items, start=1):
            text, split, error = _pick_text(item, text_field)
            yield _record(index, text, split or default_split, error)
        return
    if fmt == "parquet":
        try:
            import pyarrow.parquet as pq  # type: ignore
        except Exception:
            raise DatasetReadError(
                "Parquet datasets require the optional 'pyarrow' dependency, which is not installed in this workspace."
            ) from None
        try:
            temp = None
            if access.kind == "archive":
                from app.importer.weights import _spool_to_temp

                temp = _spool_to_temp(access, rel_path, access.limits.max_file_bytes)
                source = str(temp)
            else:
                source = str(access._safe_disk_path(rel_path))
            parquet = pq.ParquetFile(source)
            fields = [field.name for field in parquet.schema_arrow]
            selected = text_field or next((name for name in TEXT_FIELD_CANDIDATES if name in fields), None)
            if not selected or selected not in fields:
                raise DatasetReadError(
                    "Parquet dataset has no supported text column. Provide dataset metadata text_field."
                )
            index = 0
            for batch in parquet.iter_batches(batch_size=1024):
                rows = batch.to_pylist()
                for row in rows:
                    index += 1
                    if "split" in row and isinstance(row.get("split"), str) and row["split"].lower() in SPLIT_VALUES:
                        split = row["split"].lower()
                    else:
                        split = default_split
                    value = row.get(selected)
                    if not isinstance(value, str):
                        yield {
                            "line_no": index,
                            "text": None,
                            "split": split,
                            "error": f"Parquet row {index} has no string value for '{selected}'.",
                            "empty": False,
                        }
                    else:
                        yield _record(index, value, split, None)
        except DatasetReadError:
            raise
        except Exception:
            raise DatasetReadError("The Parquet dataset could not be read by pyarrow.") from None
        finally:
            if access.kind == "archive" and temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except Exception:
                    pass
        return
    raise DatasetReadError(f"Unsupported dataset format '{fmt}'.")


def _format_from_path(rel: str) -> str:
    return PurePosixPath(rel).suffix.lower().lstrip(".")


def discover_dataset_groups(
    access: SourceAccess, inventory: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Group dataset files using optional dataset metadata and split names."""

    inventory_map = {item["relative_path"]: item for item in inventory}
    dataset_files = [
        item["relative_path"]
        for item in inventory
        if item.get("file_type") == "dataset" and item.get("verification_status") != "rejected"
    ]
    groups: list[dict[str, Any]] = []
    warnings: list[str] = []
    referenced: set[str] = set()
    for item in inventory:
        if item.get("file_type") != "dataset_metadata":
            continue
        rel_meta = item["relative_path"]
        try:
            payload = json.loads(access.read_bytes(rel_meta).decode("utf-8"))
        except (AppError, UnicodeDecodeError, json.JSONDecodeError):
            warnings.append(f"Dataset metadata file '{rel_meta}' is not valid UTF-8 JSON and was ignored.")
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get("datasets"), list):
            continue
        base_dir = PurePosixPath(rel_meta).parent
        for index, entry in enumerate(payload["datasets"]):
            if not isinstance(entry, dict):
                warnings.append(f"Dataset metadata entry {index} in '{rel_meta}' is not an object.")
                continue
            identifier = sanitize_identifier(
                str(entry.get("identifier") or entry.get("name") or f"dataset-{index + 1}"),
                prefix="dataset",
            )
            name = str(entry.get("name") or identifier)[:80]
            version = sanitize_version(entry.get("version"))
            text_field = entry.get("text_field") if isinstance(entry.get("text_field"), str) else None
            files_payload: list[dict[str, Any]] = []
            splits = entry.get("splits")
            if isinstance(splits, dict):
                for split_name, file_value in splits.items():
                    if split_name not in SPLIT_VALUES or not isinstance(file_value, str):
                        warnings.append(
                            f"Dataset '{identifier}' has an invalid split entry '{split_name}' in '{rel_meta}'."
                        )
                        continue
                    files_payload.append({"path": file_value, "split": split_name})
            elif isinstance(entry.get("files"), list):
                for file_entry in entry["files"]:
                    if isinstance(file_entry, str):
                        files_payload.append({"path": file_entry, "split": infer_split(file_entry)})
                    elif isinstance(file_entry, dict) and isinstance(file_entry.get("path"), str):
                        split = file_entry.get("split")
                        files_payload.append(
                            {
                                "path": file_entry["path"],
                                "split": split if split in SPLIT_VALUES else infer_split(file_entry["path"]),
                            }
                        )
            files: list[dict[str, Any]] = []
            for file_entry in files_payload:
                raw_path = file_entry["path"].replace("\\", "/")
                candidate = raw_path.lstrip("/")
                if ".." in PurePosixPath(candidate).parts:
                    warnings.append(f"Dataset '{identifier}' references an unsafe path '{raw_path[:80]}'.")
                    continue
                if candidate not in inventory_map and str(base_dir) not in ("", "."):
                    joined = (base_dir / candidate).as_posix()
                    if joined in inventory_map:
                        candidate = joined
                if candidate not in inventory_map or candidate not in dataset_files:
                    warnings.append(
                        f"Dataset '{identifier}' references '{raw_path[:80]}', which was not found in the source inventory."
                    )
                    continue
                fmt = _format_from_path(candidate)
                files.append(
                    {
                        "path": candidate,
                        "split": file_entry["split"],
                        "format": fmt,
                        "sha256": inventory_map[candidate].get("sha256"),
                        "size_bytes": inventory_map[candidate].get("size_bytes"),
                    }
                )
                referenced.add(candidate)
            if files:
                groups.append(
                    {
                        "identifier": identifier,
                        "name": name,
                        "version": version,
                        "text_field": text_field,
                        "files": files,
                        "source_metadata_path": rel_meta,
                        "warnings": [],
                    }
                )
            else:
                warnings.append(f"Dataset '{identifier}' in '{rel_meta}' has no usable source files.")
    for rel in dataset_files:
        if rel in referenced:
            continue
        pure = PurePosixPath(rel)
        stem = pure.stem
        # If the filename is only a split name, use the parent folder for identity.
        if stem.lower() in ("train", "training", "valid", "validation", "val", "test", "eval"):
            parent_stem = pure.parent.name if pure.parent.name not in ("", ".") else "dataset"
            base = f"{parent_stem}-{stem}"
        else:
            base = stem
        groups.append(
            {
                "identifier": sanitize_identifier(base, prefix="dataset"),
                "name": base[:80],
                "version": "v1",
                "text_field": None,
                "files": [
                    {
                        "path": rel,
                        "split": infer_split(rel),
                        "format": _format_from_path(rel),
                        "sha256": inventory_map[rel].get("sha256"),
                        "size_bytes": inventory_map[rel].get("size_bytes"),
                    }
                ],
                "source_metadata_path": None,
                "warnings": [],
            }
        )
    # Keep identifiers unique by suffixing duplicates.
    used: dict[str, int] = {}
    for group in groups:
        base = group["identifier"]
        used[base] = used.get(base, 0) + 1
        if used[base] > 1:
            group["identifier"] = sanitize_identifier(f"{base}-{used[base]}", prefix="dataset")
    return groups, warnings


def preview_datasets(
    access: SourceAccess,
    inventory: list[dict[str, Any]],
    *,
    tokenizer: dict[str, Any] | None,
    tokenizer_bytes: bytes | None,
    architecture: dict[str, Any] | None,
    training_config: dict[str, Any] | None,
) -> dict[str, Any]:
    groups, discovery_warnings = discover_dataset_groups(access, inventory)
    tokenizer_ready = bool(tokenizer and tokenizer.get("compatibility") in ("Compatible", "Compatible with warnings") and tokenizer_bytes)
    encoder = None
    encoder_issue = None
    if tokenizer_ready:
        try:
            from app.engine.tokenizers import get_adapter

            adapter = get_adapter(str(tokenizer.get("algorithm")))
            encoder = adapter.open_batch_encoder(tokenizer_bytes)
        except Exception as exc:
            encoder = None
            encoder_issue = f"Verified tokenizer runtime could not encode dataset documents: {exc}"
    normalized_model = (architecture or {}).get("normalized_config") if architecture else None
    results: list[dict[str, Any]] = []
    inventory_map = {item["relative_path"]: item for item in inventory}
    for group in groups:
        warnings = list(group.get("warnings") or [])
        issues: list[str] = []
        record_count = duplicate_count = malformed_count = empty_count = 0
        char_count = token_count = 0
        tokenized = encoder is not None
        split_counts: dict[str, int] = {}
        max_doc_tokens = 0
        long_document_count = 0
        seen_hashes: set[str] = set()
        formats = {file_entry["format"] for file_entry in group["files"]}
        file_reports: list[dict[str, Any]] = []
        context_limit = int(normalized_model["context_length"]) if isinstance(normalized_model, dict) else None
        format_ok = True
        for file_entry in group["files"]:
            rel = file_entry["path"]
            fmt = file_entry["format"]
            if fmt not in SUPPORTED_DATASET_FORMATS and fmt != "parquet":
                format_ok = False
                issues.append(f"Unsupported dataset format '{fmt}' in '{rel}'.")
                file_reports.append({"path": rel, "split": file_entry["split"], "status": "incompatible", "issues": [f"Unsupported format '{fmt}'."]})
                continue
            if len(formats) > 1 and "parquet" in formats:
                format_ok = False
                issues.append("Datasets mixing Parquet and other formats are not supported as one version.")
            batch_texts: list[str] = []
            file_records = 0
            file_errors: list[str] = []
            try:
                for row in iter_dataset_records(
                    access,
                    rel,
                    fmt,
                    text_field=group.get("text_field"),
                    default_split=file_entry.get("split"),
                ):
                    if row.get("_empty"):
                        continue
                    if row.get("error"):
                        malformed_count += 1
                        p_line = row.get("line_no")
                        message = f"{rel}:{p_line}: {row['error']}"
                        if len(issues) < 30 and message not in issues:
                            issues.append(message)
                        if len(file_errors) < 10:
                            file_errors.append(message)
                        continue
                    if row.get("empty"):
                        empty_count += 1
                        continue
                    text = row["text"]
                    record_count += 1
                    file_records += 1
                    char_count += len(text)
                    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    if digest in seen_hashes:
                        duplicate_count += 1
                    else:
                        seen_hashes.add(digest)
                    split = row.get("split") or "unspecified"
                    split_counts[split] = split_counts.get(split, 0) + 1
                    if encoder is not None:
                        batch_texts.append(text)
                        if len(batch_texts) >= PREVIEW_BATCH_SIZE:
                            try:
                                encoded_batches = encoder.encode_batch_ids(batch_texts)
                                for ids in encoded_batches:
                                    length = len(ids)
                                    token_count += length
                                    max_doc_tokens = max(max_doc_tokens, length)
                                    if context_limit is not None and length > context_limit:
                                        long_document_count += 1
                            except Exception as exc:
                                tokenized = False
                                encoder = None
                                token_count = 0
                                max_doc_tokens = 0
                                long_document_count = 0
                                warnings.append(f"Tokenizer failed while encoding '{rel}': {exc}")
                                batch_texts = []
                                break
                            batch_texts = []
                if encoder is not None and batch_texts:
                    try:
                        encoded_batches = encoder.encode_batch_ids(batch_texts)
                        for ids in encoded_batches:
                            length = len(ids)
                            token_count += length
                            max_doc_tokens = max(max_doc_tokens, length)
                            if context_limit is not None and length > context_limit:
                                long_document_count += 1
                    except Exception as exc:
                        tokenized = False
                        encoder = None
                        token_count = 0
                        max_doc_tokens = 0
                        long_document_count = 0
                        warnings.append(f"Tokenizer failed while encoding '{rel}': {exc}")
            except DatasetReadError as exc:
                format_ok = False
                issues.append(f"{rel}: {exc.message}")
                file_reports.append({"path": rel, "split": file_entry.get("split"), "status": "incompatible", "issues": [exc.message]})
                inv_item = inventory_map.get(rel)
                if inv_item is not None:
                    from app.importer.scanner import update_inventory

                    update_inventory(
                        inventory,
                        rel,
                        compatibility="Incompatible",
                        verification_status="failed",
                        add_issues=[exc.message],
                    )
                continue
            except AppError as exc:
                format_ok = False
                issues.append(f"{rel}: {exc.message}")
                file_reports.append({"path": rel, "split": file_entry.get("split"), "status": "incompatible", "issues": [exc.message]})
                continue
            file_reports.append(
                {
                    "path": rel,
                    "split": file_entry.get("split"),
                    "format": fmt,
                    "sha256": file_entry.get("sha256"),
                    "size_bytes": file_entry.get("size_bytes"),
                    "record_count": file_records,
                    "status": "inspected",
                    "issues": file_errors,
                }
            )
        if malformed_count:
            warnings.append(f"{malformed_count} malformed record(s) were detected and preserved in diagnostics (not removed).")
        if duplicate_count:
            warnings.append(f"{duplicate_count} duplicate record(s) were detected; duplicates are kept.")
        if empty_count:
            warnings.append(f"{empty_count} empty record(s) were detected; they are counted but not stored as text records.")
        if long_document_count:
            warnings.append(
                f"{long_document_count} document(s) exceed the model context length of {context_limit} tokens."
            )
        if encoder_issue:
            warnings.append(encoder_issue)
        # Compatibility rules are based on the actually available data and artifacts.
        model_mismatch: list[str] = []
        if tokenized and isinstance(normalized_model, dict):
            model_tokenizer = normalized_model.get("tokenizer") or {}
            if tokenizer and tokenizer.get("algorithm") != model_tokenizer.get("kind"):
                model_mismatch.append(
                    f"Tokenizer algorithm '{tokenizer.get('algorithm')}' does not match the model's required '{model_tokenizer.get('kind')}'."
                )
            if tokenizer and int(tokenizer.get("vocab_size") or 0) > int(normalized_model.get("vocab_size") or 0):
                model_mismatch.append("Tokenizer vocabulary is larger than the model's vocabulary size.")
        if training_config and isinstance(normalized_model, dict):
            seq_len = training_config.get("sequence_length")
            if isinstance(seq_len, int) and seq_len > int(normalized_model.get("context_length") or 0):
                model_mismatch.append(
                    f"Training sequence_length {seq_len} exceeds the model context_length {normalized_model.get('context_length')}."
                )
        if not format_ok or record_count <= 0:
            compatibility = "Incompatible"
            if record_count <= 0 and format_ok:
                issues.append("The dataset contains no usable text records.")
        elif model_mismatch:
            compatibility = "Incompatible"
            issues.extend(model_mismatch)
        elif not tokenized or not isinstance(normalized_model, dict):
            compatibility = "Unverified"
            if not tokenized:
                warnings.append("Actual token counts and compatibility are unverified because no verified tokenizer was available.")
            if not isinstance(normalized_model, dict):
                warnings.append("Model vocabulary/context compatibility is unverified because no valid architecture configuration was available.")
        elif malformed_count or duplicate_count or long_document_count or warnings:
            compatibility = "Compatible with warnings"
        else:
            compatibility = "Compatible"
        inv_status = "verified" if compatibility in ("Compatible", "Compatible with warnings") else ("failed" if compatibility == "Incompatible" else "checksum_verified")
        for file_entry in group["files"]:
            rel = file_entry["path"]
            if rel in inventory_map:
                from app.importer.scanner import update_inventory

                update_inventory(
                    inventory,
                    rel,
                    compatibility=compatibility,
                    verification_status=inv_status,
                    add_issues=issues[:5],
                )
        split_manifest = (
            {name: count for name, count in split_counts.items() if name in SPLIT_VALUES}
            if any(name in SPLIT_VALUES for name in split_counts)
            else None
        )
        results.append(
            {
                "identifier": group["identifier"],
                "name": group["name"],
                "version": group["version"],
                "text_field": group.get("text_field"),
                "files": file_reports,
                "source_metadata_path": group.get("source_metadata_path"),
                "format": next(iter(formats)) if len(formats) == 1 else "mixed",
                "record_count": record_count,
                "duplicate_count": duplicate_count,
                "malformed_count": malformed_count,
                "empty_count": empty_count,
                "char_count": char_count,
                "token_count": token_count if tokenized else None,
                "token_count_method": "verified_tokenizer_encode" if tokenized else None,
                "max_document_tokens": max_doc_tokens if tokenized else None,
                "split_counts": split_counts,
                "split_manifest": split_manifest,
                "compatibility": compatibility,
                "warnings": warnings,
                "issues": issues,
            }
        )
    return {
        "available": bool(results),
        "groups": results,
        "warnings": discovery_warnings,
        "parquet_supported": _parquet_available(),
    }


def _parquet_available() -> bool:
    try:
        import pyarrow  # type: ignore  # noqa: F401

        return True
    except Exception:
        return False
