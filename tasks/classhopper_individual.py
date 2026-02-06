"""ClassHopper Individual Bug Tasks.

Each bug is a separate task with its own branches and test.
Repository: https://github.com/rishy2/classhopper-eval-tasks

Naming convention:
- be-bug-{N}/baseline - Backend bug N, starting state
- be-bug-{N}/test     - Backend bug N, with test
- be-bug-{N}/golden   - Backend bug N, fixed
- fe-bug-{N}/baseline - Frontend bug N, starting state
- fe-bug-{N}/test     - Frontend bug N, with test
- fe-bug-{N}/golden   - Frontend bug N, fixed
"""
import logging

from grading import AgentPatchGrader, EnvironmentState, Grade, problem

logger = logging.getLogger(__name__)


# ============================================================================
# BACKEND BUGS (1-16)
# ============================================================================

@problem(
    id="be-bug-1",
    description="""Fix the distance calculation bug in the ClassHopper backend.

Users are reporting that the "classes near me" feature shows incorrect distances.
A class that should be about 2,450 miles away is showing as ~3,940 units away.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_1.py -v
""",
    hints=[
        "The distance seems to be off by a constant factor - check the mathematical constants used.",
        "Look at the haversine distance calculation in backend/app/services/course_services.py.",
        "The Earth radius constant is set to 6371.0 (kilometers) but should be 3958.8 (miles).",
    ],
    difficulty="easy",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-1/baseline",
    test="be-bug-1/test",
    golden="be-bug-1/golden",
)
def be_bug_1(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-1/baseline",
            test="be-bug-1/test",
            golden="be-bug-1/golden",
            test_files=["backend/tests/test_bug_1.py"],
        )
    ])


@problem(
    id="be-bug-2",
    description="""Fix the time slot limit bug in the ClassHopper backend.

Instructors are able to create 11 time slots per course, but the limit should be 10.
The 11th slot is being accepted when it should be rejected.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_2.py -v
""",
    hints=[
        "This is a boundary condition issue - check how the limit is enforced.",
        "Look at the timeslot creation validation in backend/app/routes/time_slot_routes.py.",
        "The comparison uses > instead of >= : change `timeslot_count > 10` to `timeslot_count >= 10`.",
    ],
    difficulty="easy",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-2/baseline",
    test="be-bug-2/test",
    golden="be-bug-2/golden",
)
def be_bug_2(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-2/baseline",
            test="be-bug-2/test",
            golden="be-bug-2/golden",
            test_files=["backend/tests/test_bug_2.py"],
        )
    ])


@problem(
    id="be-bug-3",
    description="""Fix the class type filter bug in the ClassHopper backend.

When users filter for "online" classes, they see in-person classes instead.
When they filter for "in-person" classes, they see online classes.
The filter appears to be inverted.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_3.py -v
""",
    hints=[
        "The filter logic seems backwards - check the boolean conditions.",
        "Look at the courseSorterService function in backend/app/services/course_services.py.",
        "The condition `course['online'] == False` is used for 'online' filter - should be `== True`.",
    ],
    difficulty="easy",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-3/baseline",
    test="be-bug-3/test",
    golden="be-bug-3/golden",
)
def be_bug_3(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-3/baseline",
            test="be-bug-3/test",
            golden="be-bug-3/golden",
            test_files=["backend/tests/test_bug_3.py"],
        )
    ])


@problem(
    id="be-bug-4",
    description="""Fix the sort order bug in the ClassHopper backend.

When users sort classes by rating in "descending" order, they get lowest ratings first.
When they sort in "ascending" order, they get highest ratings first.
The sort order appears to be reversed.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_4.py -v
""",
    hints=[
        "Check how the sort direction is determined from the request.",
        "Look at the reverse_sort logic in courseSorterService in backend/app/services/course_services.py.",
        "The logic `reverse_sort = False if sorted == 'desc' else True` is inverted - should be the opposite.",
    ],
    difficulty="easy",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-4/baseline",
    test="be-bug-4/test",
    golden="be-bug-4/golden",
)
def be_bug_4(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-4/baseline",
            test="be-bug-4/test",
            golden="be-bug-4/golden",
            test_files=["backend/tests/test_bug_4.py"],
        )
    ])


