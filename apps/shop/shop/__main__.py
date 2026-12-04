"""Entrypoint: python -m shop <frontend|cart|orders|payment|loadgen>."""

import asyncio
import os
import sys

import uvicorn

from .common import setup_logging


def main() -> None:
    service = sys.argv[1] if len(sys.argv) > 1 else os.getenv("SERVICE", "frontend")
    setup_logging(service)
    if service == "loadgen":
        from .loadgen import main as run

        asyncio.run(run())
        return
    module = __import__(f"shop.{service}", fromlist=["create_app"])
    uvicorn.run(module.create_app(), host="0.0.0.0", port=int(os.getenv("PORT", "8080")), access_log=False)


if __name__ == "__main__":
    main()
