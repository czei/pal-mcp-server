"""The script that measures the reviewers. Every model here is fake."""

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

from tests.stage_review_helpers import answer, finding, models  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
spec_ = importlib.util.spec_from_file_location("evaluate", ROOT / "scripts" / "evaluate_stage_reviews.py")
evaluate = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(evaluate)

SOL = "gpt-6.2-sol"
KEY = evaluate.load_key()


@pytest.fixture(autouse=True)
def one_at_a_time(monkeypatch):
    """So that fake replies are used in a known order."""
    monkeypatch.setattr(evaluate, "PARALLEL", 1)


class TestAnswerKey:
    @pytest.mark.parametrize("stage", ["spec", "plan", "tasks"])
    def test_meets_the_rules_of_the_specification(self, stage):
        from tools.stage_review.stages import STAGES

        defects = [d for d in KEY if d["stage"] == stage]
        listed = [d for d in defects if not d["unlisted_file"]]
        assert len(listed) >= 10
        assert sum(d["severity"] in ("critical", "high") for d in defects) >= 4
        assert {d["focus_area"] for d in listed} == {area.id for area in STAGES[stage].focus_areas}
        if stage != "spec":
            assert len(defects) - len(listed) >= 4

    def test_passages_occur_once_and_named_files_exist(self):
        assert len({d["id"] for d in KEY}) == len(KEY)
        for defect in KEY:
            for edit in defect["edits"]:
                text = (evaluate.PROJECT / edit["file"]).read_text()
                if "before" in edit:
                    assert text.count(edit["before"]) == 1, defect["id"]
                else:
                    assert f"- [ ] {edit['delete_task']} " in text
            if defect["unlisted_file"]:
                assert (evaluate.PROJECT / defect["unlisted_file"]).exists()


class TestProjects:
    @pytest.fixture(params=["spec", "plan", "tasks"])
    def stage(self, request):
        return request.param

    def test_holds_only_what_exists_at_that_stage(self, tmp_path, stage):
        project = evaluate.build_project(stage, True, tmp_path / "p")
        names = {p.name for p in (project / evaluate.FEATURE).iterdir()}
        assert (
            names
            == {
                "spec": {"spec.md"},
                "plan": {"spec.md", "plan.md", "data-model.md"},
                "tasks": {"spec.md", "plan.md", "data-model.md", "tasks.md"},
            }[stage]
        )
        assert (project / "src/library/auth.py").exists()

    def test_every_defect_is_planted_and_the_clean_one_has_none(self, tmp_path, stage):
        planted = evaluate.build_project(stage, True, tmp_path / "a")
        clean = evaluate.build_project(stage, False, tmp_path / "b")
        for defect in KEY:
            for edit in defect["edits"]:
                if "before" not in edit or defect["stage"] != stage:
                    continue
                if any(e.get("before", "\0") in edit["after"] for d in KEY if d is not defect for e in d["edits"]):
                    continue  # Another defect changes this passage further
                after = re.sub(r"T\d{3}", "T", edit["after"])
                assert after in re.sub(r"T\d{3}", "T", (planted / edit["file"]).read_text()), defect["id"]
                assert edit["before"] in (clean / edit["file"]).read_text()

    def test_nothing_gives_the_answers_away(self, tmp_path, stage):
        project = evaluate.build_project(stage, True, tmp_path / "p")
        everything = "".join(p.read_text() for p in project.rglob("*") if p.is_file() and ".git/" not in str(p))
        history = subprocess.run(["git", "log", "-p"], cwd=project, capture_output=True, text=True).stdout
        for text in (everything, history):
            assert "planted" not in text.lower() and "answer_key" not in text
        assert not any("defect" in d["why"] and d["why"] in everything for d in KEY)

    def test_task_numbers_have_no_gaps(self, tmp_path):
        project = evaluate.build_project("tasks", True, tmp_path / "p")
        text = (project / evaluate.FEATURE / "tasks.md").read_text()
        numbers = [int(n) for n in re.findall(r"^- \[ \] T(\d{3})", text, re.MULTILINE)]
        assert numbers == list(range(1, len(numbers) + 1))
        assert all(int(n) <= len(numbers) for n in re.findall(r"T(\d{3})", text))

    def test_must_be_outside_the_repository(self, tmp_path):
        with pytest.raises(SystemExit, match="outside"):
            evaluate.main(["prepare", "--out", str(ROOT / "tests" / "x")])
        evaluate.main(["prepare", "--out", str(tmp_path / "check")])
        assert (tmp_path / "check" / "plan-defects" / ".git").exists()


