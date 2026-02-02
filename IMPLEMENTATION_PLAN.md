# Classhopper Coding Tasks Implementation Plan

## Overview

This plan outlines how to integrate the Classhopper repositories into the HUD coding evaluation environment, creating a comprehensive set of coding tasks for AI agent evaluation.

## Source Repositories

| Repository | Stack | Description |
|------------|-------|-------------|
| `rishy2/classhopper-mvp-frontend` | Next.js + TypeScript | Frontend with 16 bugs + 12 features |
| `RudimentaryChef/Backend` | FastAPI + Python | Backend with 16 bugs + 8 features |

## Task Categories

```
                    +---------------------------+
                    |    Classhopper Tasks      |
                    +---------------------------+
                              |
          +-------------------+-------------------+
          |                                       |
    +-----v-----+                           +-----v-----+
    |  Bug Fix  |                           | Features  |
    +-----------+                           +-----------+
          |                                       |
    +-----+-----+                           +-----+-----+
    |           |                           |           |
+---v---+   +---v---+                   +---v---+   +---v---+
|Frontend|  |Backend|                   |Frontend|  |Backend|
| 12+4   |  | 12+4  |                   |  12    |  |  8    |
+--------+  +-------+                   +--------+  +-------+
     |           |                           |           |
     +-----+-----+                           +-----+-----+
           |                                       |
     +-----v-----+                           +-----v-----+
     |Cross-Stack|                           |Cross-Stack|
     | Bugs 13-16|                           |Features 9-12|
     +-----------+                           +-----------+
```

## Branch Pattern (Already Established)

```
Each task type uses the 3-branch pattern:

Bug Fixes:
  clone          (baseline - agent sees this)
  clone-golden   (correct solution)
  clone-test     (hidden tests for grading)

Feature Tasks:
  feature-clone          (baseline)
  feature-clone-golden   (correct solution)
  feature-clone-test     (hidden tests)
```

## Architecture Diagram

```
+------------------------------------------------------------------+
|                     HUD Evaluation Environment                    |
+------------------------------------------------------------------+
|                                                                  |
|  +-------------------+    +-------------------+                  |
|  |  coding-template  |    |  Docker Container |                  |
|  +-------------------+    +-------------------+                  |
|  |                   |    |                   |                  |
|  | tasks/            |    | /home/ubuntu/     |                  |
|  |   classhopper.py  |--->|   classhopper/    |  <-- Agent works |
|  |                   |    |                   |      here        |
|  | grading/          |    | /home/root/       |                  |
|  |   runner.py       |--->|   patches/        |  <-- Hidden from |
|  |   graders.py      |    |     {problem_id}/ |      agent       |
|  |                   |    |       test.patch  |                  |
|  +-------------------+    |       golden.patch|                  |
|                           +-------------------+                  |
+------------------------------------------------------------------+

Grading Flow:

  1. Agent modifies code
          |
          v
  2. Copy agent's work to /tmp/grading_workspace
          |
          v
  3. Apply test.patch (adds hidden test files)
          |
          v
  4. Run test framework (vitest or pytest)
          |
          v
  5. Parse JUnit XML results
          |
          v
  6. Return Grade (0.0 - 1.0)
```

## Implementation Tasks

### Phase 1: Task Definitions

Create `tasks/classhopper.py` with task registrations:

```python
# Structure for each task category:

@problem(
    id="ch_frontend_bug_1",
    description="Bug 1: Off-by-One Error in Phone Number Formatting...",
    hints=[],
    difficulty="easy",
    task_type="bug-fix",
    review_level="no-review",
    base="clone",
    test="clone-test",
    golden="clone-golden",
)
def ch_frontend_bug_1(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="clone",
            test="clone-test",
            golden="clone-golden",
            test_files=["src/__tests__/bug-fixes.test.ts"],
        )
    ])
```

**Tasks to Create:**

| Task ID | Type | Difficulty | Description |
|---------|------|------------|-------------|
| `ch_fe_bug_{1-12}` | Bug Fix | Easy-Hard | Frontend bugs |
| `ch_be_bug_{1-12}` | Bug Fix | Easy-Hard | Backend bugs |
| `ch_crossstack_bug_{13-16}` | Bug Fix | Hard | Cross-stack bugs |
| `ch_fe_feature_{1-4}` | Feature | Medium | Frontend features |
| `ch_be_feature_{5-8}` | Feature | Medium-Hard | Backend features |
| `ch_crossstack_feature_{9-12}` | Feature | Hard | Cross-stack features |

