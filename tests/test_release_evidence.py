import json
from datetime import UTC, datetime
from pathlib import Path

from ireceptionist.release_gates import REQUIREMENTS, evaluate_release_gates
from ireceptionist.settings import AppSettings

COMMIT = "a" * 40
CI_RUN = "https://github.com/Darion-Technologies/iReceptionist/actions/runs/123"


def test_release_requires_exact_commit_and_every_required_evidence_record(tmp_path: Path) -> None:
    manifest = tmp_path / "evidence.json"
    settings = AppSettings(_env_file=None, release_commit=COMMIT, release_evidence_file=manifest)

    missing = evaluate_release_gates(settings)["gates"]
    assert missing["A"]["status"] == "FAIL"
    assert missing["B"]["status"] == missing["C"]["status"] == missing["D"]["status"] == "BLOCKED"

    evidence = {
        check: {
            "status": "PASS",
            "commit": COMMIT,
            "timestamp": datetime.now(UTC).isoformat(),
            "environment": "github-actions" if check.startswith("ci_") else "isolated audit",
            "reference": CI_RUN if check.startswith("ci_") else "audit/run-1",
        }
        for _, checks in REQUIREMENTS.values()
        for check in checks
    }
    manifest.write_text(json.dumps(evidence), encoding="utf-8")
    assert all(gate["ready"] for gate in evaluate_release_gates(settings)["gates"].values())

    evidence["ci_container"]["commit"] = "b" * 40
    manifest.write_text(json.dumps(evidence), encoding="utf-8")
    wrong_commit = evaluate_release_gates(settings)["gates"]
    assert wrong_commit["A"]["status"] == "FAIL"
    assert "ci_container: evidence belongs to a different commit" in wrong_commit["A"]["blocking_reasons"]
    assert wrong_commit["D"]["status"] == "BLOCKED"

    evidence["ci_container"]["commit"] = COMMIT
    evidence["ci_container"]["status"] = "FAIL"
    manifest.write_text(json.dumps(evidence), encoding="utf-8")
    assert evaluate_release_gates(settings)["gates"]["A"]["status"] == "FAIL"

    evidence["ci_container"]["status"] = "PASS"
    evidence["tenant_isolation"]["status"] = "FAIL"
    manifest.write_text(json.dumps(evidence), encoding="utf-8")
    tenant_failure = evaluate_release_gates(settings)["gates"]
    assert tenant_failure["A"]["ready"]
    assert tenant_failure["B"]["status"] == "FAIL"
    assert tenant_failure["C"]["status"] == "BLOCKED"
