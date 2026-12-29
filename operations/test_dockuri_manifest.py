"""Conformance and synthetic invocation tests for operations/dockuri.json."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
STANDARD_DIR = ROOT / "standard"
if str(STANDARD_DIR) not in sys.path:
    sys.path.insert(0, str(STANDARD_DIR))

MANIFEST_PATH = ROOT / "operations" / "dockuri.json"
_SECRET_KEY_RE = re.compile(
    r"(?:^|[_-])(?:api[_-]?key|secret|token|password|passwd|private[_-]?key|"
    r"access[_-]?key|client[_-]?secret|auth[_-]?header|bearer)(?:$|[_-])",
    re.IGNORECASE,
)
# Dynamically assembled so this test file contains no literal secret prefixes.
_SECRET_VALUE_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"-----BEGIN [A-Z0-9 ]+PRIV" + r"ATE KEY-----",
        r"\bsk" + r"-[A-Za-z0-9_-]{8,}",
        r"\bgh" + r"[pousr]_[A-Za-z0-9]{12,}",
        r"\bAK" + r"IA[0-9A-Z]{16}\b",
    )
)


def _load_strict(path: Path) -> dict[str, Any]:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"invalid constant: {c}")),
    )


def _scan_secrets(value: Any, hits: list[str]) -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if isinstance(key, str) and _SECRET_KEY_RE.search(key) and child not in (None, "", False):
                hits.append(f"secret_key:{key}")
            _scan_secrets(child, hits)
    elif isinstance(value, list):
        for item in value:
            _scan_secrets(item, hits)
    elif isinstance(value, str):
        for pattern in _SECRET_VALUE_PATTERNS:
            if pattern.search(value):
                hits.append("secret_value")


def _load_module(rel_path: str) -> Any:
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(f"ol_dockuri_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class OpportunityLifecycleDockuriManifestTests(unittest.TestCase):
    def test_manifest_is_closed_read_only_unique_and_secret_free(self) -> None:
        manifest = _load_strict(MANIFEST_PATH)
        hits: list[str] = []
        _scan_secrets(manifest, hits)
        self.assertEqual(hits, [])

        self.assertEqual(manifest["schema"], "wellmanifest.dockuri/manifest/v1")
        self.assertEqual(manifest["app"], "wellmanifest-opportunity-lifecycle")
        self.assertEqual(
            manifest["repository"],
            "https://github.com/wellmanifest/opportunity-lifecycle",
        )
        self.assertEqual(manifest["authority"], "catalog_only_no_execution_grant")
        self.assertIs(manifest["grants_execution_authority"], False)

        ops = manifest["operations"]
        self.assertEqual(len(ops), 9)
        self.assertEqual(len({op["id"] for op in ops}), 9)
        self.assertEqual(len({op["uri"] for op in ops}), 9)

        for op in ops:
            self.assertTrue(op["uri"].startswith("proc://wellmanifest-opportunity-lifecycle/"))
            self.assertTrue(op["uri"].endswith("/v1"))
            self.assertEqual(op["effects"], ["pure"])
            self.assertEqual(op["inputSchema"]["type"], "object")
            self.assertIs(op["inputSchema"]["additionalProperties"], False)
            self.assertEqual(op["outputSchema"]["type"], "object")
            self.assertIs(op["outputSchema"]["additionalProperties"], False)
            self.assertIs(op["outputSchema"]["properties"]["executionAuthorized"]["const"], False)

    def test_all_nine_runtime_refs_resolve_and_execute_on_synthetic_examples(self) -> None:
        manifest = _load_strict(MANIFEST_PATH)
        by_id = {op["id"]: op for op in manifest["operations"]}
        inputs: dict[str, dict[str, Any]] = {
            "summarize_opportunity_matrix": {
                "matrix": _load_strict(ROOT / "examples/bicycle-service.json"),
            },
            "summarize_opportunity_risk": {
                "record": _load_strict(ROOT / "examples/bicycle-risk.json"),
            },
            "summarize_opportunity_plan": {
                "plan": _load_strict(ROOT / "examples/bicycle-plan.json"),
                "risk": _load_strict(ROOT / "examples/bicycle-risk.json"),
                "as_of": "2026-12-27",
            },
            "summarize_opportunity_market": {
                "record": _load_strict(ROOT / "examples/bicycle-market.json"),
                "as_of": "2026-12-27",
                "max_age": 14,
            },
            "summarize_opportunity_acquisition": {
                "record": _load_strict(ROOT / "examples/bicycle-acquisition.json"),
            },
            "summarize_opportunity_pilot": {
                "record": _load_strict(ROOT / "examples/bicycle-pilot.json"),
            },
            "evaluate_lead_time_cohort": {
                "cohort_id": "cohort-smoke-r657",
                "baseline_window": {
                    "window_id": "w-base",
                    "start": "2026-12-29T10:00:00Z",
                    "end": "2026-12-29T12:00:00Z",
                },
                "candidate_window": {
                    "window_id": "w-cand",
                    "start": "2026-12-29T12:00:00Z",
                    "end": "2026-12-29T14:00:00Z",
                },
                "records": [
                    {
                        "item_id": "item-b-1",
                        "window_role": "baseline",
                        "cohort_id": "cohort-smoke-r657",
                        "criterion_version": "v1",
                        "source_ref": "uribus:item-b-1",
                        "stage": "CLAIMED",
                        "claimed_at": "2026-12-29T10:10:00Z",
                    },
                    {
                        "item_id": "item-c-1",
                        "window_role": "candidate",
                        "cohort_id": "cohort-smoke-r657",
                        "criterion_version": "v1",
                        "source_ref": "uribus:item-c-1",
                        "stage": "ACCEPTED",
                        "claimed_at": "2026-12-29T12:05:00Z",
                        "merged_at": "2026-12-29T12:20:00Z",
                        "accepted_at": "2026-12-29T12:40:00Z",
                        "has_independent_acceptance": True,
                    },
                ],
                "correction_ref": "corr://smoke/r657",
            },
            "compare_matched_cohorts": {
                "left_window": {
                    "window_id": "w-left-smoke",
                    "start": "2026-12-29T10:00:00Z",
                    "end": "2026-12-29T12:00:00Z",
                    "records": [
                        {
                            "item_id": "PR-smoke-1",
                            "repo": "wellmanifest/urg",
                            "merged": True,
                            "accepted": False,
                            "assigned_to_merge_seconds": 250.5,
                            "active_seconds": 77.0,
                            "wait_seconds": 150.0,
                            "merge_to_accept_seconds": None,
                        }
                    ],
                },
                "right_window": {
                    "window_id": "w-right-smoke",
                    "start": "2026-12-29T12:00:00Z",
                    "end": "2026-12-29T14:00:00Z",
                    "records": [
                        {
                            "item_id": "PR-smoke-1",
                            "repo": "wellmanifest/urg",
                            "merged": True,
                            "accepted": False,
                            "assigned_to_merge_seconds": 240.5,
                            "active_seconds": 72.0,
                            "wait_seconds": 145.0,
                            "merge_to_accept_seconds": None,
                        }
                    ],
                },
            },
            "evaluate_scope_comparison_guard": {
                "snapshots": [
                    {
                        "snapshot_id": "canonical-smoke",
                        "scope_kind": "canonical_native",
                        "metric_unit": "criteria",
                        "numerator": 14,
                        "denominator": 564,
                    },
                    {
                        "snapshot_id": "expanded-smoke",
                        "scope_kind": "expanded_multi_repo",
                        "metric_unit": "criteria",
                        "numerator": 29,
                        "denominator": 564,
                    },
                    {
                        "snapshot_id": "lt-open-merge",
                        "scope_kind": "lead_time_cohort",
                        "metric_unit": "seconds",
                        "numerator": 12,
                        "denominator": 12,
                        "stage_pair": "pr_open_to_merge",
                        "sample_count": 12,
                        "p50_seconds": 142.5,
                    },
                    {
                        "snapshot_id": "lt-merge-accept",
                        "scope_kind": "lead_time_cohort",
                        "metric_unit": "seconds",
                        "numerator": 0,
                        "denominator": 12,
                        "stage_pair": "merge_to_accepted",
                        "sample_count": 0,
                        "p50_seconds": None,
                    },
                ],
                "required_stages": ["pr_open_to_merge", "merge_to_accepted"],
            },
        }
        self.assertEqual(set(by_id), set(inputs))

        for op_id, op in by_id.items():
            rel_path, symbol = op["runtimeRef"].split(":", 1)
            self.assertTrue(rel_path.startswith("standard/"), rel_path)
            module = _load_module(rel_path)
            target = getattr(module, symbol, None)
            self.assertTrue(callable(target), f"{op['runtimeRef']} is not callable")

            Draft202012Validator(op["inputSchema"]).validate(inputs[op_id])
            output = target(**inputs[op_id])
            Draft202012Validator(op["outputSchema"]).validate(output)
            self.assertIs(output["executionAuthorized"], False)
            if op_id == "evaluate_lead_time_cohort":
                self.assertTrue(output["valid"])
                self.assertEqual(output["comparability"], "COMPARABLE")
                self.assertEqual(output["authority"], "advisory_only")
                self.assertIs(output["grants_execution_authority"], False)
                self.assertIs(output["auto_import"], False)
                self.assertIs(output["acceptance_granted"], False)
                self.assertEqual(output["production_gate"], "HOLD")
            elif op_id == "compare_matched_cohorts":
                self.assertTrue(output["valid"])
                self.assertEqual(output["comparability"], "EXACT_MATCH")
                self.assertEqual(output["authority"], "advisory_only")
                self.assertIs(output["grants_execution_authority"], False)
                self.assertIs(output["auto_import"], False)
                self.assertIs(output["acceptance_granted"], False)
                self.assertEqual(output["production_gate"], "HOLD")
            elif op_id == "evaluate_scope_comparison_guard":
                self.assertTrue(output["valid"])
                self.assertEqual(output["status"], "SEPARATE_SCOPES_PRESERVED")
                self.assertEqual(output["authority"], "advisory_only")
                self.assertIs(output["grants_execution_authority"], False)
                self.assertIs(output["executionAuthorized"], False)
                self.assertIs(output["auto_import"], False)
                self.assertIs(output["acceptance_granted"], False)
                self.assertEqual(output["production_gate"], "HOLD")


if __name__ == "__main__":
    unittest.main()
