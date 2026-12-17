# Claude Development Guide for PAL MCP Server

This file contains essential commands and workflows for developing and maintaining the PAL MCP Server when working with Claude. Use these instructions to efficiently run quality checks, manage the server, check logs, and run tests.

## Quick Reference Commands

### Code Quality Checks

Before making any changes or submitting PRs, always run the comprehensive quality checks:

```bash
# Activate virtual environment first
source venv/bin/activate

# Run all quality checks (linting, formatting, tests)
./code_quality_checks.sh
```

This script automatically runs:
- Ruff linting with auto-fix
- Black code formatting 
- Import sorting with isort
- Complete unit test suite (excluding integration tests)
- Verification that all checks pass 100%

**Run Integration Tests (requires API keys):**
```bash
# Run integration tests that make real API calls
./run_integration_tests.sh

# Run integration tests + simulator tests
./run_integration_tests.sh --with-simulator
```

### Server Management

#### Setup/Update the Server
```bash
# Run setup script (handles everything)
./run-server.sh
```

This script will:
- Set up Python virtual environment
- Install all dependencies
- Create/update .env file
- Configure MCP with Claude
- Verify API keys

#### View Logs
```bash
# Follow logs in real-time
./run-server.sh -f

# Or manually view logs
tail -f logs/mcp_server.log
```

### Log Management

#### View Server Logs
```bash
# View last 500 lines of server logs
tail -n 500 logs/mcp_server.log

# Follow logs in real-time
tail -f logs/mcp_server.log

# View specific number of lines
tail -n 100 logs/mcp_server.log

# Search logs for specific patterns
grep "ERROR" logs/mcp_server.log
grep "tool_name" logs/mcp_activity.log
```

#### Monitor Tool Executions Only
```bash
# View tool activity log (focused on tool calls and completions)
tail -n 100 logs/mcp_activity.log

# Follow tool activity in real-time
tail -f logs/mcp_activity.log

# Use simple tail commands to monitor logs
tail -f logs/mcp_activity.log | grep -E "(TOOL_CALL|TOOL_COMPLETED|ERROR|WARNING)"
```

#### Available Log Files

**Current log files (with proper rotation):**
```bash
# Main server log (all activity including debug info) - 20MB max, 10 backups
tail -f logs/mcp_server.log

# Tool activity only (TOOL_CALL, TOOL_COMPLETED, etc.) - 20MB max, 5 backups  
tail -f logs/mcp_activity.log
```

**For programmatic log analysis (used by tests):**
```python
# Import the LogUtils class from simulator tests
from simulator_tests.log_utils import LogUtils

# Get recent logs
recent_logs = LogUtils.get_recent_server_logs(lines=500)

# Check for errors
errors = LogUtils.check_server_logs_for_errors()

# Search for specific patterns
matches = LogUtils.search_logs_for_pattern("TOOL_CALL.*debug")
```

### Testing

Simulation tests are available to test the MCP server in a 'live' scenario, using your configured
API keys to ensure the models are working and the server is able to communicate back and forth. 

**IMPORTANT**: After any code changes, restart your Claude session for the changes to take effect.

#### Run All Simulator Tests
```bash
# Run the complete test suite
python communication_simulator_test.py

# Run tests with verbose output
python communication_simulator_test.py --verbose
```

#### Quick Test Mode (Recommended for Time-Limited Testing)
```bash
# Run quick test mode - 6 essential tests that provide maximum functionality coverage
python communication_simulator_test.py --quick

# Run quick test mode with verbose output
python communication_simulator_test.py --quick --verbose
```

**Quick mode runs these 6 essential tests:**
- `cross_tool_continuation` - Cross-tool conversation memory testing (chat, thinkdeep, codereview, analyze, debug)
- `conversation_chain_validation` - Core conversation threading and memory validation
- `consensus_workflow_accurate` - Consensus tool with flash model and stance testing
- `codereview_validation` - CodeReview tool with flash model and multi-step workflows
- `planner_validation` - Planner tool with flash model and complex planning workflows
- `token_allocation_validation` - Token allocation and conversation history buildup testing

