#!/usr/bin/env python3
"""FastAPI server for real-time evaluation visualization.

Provides WebSocket for live updates and REST API for control and file operations.
"""

import asyncio
import json
import os
import select
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from anthropic import Anthropic
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel


# =============================================================================
# Configuration
# =============================================================================

def load_api_key() -> str | None:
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


# =============================================================================
# WebSocket Connection Manager
# =============================================================================

class ConnectionManager:
    """Manages WebSocket connections and broadcasts events."""

    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        """Broadcast message to all connected clients."""
        dead_connections = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                dead_connections.append(connection)
        for conn in dead_connections:
            self.disconnect(conn)


manager = ConnectionManager()


# =============================================================================
# MCP Client
# =============================================================================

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
        print(f"[MCP] Sending: {method} (id={self.request_id})")
        self.process.stdin.write(msg.encode())
        self.process.stdin.flush()

        # Read response
        start = time.time()
        lines_received = 0
        while time.time() - start < timeout:
            if select.select([self.process.stdout], [], [], 0.5)[0]:
                raw_line = self.process.stdout.readline()
                lines_received += 1
                try:
                    line = raw_line.decode('utf-8', errors='replace').strip()
                except Exception:
                    print(f"[MCP] Failed to decode line {lines_received}")
                    continue
                if line:
                    print(f"[MCP] Received ({lines_received}): {line[:200]}{'...' if len(line) > 200 else ''}")
                    try:
                        response = json.loads(line)
                        if response.get("id") == self.request_id:
                            if "error" in response:
                                raise Exception(f"MCP error: {response['error']}")
                            return response.get("result", {})
                    except json.JSONDecodeError:
                        print(f"[MCP] Not JSON, skipping")
                        continue
        print(f"[MCP] Timeout after {timeout}s, received {lines_received} lines")
        raise TimeoutError(f"No response within {timeout}s")

    def drain_stderr(self):
        """Drain stderr to prevent blocking."""
        while select.select([self.process.stderr], [], [], 0.1)[0]:
            try:
                self.process.stderr.readline()
            except Exception:
                break

    def initialize(self):
        """Initialize MCP session."""
        self.drain_stderr()
        return self.send_request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "web-eval", "version": "1.0"}
        }, timeout=60)  # Longer timeout for initialization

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


# =============================================================================
# Evaluation Runner
# =============================================================================

