#!/usr/bin/env python3
"""Batch evaluation - fix bugs in groups and test incrementally."""

import json
import os
import select
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from anthropic import Anthropic

# Bug definitions grouped by file/difficulty
BUG_GROUPS = {
    "easy": {
        "bugs": [1, 2, 3, 4],
        "description": "Easy bugs (1-4)",
        "files": ["course_services.py", "time_slot_routes.py"],
        "details": """
## Easy Bugs to Fix:

**Bug 1** - course_services.py line ~15
- Earth radius is 6371.0 (km) but should be 3959.0 (miles)

**Bug 2** - time_slot_routes.py line ~29
- Comparison is `> 10` but should be `>= 10` to enforce max 10 timeslots

**Bug 3** - course_services.py lines ~35-42
- Filter logic is inverted: online filter gets in_person courses and vice versa
- Fix: swap the conditions

**Bug 4** - course_services.py line ~73
- Sort order is inverted: `desc` gives ascending, `asc` gives descending
- Fix: `reverse_sort = True if sorted == "desc" else False`
"""
    },
    "medium": {
        "bugs": [5, 6, 7, 8],
        "description": "Medium bugs (5-8)",
        "files": ["signup_services.py", "signup_routes.py"],
        "details": """
## Medium Bugs to Fix:

**Bug 5** - signup_services.py line ~49
- Loop break condition is `>= start_time` but should be `> start_time` (off-by-one)

**Bug 6** - signup_routes.py line ~18
- Missing `await` on async function call `check_signup_alignment`

**Bug 7** - signup_routes.py line ~124
- Wrong variable: passes class `SignupIn` instead of instance `signup_in`

**Bug 8** - signup_routes.py line ~181
- Wrong join: `Course.instructor_id` should be `Course.id`
"""
    },
    "hard": {
        "bugs": [9, 10, 11, 12],
        "description": "Hard bugs (9-12)",
        "files": ["time_slot_routes.py", "instructor_routes.py", "course_routes.py", "CRUD_services.py"],
        "details": """
## Hard Bugs to Fix:

**Bug 9** - time_slot_routes.py line ~196
- Missing `db.commit()` after setting `timeslot.visible = False`

**Bug 10** - instructor_routes.py line ~202
- Returns `not instructor.profileCompleted` but should return `instructor.profileCompleted`

**Bug 11** - course_routes.py lines ~28-37
- Return statement is only inside try block, should be after try/except

**Bug 12** - CRUD_services.py line ~29
- Returns `data_dict` but should return `db_obj`
"""
    },
    "cross_stack": {
        "bugs": [13, 14, 15, 16],
        "description": "Cross-stack bugs (13-16)",
        "files": ["time_slot_routes.py", "CourseClasses.py", "course_services.py", "instructor_routes.py"],
        "details": """
## Cross-Stack Bugs to Fix:

**Bug 13** - time_slot_routes.py line ~175
- Returns nested `{"data": {"available_seats": N}}` but frontend expects flat `{"available_seats": N}`

**Bug 14** - CourseClasses.py line ~82 + course_services.py
- Field is `class_type` but frontend sends `classType`
- Add Field alias or rename

**Bug 15** - CourseClasses.py line ~17
- Field is `course_Price` but frontend expects `coursePrice`

**Bug 16** - instructor_routes.py line ~21
- Uses `@router.put` but frontend sends POST
- Change to `@router.post`
"""
    }
}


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

    def send_request(self, method, params=None, timeout=60):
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
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "batch-eval", "version": "1.0"}
        })

    def list_tools(self):
        self.drain_stderr()
        return self.send_request("tools/list", {}).get("tools", [])

    def call_tool(self, name, arguments, timeout=120):
        self.drain_stderr()
        result = self.send_request("tools/call", {"name": name, "arguments": arguments}, timeout)
        content = result.get("content", [])
        return content[0]["text"] if content and "text" in content[0] else str(result)