**Why these 6 tests:** They cover the core functionality including conversation memory (`utils/conversation_memory.py`), chat tool functionality, file processing and deduplication, model selection (flash/flashlite/o3), and cross-tool conversation workflows. These tests validate the most critical parts of the system in minimal time.

**Note:** Some workflow tools (analyze, codereview, planner, consensus, etc.) require specific workflow parameters and may need individual testing rather than quick mode testing.

#### Run Individual Simulator Tests (For Detailed Testing)
```bash
# List all available tests
python communication_simulator_test.py --list-tests

# RECOMMENDED: Run tests individually for better isolation and debugging
python communication_simulator_test.py --individual basic_conversation
python communication_simulator_test.py --individual content_validation
python communication_simulator_test.py --individual cross_tool_continuation
python communication_simulator_test.py --individual memory_validation

# Run multiple specific tests
python communication_simulator_test.py --tests basic_conversation content_validation

# Run individual test with verbose output for debugging
python communication_simulator_test.py --individual memory_validation --verbose
```

Available simulator tests include:
- `basic_conversation` - Basic conversation flow with chat tool
- `content_validation` - Content validation and duplicate detection
- `per_tool_deduplication` - File deduplication for individual tools
- `cross_tool_continuation` - Cross-tool conversation continuation scenarios
- `cross_tool_comprehensive` - Comprehensive cross-tool file deduplication and continuation
- `line_number_validation` - Line number handling validation across tools
- `memory_validation` - Conversation memory validation
- `model_thinking_config` - Model-specific thinking configuration behavior
- `o3_model_selection` - O3 model selection and usage validation
- `ollama_custom_url` - Ollama custom URL endpoint functionality
- `openrouter_fallback` - OpenRouter fallback behavior when only provider
- `openrouter_models` - OpenRouter model functionality and alias mapping
- `token_allocation_validation` - Token allocation and conversation history validation
- `testgen_validation` - TestGen tool validation with specific test function
- `refactor_validation` - Refactor tool validation with codesmells
- `conversation_chain_validation` - Conversation chain and threading validation
- `consensus_stance` - Consensus tool validation with stance steering (for/against/neutral)

**Note**: All simulator tests should be run individually for optimal testing and better error isolation.

#### Run Unit Tests Only
```bash
# Run all unit tests (excluding integration tests that require API keys)
python -m pytest tests/ -v -m "not integration"

# Run specific test file
python -m pytest tests/test_refactor.py -v

# Run specific test function
python -m pytest tests/test_refactor.py::TestRefactorTool::test_format_response -v

# Run tests with coverage
python -m pytest tests/ --cov=. --cov-report=html -m "not integration"
```

#### Run Integration Tests (Uses Free Local Models)

**Setup Requirements:**
```bash
# 1. Install Ollama (if not already installed)
# Visit https://ollama.ai or use brew install ollama

# 2. Start Ollama service
ollama serve

# 3. Pull a model (e.g., llama3.2)
ollama pull llama3.2

# 4. Set environment variable for custom provider
export CUSTOM_API_URL="http://localhost:11434"
```

**Run Integration Tests:**
```bash
# Run integration tests that make real API calls to local models
python -m pytest tests/ -v -m "integration"

# Run specific integration test
python -m pytest tests/test_prompt_regression.py::TestPromptIntegration::test_chat_normal_prompt -v

# Run all tests (unit + integration)
python -m pytest tests/ -v
```

**Note**: Integration tests use the local-llama model via Ollama, which is completely FREE to run unlimited times. Requires `CUSTOM_API_URL` environment variable set to your local Ollama endpoint. They can be run safely in CI/CD but are excluded from code quality checks to keep them fast.

### Development Workflow

#### Before Making Changes
1. Ensure virtual environment is activated: `source .pal_venv/bin/activate`
2. Run quality checks: `./code_quality_checks.sh`
3. Check logs to ensure server is healthy: `tail -n 50 logs/mcp_server.log`

