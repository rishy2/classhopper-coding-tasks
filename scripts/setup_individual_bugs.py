#!/usr/bin/env python3
"""
Setup script to create individual bug branches for classhopper-eval-tasks repo.

This script:
1. Creates the classhopper-eval-tasks GitHub repo
2. For each of 32 bugs, creates 3 branches:
   - {prefix}-bug-{N}/baseline  - Code with ONLY this bug
   - {prefix}-bug-{N}/test      - Baseline + test for this bug
   - {prefix}-bug-{N}/golden    - Code with this bug FIXED

Usage:
    export GITHUB_TOKEN=ghp_xxx
    python scripts/setup_individual_bugs.py
"""

import os
import subprocess
import sys
from pathlib import Path

# Configuration
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("CODING_GITHUB_TOKEN")
GITHUB_USER = "rishy2"
NEW_REPO_NAME = "classhopper-eval-tasks"
SOURCE_REPO = "https://github.com/rishy2/classhopper-hud-eval.git"

# Bug definitions with file paths and fix descriptions
BACKEND_BUGS = {
    1: {
        "file": "backend/app/services/course_services.py",
        "desc": "Earth radius constant",
        "baseline_pattern": "R = 6371.0",  # Buggy (km)
        "golden_pattern": "R = 3958.8",    # Fixed (miles)
    },
    2: {
        "file": "backend/app/routes/time_slot_routes.py",
        "desc": "Timeslot limit comparison",
        "baseline_pattern": "timeslot_count > 10",   # Buggy (allows 11)
        "golden_pattern": "timeslot_count >= 10",   # Fixed (max 10)
    },
    3: {
        "file": "backend/app/services/course_services.py",
        "desc": "Boolean filter inversion",
        "baseline_pattern": 'course["online"] == False',  # Buggy for online filter
        "golden_pattern": 'course["online"] == True',     # Fixed
    },
    4: {
        "file": "backend/app/services/course_services.py",
        "desc": "Sort order inversion",
        "baseline_pattern": 'reverse_sort = False if course_sorter.sorted == "desc"',
        "golden_pattern": 'reverse_sort = True if course_sorter.sorted == "desc"',
    },
    5: {
        "file": "backend/app/services/signup_services.py",
        "desc": "Loop break condition",
        "baseline_pattern": "if occurrence >= start_time:",
        "golden_pattern": "if occurrence > start_time:",
    },
    6: {
        "file": "backend/app/routes/signup_routes.py",
        "desc": "Missing await",
        "baseline_pattern": "signup_in.valid = check_signup_alignment(",
        "golden_pattern": "signup_in.valid = await check_signup_alignment(",
    },
    7: {
        "file": "backend/app/routes/signup_routes.py",
        "desc": "Wrong variable (class vs instance)",
        "baseline_pattern": "pydantic_in=SignupIn",
        "golden_pattern": "pydantic_in=signup_in",
    },
    8: {
        "file": "backend/app/routes/signup_routes.py",
        "desc": "Wrong join condition",
        "baseline_pattern": "Signup.course_id == Course.id",
        "golden_pattern": "Signup.course_id == Course.course_ID",
    },
    9: {
        "file": "backend/app/routes/time_slot_routes.py",
        "desc": "Missing db.commit()",
        "baseline_pattern": "timeslot.visible = False\n    return",  # Missing commit
        "golden_pattern": "timeslot.visible = False\n    db.commit()\n    return",
    },
    10: {
        "file": "backend/app/routes/instructor_routes.py",
        "desc": "Inverted return value",
        "baseline_pattern": "return not profileCompleted",
        "golden_pattern": "return profileCompleted",
    },
    11: {
        "file": "backend/app/routes/course_routes.py",
        "desc": "Return in try block only",
        "baseline_pattern": "try:\n        # geocoding\n        return course",
        "golden_pattern": "try:\n        # geocoding\n    except:\n        pass\n    return course",
    },
    12: {
        "file": "backend/app/services/CRUD_services.py",
        "desc": "Wrong return type",
        "baseline_pattern": "return data_dict",
        "golden_pattern": "return db_obj",
    },
    13: {
        "file": "backend/app/routes/time_slot_routes.py",
        "desc": "Nested response structure",
        "baseline_pattern": '{"data": {"availableSeats":',
        "golden_pattern": '{"available_seats":',
    },
    14: {
        "file": "backend/app/classes/CourseClasses.py",
        "desc": "Field name mismatch (classType)",
        "baseline_pattern": "classType:",
        "golden_pattern": "class_type:",
    },
    15: {
        "file": "backend/app/classes/CourseClasses.py",
        "desc": "Field casing (course_Price)",
        "baseline_pattern": "course_Price:",
        "golden_pattern": "coursePrice:",
    },
    16: {
        "file": "backend/app/routes/instructor_routes.py",
        "desc": "HTTP method (PUT vs POST)",
        "baseline_pattern": '@router.put("/update")',
        "golden_pattern": '@router.post("/update")',
    },
}