def run_batch(group_name: str, max_steps: int = 25):
    """Run evaluation for a specific bug group."""

    if group_name not in BUG_GROUPS:
        print(f"Unknown group: {group_name}")
        print(f"Available: {list(BUG_GROUPS.keys())}")
        return None

    group = BUG_GROUPS[group_name]
    api_key = load_api_key()
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set")
        return None

    client = Anthropic(api_key=api_key)

    print("=" * 70)
    print(f"Batch Evaluation: {group['description']}")
    print(f"Bugs: {group['bugs']}")
    print(f"Files: {group['files']}")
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

        # Setup
        setup_result = mcp.call_tool("setup_problem", {"problem_id": "fix_backend_bugs"}, timeout=60)
        print(f"Setup complete\n")

        # Focused prompt for this batch
        prompt = f"""You are fixing specific bugs in the ClassHopper backend.

IMPORTANT: Only fix the bugs listed below. Do not modify any other code.

{group['details']}

## Instructions:
1. Read each file mentioned
2. Make the MINIMAL fix for each bug
3. After fixing all bugs in this batch, run: cd /home/ubuntu/project/backend && pytest tests/test_bug_fixes.py -v -k "test_bug_{group['bugs'][0]} or test_bug_{group['bugs'][1]} or test_bug_{group['bugs'][2]} or test_bug_{group['bugs'][3]}"

Files to check: {', '.join(group['files'])}

Start by reading the first file and fixing the bugs in it.
"""

        anthropic_tools = [
            {"name": t["name"], "description": t.get("description", ""), "input_schema": t.get("inputSchema", {"type": "object"})}
            for t in tools if not t["name"].startswith("_")
        ]

        messages = [{"role": "user", "content": prompt}]

        print(f"Starting (max {max_steps} steps)...\n")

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
                        print(f"Done: {block.text[:300]}...")
                break

            tool_calls = [b for b in response.content if b.type == "tool_use"]
            if not tool_calls:
                break

            messages.append({"role": "assistant", "content": response.content})

            tool_results = []
            for tc in tool_calls:
                print(f"  {tc.name}: {str(tc.input)[:80]}...")
                try:
                    result = mcp.call_tool(tc.name, tc.input, timeout=120)
                    print(f"    -> {result[:150]}..." if len(result) > 150 else f"    -> {result}")
                except Exception as e:
                    result = f"Error: {e}"
                    print(f"    -> Error: {e}")
                tool_results.append({"type": "tool_result", "tool_use_id": tc.id, "content": result})

            messages.append({"role": "user", "content": tool_results})

        # Grade
        print("\n" + "=" * 70)
        print("GRADING")
        print("=" * 70)
        grade = mcp.call_tool("grade_problem", {"problem_id": "fix_backend_bugs"}, timeout=120)
        print(grade)

        try:
            g = json.loads(grade)
            return g.get("score", 0)
        except:
            return 0

    finally:
        process.terminate()
        process.wait()


def run_all_batches():
    """Run all batches sequentially."""
    results = {}
    for group_name in ["easy", "medium", "hard", "cross_stack"]:
        print(f"\n{'#' * 70}")
        print(f"# BATCH: {group_name.upper()}")
        print(f"{'#' * 70}\n")

        score = run_batch(group_name, max_steps=20)
        results[group_name] = score

        print(f"\n{group_name} score: {score}\n")
        time.sleep(5)  # Brief pause between batches

    print("\n" + "=" * 70)
    print("FINAL RESULTS")
    print("=" * 70)
    for group, score in results.items():
        print(f"  {group}: {score}")
    print(f"  Total: {sum(r for r in results.values() if r)}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python eval_batch.py easy        # Fix easy bugs (1-4)")
        print("  python eval_batch.py medium      # Fix medium bugs (5-8)")
        print("  python eval_batch.py hard        # Fix hard bugs (9-12)")
        print("  python eval_batch.py cross_stack # Fix cross-stack bugs (13-16)")
        print("  python eval_batch.py all         # Run all batches")
        sys.exit(1)

    group = sys.argv[1]
    max_steps = int(sys.argv[2]) if len(sys.argv) > 2 else 25

    if group == "all":
        run_all_batches()
    else:
        run_batch(group, max_steps)