class EvalRunner:
    """Runs evaluations and emits events via WebSocket."""

    def __init__(self):
        self.running = False
        self.initialized = False  # True after MCP is initialized
        self.current_task: asyncio.Task | None = None
        self.process: subprocess.Popen | None = None
        self.mcp: MCPClient | None = None
        self.step = 0
        self.max_steps = 50
        self.problem_id = ""
        self.original_files: dict[str, str] = {}  # Track original file content for diffs
        self._mcp_lock = asyncio.Lock()  # Prevent concurrent MCP calls

    async def emit(self, event_type: str, data: dict):
        """Emit event to all WebSocket clients."""
        await manager.broadcast({
            "type": event_type,
            "timestamp": datetime.now().isoformat(),
            "data": data
        })

    async def start(self, problem_id: str, max_steps: int = 50):
        """Start evaluation in background."""
        if self.running:
            return {"error": "Evaluation already running"}

        print(f"[EvalRunner] Starting evaluation: problem_id={problem_id}, max_steps={max_steps}")

        self.running = True
        self.initialized = False
        self.problem_id = problem_id
        self.max_steps = max_steps
        self.step = 0
        self.original_files = {}

        self.current_task = asyncio.create_task(self._run_evaluation())
        print(f"[EvalRunner] Background task created: {self.current_task}")
        return {"status": "started", "problem_id": problem_id}

    async def stop(self):
        """Stop running evaluation."""
        if not self.running:
            return {"error": "No evaluation running"}

        self.running = False
        if self.current_task:
            self.current_task.cancel()
        if self.process:
            self.process.terminate()
            self.process.wait()
            self.process = None

        await self.emit("eval_stopped", {"reason": "user_requested"})
        return {"status": "stopped"}

    def get_status(self) -> dict:
        """Get current evaluation status."""
        return {
            "running": self.running,
            "problem_id": self.problem_id,
            "step": self.step,
            "max_steps": self.max_steps
        }

    async def _run_evaluation(self):
        """Run the actual evaluation loop."""
        import traceback

        print(f"[EvalRunner] Starting evaluation for {self.problem_id}")

        api_key = load_api_key()
        if not api_key:
            print("[EvalRunner] ERROR: No API key found")
            await self.emit("error", {"message": "ANTHROPIC_API_KEY not set. Set env var or create ~/.hud/.env"})
            self.running = False
            return

        print(f"[EvalRunner] API key found (length: {len(api_key)})")
        client = Anthropic(api_key=api_key)

        await self.emit("eval_started", {
            "problem_id": self.problem_id,
            "max_steps": self.max_steps
        })

        # Start Docker container
        await self.emit("status", {"message": "Starting Docker container..."})
        print("[EvalRunner] Starting Docker container...")

        docker_cmd = [
            "docker", "run", "--rm", "-i",
            "-e", f"PROBLEM_ID={self.problem_id}",
            "coding-template:latest"
        ]
        print(f"[EvalRunner] Docker command: {' '.join(docker_cmd)}")

        try:
            self.process = subprocess.Popen(
                docker_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0
            )
            print(f"[EvalRunner] Docker process started, PID: {self.process.pid}")
        except Exception as e:
            print(f"[EvalRunner] ERROR: Failed to start Docker: {e}")
            traceback.print_exc()
            await self.emit("error", {"message": f"Failed to start Docker: {e}"})
            self.running = False
            return

        try:
            self.mcp = MCPClient(self.process)

            # Wait for server startup (same as simple_eval.py)
            print("[EvalRunner] Waiting 3s for MCP server to start...")
            await asyncio.sleep(3)

            # Check if process is still running
            if self.process.poll() is not None:
                stderr = self.process.stderr.read().decode('utf-8', errors='replace')
                print(f"[EvalRunner] ERROR: Docker process exited early. Stderr: {stderr}")
                await self.emit("error", {"message": f"Docker container exited: {stderr[:500]}"})
                self.running = False
                return

            # Initialize MCP (don't read stdout before this - it will consume the response!)
            print("[EvalRunner] Initializing MCP...")
            async with self._mcp_lock:
                init_result = await asyncio.to_thread(self.mcp.initialize)
            print(f"[EvalRunner] MCP initialized: {init_result}")
            self.initialized = True  # Now safe for other methods to use MCP
            await self.emit("status", {
                "message": f"MCP initialized: {init_result.get('serverInfo', {}).get('name', 'unknown')}"
            })

            # List tools
            async with self._mcp_lock:
                tools = await asyncio.to_thread(self.mcp.list_tools)
            tool_names = [t["name"] for t in tools if not t["name"].startswith("_")]
            await self.emit("tools_available", {"tools": tool_names})

            # Run setup
            await self.emit("status", {"message": "Setting up problem..."})
            async with self._mcp_lock:
                setup_result = await asyncio.to_thread(
                    self.mcp.call_tool, "setup_problem", {"problem_id": self.problem_id}, 60
                )
            await self.emit("setup_complete", {"result_length": len(setup_result)})

            # Load file tree now (before agent loop starts)
            await self.emit("status", {"message": "Loading file tree..."})
            file_tree = await self.get_file_tree()
            await self.emit("file_tree_loaded", {"tree": file_tree})

            # Capture initial file state for diffs
            await self._capture_initial_files()

            # Build prompt
            prompt = self._build_prompt(setup_result)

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

            # Agent loop
            for self.step in range(1, self.max_steps + 1):
                if not self.running:
                    break

                await self.emit("step_started", {
                    "step": self.step,
                    "max_steps": self.max_steps
                })

                await self.emit("llm_request", {
                    "messages_count": len(messages),
                    "tools_count": len(anthropic_tools)
                })

                try:
                    response = await asyncio.to_thread(
                        client.messages.create,
                        model="claude-sonnet-4-20250514",
                        max_tokens=4096,
                        tools=anthropic_tools,
                        messages=messages
                    )
                except Exception as e:
                    await self.emit("error", {"message": f"API Error: {e}", "step": self.step})
                    if "rate_limit" in str(e).lower():
                        await asyncio.sleep(60)
                        continue
                    break

                # Parse and emit response
                content_blocks = self._parse_response(response)
                await self.emit("llm_response", {
                    "stop_reason": response.stop_reason,
                    "content_blocks": content_blocks,
                    "usage": {
                        "input_tokens": response.usage.input_tokens,
                        "output_tokens": response.usage.output_tokens
                    }
                })

                # Check if done
                if response.stop_reason == "end_turn":
                    break

                # Process tool calls
                tool_calls = [block for block in response.content if block.type == "tool_use"]
                if not tool_calls:
                    break

                messages.append({"role": "assistant", "content": response.content})

                # Execute tools
                tool_results = []
                for tool_call in tool_calls:
                    await self.emit("tool_call_started", {
                        "tool_name": tool_call.name,
                        "tool_input": tool_call.input
                    })

                    start_time = time.time()
                    error_msg = None

                    try:
                        async with self._mcp_lock:
                            result = await asyncio.to_thread(
                                self.mcp.call_tool, tool_call.name, tool_call.input, 120
                            )
                    except Exception as e:
                        result = f"Error: {e}"
                        error_msg = str(e)

                    duration_ms = int((time.time() - start_time) * 1000)

                    await self.emit("tool_call_completed", {
                        "tool_name": tool_call.name,
                        "tool_input": tool_call.input,
                        "result": result,
                        "error": error_msg,
                        "duration_ms": duration_ms
                    })

                    # Check for file changes
                    if tool_call.name == "editor":
                        await self._check_file_changes(tool_call.input)

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tool_call.id,
                        "content": result
                    })

                messages.append({"role": "user", "content": tool_results})

            # Run grading
            await self.emit("grading_started", {})

            try:
                async with self._mcp_lock:
                    grade_result = await asyncio.to_thread(
                        self.mcp.call_tool, "grade_problem", {"problem_id": self.problem_id}, 120
                    )

                try:
                    grade_data = json.loads(grade_result)
                    await self.emit("eval_completed", {
                        "score": grade_data.get("score", 0),
                        "subscores": grade_data.get("subscores", {}),
                        "passed": grade_data.get("passed", 0),
                        "failed": grade_data.get("failed", 0),
                        "raw": grade_result
                    })
                except json.JSONDecodeError:
                    await self.emit("eval_completed", {"raw": grade_result})

            except Exception as e:
                await self.emit("error", {"message": f"Grading error: {e}"})

        except Exception as e:
            print(f"[EvalRunner] ERROR: Evaluation error: {e}")
            traceback.print_exc()
            await self.emit("error", {"message": f"Evaluation error: {e}"})

        finally:
            print("[EvalRunner] Cleaning up...")
            self.initialized = False
            if self.process:
                self.process.terminate()
                self.process.wait()
                self.process = None
            self.running = False
            print("[EvalRunner] Done")

    def _build_prompt(self, setup_result: str) -> str:
        """Build the agent prompt."""
        return f"""You are a software engineer fixing bugs in a codebase.

Your task is to fix all bugs in the ClassHopper application. The bugs are documented in /home/ubuntu/project/BUGS_TO_FIX.md.

Read this file first to understand what needs to be fixed. The codebase is in /home/ubuntu/project/.

Use the bash tool to explore and run tests, and the editor tool to make changes.

Fix all bugs and ensure all tests pass.

Setup output:
{setup_result}"""

    def _parse_response(self, response) -> list[dict]:
        """Parse LLM response into content blocks."""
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
        return content_blocks

    async def _capture_initial_files(self):
        """Capture initial file state for diff generation."""
        try:
            # Get list of relevant files
            result = await asyncio.to_thread(
                self.mcp.call_tool, "bash",
                {"command": "find /home/ubuntu/project -type f -name '*.py' -o -name '*.ts' -o -name '*.tsx' | head -100"},
                30
            )
            files = result.strip().split('\n')

            for file_path in files[:50]:  # Limit to 50 files
                if file_path:
                    try:
                        content = await asyncio.to_thread(
                            self.mcp.call_tool, "bash", {"command": f"cat '{file_path}'"}, 10
                        )
                        self.original_files[file_path] = content
                    except Exception:
                        pass
        except Exception:
            pass

    async def _check_file_changes(self, tool_input: dict):
        """Check if a file was changed and emit event."""
        path = tool_input.get("path", "")
        command = tool_input.get("command", "")

        if command in ["create", "str_replace", "insert"]:
            await self.emit("file_changed", {
                "path": path,
                "change_type": "created" if command == "create" else "modified"
            })

    async def get_file_tree(self) -> dict:
        """Get file tree from container."""
        if not self.mcp or not self.running or not self.initialized:
            return {"error": "Container not ready"}

        try:
            async with self._mcp_lock:
                result = await asyncio.to_thread(
                    self.mcp.call_tool, "bash",
                    {"command": "find /home/ubuntu/project -type f | sort | head -200"},
                    30
                )

            files = result.strip().split('\n')
            tree = self._build_tree(files)
            return tree
        except Exception as e:
            return {"error": str(e)}

    def _build_tree(self, file_paths: list[str]) -> dict:
        """Build tree structure from file paths."""
        tree: dict[str, Any] = {"name": "/", "type": "directory", "children": {}}

        for path in file_paths:
            if not path:
                continue
            parts = path.strip('/').split('/')
            current = tree["children"]

            for i, part in enumerate(parts):
                if i == len(parts) - 1:
                    # File
                    current[part] = {"name": part, "type": "file", "path": path}
                else:
                    # Directory
                    if part not in current:
                        current[part] = {"name": part, "type": "directory", "children": {}}
                    current = current[part]["children"]

        return tree

    async def get_file_content(self, path: str) -> dict:
        """Get file content from container."""
        if not self.mcp or not self.running or not self.initialized:
            return {"error": "Container not ready"}

        try:
            async with self._mcp_lock:
                result = await asyncio.to_thread(
                    self.mcp.call_tool, "bash", {"command": f"cat '{path}'"}, 10
                )
            return {"content": result, "path": path}
        except Exception as e:
            return {"error": str(e)}

    async def get_file_diff(self, path: str) -> dict:
        """Get diff between original and current file content."""
        if not self.mcp or not self.running or not self.initialized:
            return {"error": "Container not ready"}

        original = self.original_files.get(path, "")

        try:
            async with self._mcp_lock:
                current = await asyncio.to_thread(
                    self.mcp.call_tool, "bash", {"command": f"cat '{path}'"}, 10
                )

            # Simple line-by-line diff
            original_lines = original.split('\n')
            current_lines = current.split('\n')

            diff = self._compute_diff(original_lines, current_lines)

            return {
                "path": path,
                "original": original,
                "current": current,
                "diff": diff,
                "has_changes": original != current
            }
        except Exception as e:
            return {"error": str(e)}

    def _compute_diff(self, original: list[str], current: list[str]) -> list[dict]:
        """Compute simple line diff."""
        import difflib

        diff = []
        matcher = difflib.SequenceMatcher(None, original, current)

        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == 'equal':
                for i, line in enumerate(original[i1:i2]):
                    diff.append({"type": "equal", "line": i1 + i + 1, "text": line})
            elif tag == 'delete':
                for i, line in enumerate(original[i1:i2]):
                    diff.append({"type": "delete", "line": i1 + i + 1, "text": line})
            elif tag == 'insert':
                for i, line in enumerate(current[j1:j2]):
                    diff.append({"type": "insert", "line": j1 + i + 1, "text": line})
            elif tag == 'replace':
                for i, line in enumerate(original[i1:i2]):
                    diff.append({"type": "delete", "line": i1 + i + 1, "text": line})
                for i, line in enumerate(current[j1:j2]):
                    diff.append({"type": "insert", "line": j1 + i + 1, "text": line})

        return diff


