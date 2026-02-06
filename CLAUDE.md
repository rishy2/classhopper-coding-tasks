# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

HUD (hud.ai) evaluation environment template for AI agent coding tasks. Provides a sandboxed Docker environment where agents execute bash commands and edit files, then are graded using hidden test branches.

## Commands

```bash
# Build Docker image
hud build . --build-arg REPO_URL=https://github.com/your-org/your-repo

# Start dev server with hot-reload
hud dev -w tasks -w grading --port 8765

# Run local tests
python local_test.py

# Lint
ruff check .
ruff format .
```

## Architecture

**env.py** - Registers tools (`bash`, `editor`) and scenarios on the HUD Environment. Internal tools prefixed with `_`.

**scenarios.py** - Defines `solve-task` scenario lifecycle (setup → agent interaction → grading). Key helpers: `get_problem_spec()`, `spec_to_statement()`.

**grading/** - Grading system:
- `spec.py`: `@problem` decorator registers tasks to `PROBLEM_REGISTRY`. Core types: `ProblemSpec`, `Grade`, `SubGrade`, `Grader`
- `graders.py`: `AgentPatchGrader` (main - applies test patches, runs JUnit XML tests), `FileSystemGrader`, `DirectoryGrader`
- `runner.py`: `GradingRunner` orchestrates patch application and test execution

**tasks/** - Task definitions using 3-branch pattern:
- `baseline`: Starting state agent sees
- `test`: Hidden tests for grading
- `golden`: Correct solution for validation

**tools/** - `bash.py` (sandboxed shell as ubuntu user), `editor.py` (view, create, str_replace, insert, undo_edit)

## Key Patterns

- `.git` owned by root so agents (ubuntu user) cannot access git history or solution branches
- `PROBLEM_ID` env var selects patches from `/home/root/patches/{problem_id}/`
- Grading requires JUnit XML output from test frameworks
- Hot-reload watches: tasks/, grading/, tools/