#### After Making Changes
1. Run quality checks again: `./code_quality_checks.sh`
2. Run integration tests locally: `./run_integration_tests.sh`
3. Run quick test mode for fast validation: `python communication_simulator_test.py --quick`
4. Run relevant specific simulator tests if needed: `python communication_simulator_test.py --individual <test_name>`
5. Check logs for any issues: `tail -n 100 logs/mcp_server.log`
6. Restart Claude session to use updated code

#### Before Committing/PR
1. Final quality check: `./code_quality_checks.sh`
2. Run integration tests: `./run_integration_tests.sh`
3. Run quick test mode: `python communication_simulator_test.py --quick`
4. Run full simulator test suite (optional): `./run_integration_tests.sh --with-simulator`
5. Verify all tests pass 100%

### Common Troubleshooting

#### Server Issues
```bash
# Check if Python environment is set up correctly
./run-server.sh

# View recent errors
grep "ERROR" logs/mcp_server.log | tail -20

# Check virtual environment
which python
# Should show: .../pal-mcp-server/.pal_venv/bin/python
```

#### Test Failures
```bash
# First try quick test mode to see if it's a general issue
python communication_simulator_test.py --quick --verbose

# Run individual failing test with verbose output
python communication_simulator_test.py --individual <test_name> --verbose

# Check server logs during test execution
tail -f logs/mcp_server.log

# Run tests with debug output
LOG_LEVEL=DEBUG python communication_simulator_test.py --individual <test_name>
```

#### Linting Issues
```bash
# Auto-fix most linting issues
ruff check . --fix
black .
isort .

# Check what would be changed without applying
ruff check .
black --check .
isort --check-only .
```

### File Structure Context

- `./code_quality_checks.sh` - Comprehensive quality check script
- `./run-server.sh` - Server setup and management
- `communication_simulator_test.py` - End-to-end testing framework
- `simulator_tests/` - Individual test modules
- `tests/` - Unit test suite
- `tools/` - MCP tool implementations
- `providers/` - AI provider implementations
- `systemprompts/` - System prompt definitions
- `logs/` - Server log files

### Environment Requirements

- Python 3.9+ with virtual environment
- All dependencies from `requirements.txt` installed
- Proper API keys configured in `.env` file

This guide provides everything needed to efficiently work with the PAL MCP Server codebase using Claude. Always run quality checks before and after making changes to ensure code integrity.

## Multi-Model Debate Modes

The debate server (`mcp__debate__*`) supports multiple modes controlled by per-call parameters.
All debate-capable tools (chat, debug, codereview, planner, etc.) accept these parameters.

### Default: One Outside Reviewer

Use one strong model from a different company than the model that did the work, and no debate mode. This covers code reviews too. Check each finding against the source before acting on it. Use the modes below only when the user asks for several models or a debate. Evidence: `specs/002-speckit-stage-reviews/research.md`.

### Quick Reference

| Mode | Parameters | What It Does |
|------|-----------|-------------|
| **A — Baseline** | `debate_mode=false` (or omit) | Single model, single call. Standard PAL behavior. |
| **B — Ensemble Selection** | `debate_mode=true, debate_max_rounds=1, synthesis_mode="select_best"` | 3 models answer in parallel. A judge scores each 1-10 and picks the best. No adversarial debate. |
| **C — Debate (no context enrichment)** | `debate_mode=true, debate_max_rounds=2, enable_context_requests=false` | Round 1: independent analysis. Round 2: models critique each other. No file/web requests between rounds. |
| **D — Full Debate** | `debate_mode=true, debate_max_rounds=2, enable_context_requests=true` | Same as C but models can request files/web searches after Round 1. Caller gathers and provides for Round 2. |
| **E — Adaptive** | Per-call: `escalation_mode="adaptive"` for implementation, Config D for design | Caller decides which calls get full debate vs single-model with auto-escalation. |

### Presets (conversational shorthand)

Instead of setting individual parameters, use `debate_preset`:

