"""Worker-side CLI: initialize a registered model version and record provenance.

Usage:
    python -m app.engine.init_cli --version-id <id> --seed 42 --device cpu --dtype float32
    python -m app.engine.init_cli --preset unexus_v01_equivalent --seed 42

Requires the optional worker dependencies (PyTorch). The web API never imports this.
"""

from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import select

from app.core.errors import AppError
from app.db.session import SessionLocal
from app.models.model import ModelVersion, RegisteredModel
from app.services.initialization_service import initialize_version
from app.services.model_params import estimate_parameters
from app.engine.presets import (
    UNEXUS_V01_EQUIVALENT_ASSUMPTIONS,
    unexus_v01_equivalent_config,
)


def _preset_report() -> int:
    config = unexus_v01_equivalent_config()
    report = {
        "preset": "unexus_v01_equivalent",
        "config": config.model_dump(mode="json"),
        "estimated_parameters": estimate_parameters(config).model_dump(),
        "assumptions": list(UNEXUS_V01_EQUIVALENT_ASSUMPTIONS),
    }
    print(json.dumps(report, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize a Genesis model version.")
    parser.add_argument("--version-id", help="ModelVersion id to initialize.")
    parser.add_argument("--seed", type=int, default=42, help="Explicit initialization seed.")
    parser.add_argument("--device", default="cpu", help="Device: cpu or cuda[:index].")
    parser.add_argument("--dtype", default="float32", choices=["float32", "bfloat16", "float16"])
    parser.add_argument(
        "--preset",
        choices=["unexus_v01_equivalent"],
        help="Print the reconstructed uNexus-equivalent config and estimate without touching the database.",
    )
    args = parser.parse_args(argv)

    if args.preset:
        return _preset_report()
    if not args.version_id:
        parser.error("--version-id is required unless --preset is used.")

    db = SessionLocal()
    try:
        row = db.execute(
            select(ModelVersion, RegisteredModel)
            .join(RegisteredModel, RegisteredModel.id == ModelVersion.model_id)
            .where(ModelVersion.id == args.version_id)
        ).first()
        if row is None:
            print(f"Model version {args.version_id} was not found.", file=sys.stderr)
            return 2
        version, model = row
        try:
            result = initialize_version(
                db,
                model.owner_id,
                version.id,
                seed=args.seed,
                device=args.device,
                dtype=args.dtype,
                actor_id=model.owner_id,
            )
        except AppError as exc:
            print(f"{exc.code}: {exc.message}", file=sys.stderr)
            return 1
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
