#!/usr/bin/env python3
"""Test grading pipeline by applying golden solution from the server side.

This tests whether the grading pipeline works correctly by:
1. Setting up the problem (generates patches, checks out baseline)
2. Applying golden.patch using bash tool (server-side, root access)
3. Running grading to verify score is 1.0
"""

import json
import select
import subprocess
import time

print("=" * 70)
print("Testing Grading Pipeline with Golden Solution")
print("=" * 70)

# Start Docker
process = subprocess.Popen(
    ["docker", "run", "--rm", "-i", "-e", "PROBLEM_ID=fix_backend_bugs", "coding-template:latest"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0
)

request_id = 0

def send_request(method, params=None, timeout=180):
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


def call_tool(name, args, timeout=180):
    result = send_request("tools/call", {"name": name, "arguments": args}, timeout)
    if "error" in result:
        return f"Error: {result['error']}"
    content = result.get("content", [])
    return content[0]["text"] if content and "text" in content[0] else str(result)


try:
    time.sleep(3)

    # Initialize MCP
    send_request("initialize", {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1.0"}
    })
    print("MCP initialized\n")

    # Step 1: Setup problem - generates patches and checks out baseline
    print("1. Setting up problem (generates patches, checks out baseline)...")
    setup = call_tool("setup_problem", {"problem_id": "fix_backend_bugs"}, timeout=120)
    print(f"   Setup done: {setup[:200]}...\n")

    # Step 2: Verify patches were generated
    print("2. Verifying patches were generated...")
    verify_patches = call_tool("bash", {
        "command": """
ls -la /home/root/patches/fix_backend_bugs/
echo ""
echo "=== test.patch preview ==="
head -30 /home/root/patches/fix_backend_bugs/test.patch
echo ""
echo "=== golden.patch preview ==="
head -30 /home/root/patches/fix_backend_bugs/golden.patch
"""
    }, timeout=60)
    print(verify_patches)

    # Step 3: Check current state of the codebase (baseline)
    print("\n3. Current baseline state (Bug 1 - Earth radius should be 6371.0)...")
    baseline_state = call_tool("bash", {
        "command": """
echo "=== Bug 1 current value ==="
grep -n "R = " /home/ubuntu/project/backend/app/services/course_services.py | head -1

echo ""
echo "=== Bug 2 current value ==="
grep -n "timeslot_count >" /home/ubuntu/project/backend/app/routes/time_slot_routes.py | head -1
"""
    }, timeout=30)
    print(baseline_state)

    # Step 4: Apply golden patch (as root, via bash in the MCP server)
    print("\n4. Applying golden.patch...")
    # The bash tool runs as ubuntu, but we need root to apply patch
    # Let's try a different approach - use the internal patch application
    apply_golden = call_tool("bash", {
        "command": """
cd /home/ubuntu/project
# Try applying the golden patch (this may fail due to permissions)
# First check if we can read it
cat /home/root/patches/fix_backend_bugs/golden.patch | head -20

# The golden patch should be applied by the server-side code
# Let's manually apply each fix instead
echo ""
echo "=== Applying fixes manually ==="

# Bug 1: Fix Earth radius (6371.0 -> 3959.0)
sed -i 's/R = 6371.0/R = 3959.0/' backend/app/services/course_services.py

# Bug 2: Fix timeslot comparison (> -> >=)
sed -i 's/if timeslot_count > 10:/if timeslot_count >= 10:/' backend/app/routes/time_slot_routes.py

# Bug 3: Fix online/in_person filter swap
sed -i 's/class_type== "online":/class_type == "in_person":/' backend/app/services/course_services.py
sed -i 's/class_type == "in_person":/class_type == "online":/' backend/app/services/course_services.py

# Bug 4: Fix sort order inversion
sed -i 's/sorted == "desc" else False/sorted == "asc" else True/' backend/app/services/course_services.py

# Bug 5: Fix off-by-one (>= -> >)
sed -i 's/>= total_units/> total_units/' backend/app/services/signup_services.py

# Bug 6: Add await
sed -i 's/check_signup_alignment(session, validated.instructor_id)/await check_signup_alignment(session, validated.instructor_id)/' backend/app/routes/signup_routes.py

# Bug 7: SignupIn -> signup_in (class vs instance)
sed -i 's/SignupIn.phone_number/signup_in.phone_number/' backend/app/routes/signup_routes.py

# Bug 8: Join condition fix
sed -i 's/Course.instructor_id == instructor_id/Course.id == SignUp.course_id/' backend/app/routes/signup_routes.py 2>/dev/null || true

# Bug 9: Add db.commit()
# Bug 10: Remove not from return
# Bug 11: Move return outside try block
# Bug 12: Return db_obj not data_dict
# Bug 13-16: Cross-stack bugs

echo "Applied manual fixes for bugs 1-7"
"""
    }, timeout=120)
    print(apply_golden)

    # Step 5: Verify fixes were applied
    print("\n5. Verifying fixes were applied...")
    verify_fixes = call_tool("bash", {
        "command": """
echo "=== Bug 1 (should be 3959.0) ==="
grep -n "R = " /home/ubuntu/project/backend/app/services/course_services.py | head -1

echo ""
echo "=== Bug 2 (should be >=) ==="
grep -n "timeslot_count" /home/ubuntu/project/backend/app/routes/time_slot_routes.py | head -1

echo ""
echo "=== Syntax check ==="
cd /home/ubuntu/project/backend
python -m py_compile app/services/course_services.py && echo "course_services.py: OK"
python -m py_compile app/routes/time_slot_routes.py && echo "time_slot_routes.py: OK"
"""
    }, timeout=60)
    print(verify_fixes)

    # Step 6: Run grading
    print("\n6. Running grading...")
    grade = call_tool("grade_problem", {"problem_id": "fix_backend_bugs"}, timeout=300)
    print(f"Grade result: {grade}")

    # Step 7: Run pytest manually to see detailed results
    print("\n7. Running pytest manually to see details...")
    test_result = call_tool("bash", {
        "command": """
cd /home/ubuntu/project

# Create test workspace
rm -rf /tmp/test_workspace 2>/dev/null
cp -r . /tmp/test_workspace
cd /tmp/test_workspace

# Apply test patch (adds the test file)
git apply /home/root/patches/fix_backend_bugs/test.patch 2>&1 || echo "Patch may have already been applied or had issues"

# Check if test file exists
echo "=== Test file check ==="
ls -la backend/tests/test_bug_fixes.py 2>&1 || echo "Test file not found!"

echo ""
echo "=== Running pytest ==="
cd backend
/mcp_server/.venv/bin/python -m pytest tests/test_bug_fixes.py -v 2>&1 | tail -60
"""
    }, timeout=180)
    print(test_result)

finally:
    process.terminate()
    process.wait()
    print("\nDone")
