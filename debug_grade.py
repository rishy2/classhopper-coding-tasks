#!/usr/bin/env python3
"""Debug grading - run grading manually and show full output."""

import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path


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
            "clientInfo": {"name": "debug", "version": "1.0"}
        })

    def list_tools(self):
        self.drain_stderr()
        return self.send_request("tools/list", {}).get("tools", [])

    def call_tool(self, name, arguments, timeout=120):
        self.drain_stderr()
        result = self.send_request("tools/call", {"name": name, "arguments": arguments}, timeout)
        content = result.get("content", [])
        return content[0]["text"] if content and "text" in content[0] else str(result)


def debug_grading():
    """Run setup, make a single fix, then grade to test the pipeline."""

    print("=" * 70)
    print("DEBUG: Testing grading pipeline")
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
        print("MCP initialized")

        # Setup
        print("\n1. Setting up problem...")
        setup = mcp.call_tool("setup_problem", {"problem_id": "fix_backend_bugs"}, timeout=60)
        print(f"Setup: {setup[:200]}...")

        # Make ONE simple fix (Bug 1: Earth radius)
        print("\n2. Making a single fix (Bug 1: Earth radius)...")

        # First view the file
        view_result = mcp.call_tool("editor", {
            "command": "view",
            "path": "/home/ubuntu/project/backend/app/services/course_services.py"
        })
        print(f"File contents: {view_result[:500]}...")

        # Make the fix
        edit_result = mcp.call_tool("editor", {
            "command": "str_replace",
            "path": "/home/ubuntu/project/backend/app/services/course_services.py",
            "old_str": "R = 6371.0  # Earth radius in kilometers",
            "new_str": "R = 3959.0  # Earth radius in miles"
        })
        print(f"Edit result: {edit_result[:200]}...")

        # Verify the fix
        print("\n3. Verifying the fix...")
        verify = mcp.call_tool("bash", {
            "command": "grep -n 'R = ' /home/ubuntu/project/backend/app/services/course_services.py | head -5"
        })
        print(f"Verify: {verify}")

        # Check for syntax errors
        print("\n4. Checking for syntax errors...")
        syntax = mcp.call_tool("bash", {
            "command": "cd /home/ubuntu/project/backend && python -m py_compile app/services/course_services.py && echo 'Syntax OK'"
        })
        print(f"Syntax check: {syntax}")

        # Now grade
        print("\n5. Running grading...")
        grade = mcp.call_tool("grade_problem", {"problem_id": "fix_backend_bugs"}, timeout=180)
        print(f"\nGrade result: {grade}")

        # Also check internal logs
        print("\n6. Checking grading logs...")
        logs = mcp.call_tool("hud-logs", {})
        print(f"Logs: {logs[-2000:]}" if len(logs) > 2000 else f"Logs: {logs}")

    finally:
        process.terminate()
        process.wait()


if __name__ == "__main__":
    debug_grading()
