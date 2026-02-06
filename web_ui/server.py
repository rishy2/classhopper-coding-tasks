#!/usr/bin/env python3
"""FastAPI server for real-time evaluation visualization.

Provides WebSocket for live updates and REST API for control and file operations.
Supports multiple LLM providers: Anthropic Claude, Groq (Llama), OpenAI.
"""

import asyncio
import fcntl
import json
import os
import select
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from anthropic import Anthropic
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel


# =============================================================================
# Configuration
# =============================================================================

# Available LLM providers and models
LLM_PROVIDERS = {
    "anthropic": {
        "name": "Anthropic",
        "models": [
            {"id": "claude-sonnet-4-20250514", "name": "Claude Sonnet 4"},
            {"id": "claude-3-5-sonnet-20241022", "name": "Claude 3.5 Sonnet"},
            {"id": "claude-3-5-haiku-20241022", "name": "Claude 3.5 Haiku"},
        ],
        "env_key": "ANTHROPIC_API_KEY",
    },
    "groq": {
        "name": "Groq (Free)",
        "models": [
            {"id": "llama-3.3-70b-versatile", "name": "Llama 3.3 70B (Recommended)"},
            {"id": "llama-3.1-8b-instant", "name": "Llama 3.1 8B (Fast)"},
            {"id": "qwen/qwen3-32b", "name": "Qwen 3 32B"},
            {"id": "openai/gpt-oss-120b", "name": "GPT-OSS 120B"},
        ],
        "env_key": "GROQ_API_KEY",
    },
    "openrouter": {
        "name": "OpenRouter (Free)",
        "models": [
            {"id": "nvidia/nemotron-3-nano-30b-a3b:free", "name": "Nemotron 30B (Best Free)"},
            {"id": "arcee-ai/trinity-mini:free", "name": "Trinity Mini 26B"},
            {"id": "upstage/solar-pro-3:free", "name": "Solar Pro 3"},
        ],
        "env_key": "OPENROUTER_API_KEY",
    },
}

def load_api_key(provider: str = "anthropic") -> str | None:
    """Load API key for the specified provider from environment or ~/.hud/.env"""
    provider_config = LLM_PROVIDERS.get(provider, LLM_PROVIDERS["anthropic"])
    env_key = provider_config["env_key"]

    # Check environment variable
    key = os.getenv(env_key)
    if key:
        return key

    # Check ~/.hud/.env file
    hud_env_file = Path.home() / ".hud" / ".env"
    if hud_env_file.exists():
        with open(hud_env_file) as f:
            for line in f:
                line = line.strip()
                if line.startswith(f"{env_key}="):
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
        msg_type = message.get("type", "unknown")
        print(f"[WebSocket] Broadcasting: {msg_type} to {len(self.active_connections)} clients")
        dead_connections = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception as e:
                print(f"[WebSocket] Failed to send to client: {e}")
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
        self._read_buffer = b""  # Buffer for accumulating partial reads
        # Set stdout to non-blocking mode
        fd = self.process.stdout.fileno()
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)

    def _read_line(self, timeout: float) -> bytes | None:
        """Read a complete line from stdout, handling partial reads."""
        start = time.time()
        while time.time() - start < timeout:
            # Check if we already have a complete line in buffer
            newline_pos = self._read_buffer.find(b'\n')
            if newline_pos != -1:
                line = self._read_buffer[:newline_pos]
                self._read_buffer = self._read_buffer[newline_pos + 1:]
                return line

            # Wait for more data
            remaining = timeout - (time.time() - start)
            if remaining <= 0:
                break

            if select.select([self.process.stdout], [], [], min(0.5, remaining))[0]:
                # Read available data using os.read for non-blocking
                try:
                    fd = self.process.stdout.fileno()
                    chunk = os.read(fd, 65536)  # Larger buffer for better performance
                    if chunk:
                        self._read_buffer += chunk
                    else:
                        # EOF
                        break
                except BlockingIOError:
                    # No data available yet
                    continue
                except OSError:
                    break
        return None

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
            remaining = timeout - (time.time() - start)
            raw_line = self._read_line(min(remaining, 5.0))
            if raw_line is None:
                continue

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
        """Drain stderr and print debug output."""
        while select.select([self.process.stderr], [], [], 0.1)[0]:
            try:
                line = self.process.stderr.readline()
                if line:
                    decoded = line.decode('utf-8', errors='replace').rstrip()
                    if decoded:
                        print(f"[Docker stderr] {decoded}")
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
# LLM Client Abstraction
# =============================================================================