@pytest.fixture
def results(tmp_path, monkeypatch, models):  # noqa: F811
    monkeypatch.setattr(evaluate, "SETUPS", {"stage-sol": ("stage", SOL)})
    monkeypatch.setattr(evaluate, "DOCUMENTS", ["spec-defects", "spec-clean"])
    return tmp_path / "results"


def _run(results, *options):
    evaluate.main(["run", "--results", str(results), "--runs", "2", "--no-timing", *options])


class TestRun:
    def test_spends_nothing_without_being_told_to(self, results, models, capsys):  # noqa: F811
        _run(results)
        assert models.requests == []
        out = capsys.readouterr().out
        assert "4 reviews" in out and "$" in out and "--run" in out

    def test_saves_each_review_and_does_not_repeat_it(self, results, models):  # noqa: F811
        models.add(SOL, *[answer(finding(id="1")) for _ in range(5)])
        _run(results, "--run")
        assert len(models.requests) == 4
        _run(results, "--run")
        assert len(models.requests) == 4

        saved = json.loads((results / "runs" / "stage-sol__spec-defects__1.json").read_text())
        assert saved["verdict"] == "needs_revision"
        assert saved["findings"][0]["severity"] == "high" and saved["findings"][0]["first_round"] == 0
        assert saved["usage"] == {"requests": 1, "input_tokens": 100, "output_tokens": 10}
        assert saved["cost"] > 0 and saved["seconds"] >= 0

    def test_the_reviewer_sees_nothing_about_the_test(self, results, models):  # noqa: F811
        models.add(SOL, *[answer() for _ in range(4)])
        _run(results, "--run")
        for _, system, prompt in models.requests:
            assert not re.search(r"defect|planted|clean|evaluat", system + prompt.split("=== BEGIN")[0], re.IGNORECASE)
            assert "spec-defects" not in prompt and "stage_review_fixtures" not in prompt

    def test_failures_are_kept_as_results(self, results, models):  # noqa: F811
        models.add(SOL, *[RuntimeError("down") for _ in range(4)])
        _run(results, "--run")
        saved = json.loads((results / "runs" / "stage-sol__spec-defects__1.json").read_text())
        assert saved["verdict"] == "not_reviewed" and saved["findings"] == []

    def test_the_baseline_goes_through_analyze(self, results, models, monkeypatch):  # noqa: F811
        monkeypatch.setattr(evaluate, "SETUPS", {"analyze-sol": ("analyze", SOL)})
        monkeypatch.setattr(evaluate, "DOCUMENTS", ["plan-defects"])
        models.add(SOL, "## Problems\n\n1. High: no rollback", "nothing")
        _run(results, "--run")
        saved = json.loads((results / "runs" / "analyze-sol__plan-defects__1.json").read_text())
        assert "no rollback" in saved["text"]
        assert saved["usage"]["input_tokens"] == 100
        assert "Book Holds" in models.requests[0][2] and "Safe Queries" in models.requests[0][2]


def _save(results, setup, document, run, findings, **extra):
    folder = results / "runs"
    folder.mkdir(parents=True, exist_ok=True)
    record = {
        "setup": setup,
        "document": document,
        "run": run,
        "verdict": "needs_revision",
        "seconds": 100,
        "cost": 0.1,
        "usage": {"requests": 1, "input_tokens": 1, "output_tokens": 1},
        "stopped_early": None,
        "findings": [
            {
                "id": f"F{n}",
                "severity": f.get("severity", "high"),
                "focus_area": "consistency",
                "location": "x",
                "problem": f["problem"],
                "remedy": "y",
                "first_round": f.get("first_round", 0),
                "withdrawn": f.get("withdrawn", False),
            }
            for n, f in enumerate(findings, 1)
        ],
        **extra,
    }
    (folder / f"{setup}__{document}__{run}.json").write_text(json.dumps(record))


