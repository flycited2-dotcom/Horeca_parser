"""Build a canonical master from per-source observation CSV files."""
from __future__ import annotations

import csv
import glob
import os
from collections import OrderedDict

from utils.csv_safety import neutralize_csv_formula
from utils.entity_resolution import (
    canonicalize_cluster,
    cluster_rows,
    observation_identity,
    provenance_for_rows,
)
from utils.storage import FIELDS


_HERE = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(os.path.dirname(_HERE), "output")

# Public alias retained for callers/tests from the original implementation.
FIELDNAMES = FIELDS

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _restore_csv_text(value: object) -> str:
    """Undo our serialization marker for internal matching/normalization."""
    text = str(value or "")
    if text.startswith("'") and text[1:].lstrip().startswith(_FORMULA_PREFIXES):
        return text[1:]
    return text


def _csv_safe_row(row: dict) -> dict:
    return {
        field: neutralize_csv_formula(str(row.get(field) or ""))
        for field in FIELDNAMES
    }


def _dedup_key(row: dict) -> str:
    """Backward-compatible name for the per-source observation key."""
    return observation_identity(row)


def _selected_result_files(output_dir: str) -> tuple[list[str], int]:
    pattern = os.path.join(output_dir, "result_*.csv")
    raw_files = sorted(
        [path for path in glob.glob(pattern) if "enriched" not in os.path.basename(path)],
        key=os.path.getmtime,
    )
    enriched_files = sorted(
        glob.glob(os.path.join(output_dir, "*enriched*.csv")),
        key=os.path.getmtime,
    )
    enriched_bases = {
        os.path.basename(path).replace("_enriched", "")
        for path in enriched_files
    }
    selected_raw = [
        path for path in raw_files
        if os.path.basename(path) not in enriched_bases
    ]
    return selected_raw + enriched_files, len(raw_files)


def _normalize_row(row: dict) -> dict:
    normalized = {
        field: _restore_csv_text(row.get(field))
        for field in FIELDNAMES
    }
    normalized["observation_id"] = observation_identity(normalized)
    normalized["sources"] = normalized.get("sources") or normalized.get("source", "")
    fallback_seen = normalized.get("parsed_at", "")
    normalized["first_seen"] = normalized.get("first_seen") or fallback_seen
    normalized["last_seen"] = normalized.get("last_seen") or fallback_seen
    normalized["provenance"] = provenance_for_rows([normalized])
    return normalized


def _merge_refresh(existing: dict, incoming: dict) -> dict:
    """Combine repeated observations across runs without freezing stale data."""
    merged = canonicalize_cluster([existing, incoming], FIELDNAMES)
    # It remains the same source observation until entity clustering below.
    merged["observation_id"] = existing["observation_id"]
    latest = max(
        (existing, incoming),
        key=lambda row: str(row.get("last_seen") or row.get("parsed_at") or ""),
    )
    for field in ("source", "source_id", "source_url"):
        merged[field] = latest.get(field) or existing.get(field) or incoming.get(field) or ""
    first_seen = sorted(
        str(row.get("first_seen") or "") for row in (existing, incoming)
        if row.get("first_seen")
    )
    last_seen = sorted(
        str(row.get("last_seen") or "") for row in (existing, incoming)
        if row.get("last_seen")
    )
    merged["first_seen"] = first_seen[0] if first_seen else ""
    merged["last_seen"] = last_seen[-1] if last_seen else ""
    merged["provenance"] = provenance_for_rows([existing, incoming])
    return merged


def build_master(output_dir: str = OUTPUT_DIR) -> str:
    """Merge result files into one conservative, provenance-rich entity master."""
    selected_files, raw_count = _selected_result_files(output_dir)
    observations: OrderedDict[str, dict] = OrderedDict()
    for filepath in selected_files:
        _load_csv_into(filepath, observations)

    canonical_rows = [
        canonicalize_cluster(cluster, FIELDNAMES)
        for cluster in cluster_rows(list(observations.values()))
    ]
    master_path = os.path.join(output_dir, "master_all.csv")
    os.makedirs(output_dir, exist_ok=True)
    with open(master_path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=FIELDNAMES,
            delimiter=";",
            extrasaction="ignore",
            restval="",
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()
        writer.writerows(_csv_safe_row(row) for row in canonical_rows)

    print(
        f"[merger] master_all.csv: {len(canonical_rows)} entities from "
        f"{len(observations)} observations / {raw_count} raw files"
    )
    return master_path


def _load_csv_into(filepath: str, observations: OrderedDict) -> None:
    try:
        with open(filepath, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle, delimiter=";")
            for raw_row in reader:
                row = _normalize_row(raw_row)
                key = row["observation_id"]
                if key not in observations:
                    observations[key] = row
                else:
                    observations[key] = _merge_refresh(observations[key], row)
    except Exception as exc:
        print(f"[merger] error reading {filepath}: {exc}")


def build_master_xlsx(output_dir: str = OUTPUT_DIR) -> tuple[str, str]:
    """Build master_all.csv and master_all.xlsx. Returns (csv_path, xlsx_path)."""
    csv_path = build_master(output_dir)
    xlsx_path = os.path.join(output_dir, "master_all.xlsx")
    try:
        from utils.excel_export import build_xlsx

        result = build_xlsx(csv_path, xlsx_path)
        xlsx_path = result or xlsx_path
    except Exception as exc:
        print(f"[merger] xlsx error: {exc}")
        xlsx_path = ""
    return csv_path, xlsx_path
