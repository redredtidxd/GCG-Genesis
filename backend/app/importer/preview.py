"""Compose the complete staged-import preview and compatibility report."""

from __future__ import annotations

from typing import Any

from app.importer.architecture import analyze_architecture
from app.importer.checkpoints import analyze_checkpoint_descriptors, inspect_safe_state_files
from app.importer.constants import IMPORTER_VERSION, UNEXUS_PROFILE, UNEXUS_PROVIDER
from app.importer.datasets import preview_datasets
from app.importer.metadata import analyze_tokenizer, analyze_training_config, analyze_training_history
from app.importer.scanner import SourceAccess, update_inventory
from app.importer.weights import analyze_serialization, analyze_weights

COMPATIBLE_STATES = ("Compatible", "Compatible with warnings")


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def build_preview(
    access: SourceAccess,
    inventory: list[dict[str, Any]],
    rejected: list[dict[str, Any]],
    stats: dict[str, Any],
    *,
    provider: str = UNEXUS_PROVIDER,
    project_identifier: str | None = None,
) -> dict[str, Any]:
    tokenizer, tokenizer_bytes = analyze_tokenizer(access, inventory)
    # Never persist raw tokenizer bytes or large vocabulary lists in the preview.
    tokenizer_report = dict(tokenizer)
    if isinstance(tokenizer_report.get("training_config"), dict):
        small = {
            key: value
            for key, value in dict(tokenizer_report["training_config"]).items()
            if key not in ("vocab", "vocab_entries", "tokens", "merges")
            and not (isinstance(value, (list, dict)) and len(value) > 64)
        }
        small["vocabulary_preserved_in_artifact"] = True
        tokenizer_report["training_config"] = small
    tokenizer_report.pop("imported_warnings", None)

    architecture = analyze_architecture(
        access,
        inventory,
        provider=provider,
        tokenizer_algorithm=tokenizer.get("algorithm") if tokenizer.get("compatibility") in COMPATIBLE_STATES else None,
        tokenizer_vocab_size=tokenizer.get("actual_vocab_size") if tokenizer.get("compatibility") in COMPATIBLE_STATES else None,
    )
    training_config = analyze_training_config(access, inventory)
    datasets = preview_datasets(
        access,
        inventory,
        tokenizer=tokenizer,
        tokenizer_bytes=tokenizer_bytes,
        architecture=architecture,
        training_config=training_config.get("normalized_config") if training_config.get("status") == "verified" else None,
    )
    checkpoint_descriptors = analyze_checkpoint_descriptors(access, inventory)
    weights = analyze_weights(
        access,
        inventory,
        model_config=architecture.get("normalized_config") if architecture.get("status", "").startswith("verified") else None,
        checkpoint_descriptors=checkpoint_descriptors["descriptors"],
    )
    serialization = analyze_serialization(access, inventory)
    history = analyze_training_history(access, inventory)

    weights_by_path = {entry["relative_path"]: entry for entry in weights.get("weights", [])}
    serialization_by_path = {entry["relative_path"]: entry for entry in serialization.get("files", [])}
    checkpoint_plans: list[dict[str, Any]] = []
    for descriptor in checkpoint_descriptors["descriptors"]:
        plan: dict[str, Any] = {
            "descriptor_path": descriptor["descriptor_path"],
            "checkpoint_type_requested": descriptor.get("checkpoint_type"),
            "trigger": descriptor.get("trigger"),
            "step": descriptor.get("step"),
            "epoch": descriptor.get("epoch"),
            "tokens_processed": descriptor.get("tokens_processed"),
            "weights": descriptor.get("weights"),
            "state": descriptor.get("state"),
            "state_tensors": descriptor.get("state_tensors"),
            "status": "incompatible",
            "converted_type": None,
            "resumable": False,
            "training_state_available": False,
            "issues": list(descriptor.get("issues", [])),
            "warnings": list(descriptor.get("warnings", [])),
        }
        weights_rel = descriptor.get("weights")
        if not weights_rel:
            checkpoint_plans.append(plan)
            continue
        weight_entry = weights_by_path.get(weights_rel)
        if weight_entry is not None:
            if not weight_entry.get("valid") or not weight_entry.get("loadable"):
                plan["issues"].append(
                    "Checkpoint weights failed safetensors/architecture validation: "
                    + "; ".join(weight_entry.get("issues", [])[:3])
                )
                checkpoint_plans.append(plan)
                continue
            weight_ready = True
        else:
            serial = serialization_by_path.get(weights_rel)
            ext = str(weights_rel).lower().rsplit(".", 1)[-1]
            if serial is not None and serial.get("safe_structure") and ext in ("pt", "pth", "ckpt"):
                plan["status"] = "inspection_only"
                plan["warnings"].append(
                    "PyTorch checkpoint weights were structurally inspected without executing pickle code. "
                    "Automatic conversion requires a safetensors weights export; the original file is preserved."
                )
            elif ext == "gckpt":
                plan["status"] = "inspection_only"
                plan["warnings"].append(
                    "Native Genesis checkpoint detected. Automatic re-registration is not performed because its manifest "
                    "belongs to another workspace; export its model weights as safetensors to import them."
                )
            else:
                plan["issues"].append("Checkpoint weights were rejected or are unsafe to convert.")
            checkpoint_plans.append(plan)
            continue
        if not weight_ready:
            checkpoint_plans.append(plan)
            continue
        requested = descriptor.get("checkpoint_type")
        if requested == "weights_only":
            plan["status"] = "weights_only"
            plan["converted_type"] = "weights_only"
            plan["resumable"] = False
            plan["warnings"].append(
                "Weights-only artifact: it can be used as a weights snapshot and cannot resume training."
            )
        else:
            state_check = inspect_safe_state_files(
                access, descriptor.get("state"), descriptor.get("state_tensors")
            )
            plan["state_inspection"] = {
                "available": state_check.get("available"),
                "valid": state_check.get("valid"),
                "resumable": state_check.get("resumable"),
                "tensor_count": state_check.get("tensor_count"),
                "tensor_refs": state_check.get("tensor_refs"),
                "issues": list(state_check.get("issues", [])),
                "warnings": list(state_check.get("warnings", [])),
            }
            raw_state = state_check.get("state") if isinstance(state_check.get("state"), dict) else None
            if state_check.get("valid") and state_check.get("resumable") and raw_state is not None:
                if (
                    descriptor.get("step") is not None
                    and int(raw_state.get("step", -1)) != int(descriptor["step"])
                ) or (
                    descriptor.get("epoch") is not None
                    and int(raw_state.get("epoch", -1)) != int(descriptor["epoch"])
                ):
                    plan["warnings"].append(
                        "Training state step/epoch does not match checkpoint metadata; only weights can be imported as weights-only."
                    )
                else:
                    plan["status"] = "full_resumable"
                    plan["converted_type"] = "full"
                    plan["resumable"] = True
                    plan["training_state_available"] = True
            else:
                plan["status"] = "weights_only_fallback"
                plan["converted_type"] = "weights_only"
                plan["resumable"] = False
                plan["training_state_available"] = False
                reasons = state_check.get("issues") or ["No complete safe full training state was available."]
                plan["warnings"].append(
                    "Full training state is unavailable or incomplete ("
                    + "; ".join(reasons[:3])
                    + "); the verified weights are imported as weights-only and can not resume training."
                )
        if plan["status"] in ("weights_only", "weights_only_fallback"):
            plan["warnings"].append("Resumability: false (weights-only).")
        update_inventory(
            inventory,
            descriptor["descriptor_path"],
            compatibility="Compatible with warnings" if plan["status"] in ("full_resumable", "weights_only", "weights_only_fallback") else "Unverified",
            verification_status="verified" if plan["status"] in ("full_resumable", "weights_only", "weights_only_fallback") else "checksum_verified",
            add_issues=plan["issues"],
            metadata={
                **dict(next((item.get("metadata") or {} for item in inventory if item.get("relative_path") == descriptor["descriptor_path"]), {})),
                "import_plan": plan["status"],
            },
        )
        checkpoint_plans.append(plan)

    components: dict[str, dict[str, Any]] = {
        "architecture": {
            "available": bool(architecture.get("available")),
            "status": architecture.get("status"),
            "compatibility": architecture.get("compatibility"),
            "importable": bool(architecture.get("status", "").startswith("verified") and architecture.get("normalized_config")),
            "issues": architecture.get("issues", []),
            "warnings": architecture.get("warnings", []),
        },
        "tokenizer": {
            "available": bool(tokenizer.get("available")),
            "status": tokenizer.get("status"),
            "compatibility": tokenizer.get("compatibility"),
            "importable": bool(tokenizer.get("available") and tokenizer.get("compatibility") in COMPATIBLE_STATES),
            "issues": tokenizer.get("issues", []),
            "warnings": tokenizer.get("warnings", []),
            "reason": "No tokenizer artifact discovered" if not tokenizer.get("available") else None,
        },
        "datasets": {
            "available": bool(datasets.get("groups")),
            "status": "verified" if datasets.get("groups") else "missing",
            "compatibility": (
                "Incompatible"
                if datasets.get("groups") and all(group.get("compatibility") == "Incompatible" for group in datasets["groups"])
                else "Unverified"
                if any(group.get("compatibility") == "Unverified" for group in datasets["groups"])
                else "Compatible with warnings"
                if any(group.get("compatibility") == "Compatible with warnings" for group in datasets["groups"])
                else "Compatible"
                if datasets.get("groups")
                else "Unverified"
            ),
            "importable": any(group.get("compatibility") != "Incompatible" and group.get("record_count", 0) > 0 for group in datasets.get("groups", [])),
            "issues": [issue for group in datasets.get("groups", []) for issue in group.get("issues", [])],
            "warnings": list(datasets.get("warnings", [])) + [warning for group in datasets.get("groups", []) for warning in group.get("warnings", [])],
        },
        "training_config": {
            "available": bool(training_config.get("available")),
            "status": training_config.get("status"),
            "compatibility": training_config.get("compatibility"),
            "importable": training_config.get("status") == "verified",
            "issues": training_config.get("issues", []),
            "warnings": training_config.get("warnings", []),
        },
        "weights": {
            "available": bool(weights.get("weights")),
            "status": "verified" if any(entry.get("loadable") for entry in weights.get("weights", [])) else "missing_or_incompatible",
            "compatibility": (
                "Compatible"
                if any(entry.get("compatibility") == "Compatible" for entry in weights.get("weights", []))
                else "Compatible with warnings"
                if any(entry.get("compatibility") == "Compatible with warnings" for entry in weights.get("weights", []))
                else "Incompatible"
                if weights.get("weights")
                else "Unverified"
            ),
            "importable": any(entry.get("loadable") and entry.get("compatibility") == "Compatible" for entry in weights.get("weights", [])),
            "issues": [issue for entry in weights.get("weights", []) for issue in entry.get("issues", [])],
            "warnings": list(weights.get("warnings", [])),
        },
        "checkpoints": {
            "available": bool(serialization.get("files") or checkpoint_plans),
            "status": "described" if checkpoint_plans else "missing",
            "compatibility": "Unverified" if not checkpoint_plans else (
                "Compatible with warnings" if any(plan["status"] in ("full_resumable", "weights_only", "weights_only_fallback") for plan in checkpoint_plans) else "Incompatible"
            ),
            "importable": any(plan["status"] in ("full_resumable", "weights_only", "weights_only_fallback") for plan in checkpoint_plans),
            "issues": [issue for plan in checkpoint_plans for issue in plan.get("issues", [])],
            "warnings": list(checkpoint_descriptors.get("warnings", [])) + [warning for plan in checkpoint_plans for warning in plan.get("warnings", [])],
        },
        "training_history": {
            "available": bool(history.get("available")),
            "status": history.get("status"),
            "compatibility": history.get("compatibility"),
            "importable": bool(history.get("available") and (history.get("metrics") or history.get("metadata"))),
            "issues": history.get("issues", []),
            "warnings": history.get("warnings", []),
        },
    }
    all_warnings: list[str] = []
    for component in components.values():
        all_warnings.extend(component.get("warnings", []))
    all_warnings.extend(datasets.get("warnings", []))
    all_warnings.extend(checkpoint_descriptors.get("warnings", []))
    for group in datasets.get("groups", []):
        all_warnings.extend(group.get("warnings", []))
    for plan in checkpoint_plans:
        all_warnings.extend(plan.get("warnings", []))
    preview = {
        "importer_version": IMPORTER_VERSION,
        "provider": provider,
        "project_identifier": project_identifier or (UNEXUS_PROFILE["model_identifier"] if provider == UNEXUS_PROVIDER else "external-project"),
        "source": {
            "source_directory_id": access.source_directory_id,
            "source_label": access.label,
            "source_kind": access.kind,
            "read_only": True,
            "stats": stats,
            "rejected_entries": rejected,
        },
        "inventory_summary": {
            "files_discovered": len(inventory),
            "files_rejected": len(rejected),
            "total_bytes": stats.get("total_bytes", 0),
            "by_type": {
                file_type: sum(1 for item in inventory if item.get("file_type") == file_type)
                for file_type in sorted({item.get("file_type") for item in inventory})
            },
        },
        "architecture": architecture,
        "tokenizer": tokenizer_report,
        "training_config": training_config,
        "datasets": datasets,
        "weights": weights,
        "checkpoints": {
            "descriptors": checkpoint_descriptors["descriptors"],
            "plans": checkpoint_plans,
            "serialization_files": serialization.get("files", []),
            "warnings": checkpoint_descriptors.get("warnings", []),
        },
        "training_history": history,
        "components": components,
        "warnings": _dedupe(all_warnings),
        "documented_profile": UNEXUS_PROFILE if provider == UNEXUS_PROVIDER else None,
        "profile_note": (
            "The ON-U-001 profile is a documented reference only. Source values are preserved; discrepancies are listed."
            if provider == UNEXUS_PROVIDER
            else None
        ),
    }
    return preview