def _judged(*rows):
    return json.dumps(
        {"findings": [{"ref": r, "claim": c, "severity": s, "matches": m, "in_scope": True} for r, c, s, m in rows]}
    )


class TestMatch:
    JUDGE = "anthropic/claude-opus-5.5"

    def test_matches_and_groups_without_naming_the_setup(self, tmp_path, models):  # noqa: F811
        _save(tmp_path, "stage-sol", "spec-defects", 1, [{"problem": "10 or 5?"}, {"problem": "Odd"}])
        _save(tmp_path, "analyze-sol", "spec-defects", 1, [{"problem": "Also odd"}])
        models.add(
            self.JUDGE,
            _judged(("F1", "Odd again", "high", [])),
            _judged(("F1", "Limits differ", "high", ["S02"]), ("F2", "Something is odd", "high", [])),
            json.dumps({"groups": [{"claim": "Something is odd", "members": [1, 2]}]}),
        )
        evaluate.main(["match", "--results", str(tmp_path), "--run"])

        prompts = "".join(system + prompt for _, system, prompt in models.requests)
        assert "stage-sol" not in prompts and "analyze" not in prompts
        assert "FR-004 allows 5" in models.requests[0][2]
        claims = json.loads((tmp_path / "claims.json").read_text())
        assert len(claims) == 1 and len(claims[0]["members"]) == 2

        evaluate.main(["match", "--results", str(tmp_path), "--run"])
        assert len(models.requests) == 3  # Nothing is paid for twice

    def test_an_answer_that_leaves_findings_out_is_asked_again(self, tmp_path, models):  # noqa: F811
        _save(tmp_path, "stage-sol", "spec-defects", 1, [{"problem": "a"}, {"problem": "b"}])
        models.add(
            self.JUDGE,
            _judged(("F1", "a", "high", ["S99"])),
            _judged(("F1", "a", "high", ["S02"]), ("F2", "b", "high", ["S03"])),
        )
        evaluate.main(["match", "--results", str(tmp_path), "--run"])
        assert len(models.requests) == 2
        assert "F2" in models.requests[1][2].split("could not be used")[1]

    def test_spends_nothing_without_being_told_to(self, tmp_path, models):  # noqa: F811
        _save(tmp_path, "stage-sol", "spec-defects", 1, [{"problem": "a"}])
        evaluate.main(["match", "--results", str(tmp_path)])
        assert models.requests == []


@pytest.fixture
def scored(tmp_path):
    """Two setups, two runs each, with known outcomes."""
    planted = [d for d in KEY if d["stage"] == "plan"]
    unlisted = [d["id"] for d in planted if d["unlisted_file"]]
    listed = [d["id"] for d in planted if not d["unlisted_file"]]

    def save(setup, run, matches, odd, **extra):
        rows = [{"problem": m, "severity": "high"} for m in matches] + [{"problem": o} for o in odd]
        rows[0].update(extra.pop("first", {}))
        _save(tmp_path, setup, "plan-defects", run, rows, **extra)
        judged = [
            {"ref": f"F{n}", "claim": r["problem"], "severity": "high", "in_scope": True}
            | {"matches": [r["problem"]] if r["problem"] in matches else []}
            for n, r in enumerate(rows, 1)
        ]
        (tmp_path / "matches").mkdir(exist_ok=True)
        (tmp_path / "matches" / f"{setup}__plan-defects__{run}.json").write_text(json.dumps(judged))

    save("analyze-sol", 1, listed[:4], ["wrong"])
    save("analyze-sol", 2, listed[:4], [])
    save("stage-sol", 1, listed[:10] + unlisted[:2], ["right"])
    save("stage-sol", 2, listed[:8] + unlisted[:4], ["wrong"], first={"severity": "medium"})
    members = {"right": [["stage-sol__plan-defects__1", "F13"]], "wrong": [["stage-sol__plan-defects__2", "F13"]]}
    members["wrong"].append(["analyze-sol__plan-defects__1", "F5"])
    claims = [{"id": c, "stage": "plan", "claim": c, "members": m} for c, m in members.items()]
    (tmp_path / "claims.json").write_text(json.dumps(claims))
    (tmp_path / "scores.json").write_text(json.dumps({"claims": {"right": True, "wrong": False}, "sample": {}}))
    return tmp_path