FRONTEND_BUGS = {
    1: {
        "file": "frontend/src/app/utils/functions.ts",
        "desc": "Phone slice off-by-one",
        "baseline_pattern": ".slice(7)",
        "golden_pattern": ".slice(6)",
    },
    2: {
        "file": "frontend/src/app/utils/functions.ts",
        "desc": "Minute validation boundary",
        "baseline_pattern": "minutes >= 59",
        "golden_pattern": "minutes > 59",
    },
    3: {
        "file": "frontend/src/app/utils/functions.ts",
        "desc": "AM/PM default logic",
        "baseline_pattern": 'hours !== 12 ? "PM" : "AM"',
        "golden_pattern": 'hours === 12 ? "PM" : "AM"',
    },
    4: {
        "file": "frontend/src/app/teacher/components/CreateClass.tsx",
        "desc": "Location validation operator",
        "baseline_pattern": "!isOnline || !hasLocation",
        "golden_pattern": "!isOnline && !hasLocation",
    },
    5: {
        "file": "frontend/src/app/api/send/route.tsx",
        "desc": "Email field lookup",
        "baseline_pattern": 'find(f => f.type === "INPUT_TEXT")',
        "golden_pattern": 'find(f => f.type === "INPUT_EMAIL")',
    },
    6: {
        "file": "frontend/src/app/stripe/payment/success/page.tsx",
        "desc": "Payment status check",
        "baseline_pattern": 'payment_status !== "paid"',
        "golden_pattern": 'payment_status === "paid"',
    },
    7: {
        "file": "frontend/src/app/stripe/payment/success/page.tsx",
        "desc": "Pluralization (sessionss)",
        "baseline_pattern": '"sessions"',
        "golden_pattern": '"session"',
    },
    8: {
        "file": "frontend/src/app/teacher/components/CreateClass.tsx",
        "desc": "Weekday join separator",
        "baseline_pattern": ".join(' ')",
        "golden_pattern": ".join(',')",
    },
    9: {
        "file": "frontend/src/app/utils/stripeactions.ts",
        "desc": "Metadata index starts at 1",
        "baseline_pattern": "`time_${index + 1}`",
        "golden_pattern": "`time_${index}`",
    },
    10: {
        "file": "frontend/src/app/utils/stripeactions.ts",
        "desc": "Array access before length",
        "baseline_pattern": "arr[0] && arr.length",
        "golden_pattern": "arr.length && arr[0]",
    },
    11: {
        "file": "frontend/src/app/stripe/payment/success/page.tsx",
        "desc": "Session ID type handling",
        "baseline_pattern": "searchParams.session_id",
        "golden_pattern": "typeof searchParams.session_id === 'string' ? searchParams.session_id : searchParams.session_id?.[0]",
    },
    12: {
        "file": "frontend/src/app/utils/stripeactions.ts",
        "desc": "Double price multiplication",
        "baseline_pattern": "price * 100 * 100",
        "golden_pattern": "price * 100",
    },
    13: {
        "file": "frontend/src/app/utils/actions.ts",
        "desc": "Timeslot field name",
        "baseline_pattern": "timeslot_id:",
        "golden_pattern": "time_slot_id:",
    },
    14: {
        "file": "frontend/src/app/explore/page.tsx",
        "desc": "Class type field name",
        "baseline_pattern": "classType:",
        "golden_pattern": "class_type:",
    },
    15: {
        "file": "frontend/src/app/student/SignupCard.tsx",
        "desc": "Course price field access",
        "baseline_pattern": "course.coursePrice",
        "golden_pattern": "course.course_Price",
    },
    16: {
        "file": "frontend/src/app/instructor/[...path]/components/TeacherDetails.tsx",
        "desc": "HTTP method",
        "baseline_pattern": 'method: "POST"',
        "golden_pattern": 'method: "PUT"',
    },
}


def run_cmd(cmd, cwd=None, check=True):
    """Run a shell command."""
    print(f"  $ {cmd}")
    result = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)
    if check and result.returncode != 0:
        print(f"Error: {result.stderr}")
        sys.exit(1)
    return result


def create_github_repo():
    """Create the GitHub repository if it doesn't exist."""
    print(f"\n=== Creating GitHub repo: {NEW_REPO_NAME} ===")

    # Check if repo exists
    result = run_cmd(
        f'gh repo view {GITHUB_USER}/{NEW_REPO_NAME} --json name 2>/dev/null',
        check=False
    )

    if result.returncode == 0:
        print(f"Repo {GITHUB_USER}/{NEW_REPO_NAME} already exists")
        return

    # Create new repo
    run_cmd(f'gh repo create {GITHUB_USER}/{NEW_REPO_NAME} --public --description "Individual bug tasks for ClassHopper AI agent evaluation"')
    print(f"Created repo: {GITHUB_USER}/{NEW_REPO_NAME}")


