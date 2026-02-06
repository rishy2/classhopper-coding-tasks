"""ScheduleHero Evaluation Tasks.

Repository: https://github.com/rishy2/schedulehero-eval-tasks

Task naming convention:
- be-bug-{N}/baseline - Backend bug N, starting state
- be-bug-{N}/test     - Backend bug N, with hidden tests
- be-bug-{N}/golden   - Backend bug N, correct solution
- fe-bug-{N}/baseline - Frontend bug N, starting state
- fe-bug-{N}/test     - Frontend bug N, with hidden tests
- fe-bug-{N}/golden   - Frontend bug N, correct solution

Tech stack:
- Backend: Node.js 20, Hono framework, Drizzle ORM, PostgreSQL
- Frontend: Next.js 14, React, Tailwind CSS, Radix UI

To add bugs:
1. Create baseline branch with the bug
2. Create test branch with hidden tests that fail on baseline, pass on golden
3. Create golden branch with the fix
4. Register the task below using @problem decorator
"""

import logging

from grading import AgentPatchGrader, EnvironmentState, Grade, problem

logger = logging.getLogger(__name__)


# ============================================================================
# BACKEND BUGS - Add your backend bugs here
# ============================================================================

@problem(
    id="sh-be-bug-1",
    description="""Fix the schedule name persistence bug in ScheduleHero backend.

Users report that when they edit a schedule and change its name, the new name
is not saved. The courses are updated correctly, but the schedule name reverts
to the old value after refresh.

The backend is in the `backend/` directory.
Run tests with: cd backend && npm run test
""",
    hints=[
        "Look at the editSchedule function in src/utils.ts.",
        "Check if the schedule name is being updated in the database.",
    ],
    difficulty="easy",
    task_type="bugfix",
    review_level="no-review",
    base="sh-be-bug-1/baseline",
    test="sh-be-bug-1/test",
    golden="sh-be-bug-1/golden",
)
def sh_be_bug_1(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="sh-be-bug-1/baseline",
            test="sh-be-bug-1/test",
            golden="sh-be-bug-1/golden",
            test_files=["backend/tests/test_bug_1.js"],
        )
    ])


# Example template for additional backend bugs:
#
# @problem(
#     id="sh-be-bug-2",
#     description="""Description here...""",
#     hints=["Hint 1", "Hint 2"],
#     difficulty="easy",
#     task_type="bugfix",
#     review_level="no-review",
#     base="sh-be-bug-2/baseline",
#     test="sh-be-bug-2/test",
#     golden="sh-be-bug-2/golden",
# )
# def sh_be_bug_2(state: EnvironmentState) -> Grade:
#     return Grade.from_subscores([
#         AgentPatchGrader.grade(
#             state=state,
#             weight=1.0,
#             base="sh-be-bug-2/baseline",
#             test="sh-be-bug-2/test",
#             golden="sh-be-bug-2/golden",
#             test_files=["backend/tests/test_bug_2.ts"],
#         )
#     ])


# ============================================================================
# FRONTEND BUGS - Add your frontend bugs here
# ============================================================================

# Example template for frontend bugs:
#
# @problem(
#     id="sh-fe-bug-1",
#     description="""Fix the schedule display bug in ScheduleHero frontend.
#
# Users report that course times are displayed incorrectly on the schedule grid.
#
# The frontend is in the `frontend/` directory.
# Run tests with: cd frontend && npm run test
# """,
#     hints=[
#         "Check the time conversion logic.",
#         "Look at the ScheduleGrid component.",
#     ],
#     difficulty="easy",
#     task_type="bugfix",
#     review_level="no-review",
#     base="sh-fe-bug-1/baseline",
#     test="sh-fe-bug-1/test",
#     golden="sh-fe-bug-1/golden",
# )
# def sh_fe_bug_1(state: EnvironmentState) -> Grade:
#     return Grade.from_subscores([
#         AgentPatchGrader.grade(
#             state=state,
#             weight=1.0,
#             base="sh-fe-bug-1/baseline",
#             test="sh-fe-bug-1/test",
#             golden="sh-fe-bug-1/golden",
#             test_files=["frontend/__tests__/test_bug_1.tsx"],
#         )
#     ])