| Preset | What it does | Equivalent to |
|--------|-------------|---------------|
| `"ensemble"` / `"pick_best"` | 3 models, pick best (Config B) | `debate_max_rounds=1, synthesis_mode="select_best"` |
| `"debate"` / `"adversarial"` | 2-round adversarial debate (Config C) | `debate_max_rounds=2, enable_context_requests=false` |
| `"full"` / `"research"` | Debate + context requests (Config D) | `debate_max_rounds=2, enable_context_requests=true` |
| `"quick"` / `"parallel"` | 1 round, synthesize (no debate) | `debate_max_rounds=1` |

### Examples

**Ensemble — pick best of 3 (conversational):**
```
Use mcp__debate__chat with debate_mode=true, debate_preset="ensemble", prompt="..."
```

**Adversarial debate (conversational):**
```
Use mcp__debate__chat with debate_mode=true, debate_preset="debate", prompt="..."
```

**Full debate with context requests:**
```
Use mcp__debate__chat with debate_mode=true, debate_preset="full", prompt="..."
```

**Or use raw parameters for full control:**
```
Use mcp__debate__chat with debate_mode=true, debate_max_rounds=2, synthesis_mode="select_best", enable_context_requests=true, prompt="..."
```

**Specify exact models:**
```
Use mcp__debate__chat with debate_mode=true, debate_models=[{"alias":"gemini","model":"gemini-4-hydrogen"},{"alias":"gpt","model":"gpt-6.2-sol"},{"alias":"minimax","model":"minimax/minimax-m4"}], prompt="..."
```

### Default Models (from .env)
When `debate_models` is not specified, uses `DEBATE_DEFAULT_MODELS` from `.env`:
`gpt-6.2-sol, gemini-4-hydrogen, minimax/minimax-m4` (synthesis: `anthropic/claude-opus-5.5`)

GPT and Gemini 4 Hydrogen (half Neon's cost) run on their native keys; MiniMax M4 runs via OpenRouter.
Claude is the caller, so it is left out of the roster.

**HARD RULE — one panelist per model family.** Every model on a debate panel (default roster,
per-tool overrides, and any per-call `debate_models`) must come from a different family:
OpenAI, Google, Anthropic, MiniMax, Moonshot, Z.ai, DeepSeek, Qwen, Meta, xAI, etc. Never put two
models from one family on a panel, not even to close an ability gap: same-family models share
blind spots, which defeats the point of a debate. If no strong model is available from a new
family, accept a weaker one or run fewer panelists; never double up. The rule covers the reviewing
panelists only: the synthesis (combining) model may come from any family, including Claude.

### Per-Tool Overrides (from .env)
- **Code review** and **Planner**: same roster as the default
- Add more with `DEBATE_MODELS_<TOOLNAME>` in `.env` (supported: codereview, planner, debug, secaudit, analyze, chat, refactor, docgen, testgen)

### Output Format
Debate results show as markdown with:
- Header: models, participation per round, timing, config, warnings
- Round 1: each model's full independent analysis
- Round 2: each model's adversarial critique of the others
- Context Requests: what models asked for (files, web searches, docs)
- Synthesis: merged result with agreement/disagreement/recommendations

### Ablation Benchmarking
Configs A-E are designed for ablation testing. Run the same prompt through each config and compare:
- Does diversity help? (A vs B)
- Does debate add value? (B vs C)
- Does context enrichment help? (C vs D)
- Does adaptive intensity match full debate quality? (C vs E)

## Active Technologies
- Python 3.12 — inherited from PAL/Zen upstream + mcp (MCP SDK), pydantic, google-generativeai, openai, (001-multi-model-agent-teams)
- In-memory sessions (transient); JSONL files on disk for evaluation (001-multi-model-agent-teams)
- Python 3.12 + mcp, pydantic, and the existing provider libraries; nothing new (002-speckit-stage-reviews)
- One line per review in `logs/evaluation.jsonl` (002-speckit-stage-reviews)

## Recent Changes
- 001-multi-model-agent-teams: Added Python 3.12 — inherited from PAL/Zen upstream + mcp (MCP SDK), pydantic, google-generativeai, openai,
