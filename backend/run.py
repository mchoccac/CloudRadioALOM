#!/usr/bin/env python3
"""
Cloud Radio ALOM - Entry point for running the backend server.

Usage:
    python run.py                    # Run with default settings
    python run.py --reload           # Run with auto-reload (development)
    python run.py --host 0.0.0.0     # Bind to all interfaces
    python run.py --port 8001        # Custom port
"""

import sys
import os

# Ensure the backend directory is in the Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn
from app.config import settings


def main():
    """Run the FastAPI application with uvicorn."""
    import argparse

    parser = argparse.ArgumentParser(description="Cloud Radio ALOM Backend Server")
    parser.add_argument("--host", default=settings.host, help="Host to bind to")
    parser.add_argument("--port", type=int, default=settings.port, help="Port to bind to")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload (development)")
    parser.add_argument("--log-level", default="info", help="Log level")

    args = parser.parse_args()

    print(f"  ___ _               _                          ")
    print(f" / __| |___ __ _ ___ | | ___ _ __ ___ _ _  __ _  ")
    print(f"| (__| / -_) _` / _ \\| |/ _ \\ '_ \\/ _ \\ ' \\/ _` | ")
    print(f" \\___|_\\___\\__,_\\___/|_|\\___/ .__/\\___/_||_\\__,_| ")
    print(f"                            |_|                   ")
    print(f"  Radio Automation Server v0.1.0")
    print(f"  Listening on http://{args.host}:{args.port}")
    print(f"  API Docs at http://{args.host}:{args.port}/docs")
    print(f"  WebSocket at ws://{args.host}:{args.port}/ws/status")
    print()

    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level=args.log_level,
    )


if __name__ == "__main__":
    main()
