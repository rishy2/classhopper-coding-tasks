"""Local test script using Anthropic Claude with HUD tracing.

This uses hud.eval() with trace=True to send traces to HUD platform while
using YOUR Anthropic API key for inference (free tracing).
"""

import asyncio
import os
from pathlib import Path

import hud
from anthropic import Anthropic
from hud import Environment
from scenarios import register_scenarios


def load_api_key():
    """Load ANTHROPIC_API_KEY from environment or ~/.hud/.env"""
    key = os.getenv("ANTHROPIC_API_KEY")
    if key:
        return key

    # Try loading from HUD's config file
    hud_env_file = Path.home() / ".hud" / ".env"
    if hud_env_file.exists():
        with open(hud_env_file) as f:
            for line in f:
                line = line.strip()
                if line.startswith("ANTHROPIC_API_KEY="):
                    return line.split("=", 1)[1]
    return None


# Connect to running container
DEV_URL = os.getenv("HUD_DEV_URL", "http://localhost:8765/mcp")

env = Environment("coding")
env.connect_url(DEV_URL)
register_scenarios(env)

# Anthropic client - load key from env or ~/.hud/.env
api_key = load_api_key()
client = Anthropic(api_key=api_key) if api_key else None


async def test_tools_standalone():
    """Test environment tools directly (no scenario)."""
    print("=== Test 1: Standalone Tools ===")
    print(f"Connecting to: {DEV_URL}")

    async with env:
        tools = env.as_tools()
        visible_tools = [t for t in tools if not t.name.startswith("_")]
        print(f"Agent-visible tools: {[t.name for t in visible_tools]}")

        result = await env.call_tool("bash", command="echo 'Hello from HUD'")
        print(f"Bash result: {result}")


async def test_solve_task_with_tracing(problem_id: str = "fix_backend_bugs", max_steps: int = 50):
    """Test solve-task scenario with Anthropic Claude and HUD tracing."""
    print(f"\n=== Test: {problem_id} (with HUD tracing) ===")

    async with env:
        # Create task from scenario
        task = env("solve-task", problem_id=problem_id)

        # Use hud.eval with trace=True for free platform tracing
        async with hud.eval(task, trace=True) as ctx:
            print(f"Trace URL: https://hud.ai/trace/{ctx.trace_id}")
            print(f"Prompt length: {len(ctx.prompt)} chars")

            # Convert tools to Anthropic format
            anthropic_tools = []
            for tool in ctx.as_tools():
                if not tool.name.startswith('_'):
                    anthropic_tools.append({
                        "name": tool.name,
                        "description": tool.description or f"Tool: {tool.name}",
                        "input_schema": tool.inputSchema if hasattr(tool, 'inputSchema') else {"type": "object", "properties": {}}
                    })

            messages = [{"role": "user", "content": ctx.prompt}]

            print(f"Starting agent loop (max {max_steps} steps)...")
            for step in range(max_steps):
                print(f"\n--- Step {step + 1} ---")

                response = client.messages.create(
                    model="claude-sonnet-4-20250514",
                    max_tokens=4096,
                    tools=anthropic_tools,
                    messages=messages
                )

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

                # Execute tools through ctx (enables tracing)
                tool_results = []
                for tool_call in tool_calls:
                    print(f"  Tool: {tool_call.name}")
                    try:
                        result = await ctx.call_tool(tool_call.name, **tool_call.input)
                        result_text = result.content[0].text if hasattr(result, 'content') else str(result)
                        if len(result_text) > 500:
                            result_text_display = result_text[:500] + "... [truncated]"
                        else:
                            result_text_display = result_text
                        print(f"    Result: {result_text_display[:200]}...")
                    except Exception as e:
                        result_text = f"Error: {e}"
                        print(f"    Error: {e}")

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tool_call.id,
                        "content": result_text
                    })

                messages.append({"role": "user", "content": tool_results})

            # The scenario will auto-grade on exit
            print(f"\n=== Results ===")
            print(f"View full trace at: https://hud.ai/trace/{ctx.trace_id}")


async def main():
    print("=" * 60)
    print("Local Test with Anthropic Claude + HUD Tracing")
    print("=" * 60)
    print(f"Container URL: {DEV_URL}")
    print("Make sure dev server is running: hud dev -w tasks -w grading --port 8765")
    print()

    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set")
        print("Set it via: export ANTHROPIC_API_KEY=your_key")
        print("Or run: hud set ANTHROPIC_API_KEY=your_key")
        return

    await test_tools_standalone()
    await test_solve_task_with_tracing("fix_backend_bugs", max_steps=50)


if __name__ == "__main__":
    asyncio.run(main())