class TestSummary:
    def test_numbers(self, scored):
        result = evaluate.summarize(scored)["stage-sol"]["plan-defects"]
        assert result["found"]["average"] == pytest.approx(12 / 15)
        assert result["unlisted"] == {"average": 0.75, "low": 0.5, "high": 1.0}
        assert result["valid_blocking"]["average"] == pytest.approx((1 + 11 / 12) / 2)
        assert evaluate.summarize(scored)["analyze-sol"]["plan-defects"]["found"]["average"] == pytest.approx(4 / 15)

    def test_steadiness_of_severity(self, scored):
        """P01 was rated high in one run and medium in the other."""
        steadiness = evaluate.severity_steadiness(scored, "stage-sol")
        assert steadiness["P01"] == (1, 2)

    def test_withdrawn_findings_do_not_count_but_show_in_the_lookup_comparison(self, tmp_path):
        rows = [{"problem": "P01"}, {"problem": "P02", "withdrawn": True}, {"problem": "P03", "first_round": 2}]
        _save(tmp_path, "stage-sol", "plan-defects", 1, rows)
        (tmp_path / "matches").mkdir()
        judged = [
            {"ref": f"F{n}", "claim": "", "severity": "high", "in_scope": True, "matches": [r["problem"]]}
            for n, r in enumerate(rows, 1)
        ]
        (tmp_path / "matches" / "stage-sol__plan-defects__1.json").write_text(json.dumps(judged))
        result = evaluate.summarize(tmp_path)["stage-sol"]["plan-defects"]
        assert result["found"]["average"] == pytest.approx(2 / 15)
        assert result["listed_before_lookups"]["average"] == pytest.approx(2 / 11)
        assert result["listed"]["average"] == pytest.approx(2 / 11)

    def test_report(self, scored, capsys):
        evaluate.main(["summary", "--results", str(scored)])
        text = capsys.readouterr().out
        assert "SC-001" in text and "SC-010" in text
        assert re.search(r"stage-sol.*80%", text)

    @pytest.mark.parametrize(
        "a, b, tied",
        [
            ((0.5, 0.4, 0.6), (0.55, 0.5, 0.6), True),
            ((0.5, 0.5, 0.5), (0.8, 0.8, 0.8), False),
            ((0.5, 0.3, 0.8), (0.62, 0.4, 0.8), True),
        ],
    )
    def test_ties(self, a, b, tied):
        def stats(values):
            return dict(zip(("average", "low", "high"), values))

        assert evaluate.is_tie(stats(a), stats(b)) is tied


class TestScore:
    def test_asks_about_each_claim_once_and_remembers(self, scored, monkeypatch, capsys):
        (scored / "scores.json").unlink()
        replies = iter(["y", "q"])
        monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))
        evaluate.main(["score", "--results", str(scored)])
        assert len(json.loads((scored / "scores.json").read_text())["claims"]) == 1

        replies = iter(["n"] + ["y"] * 40)
        evaluate.main(["score", "--results", str(scored)])
        scores = json.loads((scored / "scores.json").read_text())
        assert set(scores["claims"].values()) == {True, False}
        assert len(scores["sample"]) == 30
        out = capsys.readouterr().out
        assert "stage-sol" not in out and "analyze" not in out
