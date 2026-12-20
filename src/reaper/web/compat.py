"""Shared Flask-compatibility helpers for the FastAPI routers.

``jsonify`` existed as an identical copy-paste shim in app_async.py and every
router module.  Centralising it here keeps the call sites unchanged while
removing the duplication.
"""

from __future__ import annotations

from fastapi.responses import JSONResponse


def jsonify(*args, **kwargs):
    content = args[0] if args and isinstance(args[0], dict) else kwargs
    status_code = kwargs.pop("status_code", 200)
    return JSONResponse(content=content, status_code=status_code)
