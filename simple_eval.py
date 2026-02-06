#!/usr/bin/env python3
"""Simple standalone evaluation using Docker + Anthropic API directly."""

import json
import os
import select
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from anthropic import Anthropic

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)


class EvalLogger:
    """Logger that captures full LLM responses and tool actions."""

    def __init__(self, log_dir: str = "eval_logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)

        # Create timestamped log file
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_file = self.log_dir / f"eval_{timestamp}.jsonl"
        self.summary_file = self.log_dir / f"eval_{timestamp}_summary.md"

        self.entries = []
        self.step_count = 0
        self.start_time = time.time()

        print(f"Logging to: {self.log_file}")
        print(f"Summary to: {self.summary_file}")

    def log(self, event_type: str, data: dict):
        """Log an event with timestamp."""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "elapsed_seconds": round(time.time() - self.start_time, 2),
            "event_type": event_type,
            "step": self.step_count,
            **data
        }
        self.entries.append(entry)

        # Append to JSONL file immediately
        with open(self.log_file, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def log_llm_request(self, messages: list, tools: list):
        """Log the request sent to LLM."""
        self.log("llm_request", {
            "message_count": len(messages),
            "tool_count": len(tools),
            "last_message_role": messages[-1]["role"] if messages else None,
        })

    def log_llm_response(self, response):
        """Log full LLM response including reasoning."""
        content_blocks = []
        for block in response.content:
            if hasattr(block, 'text'):
                content_blocks.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                content_blocks.append({
                    "type": "tool_use",
                    "tool_name": block.name,
                    "tool_input": block.input,
                    "tool_id": block.id
                })
            elif hasattr(block, 'thinking'):
                content_blocks.append({"type": "thinking", "thinking": block.thinking})

        self.log("llm_response", {
            "stop_reason": response.stop_reason,
            "model": response.model,
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
            "content_blocks": content_blocks
        })

    def log_tool_call(self, tool_name: str, tool_input: dict, result: str, error: str = None):
        """Log a tool call and its result."""
        self.log("tool_call", {
            "tool_name": tool_name,
            "tool_input": tool_input,
            "result": result,
            "result_length": len(result) if result else 0,
            "error": error
        })

    def log_grade(self, grade_result: str):
        """Log the final grade."""
        self.log("grade", {"result": grade_result})

    def increment_step(self):
        """Increment step counter."""
        self.step_count += 1

    def write_summary(self, final_grade: str = None):
        """Write a human-readable summary markdown file."""
        with open(self.summary_file, "w") as f:
            f.write("# Evaluation Summary\n\n")
            f.write(f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"**Total Steps:** {self.step_count}\n")
            f.write(f"**Duration:** {round(time.time() - self.start_time, 1)}s\n")
            f.write(f"**Log File:** {self.log_file}\n\n")

            if final_grade:
                try:
                    grade = json.loads(final_grade)
                    f.write(f"## Final Score: {grade.get('score', 'N/A')}\n\n")
                except:
                    f.write(f"## Final Grade: {final_grade}\n\n")

            f.write("## Step-by-Step Actions\n\n")

            for entry in self.entries:
                if entry["event_type"] == "llm_response":
                    f.write(f"### Step {entry['step']}\n")
                    f.write(f"- Tokens: {entry.get('input_tokens', '?')} in / {entry.get('output_tokens', '?')} out\n")

                    for block in entry.get("content_blocks", []):
                        if block["type"] == "text":
                            text = block["text"][:500] + "..." if len(block["text"]) > 500 else block["text"]
                            f.write(f"- **Response:** {text}\n")
                        elif block["type"] == "tool_use":
                            f.write(f"- **Tool:** `{block['tool_name']}`\n")
                            f.write(f"  - Input: `{json.dumps(block['tool_input'])[:200]}`\n")
                    f.write("\n")

                elif entry["event_type"] == "tool_call":
                    result_preview = entry["result"][:300] + "..." if len(entry["result"]) > 300 else entry["result"]
                    f.write(f"  - **Result ({entry['result_length']} chars):** {result_preview}\n\n")

        print(f"\nSummary written to: {self.summary_file}")


def load_api_key():
    """Load ANTHROPIC_API_KEY from environment or ~/.hud/.env"""
    key = os.getenv("ANTHROPIC_API_KEY")
    if key:
        return key
    hud_env_file = Path.home() / ".hud" / ".env"
    if hud_env_file.exists():
        with open(hud_env_file) as f:
            for line in f:
                line = line.strip()
                if line.startswith("ANTHROPIC_API_KEY="):
                    return line.split("=", 1)[1]
    return None


class MCPClient:
    """Simple MCP client for stdio communication with Docker container."""

    def __init__(self, process):
        self.process = process
        self.request_id = 0

    def send_request(self, method: str, params: dict = None, timeout: int = 30) -> dict:
        """Send JSON-RPC request and wait for response."""
        self.request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": method,
            "params": params or {}
        }

        msg = json.dumps(request) + "\n"
        self.process.stdin.write(msg.encode())
        self.process.stdin.flush()

        # Read response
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
        """Drain stderr to prevent blocking."""
        while select.select([self.process.stderr], [], [], 0.1)[0]:
            self.process.stderr.readline()

    def initialize(self):
        """Initialize MCP session."""
        self.drain_stderr()
        return self.send_request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "simple-eval", "version": "1.0"}
        })

    def list_tools(self):
        """List available tools."""
        self.drain_stderr()
        result = self.send_request("tools/list", {})
        return result.get("tools", [])

    def call_tool(self, name: str, arguments: dict, timeout: int = 60):
        """Call a tool and return result."""
        self.drain_stderr()
        result = self.send_request("tools/call", {
            "name": name,
            "arguments": arguments
        }, timeout=timeout)
        content = result.get("content", [])
        if content and "text" in content[0]:
            return content[0]["text"]
        return str(result)