# =============================================================================
# Global eval runner instance
# =============================================================================

eval_runner = EvalRunner()


# =============================================================================
# FastAPI Application
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle handler."""
    yield
    # Cleanup on shutdown
    if eval_runner.running:
        await eval_runner.stop()


app = FastAPI(title="Eval Visualization", lifespan=lifespan)

# Mount static files
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


# =============================================================================
# API Models
# =============================================================================

class StartEvalRequest(BaseModel):
    problem_id: str = "fix_backend_bugs"
    max_steps: int = 50


class FileRequest(BaseModel):
    path: str


# =============================================================================
# REST Endpoints
# =============================================================================

@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve the main dashboard."""
    return FileResponse(static_dir / "index.html")


@app.post("/api/eval/start")
async def start_eval(request: StartEvalRequest):
    """Start an evaluation."""
    return await eval_runner.start(request.problem_id, request.max_steps)


@app.post("/api/eval/stop")
async def stop_eval():
    """Stop the running evaluation."""
    return await eval_runner.stop()


@app.get("/api/eval/status")
async def get_status():
    """Get current evaluation status."""
    return eval_runner.get_status()


@app.get("/api/files/tree")
async def get_file_tree():
    """Get file tree from container."""
    return await eval_runner.get_file_tree()


@app.post("/api/files/content")
async def get_file_content(request: FileRequest):
    """Get file content."""
    return await eval_runner.get_file_content(request.path)


