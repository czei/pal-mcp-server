"""A code review by one outside reviewer can open project files that were not listed."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import config
from systemprompts import CODEREVIEW_PROMPT
from systemprompts.codereview_prompt import build_codereview_lookup_prompt
from tests.test_project_lookup_access import git
from tools.codereview import CodeReviewTool
from tools.project_lookup.lookup import Limits

FIRST = "[HIGH] src/app.py:2 - total() may get a string\n→ Fix: convert it"
FINAL = "[CRITICAL] src/app.py:2 - parse() returns None for an empty line\n→ Fix: check for it"


def look(kind="read", target="src/parse.py", why="what parse() returns", **extra):
    key = {"read": "path", "search": "text", "find": "pattern"}[kind]
    return {"kind": kind, key: target, "why": why, **extra}


def asking(review, *lookups):
    return f"{review}\n\n```json\n{json.dumps({'lookups': list(lookups)}, indent=2)}\n```"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("def run(line):\n    return total(parse(line))\n")
    (root / "src" / "parse.py").write_text("def parse(line):\n    return line.split() if line else None\n")
    (root / ".env").write_text("PASSWORD=hunter2\n")
    (root / ".gitignore").write_text(".env\n")
    git(root, "init", "-q")
    return root


async def review(files, *answers, window=1_000_000, **extra):
    """Run a review against a model that gives these answers. Returns (response, requests)."""
    provider = Mock()
    provider.generate_content.side_effect = [a if isinstance(a, Exception) else Mock(content=a) for a in answers]
    allocation = SimpleNamespace(file_tokens=50_000, total_tokens=200_000)
    capabilities = Mock(context_window=window, allow_code_generation=False)
    capabilities.get_effective_temperature = capabilities.temperature_constraint.get_corrected_value = lambda t: t
    context = Mock(provider=provider, capabilities=capabilities)
    context.calculate_token_allocation.return_value = allocation
    tool = CodeReviewTool()
    with patch.object(CodeReviewTool, "_resolve_model_context", return_value=("flash", context)):
        result = await tool.execute(
            {
                "step": "Review the change",
                "step_number": 1,
                "total_steps": 1,
                "next_step_required": False,
                "findings": "Looks fine so far",
                "relevant_files": [str(f) for f in files],
                "model": "flash",
                **extra,
            }
        )
    return json.loads(result[0].text), [call.kwargs["prompt"] for call in provider.generate_content.call_args_list]


@pytest.mark.asyncio
async def test_the_reviewer_opens_a_file_that_was_not_listed(project):
    response, prompts = await review([project / "src/app.py"], asking(FIRST, look()), FINAL)

    assert len(prompts) == 2
    assert "line.split()" not in prompts[0] and "line.split()" in prompts[1]
    assert prompts[1].startswith(prompts[0])
    expert = response["expert_analysis"]
    assert response["status"] == "calling_expert_analysis"
    assert expert["raw_analysis"] == FINAL
    assert expert["review_before_lookups"] == FIRST
    assert expert["files_opened"] == {"src/parse.py": ["what parse() returns"]}
    assert "stopped_early" not in expert


@pytest.mark.asyncio
async def test_a_review_without_lookups_reads_as_before(project):
    response, prompts = await review([project / "src/app.py"], FIRST)
    assert len(prompts) == 1
    assert response["expert_analysis"]["raw_analysis"] == FIRST
    assert set(response["expert_analysis"]) == {"status", "raw_analysis", "format", "note"}


@pytest.mark.asyncio
async def test_an_empty_list_of_lookups_is_not_shown(project):
    response, prompts = await review([project / "src/app.py"], asking(FIRST))
    assert len(prompts) == 1
    assert response["expert_analysis"]["raw_analysis"] == FIRST


@pytest.mark.asyncio
async def test_json_in_a_suggested_fix_is_part_of_the_review(project):
    with_fix = f'{FIRST}\n```json\n{{"timeout": 5}}\n```\nThat is all.'
    response, _ = await review([project / "src/app.py"], with_fix)
    assert response["expert_analysis"]["raw_analysis"] == with_fix


@pytest.mark.asyncio
async def test_refused_files_are_listed_and_do_not_end_the_review(project):
    response, prompts = await review(
        [project / "src/app.py"], asking(FIRST, look(target=".env", why="the password")), FINAL
    )
    assert "hunter2" not in "".join(prompts)
    assert response["expert_analysis"]["lookups_refused"] == [".env (the password)"]
    assert response["expert_analysis"]["raw_analysis"] == FINAL


@pytest.mark.parametrize("failure", [RuntimeError("server error"), "", '{"status": "focused_review_required"}'])
@pytest.mark.asyncio
async def test_a_failure_partway_keeps_the_last_good_review(project, failure):
    second = asking(FINAL, look("search", "def total"))
    response, prompts = await review([project / "src/app.py"], asking(FIRST, look()), second, failure)

    assert len(prompts) == 3
    expert = response["expert_analysis"]
    assert response["status"] == "calling_expert_analysis"
    assert expert["raw_analysis"] == FINAL and expert["review_before_lookups"] == FIRST
    assert expert["stopped_early"]
    assert expert["open_checks"] == ["what parse() returns"]


@pytest.mark.asyncio
async def test_the_number_of_rounds_is_limited(project, monkeypatch):
    monkeypatch.setattr(config, "STAGE_REVIEW_MAX_LOOKUP_ROUNDS", 2)
    response, prompts = await review([project / "src/app.py"], *[asking(FIRST, look())] * 5)
    assert len(prompts) == 3
    assert "No more lookups will be run" in prompts[2]
    assert "limit on rounds" in response["expert_analysis"]["stopped_early"]


@pytest.mark.asyncio
async def test_a_slow_first_review_is_kept_but_gets_no_lookups(project, monkeypatch):
    monkeypatch.setattr(config, "STAGE_REVIEW_TIMEOUT_SECONDS", 0)
    response, prompts = await review([project / "src/app.py"], asking(FIRST, look()), FINAL)
    assert len(prompts) == 1
    expert = response["expert_analysis"]
    assert expert["raw_analysis"] == FIRST
    assert "limit on time" in expert["stopped_early"] and "review_before_lookups" not in expert


@pytest.mark.asyncio
async def test_a_round_that_takes_too_long_is_given_up(project):
    async def give_up(request, timeout):
        assert 0 < timeout <= config.STAGE_REVIEW_TIMEOUT_SECONDS
        request.close()
        raise TimeoutError

    with patch("tools.project_lookup.prose_review.asyncio.wait_for", give_up):
        response, _ = await review([project / "src/app.py"], asking(FIRST, look()), FINAL)
    assert response["expert_analysis"]["raw_analysis"] == FIRST
    assert "in time" in response["expert_analysis"]["stopped_early"]


@pytest.mark.asyncio
async def test_unreadable_lookups_do_not_lose_the_review(project):
    broken = FIRST + '\n\n```json\n{"lookups": [{"kind": "run", "command": "ls"}]}\n```'
    response, prompts = await review([project / "src/app.py"], broken)
    assert len(prompts) == 1
    assert response["expert_analysis"]["raw_analysis"] == FIRST
    assert "could not be read" in response["expert_analysis"]["stopped_early"]


@pytest.mark.asyncio
async def test_lookups_can_be_turned_off(project):
    response, prompts = await review([project / "src/app.py"], FIRST, allow_lookups=False)
    assert CODEREVIEW_PROMPT in prompts[0]
    assert response["expert_analysis"]["raw_analysis"] == FIRST


@pytest.mark.asyncio
async def test_files_from_two_projects_open_nothing(project, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "lib.py").write_text("x = 1\n")
    git(other, "init", "-q")
    _, prompts = await review([project / "src/app.py", other / "lib.py"], FIRST)
    assert CODEREVIEW_PROMPT in prompts[0]


@pytest.mark.asyncio
async def test_a_project_folder_can_be_listed(project):
    _, prompts = await review([project], asking(FIRST, look()), FINAL)
    assert len(prompts) == 2


@pytest.mark.asyncio
async def test_a_scope_that_is_too_large_is_reported_as_before(project):
    too_large = {"status": "focused_review_required", "reason": "too big", "suggestion": "split it"}
    response, _ = await review([project / "src/app.py"], json.dumps(too_large))
    assert response["expert_analysis"] == too_large


def test_only_one_section_of_the_prompt_differs():
    limits = Limits(rounds=6, per_round=6, tokens=60_000, deadline=0)
    prompt = build_codereview_lookup_prompt(CODEREVIEW_PROMPT, limits)
    end = "2. IF SCOPE TOO LARGE FOR FOCUSED REVIEW"

    assert "files_required_to_continue" not in prompt and '"lookups"' in prompt
    assert prompt.split("1. IF YOU WANT")[0] == CODEREVIEW_PROMPT.split("1. IF MORE INFORMATION")[0]
    assert prompt.split(end)[1] == CODEREVIEW_PROMPT.split(end)[1]


@pytest.mark.asyncio
async def test_each_model_of_a_panel_gets_the_usual_prompt(project):
    """Panels talk through another path, which cannot run lookups."""
    tool = CodeReviewTool()
    tool.initial_request = "Review the change"
    tool.consolidated_findings.relevant_files = {str(project / "src/app.py")}
    provider = Mock()
    provider.generate_content.return_value = Mock(content=FIRST)
    context = Mock(provider=provider, capabilities=None)
    context.calculate_token_allocation.return_value = SimpleNamespace(file_tokens=50_000, total_tokens=200_000)
    request = tool.get_workflow_request_model()(
        step="Review", step_number=1, total_steps=1, next_step_required=False, findings="", relevant_files=["/a.py"]
    )
    with patch("utils.model_context.ModelContext", return_value=context):
        await tool._run_expert_analysis_for_model(request, "flash")
    assert CODEREVIEW_PROMPT in provider.generate_content.call_args.kwargs["prompt"]


@pytest.mark.asyncio
async def test_two_reviews_at_once_do_not_mix(project):
    """The tool is one shared object, and looking for the project gives other requests a turn."""
    prompts = []

    def provider(name):
        def generate(prompt, **_):
            prompts.append((name, prompt))
            return Mock(content=FIRST)

        return Mock(generate_content=generate)

    tool = CodeReviewTool()
    contexts = {}
    for name in ("one", "two"):
        capabilities = Mock(context_window=1_000_000, allow_code_generation=False)
        capabilities.get_effective_temperature = lambda t: t
        capabilities.temperature_constraint.get_corrected_value = lambda t: t
        contexts[name] = Mock(provider=provider(name), capabilities=capabilities)
        contexts[name].calculate_token_allocation.return_value = SimpleNamespace(
            file_tokens=50_000, total_tokens=200_000
        )

    def arguments(name, file):
        return {
            "step": f"Review {name}",
            "step_number": 1,
            "total_steps": 1,
            "next_step_required": False,
            "findings": f"Findings of {name}",
            "relevant_files": [str(project / file)],
            "model": name,
        }

    with patch.object(
        CodeReviewTool, "_resolve_model_context", lambda self, args, request: (args["model"], contexts[args["model"]])
    ):
        await asyncio.gather(
            tool.execute(arguments("one", "src/app.py")), tool.execute(arguments("two", "src/parse.py"))
        )

    sent = dict(prompts)
    assert "return total(parse(line))" in sent["one"] and "line.split()" not in sent["one"]
    assert "Findings of one" in sent["one"] and "Findings of two" not in sent["one"]
    assert "line.split()" in sent["two"] and "Findings of two" in sent["two"]


@pytest.mark.asyncio
async def test_lookups_turned_off_in_one_step_stay_off(project):
    files = [str(project / "src/app.py")]
    common = {"total_steps": 2, "findings": "n/a", "relevant_files": files, "model": "flash"}
    tool = CodeReviewTool()
    provider = Mock()
    provider.generate_content.return_value = Mock(content=FIRST)
    context = Mock(provider=provider, capabilities=None)
    context.calculate_token_allocation.return_value = SimpleNamespace(file_tokens=50_000, total_tokens=200_000)
    with patch.object(CodeReviewTool, "_resolve_model_context", return_value=("flash", context)):
        first = await tool.execute(
            {"step": "Plan", "step_number": 1, "next_step_required": True, "allow_lookups": False, **common}
        )
        thread = json.loads(first[0].text)["continuation_id"]
        again = CodeReviewTool()  # As after a restart: only the saved conversation is left
        await again.execute(
            {"step": "Done", "step_number": 2, "next_step_required": False, "continuation_id": thread, **common}
        )
    assert CODEREVIEW_PROMPT in provider.generate_content.call_args.kwargs["prompt"]


@pytest.mark.asyncio
async def test_a_short_remark_does_not_replace_the_review(project):
    long_review = "\n".join([FIRST] * 5)
    response, _ = await review([project / "src/app.py"], asking(long_review, look()), "Nothing changed.")
    text = response["expert_analysis"]["raw_analysis"]
    assert text.startswith(long_review) and text.endswith("**After opening files:** Nothing changed.")


@pytest.mark.asyncio
async def test_lookups_that_never_reached_the_reviewer_are_not_called_an_update(project):
    response, _ = await review([project / "src/app.py"], asking(FIRST, look()), RuntimeError("server error"))
    expert = response["expert_analysis"]
    assert expert["raw_analysis"] == FIRST and "RuntimeError" in expert["stopped_early"]
    assert "review_before_lookups" not in expert


@pytest.mark.asyncio
async def test_deeply_nested_lookups_do_not_lose_the_review(project):
    broken = asking(FINAL, look())[:-5] + "[" * 100_000
    response, _ = await review([project / "src/app.py"], asking(FIRST, look()), broken)
    assert FINAL in response["expert_analysis"]["raw_analysis"]
    assert response["expert_analysis"]["review_before_lookups"] == FIRST