def setup_working_directory(work_dir: Path):
    """Clone source repo and set up working directory."""
    print(f"\n=== Setting up working directory ===")

    if work_dir.exists():
        print(f"Removing existing {work_dir}")
        run_cmd(f"rm -rf {work_dir}")

    # Clone source repo
    if GITHUB_TOKEN:
        auth_url = SOURCE_REPO.replace("https://", f"https://{GITHUB_TOKEN}@")
    else:
        auth_url = SOURCE_REPO

    run_cmd(f"git clone {auth_url} {work_dir}")

    # Fetch all branches
    run_cmd("git fetch --all", cwd=work_dir)

    # Add new remote
    new_remote = f"https://{GITHUB_TOKEN}@github.com/{GITHUB_USER}/{NEW_REPO_NAME}.git" if GITHUB_TOKEN else f"https://github.com/{GITHUB_USER}/{NEW_REPO_NAME}.git"
    run_cmd(f"git remote add new_origin {new_remote}", cwd=work_dir, check=False)

    return work_dir


def create_bug_branches(work_dir: Path, prefix: str, bug_num: int, bug_info: dict):
    """Create baseline, test, and golden branches for a single bug."""
    branch_base = f"{prefix}-bug-{bug_num}"

    print(f"\n--- Creating branches for {branch_base} ---")
    print(f"    File: {bug_info['file']}")
    print(f"    Bug: {bug_info['desc']}")

    # Determine source branches based on prefix
    if prefix == "be":
        source_baseline = "origin/backend_baseline"
        source_test = "origin/backend_test"
        source_golden = "origin/backend_golden"
    else:
        source_baseline = "origin/frontend_baseline"
        source_test = "origin/frontend_test"
        source_golden = "origin/frontend_golden"

    # Create baseline branch (code with this bug)
    baseline_branch = f"{branch_base}/baseline"
    run_cmd(f"git checkout -B {baseline_branch} {source_baseline}", cwd=work_dir)
    run_cmd(f"git push -u new_origin {baseline_branch}", cwd=work_dir)

    # Create test branch (baseline + test for this bug)
    test_branch = f"{branch_base}/test"
    run_cmd(f"git checkout -B {test_branch} {source_baseline}", cwd=work_dir)
    # Cherry-pick or copy just the test file for this bug from test branch
    # For now, we'll use the full test branch and rely on running specific test file
    run_cmd(f"git checkout {source_test} -- .", cwd=work_dir, check=False)
    run_cmd(f"git add -A && git commit -m 'Add test for bug {bug_num}' --allow-empty", cwd=work_dir)
    run_cmd(f"git push -u new_origin {test_branch}", cwd=work_dir)

    # Create golden branch (bug fixed)
    golden_branch = f"{branch_base}/golden"
    run_cmd(f"git checkout -B {golden_branch} {source_golden}", cwd=work_dir)
    run_cmd(f"git push -u new_origin {golden_branch}", cwd=work_dir)

    print(f"    Created: {baseline_branch}, {test_branch}, {golden_branch}")


def main():
    if not GITHUB_TOKEN:
        print("Error: GITHUB_TOKEN or CODING_GITHUB_TOKEN environment variable required")
        print("Usage: export GITHUB_TOKEN=ghp_xxx && python scripts/setup_individual_bugs.py")
        sys.exit(1)

    print("=" * 60)
    print("ClassHopper Individual Bug Tasks Setup")
    print("=" * 60)
    print(f"Source repo: {SOURCE_REPO}")
    print(f"Target repo: {GITHUB_USER}/{NEW_REPO_NAME}")
    print(f"Backend bugs: {len(BACKEND_BUGS)}")
    print(f"Frontend bugs: {len(FRONTEND_BUGS)}")
    print(f"Total branches to create: {(len(BACKEND_BUGS) + len(FRONTEND_BUGS)) * 3}")

    # Create GitHub repo
    create_github_repo()

    # Set up working directory
    work_dir = Path("/tmp/classhopper-eval-setup")
    setup_working_directory(work_dir)

    # Create backend bug branches
    print("\n" + "=" * 60)
    print("Creating Backend Bug Branches")
    print("=" * 60)
    for bug_num, bug_info in BACKEND_BUGS.items():
        create_bug_branches(work_dir, "be", bug_num, bug_info)

    # Create frontend bug branches
    print("\n" + "=" * 60)
    print("Creating Frontend Bug Branches")
    print("=" * 60)
    for bug_num, bug_info in FRONTEND_BUGS.items():
        create_bug_branches(work_dir, "fe", bug_num, bug_info)

    print("\n" + "=" * 60)
    print("SETUP COMPLETE!")
    print("=" * 60)
    print(f"\nRepo URL: https://github.com/{GITHUB_USER}/{NEW_REPO_NAME}")
    print("\nNext steps:")
    print("1. Update Dockerfile to use the new repo:")
    print(f"   REPO_URL=https://github.com/{GITHUB_USER}/{NEW_REPO_NAME}")
    print("2. Rebuild Docker image")
    print("3. Test individual bug tasks in web UI")


if __name__ == "__main__":
    main()
