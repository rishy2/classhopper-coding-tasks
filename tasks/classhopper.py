"""ClassHopper bug fixing tasks.

Repository: https://github.com/rishy2/classhopper-hud-eval
Monorepo with backend (FastAPI/Python) and frontend (Next.js/TypeScript)
"""
import logging

from grading import AgentPatchGrader, EnvironmentState, Grade, problem

logger = logging.getLogger(__name__)


@problem(
    id="fix_backend_bugs",
    description="""Fix all 16 bugs in the ClassHopper backend (FastAPI/Python).

The backend is located in the `backend/` directory. You need to find and fix bugs in:

**Easy Bugs (1-4):**
- Bug 1: Wrong Earth radius constant in haversine distance calculation
- Bug 2: Wrong comparison operator (> vs >=) in timeslot limit check
- Bug 3: Inverted boolean filter for online/in-person classes
- Bug 4: Inverted sort order (desc gives asc, asc gives desc)

**Medium Bugs (5-8):**
- Bug 5: Off-by-one error in loop break condition
- Bug 6: Missing await on async function call
- Bug 7: Wrong variable passed to function (class instead of instance)
- Bug 8: Wrong join condition (Course.id vs Course.course_ID)

**Hard Bugs (9-12):**
- Bug 9: Missing db.commit() after visibility change
- Bug 10: Inverted return value in profile completion check
- Bug 11: Return statement only in try block (should be after try/except)
- Bug 12: Wrong return type (data_dict vs db_obj)

**Cross-Stack Bugs (13-16):**
- Bug 13: Wrong response structure (nested vs flat)
- Bug 14: Field name mismatch (classType vs class_type)
- Bug 15: Field casing mismatch (course_Price vs coursePrice)
- Bug 16: HTTP method mismatch (PUT vs POST)

Look at BUGS_TO_FIX.md for detailed hints. Focus on the backend/ directory.

Run tests with: cd backend && pytest tests/test_bug_fixes.py -v
""",
    hints=[],
    difficulty="hard",
    task_type="coding",
    review_level="no-review",
    base="backend_baseline",
    test="backend_test",
    golden="backend_golden",
)
def fix_backend_bugs(state: EnvironmentState) -> Grade:
    """
    Fix all 16 backend bugs in the ClassHopper application.

    Grading:
    - Full score (1.0): All backend tests pass
    - Partial score: Proportional to tests passed
    - Zero score (0.0): No tests pass
    """
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="backend_baseline",
            test="backend_test",
            golden="backend_golden",
            test_files=["backend/tests/test_bug_fixes.py"],
        )
    ])


@problem(
    id="fix_frontend_bugs",
    description="""Fix all 16 bugs in the ClassHopper frontend (Next.js/TypeScript).

The frontend is located in the `frontend/` directory. You need to find and fix bugs in:

**Easy Bugs (1-4):**
- Bug 1: Off-by-one error in phone number formatting (slice offset)
- Bug 2: Wrong comparison operator in time validation (>= vs >)
- Bug 3: Inverted AM/PM logic (12:00 defaults to wrong period)
- Bug 4: Wrong logical operator (&& vs ||) in location validation

**Medium Bugs (5-8):**
- Bug 5: Wrong field lookup for email
- Bug 6: Inverted payment status check (=== vs !==)
- Bug 7: Wrong pluralization ("sessionss" double s)
- Bug 8: Wrong array join separator (space vs comma)

**Hard Bugs (9-12):**
- Bug 9: Array index starts at 1 instead of 0 in Stripe metadata
- Bug 10: Array access before length check
- Bug 11: Missing type handling for undefined search params
- Bug 12: Double price multiplication (100 * 100)

**Cross-Stack Bugs (13-16):**
- Bug 13: Wrong field name (timeslot_id vs time_slot_id)
- Bug 14: Field name mismatch (classType vs class_type)
- Bug 15: Field casing mismatch (coursePrice vs course_Price)
- Bug 16: HTTP method mismatch (POST vs PUT)

Look at BUGS_TO_FIX.md for detailed hints. Focus on the frontend/ directory.

Run tests with: cd frontend && npm install && npx vitest run
""",
    hints=[],
    difficulty="hard",
    task_type="coding",
    review_level="no-review",
    base="frontend_baseline",
    test="frontend_test",
    golden="frontend_golden",
)
def fix_frontend_bugs(state: EnvironmentState) -> Grade:
    """
    Fix all 16 frontend bugs in the ClassHopper application.

    Grading:
    - Full score (1.0): All frontend tests pass
    - Partial score: Proportional to tests passed
    - Zero score (0.0): No tests pass
    """
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="frontend_baseline",
            test="frontend_test",
            golden="frontend_golden",
            test_files=["frontend/src/__tests__/bug-fixes.test.ts"],
        )
    ])
