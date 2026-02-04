#!/usr/bin/env python3
"""Run the web visualization server.

Usage:
    python -m web_ui
    python -m web_ui --port 8000 --host 0.0.0.0
"""

import argparse
import uvicorn

from .server import app


def main():
    parser = argparse.ArgumentParser(description="Eval Visualization Server")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind to")
    parser.add_argument("--port", type=int, default=8000, help="Port to bind to")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload")

    args = parser.parse_args()

    print(f"Starting Eval Visualization server at http://{args.host}:{args.port}")
    print("Open http://localhost:8000 in your browser")

    uvicorn.run(
        "web_ui.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload
    )


if __name__ == "__main__":
    main()