@app.post("/api/files/diff")
async def get_file_diff(request: FileRequest):
    """Get file diff."""
    return await eval_runner.get_file_diff(request.path)


@app.get("/api/problems")
async def list_problems():
    """List available problems."""
    # Import here to avoid circular imports
    try:
        import tasks  # noqa
        from grading import PROBLEM_REGISTRY

        problems = []
        for spec in PROBLEM_REGISTRY:
            problems.append({
                "id": spec.id,
                "description": spec.description[:200] + "..." if len(spec.description) > 200 else spec.description,
                "difficulty": getattr(spec, "difficulty", "unknown")
            })
        return {"problems": problems}
    except Exception as e:
        return {"error": str(e), "problems": [
            {"id": "fix_backend_bugs", "description": "Fix backend bugs", "difficulty": "hard"},
            {"id": "fix_frontend_bugs", "description": "Fix frontend bugs", "difficulty": "hard"}
        ]}


# =============================================================================
# WebSocket Endpoint
# =============================================================================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for live updates."""
    await manager.connect(websocket)

    try:
        # Send current status on connect
        await websocket.send_json({
            "type": "status",
            "data": eval_runner.get_status()
        })

        # Keep connection alive
        while True:
            try:
                # Wait for messages (ping/pong for keep-alive)
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30)

                # Handle client commands
                try:
                    msg = json.loads(data)
                    if msg.get("type") == "ping":
                        await websocket.send_json({"type": "pong"})
                    elif msg.get("type") == "get_status":
                        await websocket.send_json({
                            "type": "status",
                            "data": eval_runner.get_status()
                        })
                except json.JSONDecodeError:
                    pass

            except asyncio.TimeoutError:
                # Send ping to keep connection alive
                try:
                    await websocket.send_json({"type": "ping"})
                except Exception:
                    break

    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)


# =============================================================================
# Main Entry Point
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
