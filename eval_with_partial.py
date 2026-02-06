#!/usr/bin/env python3
"""Evaluation with partial test results - shows which tests pass/fail."""

import json
import os
import re
import select
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from anthropic import Anthropic

BUG_GROUPS = {
    "easy": [1, 2, 3, 4],
    "medium": [5, 6, 7, 8],
    "hard": [9, 10, 11, 12],
    "cross_stack": [13, 14, 15, 16],
}

BUG_DETAILS = """
## All 16 Bugs Summary:

**Bug 1** - course_services.py:15 - Earth radius 6371.0→3959.0 (km→miles)
**Bug 2** - time_slot_routes.py:29 - Comparison > → >= for max 10 timeslots
**Bug 3** - course_services.py:35-42 - Swap online/in_person filter logic
**Bug 4** - course_services.py:73 - Invert sort order logic
**Bug 5** - signup_services.py:49 - Loop break >= → > (off-by-one)
**Bug 6** - signup_routes.py:18 - Add missing `await` on check_signup_alignment
**Bug 7** - signup_routes.py:124 - SignupIn class → signup_in instance
**Bug 8** - signup_routes.py:181 - Join Course.instructor_id → Course.id
**Bug 9** - time_slot_routes.py:196 - Add db.commit() after visibility change
**Bug 10** - instructor_routes.py:202 - Remove `not` from return
**Bug 11** - course_routes.py:28-37 - Move return outside try block
**Bug 12** - CRUD_services.py:29 - Return db_obj not data_dict
**Bug 13** - time_slot_routes.py:175 - Flatten nested response structure
**Bug 14** - CourseClasses.py:82 + course_services.py - class_type → classType
**Bug 15** - CourseClasses.py:17 - course_Price → coursePrice
**Bug 16** - instructor_routes.py:21 - @router.put → @router.post
"""


def load_api_key():
    key = os.getenv("ANTHROPIC_API_KEY")
    if key:
        return key
    hud_env_file = Path.home() / ".hud" / ".env"
    if hud_env_file.exists():
        with open(hud_env_file) as f:
            for line in f:
                if line.strip().startswith("ANTHROPIC_API_KEY="):
                    return line.strip().split("=", 1)[1]
    return None


class MCPClient:
    def __init__(self, process):
        self.process = process
        self.request_id = 0

    def send_request(self, method, params=None, timeout=120):
        self.request_id += 1
        request = {"jsonrpc": "2.0", "id": self.request_id, "method": method, "params": params or {}}
        self.process.stdin.write((json.dumps(request) + "\n").encode())
        self.process.stdin.flush()

        start = time.time()
        while time.time() - start < timeout:
            if select.select([self.process.stdout], [], [], 0.5)[0]:
                line = self.process.stdout.readline().decode().strip()
                if line:
                    try:
                        response = json.loads(line)
                        if response.get("id") == self.request_id:
                            if "error" in response:
                                raise Exception(f"MCP error: {response['error']}")
                            return response.get("result", {})
                    except json.JSONDecodeError:
                        continue
        raise TimeoutError(f"No response within {timeout}s")

    def drain_stderr(self):
        while select.select([self.process.stderr], [], [], 0.1)[0]:
            self.process.stderr.readline()

    def initialize(self):
        self.drain_stderr()
        return self.send_request("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "eval-partial", "version": "1.0"}
        })

    def list_tools(self):
        self.drain_stderr()
        return self.send_request("tools/list", {}).get("tools", [])

    def call_tool(self, name, arguments, timeout=120):
        self.drain_stderr()
        result = self.send_request("tools/call", {"name": name, "arguments": arguments}, timeout)
        content = result.get("content", [])
        return content[0]["text"] if content and "text" in content[0] else str(result)


