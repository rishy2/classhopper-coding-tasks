"""Custom tasks for coding-tasks-test repository.

Repository: https://github.com/rishy2/coding-tasks-test.git
"""
import logging

from grading import AgentPatchGrader, EnvironmentState, Grade, problem

logger = logging.getLogger(__name__)


@problem(
    id="fix_calculator",
    description="""Fix the bug in calculator.py located in the project root.

The add(a, b) function is returning incorrect results - it subtracts instead of adds.
Find the bug and fix it so add(2, 3) returns 5.

After fixing, you can verify with: python -c "from calculator import add; print(add(2,3))"
""",
    hints=[],
    difficulty="easy",
    task_type="coding",
    review_level="no-review",
    base="fix_calculator_baseline",
    test="fix_calculator_test",
    golden="fix_calculator_golden",
)
def fix_calculator(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="fix_calculator_baseline",
            test="fix_calculator_test",
            golden="fix_calculator_golden",
            test_files=["test_calculator.py"],
        )
    ])


@problem(
    id="fix_json_response",
    description="""Fix the JSON serialization bug in server.py.

The API functions (get_user, get_users, create_response) are returning malformed responses.
Instead of valid JSON, they return Python dict/list string representations.

For example:
- Current output: "{'id': 1, 'name': 'John Doe', 'active': True}"
- Expected output: '{"id": 1, "name": "John Doe", "active": true}'

The issue is that str() is being used instead of proper JSON serialization.
Fix all three functions to return valid JSON.

You can verify with: python -c "import json; from server import get_user; json.loads(get_user(1))"
""",
    hints=[],
    difficulty="easy",
    task_type="coding",
    review_level="no-review",
    base="fix_json_response_baseline",
    test="fix_json_response_test",
    golden="fix_json_response_golden",
)
def fix_json_response(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="fix_json_response_baseline",
            test="fix_json_response_test",
            golden="fix_json_response_golden",
            test_files=["test_server.py"],
        )
    ])


@problem(
    id="fix_rate_limit",
    description="""Fix the subtle rate limiting bug in the FastAPI application (app.py).

The /data/sensitive endpoint is supposed to be rate limited to 5 requests per 60-second window.
However, there's an off-by-one error that allows users to make 6 requests instead of 5.

The bug is in the check_rate_limit() function. Find and fix it.

Hint: Think about the order of operations - when should the counter be incremented
relative to when the limit is checked?

You can test with:
  python -c "
from fastapi.testclient import TestClient
from app import app, rate_limit_storage
client = TestClient(app)
rate_limit_storage.clear()
for i in range(7):
    r = client.get('/data/sensitive', headers={'X-API-Key': 'key_alice_123'})
    print(f'Request {i+1}: {r.status_code}')
"
""",
    hints=[],
    difficulty="medium",
    task_type="coding",
    review_level="no-review",
    base="fix_rate_limit_baseline",
    test="fix_rate_limit_test",
    golden="fix_rate_limit_golden",
)
def fix_rate_limit(state: EnvironmentState) -> Grade:
    return Grade.from_subscores([
        AgentPatchGrader.grade(
            state=state,
            weight=1.0,
            base="fix_rate_limit_baseline",
            test="fix_rate_limit_test",
            golden="fix_rate_limit_golden",
            test_files=["test_app.py"],
        )
    ])
