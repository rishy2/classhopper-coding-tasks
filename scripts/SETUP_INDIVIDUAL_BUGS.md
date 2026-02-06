# Setting Up Individual Bug Tasks

## Overview

To create 32 individual bug tasks, we need 96 branches (3 per bug):
- `{prefix}-bug-{N}/baseline` - Code with ONLY this bug
- `{prefix}-bug-{N}/test` - Baseline + test for this bug
- `{prefix}-bug-{N}/golden` - Clean code (bug fixed)

## The Challenge

The current `classhopper-hud-eval` repo has:
- `backend_baseline` - ALL 16 backend bugs
- `backend_golden` - ALL bugs fixed
- `backend_test` - Tests for ALL bugs

For individual tasks, we need to **isolate** each bug.

## Approach

### Strategy: Start from Golden, Introduce One Bug

```
golden (clean) ──┬── introduce bug 1 ──> be-bug-1/baseline
                 ├── introduce bug 2 ──> be-bug-2/baseline
                 ├── introduce bug 3 ──> be-bug-3/baseline
                 └── ...
```

### Step-by-Step for Each Bug

#### Backend Bug 1: Earth Radius

**1. Create baseline (golden + introduce bug):**
```bash
git checkout -b be-bug-1/baseline origin/backend_golden

# Edit backend/app/services/course_services.py
# Change: R = 3958.8  →  R = 6371.0

git commit -am "Introduce bug 1: wrong Earth radius"
git push origin be-bug-1/baseline
```

**2. Create test branch (baseline + test file):**
```bash
git checkout -b be-bug-1/test be-bug-1/baseline

# Create backend/tests/test_bug_1.py with ONLY bug 1 tests
cat > backend/tests/test_bug_1.py << 'EOF'
"""Test for Bug 1: Earth Radius"""
import pytest
from app.services.course_services import haversineDistance

class TestBug1EarthRadius:
    def test_nyc_to_la_returns_miles(self):
        distance = haversineDistance(-74.006, 40.7128, -118.2437, 34.0522)
        assert 2400 < distance < 2500, f"Expected ~2451 miles, got {distance}"

    def test_one_degree_latitude_is_about_69_miles(self):
        distance = haversineDistance(-74.0, 40.0, -74.0, 41.0)
        assert 60 < distance < 80, f"Expected ~69 miles, got {distance}"
EOF

git add backend/tests/test_bug_1.py
git commit -m "Add test for bug 1"
git push origin be-bug-1/test
```

**3. Create golden branch (clean code):**
```bash
git checkout -b be-bug-1/golden origin/backend_golden
git push origin be-bug-1/golden
```

---

## Bug Reference Table

### Backend Bugs

| Bug | File | Baseline (buggy) | Golden (fixed) |
|-----|------|------------------|----------------|
| 1 | `course_services.py` | `R = 6371.0` | `R = 3958.8` |
| 2 | `time_slot_routes.py` | `count > 10` | `count >= 10` |
| 3 | `course_services.py` | `online == False` for online filter | `online == True` |
| 4 | `course_services.py` | `reverse = False if desc` | `reverse = True if desc` |
| 5 | `signup_services.py` | `occurrence >= start_time` | `occurrence > start_time` |
| 6 | `signup_routes.py` | `check_signup_alignment(` | `await check_signup_alignment(` |
| 7 | `signup_routes.py` | `pydantic_in=SignupIn` | `pydantic_in=signup_in` |
| 8 | `signup_routes.py` | `Course.id` | `Course.course_ID` |
| 9 | `time_slot_routes.py` | missing `db.commit()` | add `db.commit()` |
| 10 | `instructor_routes.py` | `return not profileCompleted` | `return profileCompleted` |
| 11 | `course_routes.py` | return inside try only | return outside try/except |
| 12 | `CRUD_services.py` | `return data_dict` | `return db_obj` |
| 13 | `time_slot_routes.py` | nested `{"data": {"availableSeats": N}}` | flat `{"available_seats": N}` |
| 14 | `CourseClasses.py` | `classType` field | `class_type` field |
| 15 | `CourseClasses.py` | `course_Price` | `coursePrice` |
| 16 | `instructor_routes.py` | `@router.put` | `@router.post` |

### Frontend Bugs

| Bug | File | Baseline (buggy) | Golden (fixed) |
|-----|------|------------------|----------------|
| 1 | `functions.ts` | `.slice(7)` | `.slice(6)` |
| 2 | `functions.ts` | `minutes >= 59` | `minutes > 59` |
| 3 | `functions.ts` | `hours !== 12 ? "PM" : "AM"` | `hours === 12 ? "PM" : "AM"` |
| 4 | `CreateClass.tsx` | `\|\|` | `&&` |
| 5 | `send/route.tsx` | `INPUT_TEXT` | `INPUT_EMAIL` |
| 6 | `success/page.tsx` | `!== "paid"` | `=== "paid"` |
| 7 | `success/page.tsx` | `"sessions"` | `"session"` |
| 8 | `CreateClass.tsx` | `.join(' ')` | `.join(',')` |
| 9 | `stripeactions.ts` | `index + 1` | `index` |
| 10 | `stripeactions.ts` | `arr[0] && arr.length` | `arr.length && arr[0]` |
| 11 | `success/page.tsx` | raw `session_id` | type-checked `session_id` |
| 12 | `stripeactions.ts` | `* 100 * 100` | `* 100` |
| 13 | `actions.ts` | `timeslot_id` | `time_slot_id` |
| 14 | `explore/page.tsx` | `classType` | `class_type` |
| 15 | `SignupCard.tsx` | `coursePrice` | `course_Price` |
| 16 | `TeacherDetails.tsx` | `"POST"` | `"PUT"` |

---

## Automation Script

Run the automated script:
```bash
export GITHUB_TOKEN=ghp_xxx
python scripts/setup_individual_bugs.py
```

This creates the repo and basic branch structure. You'll need to manually:
1. Verify each baseline has ONLY its bug
2. Create individual test files for each bug
3. Test that: baseline + test.patch → test FAILS
4. Test that: golden + test.patch → test PASSES

---

## Individual Test File Template

```python
# backend/tests/test_bug_{N}.py
"""Test for Backend Bug {N}: {description}"""
import pytest
# imports...

class TestBug{N}{Name}:
    def test_case_1(self):
        # Test that catches the bug
        pass

    def test_case_2(self):
        # Additional test coverage
        pass
```

```typescript
// frontend/src/__tests__/test_bug_{N}.test.ts
import { describe, it, expect } from 'vitest'
// imports...

describe('Bug {N}: {description}', () => {
  it('should ...', () => {
    // Test that catches the bug
  })
})
```

---

## Verification Checklist

For each bug:
- [ ] Baseline has ONLY this bug (all other code is correct)
- [ ] Test file tests ONLY this bug
- [ ] Test FAILS on baseline
- [ ] Test PASSES on golden
- [ ] Task definition in `tasks/classhopper_individual.py` is correct
- [ ] Task registered in `remote_tasks.json`
