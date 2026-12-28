"""IaC cost-estimation API — shift-left FinOps for PR pipelines.

Accepts a Terraform plan JSON, ARM/Bicep template, or CloudFormation
template (JSON or YAML) either as a JSON body (``{"plan": {...}}`` /
``{"template": {...}}``) or as a multipart file upload, and returns a
per-resource monthly cost delta breakdown.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import yaml
from fastapi import APIRouter, Request, UploadFile
from fastapi.responses import JSONResponse

from reaper.engine.core.iac_estimator import (
    IacCostEstimator,
    detect_format,
)
from reaper.utils.error_handler import get_logger

logger = get_logger(__name__)

iac_router = APIRouter(tags=["iac"])

_ESTIMATOR = IacCostEstimator()

_MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB — plan files can be large


def _doc_from_payload(data: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Extract the template document from a JSON request body."""
    for key in ("plan", "template", "document"):
        doc = data.get(key)
        if isinstance(doc, dict):
            fmt = detect_format(doc)
            if fmt:
                return doc, fmt
    # Some callers post the raw document at top level.
    fmt = detect_format(data)
    if fmt:
        return data, fmt
    raise ValueError(
        "Request body must contain a Terraform plan (resource_changes), "
        "ARM template (resources), or CloudFormation template (Resources) "
        "under 'plan', 'template', or at the top level."
    )


@iac_router.get("/api/iac/formats")
async def iac_formats():
    return {
        "status": "success",
        "formats": [
            {
                "name": "terraform-plan",
                "detect": "resource_changes",
                "produce": "terraform show -json tfplan.binaryplan > plan.json",
            },
            {
                "name": "arm-template",
                "detect": "resources",
                "produce": "az bicep build --file main.bicep --outfile main.json",
            },
            {
                "name": "cloudformation",
                "detect": "Resources",
                "produce": "template.json or template.yaml",
            },
        ],
    }


@iac_router.post("/api/iac/estimate")
async def estimate_iac_cost(request: Request):  # noqa: PLR0911 - input validation has many guard clauses
    """Estimate monthly cost deltas for an IaC plan/template.

    JSON body:  ``{"plan": {...}}`` (or ``template``/``document``, or the raw doc)
    Multipart:  ``file`` field with .json/.yaml/.yml content.
    """
    content_type = request.headers.get("content-type", "")

    try:
        if "multipart/form-data" in content_type:
            form = await request.form()
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                return JSONResponse(
                    status_code=400,
                    content={"status": "error", "message": "multipart request requires a 'file' field"},
                )
            raw = await upload.read()
            if len(raw) > _MAX_UPLOAD_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"status": "error", "message": "File exceeds 20 MB limit"},
                )
            try:
                doc = json.loads(raw)
            except json.JSONDecodeError:
                doc = yaml.safe_load(raw)
            fmt = detect_format(doc)
            if fmt is None:
                return JSONResponse(
                    status_code=400,
                    content={
                        "status": "error",
                        "message": "Unrecognized IaC format — expected Terraform plan, ARM template, or CloudFormation",
                    },
                )
            estimate = _ESTIMATOR.estimate_document(doc, fmt, source_file=upload.filename or "<upload>")
        else:
            body = await request.body()
            if not body:
                return JSONResponse(
                    status_code=400,
                    content={"status": "error", "message": "Request body is required"},
                )
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                return JSONResponse(
                    status_code=400,
                    content={"status": "error", "message": "Invalid JSON body"},
                )
            doc, fmt = _doc_from_payload(data)
            estimate = _ESTIMATOR.estimate_document(doc, fmt, source_file="<api>")

        result = await asyncio.to_thread(estimate.to_dict)
        return {"status": "success", **result}
    except ValueError as e:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(e)})
    except Exception as e:
        logger.error(f"IaC estimate failed: {e}")
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": f"Estimation failed: {e!s}"},
        )
