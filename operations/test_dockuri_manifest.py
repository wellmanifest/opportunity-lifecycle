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

    def test_all_schemas_are_recursively_closed(self) -> None:
        manifest = _load_strict(MANIFEST_PATH)
        issues: list[str] = []
        forbidden_ref_keys = ("$ref", "$recursiveRef", "$dynamicRef")

        def _scan(schema: Any, path: str) -> None:
            if not isinstance(schema, dict):
                return
            for ref_key in forbidden_ref_keys:
                if ref_key in schema:
                    issues.append(f"{path}: forbidden {ref_key} for CoTutorial repo-registry compatibility")
            raw_type = schema.get("type")
            if isinstance(raw_type, list):
                types = [t for t in raw_type if isinstance(t, str)]
            elif isinstance(raw_type, str):
                types = [raw_type]
            else:
                types = []
            if "object" in types:
                additional = schema.get("additionalProperties")
                typed_map = isinstance(additional, dict) and bool(additional.get("type"))
                if additional is not False and not typed_map:
                    issues.append(f"{path}: open object additionalProperties={additional!r}")
                for prop_name, prop_schema in (schema.get("properties") or {}).items():
                    _scan(prop_schema, f"{path}.properties.{prop_name}")
                if isinstance(additional, dict) and additional.get("type") == "object":
                    _scan(additional, f"{path}.additionalProperties")
            if "array" in types:
                items = schema.get("items")
                if not isinstance(items, dict):
                    issues.append(f"{path}: array missing items schema")
                else:
                    _scan(items, f"{path}.items")
            for branch_key in ("anyOf", "oneOf", "allOf"):
                for idx, branch in enumerate(schema.get(branch_key) or []):
                    _scan(branch, f"{path}.{branch_key}[{idx}]")

        for op in manifest["operations"]:
            Draft202012Validator.check_schema(op["inputSchema"])
            Draft202012Validator.check_schema(op["outputSchema"])
            _scan(op["inputSchema"], f"{op['id']}.inputSchema")
            _scan(op["outputSchema"], f"{op['id']}.outputSchema")

        self.assertEqual(issues, [])

    def test_nested_populated_branches_and_forged_nested_keys_are_enforced(self) -> None:
        manifest = _load_strict(MANIFEST_PATH)
        by_id = {op["id"]: op for op in manifest["operations"]}

        # Matrix forged nested key
        matrix_mod = _load_module("standard/matrix_check.py")
        matrix_out = matrix_mod.summarize(_load_strict(ROOT / "examples/bicycle-service.json"))
        matrix_validator = Draft202012Validator(by_id["summarize_opportunity_matrix"]["outputSchema"])
        matrix_validator.validate(matrix_out)
        self.assertFalse(
            matrix_validator.is_valid({**matrix_out, "states": {**matrix_out["states"], "extra": 1}})
        )

        # Risk forged nested key
        risk_mod = _load_module("standard/risk_check.py")
        risk_out = risk_mod.summarize(_load_strict(ROOT / "examples/bicycle-risk.json"))
        risk_validator = Draft202012Validator(by_id["summarize_opportunity_risk"]["outputSchema"])
        risk_validator.validate(risk_out)
        self.assertFalse(
            risk_validator.is_valid(
                {**risk_out, "atLeastOneSuccess": {**risk_out["atLeastOneSuccess"], "extra": True}}
            )
        )

        # Lead-time populated waiting_bottlenecks + top_waiting_bottleneck + forged nested key
        lt_mod = _load_module("standard/lead_time_cohort.py")
        lt_out = lt_mod.evaluate_lead_time_cohort(
            cohort_id="cohort-waiting-test",
            baseline_window={
                "window_id": "w-base",
                "start": "2026-12-29T10:00:00Z",
                "end": "2026-12-29T12:00:00Z",
            },
            candidate_window={
                "window_id": "w-cand",
                "start": "2026-12-29T12:00:00Z",
                "end": "2026-12-29T14:00:00Z",
            },
            records=[
                {
                    "item_id": "item-b-1",
                    "window_role": "baseline",
                    "cohort_id": "cohort-waiting-test",
                    "criterion_version": "v1",
                    "source_ref": "uribus:item-b-1",
                    "stage": "HOLD",
                    "claimed_at": "2026-12-29T10:10:00Z",
                    "waiting_owner": "owner:review",
                    "waiting_step": "independent_review",
                    "waiting_category": "owner_review",
                },
                {
                    "item_id": "item-c-1",
                    "window_role": "candidate",
                    "cohort_id": "cohort-waiting-test",
                    "criterion_version": "v1",
                    "source_ref": "uribus:item-c-1",
                    "stage": "ACCEPTED",
                    "claimed_at": "2026-12-29T12:05:00Z",
                    "merged_at": "2026-12-29T12:20:00Z",
                    "accepted_at": "2026-12-29T12:40:00Z",
                    "has_independent_acceptance": True,
                },
            ],
        )
        self.assertIsNotNone(lt_out["baseline"]["top_waiting_bottleneck"])
        lt_validator = Draft202012Validator(by_id["evaluate_lead_time_cohort"]["outputSchema"])
        lt_validator.validate(lt_out)
        self.assertFalse(
            lt_validator.is_valid(
                {
                    **lt_out,
                    "baseline": {
                        **lt_out["baseline"],
                        "stage_counts": {**lt_out["baseline"]["stage_counts"], "EXTRA": 1},
                    },
                }
            )
        )

        # Matched cohorts disjoint keys (deltas: None) + forged nested key on matched output
        mc_mod = _load_module("standard/cohort_comparison.py")
        mc_validator = Draft202012Validator(by_id["compare_matched_cohorts"]["outputSchema"])
        mc_disjoint = mc_mod.compare_matched_cohorts(
            left_window={
                "window_id": "w-l",
                "start": "2026-12-29T10:00:00Z",
                "end": "2026-12-29T12:00:00Z",
                "records": [
                    {
                        "item_id": "PR-1",
                        "repo": "wellmanifest/urg",
                        "merged": True,
                        "accepted": False,
                        "assigned_to_merge_seconds": 100.0,
                        "active_seconds": 50.0,
                        "wait_seconds": 50.0,
                        "merge_to_accept_seconds": None,
                    }
                ],
            },
            right_window={
                "window_id": "w-r",
                "start": "2026-12-29T12:00:00Z",
                "end": "2026-12-29T14:00:00Z",
                "records": [
                    {
                        "item_id": "PR-2",
                        "repo": "wellmanifest/urg",
                        "merged": True,
                        "accepted": False,
                        "assigned_to_merge_seconds": 120.0,
                        "active_seconds": 60.0,
                        "wait_seconds": 60.0,
                        "merge_to_accept_seconds": None,
                    }
                ],
            },
        )
        self.assertEqual(mc_disjoint["status"], "HOLD")
        self.assertIsNone(mc_disjoint["matched_comparison"]["deltas"])
        mc_validator.validate(mc_disjoint)
        mc_matched = mc_mod.compare_matched_cohorts(
            left_window={
                "window_id": "w-l",
                "start": "2026-12-29T10:00:00Z",
                "end": "2026-12-29T12:00:00Z",
                "records": [
                    {
                        "item_id": "PR-1",
                        "repo": "wellmanifest/urg",
                        "merged": True,
                        "accepted": False,
                        "assigned_to_merge_seconds": 100.0,
                        "active_seconds": 50.0,
                        "wait_seconds": 50.0,
                        "merge_to_accept_seconds": None,
                    }
                ],
            },
            right_window={
                "window_id": "w-r",
                "start": "2026-12-29T12:00:00Z",
                "end": "2026-12-29T14:00:00Z",
                "records": [
                    {
                        "item_id": "PR-1",
                        "repo": "wellmanifest/urg",
                        "merged": True,
                        "accepted": False,
                        "assigned_to_merge_seconds": 90.0,
                        "active_seconds": 45.0,
                        "wait_seconds": 45.0,
                        "merge_to_accept_seconds": None,
                    }
                ],
            },
        )
        mc_validator.validate(mc_matched)
        self.assertFalse(
            mc_validator.is_valid(
                {
                    **mc_matched,
                    "matched_comparison": {
                        **mc_matched["matched_comparison"],
                        "deltas": {**mc_matched["matched_comparison"]["deltas"], "extra": 0},
                    },
                }
            )
        )

        # Scope comparison guard populated claim_evaluations + forged nested key
        scg_mod = _load_module("standard/scope_comparison_guard.py")
        scg_validator = Draft202012Validator(by_id["evaluate_scope_comparison_guard"]["outputSchema"])
        scg_out = scg_mod.evaluate_scope_comparison_guard(
            snapshots=[
                {
                    "snapshot_id": "s1",
                    "scope_kind": "canonical_native",
                    "metric_unit": "criteria",
                    "numerator": 14,
                    "denominator": 564,
                },
                {
                    "snapshot_id": "s2",
                    "scope_kind": "expanded_multi_repo",
                    "metric_unit": "criteria",
                    "numerator": 29,
                    "denominator": 564,
                },
            ],
            claimed_comparisons=[
                {
                    "claim_id": "c1",
                    "kind": "sum",
                    "left_snapshot_id": "s1",
                    "right_snapshot_id": "s2",
                }
            ],
        )
        self.assertEqual(len(scg_out["claim_evaluations"]), 1)
        self.assertFalse(scg_out["claim_evaluations"][0]["allowed"])
        scg_validator.validate(scg_out)
        self.assertFalse(
            scg_validator.is_valid(
                {
                    **scg_out,
                    "claim_evaluations": [{**scg_out["claim_evaluations"][0], "extra": True}],
                }
            )
        )


if __name__ == "__main__":
    unittest.main()