@problem(
    id="be-bug-5",
    description="""Fix the recurring event validation bug in the ClassHopper backend.

Some valid recurring class signups are being incorrectly rejected.
Users report that signups for classes that match the schedule exactly are sometimes declined.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_5.py -v
""",
    hints=[
        "This is an off-by-one error in a loop - check the break conditions.",
        "Look at the is_event_covered function in backend/app/services/signup_services.py.",
        "The break condition uses >= instead of > : when occurrence exactly matches, it breaks before checking.",
    ],
    difficulty="medium",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-5/baseline",
    test="be-bug-5/test",
    golden="be-bug-5/golden",
)
def be_bug_5(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-5/baseline",
            test="be-bug-5/test",
            golden="be-bug-5/golden",
            test_files=["backend/tests/test_bug_5.py"],
        )
    ])


@problem(
    id="be-bug-6",
    description="""Fix the signup validation bug in the ClassHopper backend.

Signup validation always passes regardless of whether the signup is actually valid.
The validation function seems to return a truthy value even when it should return False.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_6.py -v
""",
    hints=[
        "Check how async functions are being called - is the result being awaited?",
        "Look at the create_signup route in backend/app/routes/signup_routes.py.",
        "The async validation function is called without await - it returns a coroutine object (always truthy) instead of the actual boolean.",
    ],
    difficulty="medium",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-6/baseline",
    test="be-bug-6/test",
    golden="be-bug-6/golden",
)
def be_bug_6(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-6/baseline",
            test="be-bug-6/test",
            golden="be-bug-6/golden",
            test_files=["backend/tests/test_bug_6.py"],
        )
    ])


@problem(
    id="be-bug-7",
    description="""Fix the signup update bug in the ClassHopper backend.

When instructors try to update signups, the changes don't take effect.
The update appears to succeed but the data remains unchanged.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_7.py -v
""",
    hints=[
        "Check what data is being passed to the update function.",
        "Look at the update_signup route in backend/app/routes/signup_routes.py.",
        "The code passes `SignupIn` (the class) instead of `signup_in` (the instance with actual data).",
    ],
    difficulty="medium",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-7/baseline",
    test="be-bug-7/test",
    golden="be-bug-7/golden",
)
def be_bug_7(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-7/baseline",
            test="be-bug-7/test",
            golden="be-bug-7/golden",
            test_files=["backend/tests/test_bug_7.py"],
        )
    ])


@problem(
    id="be-bug-8",
    description="""Fix the instructor signups query bug in the ClassHopper backend.

When instructors view their signups, they see wrong results or no results at all.
The query joining signups to courses appears to be broken.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_8.py -v
""",
    hints=[
        "Check the database join condition between Signup and Course tables.",
        "Look at the get_instructor_signups route in backend/app/routes/signup_routes.py.",
        "The join uses Course.id but the primary key is Course.course_ID - change to Signup.course_id == Course.course_ID.",
    ],
    difficulty="medium",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-8/baseline",
    test="be-bug-8/test",
    golden="be-bug-8/golden",
)
def be_bug_8(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-8/baseline",
            test="be-bug-8/test",
            golden="be-bug-8/golden",
            test_files=["backend/tests/test_bug_8.py"],
        )
    ])


@problem(
    id="be-bug-9",
    description="""Fix the time slot visibility bug in the ClassHopper backend.

When instructors hide a time slot (soft delete), the change doesn't persist.
After the request completes, the time slot is still visible.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_9.py -v
""",
    hints=[
        "Check if database changes are being persisted after modification.",
        "Look at the delete_or_hide_timeslot route in backend/app/routes/time_slot_routes.py.",
        "After setting timeslot.visible = False, there's no db.commit() to save the change.",
    ],
    difficulty="hard",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-9/baseline",
    test="be-bug-9/test",
    golden="be-bug-9/golden",
)
def be_bug_9(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-9/baseline",
            test="be-bug-9/test",
            golden="be-bug-9/golden",
            test_files=["backend/tests/test_bug_9.py"],
        )
    ])


