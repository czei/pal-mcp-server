#!/usr/bin/env python3
"""
Document review through the real MCP server, with a low-cost model.

A short specification has one planted contradiction. The review must find it, block on it, and record it.
Code reviewed with a specification beside it must stay a code review.
"""

import json
from pathlib import Path

import config

from .base_test import BaseSimulatorTest

SPEC = """# Feature Specification: Parcel Tracking

**Input**: User description: "Let customers see where their parcel is"

## Requirements

- **FR-001**: Customers MUST be able to see the current location of their own parcel at any time
- **FR-002**: The location of a parcel MUST NEVER be shown to customers under any circumstances

## Success Criteria

- **SC-001**: 95% of customers see the location of their parcel within 2 seconds
"""

CODE = """def share(total, people):
    return total / len(people)
"""


class StageReviewValidationTest(BaseSimulatorTest):
    """A specification review and a code review through the MCP server"""

    @property
    def test_name(self) -> str:
        return "stage_review_validation"

    @property
    def test_description(self) -> str:
        return "Spec Kit document reviews: verdict, finding, record and log"

    def run_test(self) -> bool:
        self.logger.info("Test: Spec Kit document review")
        self.setup_test_files()
        try:
            spec = self.create_additional_test_file("spec.md", SPEC)
            code = self.create_additional_test_file("share.py", CODE)
            return self._spec_is_reviewed(spec) and self._code_stays_a_code_review(code, spec)
        except Exception as e:
            self.logger.error(f"Stage review validation failed: {e}")
            return False
        finally:
            self.cleanup_test_files()

    def _spec_is_reviewed(self, spec: str) -> bool:
        log = Path(config.EVALUATION_LOG_DIR) / "evaluation.jsonl"
        lines_before = len(log.read_text().splitlines()) if log.exists() else 0

        report, _ = self.call_mcp_tool(
            "codereview",
            {
                "step": "Review the specification",
                "step_number": 1,
                "total_steps": 1,
                "next_step_required": False,
                "findings": "n/a",
                "review_target": "spec",
                "primary_document": spec,
                "model": "flash",
            },
        )
        if not report or not report.startswith("# NEEDS REVISION: spec.md"):
            self.logger.error(f"Expected NEEDS REVISION, got: {(report or 'nothing')[:300]}")
            return False
        flaws = report.split("## Flaws", 1)[-1].split("\n## ", 1)[0]
        if "FR-001" not in flaws or "FR-002" not in flaws:
            self.logger.error(f"The planted contradiction was not found: {flaws[:500]}")
            return False

        record = json.loads(report.split("```json")[-1].split("```")[0])
        if record["stage"] != "spec" or record["verdict"] != "needs_revision" or not record["document_sha256"]:
            self.logger.error(f"Wrong review record: {record}")
            return False

        events = [json.loads(line) for line in log.read_text().splitlines()[lines_before:]]
        events = [e for e in events if e.get("document_sha256") == record["document_sha256"]]
        if not events or events[-1].get("verdict") != "needs_revision" or any("verdict" in e for e in events[:-1]):
            self.logger.error(f"Expected one log line per request, the last with the verdict: {events}")
            return False
        self.logger.info(f"  ✅ The contradiction blocks the specification ({len(events)} request(s) logged)")
        return True

    def _code_stays_a_code_review(self, code: str, spec: str) -> bool:
        response, _ = self.call_mcp_tool(
            "codereview",
            {
                "step": "Review this function against its specification",
                "step_number": 1,
                "total_steps": 1,
                "next_step_required": False,
                "findings": "n/a",
                "relevant_files": [code, spec],
                "model": "flash",
            },
        )
        data = json.loads(response or "{}")
        if data.get("status") != "calling_expert_analysis" or not data.get("expert_analysis"):
            self.logger.error(f"Expected a code review, got: {(response or 'nothing')[:300]}")
            return False
        self.logger.info("  ✅ Code with a specification beside it is still reviewed as code")
        return True