def run_evaluation(bug_group: str = "all", max_steps: int = 40):
    """Run evaluation for a specific bug group or all bugs."""

    api_key = load_api_key()
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set")
        return

    client = Anthropic(api_key=api_key)

    # Determine which bugs to fix
    if bug_group == "all":
        bugs_to_fix = list(range(1, 17))
        focus_text = "all 16 bugs"
    elif bug_group in BUG_GROUPS:
        bugs_to_fix = BUG_GROUPS[bug_group]
        focus_text = f"bugs {bugs_to_fix}"
    else:
        print(f"Unknown group: {bug_group}")
        print(f"Available: all, easy, medium, hard, cross_stack")
        return

    print("=" * 70)
    print(f"Evaluation: Fix {focus_text}")
    print(f"Max steps: {max_steps}")
    print("=" * 70)

    # Start Docker
    process = subprocess.Popen(
        ["docker", "run", "--rm", "-i", "-e", "PROBLEM_ID=fix_backend_bugs", "coding-template:latest"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0
    )

    try:
        time.sleep(3)
        mcp = MCPClient(process)
        mcp.initialize()
        tools = mcp.list_tools()
        print("MCP initialized\n")

        # Setup
        setup = mcp.call_tool("setup_problem", {"problem_id": "fix_backend_bugs"}, timeout=60)
        print("Setup complete\n")

        # Build focused prompt
        prompt = f"""You are fixing bugs in the ClassHopper backend.

TASK: Fix {focus_text} in the ClassHopper backend.

{BUG_DETAILS}

IMPORTANT RULES:
1. The environment is already set up - DO NOT call setup_problem
2. Make MINIMAL changes - just fix the bug, nothing else
3. Files are in /home/ubuntu/project/backend/app/
4. Use the editor tool to view and edit files
5. After each fix, verify with bash: grep -n "PATTERN" FILE

Start by viewing and fixing Bug 1 (course_services.py line 15), then continue through the list.
"""

        # Filter out internal tools and setup/grade tools
        excluded_tools = {"setup_problem", "grade_problem"}
        anthropic_tools = [
            {"name": t["name"], "description": t.get("description", ""), "input_schema": t.get("inputSchema", {"type": "object"})}
            for t in tools if not t["name"].startswith("_") and t["name"] not in excluded_tools
        ]

        messages = [{"role": "user", "content": prompt}]

        print(f"Starting agent loop (max {max_steps} steps)...\n")

        for step in range(max_steps):
            print(f"--- Step {step + 1}/{max_steps} ---")

            try:
                response = client.messages.create(
                    model="claude-sonnet-4-20250514",
                    max_tokens=4096,
                    tools=anthropic_tools,
                    messages=messages
                )
            except Exception as e:
                print(f"API Error: {e}")
                if "rate_limit" in str(e).lower():
                    print("Rate limited, waiting 60s...")
                    time.sleep(60)
                    continue
                break

            if response.stop_reason == "end_turn":
                for block in response.content:
                    if hasattr(block, 'text'):
                        print(f"Agent finished: {block.text[:300]}...")
                break

            tool_calls = [b for b in response.content if b.type == "tool_use"]
            if not tool_calls:
                break

            messages.append({"role": "assistant", "content": response.content})

            tool_results = []
            for tc in tool_calls:
                print(f"  {tc.name}: {str(tc.input)[:60]}...")
                try:
                    result = mcp.call_tool(tc.name, tc.input, timeout=120)
                    print(f"    -> {result[:100]}..." if len(result) > 100 else f"    -> {result}")
                except Exception as e:
                    result = f"Error: {e}"
                    print(f"    -> Error: {e}")
                tool_results.append({"type": "tool_result", "tool_use_id": tc.id, "content": result})

            messages.append({"role": "user", "content": tool_results})

        # Run grading and get detailed results
        print("\n" + "=" * 70)
        print("GRADING")
        print("=" * 70)

        # First, get official grade
        grade = mcp.call_tool("grade_problem", {"problem_id": "fix_backend_bugs"}, timeout=180)
        print(f"Official grade: {grade}")

        # Now run pytest manually to see which tests pass/fail
        print("\n" + "-" * 70)
        print("DETAILED TEST RESULTS")
        print("-" * 70)

        # Apply test patch manually and run pytest
        test_output = mcp.call_tool("bash", {
            "command": """
cd /home/ubuntu/project
# Create test workspace
cp -r . /tmp/test_workspace 2>/dev/null || true
cd /tmp/test_workspace

# Apply test patch
git apply /home/root/patches/fix_backend_bugs/test.patch 2>/dev/null

# Run pytest with verbose output
cd backend
/mcp_server/.venv/bin/python -m pytest tests/test_bug_fixes.py -v 2>&1 | head -100
"""
        }, timeout=120)
        print(test_output)

        # Parse results
        passed = len(re.findall(r'PASSED', test_output))
        failed = len(re.findall(r'FAILED', test_output))
        print(f"\n{'=' * 70}")
        print(f"SUMMARY: {passed} passed, {failed} failed out of 16 tests")
        print(f"Partial score: {passed}/16 = {passed/16:.1%}")
        print(f"{'=' * 70}")

    finally:
        process.terminate()
        process.wait()


if __name__ == "__main__":
    group = sys.argv[1] if len(sys.argv) > 1 else "all"
    steps = int(sys.argv[2]) if len(sys.argv) > 2 else 40

    run_evaluation(group, steps)