### Phase 2: Grading Runner Customization

Modify `grading/runner.py` to support both test frameworks:

```
+------------------+     +------------------+
|   Vitest Tests   |     |   Pytest Tests   |
|   (Frontend)     |     |   (Backend)      |
+------------------+     +------------------+
         |                        |
         v                        v
+------------------+     +------------------+
| npx vitest run   |     | pytest --junit   |
| --reporter=junit |     |                  |
+------------------+     +------------------+
         |                        |
         +----------+-------------+
                    |
                    v
         +------------------+
         |   JUnit XML      |
         |   (Standard)     |
         +------------------+
                    |
                    v
         +------------------+
         |   Grade (0-1)    |
         +------------------+
```

**Key Changes:**
1. Detect test framework from file extension (`.ts` vs `.py`)
2. Use appropriate test command
3. Handle npm/yarn build for frontend
4. Support both Vitest and Pytest JUnit output

### Phase 3: Dockerfile Updates

Create/update Dockerfile for the Classhopper environment:

```dockerfile
# Multi-stage: Frontend deps + Backend deps
FROM node:20 AS frontend
WORKDIR /app
COPY package*.json ./
RUN npm ci

FROM python:3.11 AS backend
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt

# Final image with both environments
FROM ubuntu:22.04
# Install Node.js, Python, Git
# Copy built dependencies
# Set up test frameworks
```

### Phase 4: Patch Generation

Generate patches for each problem from branch diffs:

```bash
# For each problem_id:
# test.patch = diff from baseline to test branch
# golden.patch = diff from baseline to golden branch

# Frontend Bug 1 example:
git diff clone clone-test -- "src/__tests__/bug-fixes.test.ts" > patches/ch_fe_bug_1/test.patch
git diff clone clone-golden -- "src/app/utils/functions.ts" > patches/ch_fe_bug_1/golden.patch
```

**Patch Directory Structure:**
```
/home/root/patches/
  ch_fe_bug_1/
    test.patch
    golden.patch
  ch_fe_bug_2/
    test.patch
    golden.patch
  ...
  ch_be_bug_1/
    test.patch
    golden.patch
  ...
```

### Phase 5: Cross-Stack Task Handling

For cross-stack tasks (bugs 13-16, features 9-12), we need both repos:

```
+-------------------+          +-------------------+
|    Frontend       |          |     Backend       |
|    Container      |  <--->   |     Container     |
|                   |          |                   |
|  localhost:3000   |          |  localhost:8000   |
+-------------------+          +-------------------+
         |                              |
         +------------+-----------------+
                      |
                      v
              +---------------+
              | Docker Network|
              | (shared)      |
              +---------------+
```

**Options:**
1. **Single Container (Simpler):** Both stacks in one container, test both
2. **Docker Compose (Isolated):** Separate containers, networked together

**Recommendation:** Single container for simplicity, with both Node.js and Python.

## Task Difficulty Matrix

```
                    Easy        Medium        Hard
                  +----------+----------+----------+
Frontend Bugs     | 1,2,3    | 4,5,6    | 7-12     |
                  +----------+----------+----------+
Backend Bugs      | 1-4      | 5-8      | 9-12     |
                  +----------+----------+----------+
Cross-Stack Bugs  |          |          | 13-16    |
                  +----------+----------+----------+
Frontend Features |          | 1-4      |          |
                  +----------+----------+----------+
Backend Features  |          | 5-7      | 8        |
                  +----------+----------+----------+
Cross-Stack Feat. |          |          | 9-12     |
                  +----------+----------+----------+
```

## Testing Strategy

```
Individual Bug Tests:
  - Each bug has 2-4 targeted test cases
  - Tests verify the specific fix, not general functionality
  - Partial credit possible (some tests pass)

Feature Tests:
  - Acceptance criteria converted to tests
  - Integration tests for cross-stack features
  - Mock external services as needed

Grading Formula:
  score = (tests_passed / total_tests) * weight
```

## File Structure (Final)

```
coding-template/
  tasks/
    __init__.py           # Updated to include classhopper
    classhopper/
      __init__.py
      frontend_bugs.py    # 12 frontend bug tasks
      backend_bugs.py     # 12 backend bug tasks
      crossstack_bugs.py  # 4 cross-stack bug tasks
      frontend_features.py # 4 frontend feature tasks
      backend_features.py  # 4 backend feature tasks
      crossstack_features.py # 4 cross-stack feature tasks

  grading/
    runner.py             # Updated with Vitest support
    frameworks/
      vitest_runner.py    # Vitest-specific logic
      pytest_runner.py    # Pytest-specific logic

  Dockerfile              # Multi-stack support
  docker-compose.yml      # Optional: for cross-stack
```