class LLMClient:
    """Abstract LLM client that supports multiple providers."""

    def __init__(self, provider: str, model: str, api_key: str):
        self.provider = provider
        self.model = model
        self.api_key = api_key

        if provider == "anthropic":
            self.client = Anthropic(api_key=api_key)
        elif provider in ("groq", "openrouter"):
            self.client = None  # Use httpx for OpenAI-compatible APIs
        else:
            raise ValueError(f"Unknown provider: {provider}")

    def create_message(self, messages: list, tools: list, max_tokens: int = 4096) -> dict:
        """Create a message with the LLM. Returns normalized response."""
        if self.provider == "anthropic":
            return self._anthropic_call(messages, tools, max_tokens)
        elif self.provider == "groq":
            return self._groq_call(messages, tools, max_tokens)
        elif self.provider == "openrouter":
            return self._openrouter_call(messages, tools, max_tokens)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")

    def _anthropic_call(self, messages: list, tools: list, max_tokens: int) -> dict:
        """Call Anthropic API with retry on rate limits."""
        max_retries = 5

        for attempt in range(max_retries):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    tools=tools,
                    messages=messages
                )
                return {
                    "provider": "anthropic",
                    "raw": response,
                    "stop_reason": response.stop_reason,
                    "content": response.content,
                    "usage": {
                        "input_tokens": response.usage.input_tokens,
                        "output_tokens": response.usage.output_tokens
                    }
                }
            except Exception as e:
                error_str = str(e).lower()
                if "rate" in error_str or "429" in error_str or "overloaded" in error_str:
                    wait_time = min(30 * (attempt + 1), 120)  # 30s, 60s, 90s, 120s
                    print(f"[Anthropic] Rate limited, waiting {wait_time}s (attempt {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                raise

        raise Exception("Anthropic rate limit exceeded after max retries")

    def _parse_xml_tool_call(self, failed_generation: str) -> dict | None:
        """Parse XML-formatted tool calls that Llama models sometimes output.

        Handles format: <function=tool_name [{"key": "value"}]></function>
        """
        import re

        # Extract text before the function call (the reasoning)
        text_before = ""
        func_match = re.search(r'<function=', failed_generation)
        if func_match:
            text_before = failed_generation[:func_match.start()].strip()

        # Find all function calls - multiple formats Llama uses:
        # Format 1: <function=bash [{"command": "..."}]></function>
        # Format 2: <function=bash {"command": "..."}></function>
        # Format 3: <function=editor[]{"command": "..."}></function> (empty brackets + json)

        # Try format with [json_object]
        pattern = r'<function=(\w+)\s*(\[\{[\s\S]*?\}\])><\/function>'
        matches = re.findall(pattern, failed_generation)

        if not matches:
            # Try format with empty brackets then json: name[]{}
            pattern2 = r'<function=(\w+)\[\](\{[\s\S]*?\})<\/function>'
            matches = re.findall(pattern2, failed_generation)

        if not matches:
            # Try without any brackets: <function=bash {"command": "..."}></function>
            pattern3 = r'<function=(\w+)\s*(\{[\s\S]*?\})><\/function>'
            matches = re.findall(pattern3, failed_generation)

        if not matches:
            print(f"[Groq] Could not parse XML tool call from: {failed_generation[:200]}...")
            return None

        content = []

        # Add text content if present
        if text_before:
            content.append(type("TextBlock", (), {"type": "text", "text": text_before})())

        # Parse each tool call
        for tool_name, args_str in matches:
            try:
                args_str = args_str.strip()

                # If wrapped in [], parse the inner object
                if args_str.startswith('[') and args_str.endswith(']'):
                    # It's an array with one object, extract the object
                    parsed = json.loads(args_str)
                    args = parsed[0] if isinstance(parsed, list) and len(parsed) > 0 else parsed
                else:
                    args = json.loads(args_str)

                tool_id = f"call_{tool_name}_{int(time.time()*1000)}"

                content.append(type("ToolUse", (), {
                    "type": "tool_use",
                    "id": tool_id,
                    "name": tool_name,
                    "input": args
                })())
                print(f"[Groq] Parsed XML tool call: {tool_name}({list(args.keys()) if isinstance(args, dict) else args})")
            except json.JSONDecodeError as e:
                print(f"[Groq] Failed to parse tool args: {args_str[:200]}... Error: {e}")
                continue

        if not content:
            return None

        return {
            "provider": "groq",
            "raw": {"parsed_from_xml": True},
            "stop_reason": "tool_use",
            "content": content,
            "usage": {"input_tokens": 0, "output_tokens": 0}
        }

    def _groq_call(self, messages: list, tools: list, max_tokens: int) -> dict:
        """Call Groq API (OpenAI-compatible)."""
        # Convert Anthropic-style messages to OpenAI format
        oai_messages = self._convert_messages_to_openai(messages)
        oai_tools = self._convert_tools_to_openai(tools)

        # Add system message for Llama to use tools correctly
        system_msg = {
            "role": "system",
            "content": """You are a helpful coding assistant. You have access to these tools:

1. "bash" - Run shell commands. Parameters: {"command": "string"}
2. "editor" - View/edit files. Parameters: {"command": "view"|"str_replace"|"create", "path": "string", ...}

IMPORTANT:
- Use EXACTLY these tool names: "bash" and "editor"
- Do NOT use "str_replace_editor" - the tool is called "editor"
- Use the function calling API directly, not XML or markdown"""
        }
        oai_messages = [system_msg] + oai_messages

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": oai_messages,
            "max_tokens": max_tokens,
        }
        if oai_tools:
            payload["tools"] = oai_tools
            payload["tool_choice"] = "auto"

        # Retry with backoff for rate limits
        max_retries = 5
        for attempt in range(max_retries):
            with httpx.Client(timeout=120) as client:
                response = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers=headers,
                    json=payload
                )
                if response.status_code == 429:
                    # Rate limited - wait and retry
                    retry_after = int(response.headers.get("retry-after", 10))
                    wait_time = min(retry_after, 60)  # Cap at 60s
                    print(f"[Groq] Rate limited, waiting {wait_time}s (attempt {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                if response.status_code == 400:
                    # Check if this is a tool_use_failed error - parse XML tool calls
                    error_data = response.json()
                    error_info = error_data.get("error", {})
                    if error_info.get("code") == "tool_use_failed":
                        failed_gen = error_info.get("failed_generation", "")
                        print(f"[Groq] Tool use failed, attempting to parse XML: {failed_gen[:200]}...")
                        parsed = self._parse_xml_tool_call(failed_gen)
                        if parsed:
                            return parsed
                    print(f"[Groq] 400 Bad Request: {response.text}")
                response.raise_for_status()
                data = response.json()
                break
        else:
            raise Exception("Groq rate limit exceeded after max retries")

        # Convert response to Anthropic-like format
        choice = data["choices"][0]
        message = choice["message"]

        # Build content list (Anthropic-style)
        content = []
        if message.get("content"):
            content.append(type("TextBlock", (), {"type": "text", "text": message["content"]})())

        # Handle tool calls
        if message.get("tool_calls"):
            for tc in message["tool_calls"]:
                content.append(type("ToolUse", (), {
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": tc["function"]["name"],
                    "input": json.loads(tc["function"]["arguments"])
                })())

        # Determine stop reason
        finish_reason = choice.get("finish_reason", "stop")
        if finish_reason == "tool_calls":
            stop_reason = "tool_use"
        elif finish_reason == "stop":
            stop_reason = "end_turn"
        else:
            stop_reason = finish_reason

        return {
            "provider": "groq",
            "raw": data,
            "stop_reason": stop_reason,
            "content": content,
            "usage": {
                "input_tokens": data.get("usage", {}).get("prompt_tokens", 0),
                "output_tokens": data.get("usage", {}).get("completion_tokens", 0)
            }
        }

    def _openrouter_call(self, messages: list, tools: list, max_tokens: int) -> dict:
        """Call OpenRouter API (OpenAI-compatible, better tool support)."""
        oai_messages = self._convert_messages_to_openai(messages)
        oai_tools = self._convert_tools_to_openai(tools)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:8000",  # Required by OpenRouter
            "X-Title": "AI Agent Eval"
        }

        payload = {
            "model": self.model,
            "messages": oai_messages,
            "max_tokens": max_tokens,
        }
        if oai_tools:
            payload["tools"] = oai_tools
            payload["tool_choice"] = "auto"

        with httpx.Client(timeout=120) as client:
            response = client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=payload
            )
            if response.status_code == 429:
                retry_after = int(response.headers.get("retry-after", 30))
                print(f"[OpenRouter] Rate limited, waiting {retry_after}s")
                time.sleep(retry_after)
                response = client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers=headers,
                    json=payload
                )
            if response.status_code != 200:
                print(f"[OpenRouter] Error {response.status_code}: {response.text[:500]}")
            response.raise_for_status()
            data = response.json()

        # Convert response to Anthropic-like format
        choice = data["choices"][0]
        message = choice["message"]

        content = []
        if message.get("content"):
            content.append(type("TextBlock", (), {"type": "text", "text": message["content"]})())

        if message.get("tool_calls"):
            for tc in message["tool_calls"]:
                content.append(type("ToolUse", (), {
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": tc["function"]["name"],
                    "input": json.loads(tc["function"]["arguments"])
                })())

        finish_reason = choice.get("finish_reason", "stop")
        stop_reason = "tool_use" if finish_reason == "tool_calls" else ("end_turn" if finish_reason == "stop" else finish_reason)

        return {
            "provider": "openrouter",
            "raw": data,
            "stop_reason": stop_reason,
            "content": content,
            "usage": {
                "input_tokens": data.get("usage", {}).get("prompt_tokens", 0),
                "output_tokens": data.get("usage", {}).get("completion_tokens", 0)
            }
        }

    def _convert_messages_to_openai(self, messages: list) -> list:
        """Convert Anthropic-style messages to OpenAI format."""
        oai_messages = []

        for msg in messages:
            role = msg["role"]
            content = msg["content"]

            if role == "user":
                if isinstance(content, str):
                    oai_messages.append({"role": "user", "content": content})
                elif isinstance(content, list):
                    # Handle tool results
                    for item in content:
                        if isinstance(item, dict) and item.get("type") == "tool_result":
                            tool_msg = {
                                "role": "tool",
                                "tool_call_id": item["tool_use_id"],
                                "content": item.get("content", "")
                            }
                            # Groq requires the tool name
                            if "tool_name" in item:
                                tool_msg["name"] = item["tool_name"]
                            oai_messages.append(tool_msg)
                        elif isinstance(item, dict) and item.get("type") == "text":
                            oai_messages.append({"role": "user", "content": item["text"]})
                        else:
                            oai_messages.append({"role": "user", "content": str(item)})
            elif role == "assistant":
                if isinstance(content, str):
                    oai_messages.append({"role": "assistant", "content": content})
                elif isinstance(content, list):
                    # Handle assistant messages with tool calls
                    text_parts = []
                    tool_calls = []

                    for item in content:
                        if hasattr(item, "type"):
                            if item.type == "text":
                                text_parts.append(item.text)
                            elif item.type == "tool_use":
                                tool_calls.append({
                                    "id": item.id,
                                    "type": "function",
                                    "function": {
                                        "name": item.name,
                                        "arguments": json.dumps(item.input)
                                    }
                                })

                    msg_dict = {"role": "assistant"}
                    # OpenAI/Groq requires content field even with tool_calls
                    msg_dict["content"] = "\n".join(text_parts) if text_parts else None
                    if tool_calls:
                        msg_dict["tool_calls"] = tool_calls
                    oai_messages.append(msg_dict)

        return oai_messages

    def _convert_tools_to_openai(self, tools: list) -> list:
        """Convert Anthropic-style tools to OpenAI format."""
        oai_tools = []
        for tool in tools:
            oai_tools.append({
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get("input_schema", {"type": "object", "properties": {}})
                }
            })
        return oai_tools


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
        self.last_file_tree: dict = {}  # Keep last file tree after container stops

    async def emit(self, event_type: str, data: dict):
        """Emit event to all WebSocket clients."""
        await manager.broadcast({
            "type": event_type,
            "timestamp": datetime.now().isoformat(),
            "data": data
        })

    async def start(self, problem_id: str, max_steps: int = 50, provider: str = "anthropic", model: str = None):
        """Start evaluation in background."""
        if self.running:
            return {"error": "Evaluation already running"}

        print(f"[EvalRunner] Starting evaluation: problem_id={problem_id}, max_steps={max_steps}, provider={provider}, model={model}")

        self.running = True
        self.initialized = False
        self.problem_id = problem_id
        self.max_steps = max_steps
        self.step = 0
        self.original_files = {}
        self.last_file_tree = {}  # Clear cached tree for new run
        self.provider = provider
        self.model = model or LLM_PROVIDERS[provider]["models"][0]["id"]

        self.current_task = asyncio.create_task(self._run_evaluation())
        print(f"[EvalRunner] Background task created: {self.current_task}")
        return {"status": "started", "problem_id": problem_id, "provider": provider, "model": self.model}

    async def stop(self):
        """Stop running evaluation."""
        if not self.running:
            return {"error": "No evaluation running"}

        self.running = False
        if self.current_task:
            self.current_task.cancel()
        if self.process:
            try:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    print("[EvalRunner] Process didn't terminate, killing...")
                    self.process.kill()
                    self.process.wait(timeout=3)
            except Exception as e:
                print(f"[EvalRunner] Stop error: {e}")
            finally:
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

        print(f"[EvalRunner] Starting evaluation for {self.problem_id} with {self.provider}/{self.model}")

        api_key = load_api_key(self.provider)
        if not api_key:
            env_key = LLM_PROVIDERS[self.provider]["env_key"]
            print(f"[EvalRunner] ERROR: No API key found for {self.provider}")
            await self.emit("error", {"message": f"{env_key} not set. Set env var or create ~/.hud/.env"})
            self.running = False
            return

        print(f"[EvalRunner] API key found for {self.provider} (length: {len(api_key)})")
        llm_client = LLMClient(self.provider, self.model, api_key)

        await self.emit("eval_started", {
            "problem_id": self.problem_id,
            "max_steps": self.max_steps
        })

        # Start Docker container
        await self.emit("status", {"message": "Starting Docker container..."})
        print("[EvalRunner] Starting Docker container...")

        # Docker image name - select based on problem ID prefix, or override via DOCKER_IMAGE env var
        if os.environ.get("DOCKER_IMAGE"):
            docker_image = os.environ.get("DOCKER_IMAGE")
        elif self.problem_id.startswith("sh-"):
            docker_image = "schedulehero:latest"
        elif self.problem_id.startswith("be-bug-") or self.problem_id.startswith("fe-bug-"):
            # Individual ClassHopper bugs
            docker_image = "classhopper-individual-eval:latest"
        elif self.problem_id in ("fix_backend_bugs", "fix_frontend_bugs"):
            # All ClassHopper bugs combined
            docker_image = "classhopper-all-bugs:latest"
        else:
            docker_image = "classhopper-individual-eval:latest"
        docker_cmd = [
            "docker", "run", "--rm", "-i",
            "-e", f"PROBLEM_ID={self.problem_id}",
            docker_image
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

            # Start a background thread to continuously read stderr
            import threading
            self._stderr_stop = threading.Event()

            def read_stderr():
                while not self._stderr_stop.is_set():
                    if self.process and self.process.stderr:
                        try:
                            line = self.process.stderr.readline()
                            if line:
                                decoded = line.decode('utf-8', errors='replace').rstrip()
                                if decoded:
                                    print(f"[Docker stderr] {decoded}")
                            elif self.process.poll() is not None:
                                break
                        except Exception:
                            break
                    else:
                        break

            self._stderr_thread = threading.Thread(target=read_stderr, daemon=True)
            self._stderr_thread.start()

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

            # Skip upfront file caching - we'll cache lazily when files are edited

            # Build prompt
            prompt = self._build_prompt(setup_result)

            # Emit the system prompt so UI can display it
            print(f"[EvalRunner] Emitting system_prompt (prompt length: {len(prompt)} chars)")
            await self.emit("system_prompt", {
                "prompt": prompt,
                "setup_result": setup_result
            })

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
                    print(f"[LLM] Calling {llm_client.provider}/{llm_client.model}...")
                    response = await asyncio.to_thread(
                        llm_client.create_message,
                        messages=messages,
                        tools=anthropic_tools,
                        max_tokens=4096
                    )
                except Exception as e:
                    print(f"[LLM] ERROR: {e}")
                    import traceback
                    traceback.print_exc()
                    await self.emit("error", {"message": f"API Error: {e}", "step": self.step})
                    error_str = str(e).lower()
                    if "rate" in error_str or "429" in error_str or "overloaded" in error_str:
                        print(f"[LLM] Rate limited, waiting 60s...")
                        await asyncio.sleep(60)
                        continue
                    break

                # Parse and emit response (response is now normalized dict)
                content_blocks = self._parse_response_normalized(response)
                print(f"[LLM] Response: stop_reason={response['stop_reason']}, blocks={len(content_blocks)}, content_types={[b.get('type') for b in content_blocks]}")
                await self.emit("llm_response", {
                    "stop_reason": response["stop_reason"],
                    "content_blocks": content_blocks,
                    "usage": response["usage"]
                })

                # Check if done
                if response["stop_reason"] == "end_turn":
                    # If model stopped early with no content, prompt to continue
                    if len(response["content"]) == 0 and self.step < 5:
                        print(f"[LLM] Model stopped early with no content, prompting to continue...")
                        messages.append({"role": "assistant", "content": "I need to continue working on the bugs."})
                        messages.append({"role": "user", "content": "Please continue fixing the bugs. Remember to use the 'editor' tool (not 'str_replace_editor') to make changes. You have not completed the task yet."})
                        continue
                    break

                # Process tool calls
                tool_calls = [block for block in response["content"] if hasattr(block, "type") and block.type == "tool_use"]
                if not tool_calls:
                    # No tool calls but not end_turn - prompt to continue
                    if self.step < 5:
                        print(f"[LLM] No tool calls, prompting to continue...")
                        messages.append({"role": "user", "content": "Please continue. Use the 'bash' tool to read files and the 'editor' tool to make changes."})
                        continue
                    break

                messages.append({"role": "assistant", "content": response["content"]})

                # Execute tools
                tool_results = []
                for tool_call in tool_calls:
                    await self.emit("tool_call_started", {
                        "tool_name": tool_call.name,
                        "tool_input": tool_call.input
                    })

                    # Cache file content BEFORE modification for diff support
                    if tool_call.name == "editor":
                        await self._cache_file_before_edit(tool_call.input)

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

                    # Yield to allow file content requests to acquire lock
                    await asyncio.sleep(0.1)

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

                    tool_result = {
                        "type": "tool_result",
                        "tool_use_id": tool_call.id,
                        "content": result
                    }
                    # Groq/OpenRouter need tool_name, Anthropic doesn't allow it
                    if llm_client.provider in ("groq", "openrouter"):
                        tool_result["tool_name"] = tool_call.name
                    tool_results.append(tool_result)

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

            # Stop stderr reading thread
            if hasattr(self, '_stderr_stop'):
                self._stderr_stop.set()
            if hasattr(self, '_stderr_thread') and self._stderr_thread.is_alive():
                self._stderr_thread.join(timeout=1)

            if self.process:
                try:
                    self.process.terminate()
                    # Wait with timeout, then force kill
                    try:
                        self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        print("[EvalRunner] Process didn't terminate, killing...")
                        self.process.kill()
                        self.process.wait(timeout=3)
                except Exception as e:
                    print(f"[EvalRunner] Cleanup error: {e}")
                finally:
                    self.process = None
            self.running = False
            print("[EvalRunner] Done")

    def _build_prompt(self, setup_result: str) -> str:
        """Build the agent prompt."""
        return f"""You are a software engineer fixing bugs in a codebase.

CRITICAL RULES - FOLLOW EXACTLY:
- Do NOT create any test files
- Do NOT create any "tests" directories
- Do NOT run pytest or any testing commands
- ONLY fix the bug in the existing source code files
- Grading runs hidden tests automatically after you finish

IMPORTANT: Always briefly explain your reasoning before making tool calls.

## Available Tools (USE EXACT NAMES)

1. **bash** - Run shell commands
   - Example: {{"command": "ls -la /home/ubuntu/project"}}

2. **editor** - View and edit files (NOT "str_replace_editor", just "editor")
   - View file: {{"command": "view", "path": "/path/to/file"}}
   - Replace text: {{"command": "str_replace", "path": "/path/to/file", "old_str": "old text", "new_str": "new text"}}
   - Create file: {{"command": "create", "path": "/path/to/file", "file_text": "content"}}

## Instructions

1. Read the task description below carefully
2. Explore the codebase to find the bug described
3. Fix the bug using the editor tool
4. ONLY fix the bug described in the task - do not look for or fix other bugs

## Task Description:
{setup_result}"""

    def _parse_response(self, response) -> list[dict]:
        """Parse LLM response into content blocks (legacy Anthropic format)."""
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

    def _parse_response_normalized(self, response: dict) -> list[dict]:
        """Parse normalized LLM response into content blocks."""
        content_blocks = []
        for block in response.get("content", []):
            if hasattr(block, 'text'):
                content_blocks.append({"type": "text", "text": block.text})
            elif hasattr(block, 'type') and block.type == "tool_use":
                content_blocks.append({
                    "type": "tool_use",
                    "tool_name": block.name,
                    "tool_input": block.input,
                    "tool_id": block.id
                })
            elif hasattr(block, 'thinking'):
                content_blocks.append({"type": "thinking", "thinking": block.thinking})
        return content_blocks

    async def _cache_file_before_edit(self, tool_input: dict):
        """Cache file content before it's modified (lazy caching for diffs)."""
        path = tool_input.get("path", "")
        command = tool_input.get("command", "")

        # Only cache for commands that modify files, and only if not already cached
        if command in ["create", "str_replace", "insert"] and path and path not in self.original_files:
            try:
                async with self._mcp_lock:
                    content = await asyncio.to_thread(
                        self.mcp.call_tool, "bash", {"command": f"cat '{path}' 2>/dev/null"}, 10
                    )
                if content and not content.startswith("Error") and not content.startswith("cat:"):
                    self.original_files[path] = content
                    print(f"[EvalRunner] Cached original: {path}")
                elif command == "create":
                    # For new files, cache empty string
                    self.original_files[path] = ""
            except Exception as e:
                print(f"[EvalRunner] Failed to cache {path}: {e}")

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
            # Return cached tree if available
            if self.last_file_tree:
                return self.last_file_tree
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
            self.last_file_tree = tree  # Cache for after container stops
            return tree
        except Exception as e:
            if self.last_file_tree:
                return self.last_file_tree
            return {"error": str(e)}

    def _build_tree(self, file_paths: list[str]) -> dict:
        """Build tree structure from file paths, rooted at /home/ubuntu/project."""
        tree: dict[str, Any] = {"name": "project", "type": "directory", "path": "/home/ubuntu/project", "children": {}}
        prefix = "/home/ubuntu/project/"

        for full_path in file_paths:
            if not full_path:
                continue

            # Strip the project prefix to get relative path
            if full_path.startswith(prefix):
                rel_path = full_path[len(prefix):]
            else:
                # Skip files outside project directory
                continue

            parts = rel_path.split('/')
            current = tree["children"]
            current_path = "/home/ubuntu/project"

            for i, part in enumerate(parts):
                current_path = f"{current_path}/{part}"
                if i == len(parts) - 1:
                    # File
                    current[part] = {"name": part, "type": "file", "path": full_path}
                else:
                    # Directory
                    if part not in current:
                        current[part] = {"name": part, "type": "directory", "path": current_path, "children": {}}
                    current = current[part]["children"]

        return tree

    async def get_file_content(self, path: str) -> dict:
        """Get file content from container."""
        if not self.mcp or not self.initialized:
            # Return cached content if available
            if path in self.original_files:
                return {"content": self.original_files[path], "path": path, "cached": True}
            return {"error": "Container not ready - file not in cache"}

        # First, check cache - return immediately if available
        if path in self.original_files:
            # Try to get fresh content, but return cached if we can't
            if self._mcp_lock.locked():
                return {"content": self.original_files[path], "path": path, "cached": True}

        # If eval is running and file not cached, return error
        if self._mcp_lock.locked() and path not in self.original_files:
            return {"error": "Eval in progress - file not in cache. Try a cached file or wait."}

        try:
            # Try to acquire lock with short timeout
            try:
                async with asyncio.timeout(2):
                    async with self._mcp_lock:
                        print(f"[FileContent] Loading: {path}")
                        result = await asyncio.to_thread(
                            self.mcp.call_tool, "bash", {"command": f"cat '{path}' 2>/dev/null"}, 10
                        )
                        print(f"[FileContent] Got {len(result) if result else 0} chars")
                        # Cache the result for future use
                        if result and not result.startswith("Error"):
                            self.original_files[path] = result
            except asyncio.TimeoutError:
                # Return cached if available
                if path in self.original_files:
                    return {"content": self.original_files[path], "path": path, "cached": True}
                return {"error": "Timeout - try again when eval pauses"}

            # Ensure result is a string
            if result is None:
                return {"error": "Empty response from container"}
            if not isinstance(result, str):
                result = str(result)

            return {"content": result, "path": path}
        except Exception as e:
            import traceback
            print(f"[FileContent] Error: {e}")
            traceback.print_exc()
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
    provider: str = "anthropic"
    model: str | None = None  # If None, uses default model for provider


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
    return await eval_runner.start(
        request.problem_id,
        request.max_steps,
        request.provider,
        request.model
    )


@app.get("/api/providers")
async def list_providers():
    """List available LLM providers and their models."""
    providers = []
    for key, config in LLM_PROVIDERS.items():
        has_key = load_api_key(key) is not None
        providers.append({
            "id": key,
            "name": config["name"],
            "models": config["models"],
            "configured": has_key,
            "env_key": config["env_key"]
        })
    return {"providers": providers}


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
