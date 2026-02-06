#!/usr/bin/env python3
"""Test grading with the golden (correct) solution to verify the grading pipeline works."""

import json
import select
import subprocess
import time

print("Testing grading with GOLDEN solution...")
print("=" * 60)

# Start Docker
process = subprocess.Popen(
    ["docker", "run", "--rm", "-i", "-e", "PROBLEM_ID=fix_backend_bugs", "coding-template:latest"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0
)

request_id = 0

def send_request(method, params=None, timeout=120):
    global request_id
    request_id += 1
    request = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
    process.stdin.write((json.dumps(request) + "\n").encode())
    process.stdin.flush()

    start = time.time()
    while time.time() - start < timeout:
        if select.select([process.stdout], [], [], 0.5)[0]:
            line = process.stdout.readline().decode().strip()
            if line:
                try:
                    response = json.loads(line)
                    if response.get("id") == request_id:
                        if "error" in response:
                            return {"error": response["error"]}
                        return response.get("result", {})
                except json.JSONDecodeError:
                    continue
    return {"error": "timeout"}

def call_tool(name, args, timeout=120):
    result = send_request("tools/call", {"name": name, "arguments": args}, timeout)
    if "error" in result:
        return f"Error: {result['error']}"
    content = result.get("content", [])
    return content[0]["text"] if content and "text" in content[0] else str(result)

try:
    time.sleep(3)

    # Initialize
    send_request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1.0"}})
    print("MCP initialized")

    # Setup
    print("\n1. Setting up problem...")
    setup = call_tool("setup_problem", {"problem_id": "fix_backend_bugs"})
    print(f"Setup done: {setup[:100]}...")

    # Apply GOLDEN patch (the correct solution)
    print("\n2. Applying GOLDEN patch (correct solution)...")
    golden_result = call_tool("bash", {
        "command": """
cd /home/ubuntu/project
echo "Applying golden patch..."
sudo git apply /home/root/patches/fix_backend_bugs/golden.patch 2>&1
echo "Golden patch applied!"
"""
    }, timeout=60)
    print(golden_result)

    # Verify some fixes
    print("\n3. Verifying golden fixes...")
    verify = call_tool("bash", {
        "command": """
echo "=== Bug 1 (Earth radius should be 3959) ==="
grep -n "R = " /home/ubuntu/project/backend/app/services/course_services.py | head -1

echo ""
echo "=== Bug 2 (should be >= 10) ==="
grep -n "timeslot_count" /home/ubuntu/project/backend/app/routes/time_slot_routes.py | head -1

echo ""
echo "=== Syntax check ==="
cd /home/ubuntu/project/backend
python -m py_compile app/services/course_services.py && echo "course_services.py: OK"
python -m py_compile app/routes/time_slot_routes.py && echo "time_slot_routes.py: OK"
"""
    })
    print(verify)

    # Run grading
    print("\n4. Running grading on GOLDEN solution...")
    grade = call_tool("grade_problem", {"problem_id": "fix_backend_bugs"}, timeout=180)
    print(f"Grade result: {grade}")

    # Also manually run pytest to see details
    print("\n5. Running pytest manually to see test details...")
    test_result = call_tool("bash", {
        "command": """
cd /home/ubuntu/project
cp -r . /tmp/golden_test 2>/dev/null
cd /tmp/golden_test

# Apply test patch (adds test file)
sudo git apply /home/root/patches/fix_backend_bugs/test.patch 2>&1

# Check if test file exists
echo "=== Test file check ==="
ls -la backend/tests/test_bug_fixes.py 2>&1

echo ""
echo "=== Running pytest ==="
cd backend
/mcp_server/.venv/bin/python -m pytest tests/test_bug_fixes.py -v 2>&1 | tail -40
"""
    }, timeout=120)
    print(test_result)

finally:
    process.terminate()
    process.wait()
    print("\nDone")