def run_evaluation(problem_id: str = "fix_backend_bugs", max_steps: int = 50, log_dir: str = "eval_logs"):
    """Run evaluation using Docker container and Anthropic API."""

    api_key = load_api_key()
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set")
        print("Set it via: export ANTHROPIC_API_KEY=your_key")
        return None

    client = Anthropic(api_key=api_key)
    logger = EvalLogger(log_dir=log_dir)

    print("=" * 70)
    print("Local Evaluation: ClassHopper Bug Fixing")
    print("=" * 70)
    print(f"Problem: {problem_id}")
    print(f"Max steps: {max_steps}")
    print()

    # Start Docker container with MCP server
    print("Starting Docker container...")
    docker_cmd = [
        "docker", "run", "--rm", "-i",
        "-e", f"PROBLEM_ID={problem_id}",
        "coding-template:latest"
    ]

    process = subprocess.Popen(
        docker_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0
    )

    final_grade = None

    try:
        mcp = MCPClient(process)

        # Wait for server startup
        time.sleep(3)

        # Initialize MCP
        init_result = mcp.initialize()
        print(f"MCP initialized: {init_result.get('serverInfo', {}).get('name', 'unknown')}")

        # List tools
        tools = mcp.list_tools()
        tool_names = [t["name"] for t in tools if not t["name"].startswith("_")]
        print(f"Available tools: {tool_names}")

        # Run setup
        print("\nSetting up problem...")
        setup_result = mcp.call_tool("setup_problem", {"problem_id": problem_id}, timeout=60)
        print(f"Setup complete ({len(setup_result)} chars)")

        # Build prompt
        prompt = f"""You are a software engineer fixing bugs in a codebase.

Your task is to fix all 16 bugs in the ClassHopper backend. The bugs are documented in /home/ubuntu/project/BUGS_TO_FIX.md.

Read this file first to understand what needs to be fixed. The codebase is located in /home/ubuntu/project/backend/.

Use the bash tool to explore and run tests, and the editor tool to make changes.

You can run tests with: cd /home/ubuntu/project/backend && pytest tests/test_bug_fixes.py -v

Fix all bugs and ensure all tests pass.

Setup output:
{setup_result}"""

        # Convert tools to Anthropic format
        anthropic_tools = []
        for tool in tools:
            if not tool["name"].startswith("_"):
                anthropic_tools.append({
                    "name": tool["name"],
                    "description": tool.get("description", f"Tool: {tool['name']}"),
                    "input_schema": tool.get("inputSchema", {"type": "object", "properties": {}})
                })

        messages = [{"role": "user", "content": prompt}]

        print(f"\nStarting agent loop (max {max_steps} steps)...")
        print("-" * 70)

        logger.log("setup", {
            "problem_id": problem_id,
            "max_steps": max_steps,
            "prompt_length": len(prompt),
            "tools": tool_names
        })

        for step in range(max_steps):
            logger.increment_step()
            print(f"\n--- Step {step + 1}/{max_steps} ---")

            logger.log_llm_request(messages, anthropic_tools)

            try:
                response = client.messages.create(
                    model="claude-sonnet-4-20250514",
                    max_tokens=4096,
                    tools=anthropic_tools,
                    messages=messages
                )
            except Exception as e:
                print(f"API Error: {e}")
                logger.log("error", {"type": "api_error", "message": str(e)})
                if "rate_limit" in str(e).lower():
                    print("Rate limited. Waiting 60s...")
                    time.sleep(60)
                    continue
                break

            # Log the full response
            logger.log_llm_response(response)

            # Check if agent is done
            if response.stop_reason == "end_turn":
                for block in response.content:
                    if hasattr(block, 'text'):
                        print(f"Agent finished: {block.text[:500]}...")
                break

            # Process tool calls
            tool_calls = [block for block in response.content if block.type == "tool_use"]
            if not tool_calls:
                print("No tool calls, agent finished")
                break

            # Add assistant message
            messages.append({"role": "assistant", "content": response.content})

            # Execute tools
            tool_results = []
            for tool_call in tool_calls:
                print(f"  Tool: {tool_call.name}")
                error_msg = None
                try:
                    result = mcp.call_tool(tool_call.name, tool_call.input, timeout=120)
                    if len(result) > 300:
                        print(f"    Result: {result[:300]}...")
                    else:
                        print(f"    Result: {result}")
                except Exception as e:
                    result = f"Error: {e}"
                    error_msg = str(e)
                    print(f"    Error: {e}")

                # Log the tool call with full result
                logger.log_tool_call(tool_call.name, tool_call.input, result, error_msg)

                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_call.id,
                    "content": result
                })

            messages.append({"role": "user", "content": tool_results})

        # Run grading
        print("\n" + "=" * 70)
        print("GRADING")
        print("=" * 70)

        try:
            grade_result = mcp.call_tool("grade_problem", {"problem_id": problem_id}, timeout=120)
            print(grade_result)
            final_grade = grade_result
            logger.log_grade(grade_result)
        except Exception as e:
            print(f"Grading error: {e}")
            logger.log("error", {"type": "grading_error", "message": str(e)})

        # Write summary
        logger.write_summary(final_grade)

    finally:
        process.terminate()
        process.wait()

    return final_grade


if __name__ == "__main__":
    problem_id = sys.argv[1] if len(sys.argv) > 1 else "fix_backend_bugs"
    max_steps = int(sys.argv[2]) if len(sys.argv) > 2 else 50

    result = run_evaluation(problem_id, max_steps)

    print("\n" + "=" * 70)
    print("EVALUATION COMPLETE")
    print("=" * 70)
    if result:
        try:
            grade = json.loads(result)
            print(f"Final Score: {grade.get('score', 'N/A')}")
            print(f"Subscores: {grade.get('subscores', {})}")
        except:
            print(f"Grade: {result}")