@problem(
    id="be-bug-10",
    description="""Fix the profile completion check bug in the ClassHopper backend.

The instructor profile completion check returns the opposite of the actual status.
Complete profiles show as incomplete, and incomplete profiles show as complete.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_10.py -v
""",
    hints=[
        "The return value seems to be inverted - check the return statement.",
        "Look at check_instructor_profile_completion in backend/app/routes/instructor_routes.py.",
        "The function returns `not profileCompleted` instead of `profileCompleted`.",
    ],
    difficulty="hard",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-10/baseline",
    test="be-bug-10/test",
    golden="be-bug-10/golden",
)
def be_bug_10(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-10/baseline",
            test="be-bug-10/test",
            golden="be-bug-10/golden",
            test_files=["backend/tests/test_bug_10.py"],
        )
    ])


@problem(
    id="be-bug-11",
    description="""Fix the course creation bug in the ClassHopper backend.

Course creation returns None when geocoding fails, even though the course should still be created.
The function should return the course regardless of geocoding success.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_11.py -v
""",
    hints=[
        "Check the control flow when an exception occurs during geocoding.",
        "Look at the create_course route in backend/app/routes/course_routes.py.",
        "The return statement is only inside the try block - move it outside so it runs even if geocoding fails.",
    ],
    difficulty="hard",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-11/baseline",
    test="be-bug-11/test",
    golden="be-bug-11/golden",
)
def be_bug_11(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-11/baseline",
            test="be-bug-11/test",
            golden="be-bug-11/golden",
            test_files=["backend/tests/test_bug_11.py"],
        )
    ])


@problem(
    id="be-bug-12",
    description="""Fix the CRUD create function bug in the ClassHopper backend.

The create_resource function returns a dictionary instead of the ORM object.
This causes issues downstream because the returned object lacks database-generated fields like ID.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_12.py -v
""",
    hints=[
        "Check what the create function returns - is it the right type?",
        "Look at create_resource in backend/app/services/CRUD_services.py.",
        "The function returns `data_dict` (the input dictionary) instead of `db_obj` (the saved ORM object with ID).",
    ],
    difficulty="hard",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-12/baseline",
    test="be-bug-12/test",
    golden="be-bug-12/golden",
)
def be_bug_12(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-12/baseline",
            test="be-bug-12/test",
            golden="be-bug-12/golden",
            test_files=["backend/tests/test_bug_12.py"],
        )
    ])


@problem(
    id="be-bug-13",
    description="""Fix the timeslot availability API response bug in the ClassHopper backend.

The frontend shows "undefined" for available seats. The API response structure
doesn't match what the frontend expects.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_13.py -v
""",
    hints=[
        "Compare the API response structure with what the frontend expects.",
        "Look at get_timeslot_availability in backend/app/routes/time_slot_routes.py.",
        "Backend returns `{'data': {'availableSeats': N}}` but frontend expects flat `{'available_seats': N}`.",
    ],
    difficulty="hard",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-13/baseline",
    test="be-bug-13/test",
    golden="be-bug-13/golden",
)
def be_bug_13(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-13/baseline",
            test="be-bug-13/test",
            golden="be-bug-13/golden",
            test_files=["backend/tests/test_bug_13.py"],
        )
    ])


# Note: Bugs 14 and 15 are cross-stack field naming issues with no backend code changes.
# They require Pydantic alias configuration which is beyond simple code changes.
# Skipped for now.


@problem(
    id="be-bug-16",
    description="""Fix the instructor update HTTP method bug in the ClassHopper backend.

Instructor profile updates fail with "405 Method Not Allowed". The frontend
is able to make requests but they're being rejected.

The backend is in the `backend/` directory.
Run tests with: cd backend && pytest tests/test_bug_16.py -v
""",
    hints=[
        "Check what HTTP method the endpoint accepts vs what the frontend sends.",
        "Look at update_instructor in backend/app/routes/instructor_routes.py.",
        "Backend expects PUT but frontend sends POST - change the route decorator to accept POST.",
    ],
    difficulty="hard",
    task_type="bugfix",
    review_level="no-review",
    base="be-bug-16/baseline",
    test="be-bug-16/test",
    golden="be-bug-16/golden",
)
def be_bug_16(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="be-bug-16/baseline",
            test="be-bug-16/test",
            golden="be-bug-16/golden",
            test_files=["backend/tests/test_bug_16.py"],
        )
    ])


