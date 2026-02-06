#!/usr/bin/env python3
"""Run evaluation locally using Docker container and your own Anthropic API key.

This bypasses HUD's gateway and uses your ANTHROPIC_API_KEY directly.
"""

import asyncio
import json
import os
from pathlib import Path

from anthropic import Anthropic
from hud import Environment
import hud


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


async def run_evaluation(problem_id: str = "fix_backend_bugs", max_steps: int = 50):
    """Run evaluation using Docker container and Anthropic API."""

    api_key = load_api_key()
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set")
        return

    client = Anthropic(api_key=api_key)

    # Create environment that connects to Docker via stdio
    env = Environment("coding")
    env.connect_image("coding-template:latest")

    print(f"Starting evaluation for {problem_id}")
    print("=" * 60)

    async with env:
        # Create task
        task = hud.types.Task(
            env=env,
            setup_tool={"name": "setup_problem", "arguments": {"problem_id": problem_id}},
            evaluate_tool={"name": "grade_problem", "arguments": {"problem_id": problem_id}},
        )

        # Run with tracing
        async with hud.eval(task, trace=True) as ctx:
            print(f"Trace URL: https://hud.ai/trace/{ctx.trace_id}")
            print(f"Prompt length: {len(ctx.prompt)} chars")
            print()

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
                print(f"\n--- Step {step + 1}/{max_steps} ---")

                try:
                    response = client.messages.create(
                        model="claude-sonnet-4-20250514",
                        max_tokens=4096,
                        tools=anthropic_tools,
                        messages=messages
                    )
                except Exception as e:
                    print(f"API Error: {e}")
                    break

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
                    try:
                        result = await ctx.call_tool(tool_call.name, **tool_call.input)
                        result_text = result.content[0].text if hasattr(result, 'content') else str(result)
                        if len(result_text) > 300:
                            print(f"    Result: {result_text[:300]}...")
                        else:
                            print(f"    Result: {result_text}")
                    except Exception as e:
                        result_text = f"Error: {e}"
                        print(f"    Error: {e}")

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tool_call.id,
                        "content": result_text
                    })

                messages.append({"role": "user", "content": tool_results})

            # Run grading
            print(f"\n{'=' * 60}")
            print("Running grading...")
            try:
                grade_result = await ctx.call_tool("grade_problem", problem_id=problem_id)
                grade_text = grade_result.content[0].text if hasattr(grade_result, 'content') else str(grade_result)
                print(f"\n{'=' * 60}")
                print("GRADING RESULTS")
                print("=" * 60)
                print(grade_text)
            except Exception as e:
                print(f"Grading error: {e}")

            print(f"\n{'=' * 60}")
            print(f"Evaluation complete!")
            print(f"View trace at: https://hud.ai/trace/{ctx.trace_id}")


if __name__ == "__main__":
    import sys
    problem_id = sys.argv[1] if len(sys.argv) > 1 else "fix_backend_bugs"
    max_steps = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    asyncio.run(run_evaluation(problem_id, max_steps))