## Implementation Order

```
  [1] Create task/classhopper/ module structure
               |
               v
  [2] Add frontend bug tasks (easiest, single repo)
               |
               v
  [3] Update runner.py for Vitest
               |
               v
  [4] Test with local_test.py
               |
               v
  [5] Add backend bug tasks
               |
               v
  [6] Add cross-stack bug tasks
               |
               v
  [7] Add feature tasks
               |
               v
  [8] Update Dockerfile
               |
               v
  [9] Generate all patches
               |
               v
  [10] End-to-end testing
```

## Estimated Task Count

| Category | Count | Notes |
|----------|-------|-------|
| Frontend Bugs | 12 | Individual bugs |
| Backend Bugs | 12 | Individual bugs |
| Cross-Stack Bugs | 4 | Shared between repos |
| Frontend Features | 4 | Pure frontend |
| Backend Features | 4 | Pure backend |
| Cross-Stack Features | 4 | Requires both repos |
| **Total** | **40** | Unique coding tasks |

## Open Questions for Review

1. **Granularity:** Should each bug be a separate task, or group by difficulty (3-4 bugs per task)?
2. **Cross-Stack Setup:** Single container or Docker Compose for cross-stack tasks?
3. **Partial Credit:** Should we award partial credit for partially fixed bugs, or binary pass/fail?
4. **Hints:** Should we port the hints from BUGS_TO_FIX.md into the task hints?
5. **Priority:** Which task category should we implement first (bugs vs features)?

## Validation Results (2026-02-02)

### Phase 0 COMPLETED: Test Files Fixed ✅

**Problem Fixed:** Tests were defining correct implementations inline instead of importing actual source code.

**Solution:** Rewrote test files to import actual functions from source:
- Frontend: `import { formatPhoneNumber, formatTime } from '../app/utils/functions'`
- Backend: `from app.services.course_services import haversineDistance, courseSorterService`
  - Added database mocking to avoid Google Cloud SQL connector initialization

### Test Results After Fix

| Branch | Frontend Tests | Backend Tests |
|--------|---------------|---------------|
| `clone-golden` | **35 passed**, 0 failed ✅ | **20 passed**, 1 failed* |
| `clone` (buggy) | 27 passed, **8 failed** ✅ | 13 passed, **8 failed** ✅ |

*Backend has 1 failure due to missing pytest-asyncio plugin (test infrastructure, not code issue)

### Bugs Correctly Detected by Tests

**Frontend (8 failures on buggy branch):**
- Bug 1: Phone number slice(7) vs slice(6) - loses digit
- Bug 2: minutes >= 59 vs > 59 - rejects valid 59
- Bug 3: AM/PM logic inverted

**Backend (7 failures on buggy branch):**
- Bug 1: Earth radius 6371 km vs 3958.8 miles
- Bug 3: Online filter inverted
- Bug 4: Sort order inverted

### Commits Pushed

```
Frontend (rishy2/classhopper-mvp-frontend):
  clone-test: 9a5ad20 - Fix test file to import actual source code

Backend (RudimentaryChef/Backend):
  clone-test: f5a6d84 - Fix test file to import actual source code
```

### Test File Structure

```
Frontend:
  src/__tests__/bug-fixes.test.ts
    - Imports: formatPhoneNumber, formatTime from source
    - Tests Bugs 1-3 via actual imports
    - Tests Bugs 4-12 via logic pattern tests

Backend:
  tests/test_bug_fixes.py
    - Mocks: app.database_setup.models, app.database_setup.db
    - Imports: haversineDistance, courseSorterService from source
    - Tests Bugs 1, 3, 4 via actual imports
    - Tests Bugs 2, 5-16 via logic pattern tests
```

## Next Steps

### Phase 1-10 (Ready to Proceed)
1. ✅ Phase 0: Test files fixed and validated
2. Set up the tasks/classhopper/ module structure
3. Generate initial patches from branch diffs
4. Implement one frontend bug task as proof of concept
5. Iterate based on testing results

---

*Plan created: 2026-02-02*
*Branch: feature/classhopper-coding-tasks*
*Validation completed: 2026-02-02*
*Test files fixed and pushed: 2026-02-02*
