from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func

from reaper.collectors.providers.azure_collector import get_azure_collector
from reaper.engine.core.calculator import SpotEvictionPredictor
from reaper.engine.core.economics import RegionalArbitrage
from reaper.engine.models.resources import (
    ActionLog,
    AppSetting,
    BusinessMetric,
    CloudCommitment,
    CostHistory,
    ReapAction,
    Resource,
    SessionLocal,
)
from reaper.utils.error_handler import ErrorCategory, get_logger, handle_exception
from reaper.web.app_async import persist_settings_state, settings_state
from reaper.web.compat import jsonify
from reaper.web.deps import require_mutation_auth

logger = get_logger(__name__)

router = APIRouter(tags=["finops"])

def _run_collector(method_name: str):
    """Helper function to run AzureCollector methods synchronously."""
    c = get_azure_collector()
    method = getattr(c, method_name, None)
    if method and callable(method):
        return method()
    return []


def _is_remediation_enabled() -> bool:
    """Mirror AzureRemediator's dry-run gate: real changes require both
    ENABLE_REMEDIATION=true and DRY_RUN_MODE!=true."""
    return (
        os.getenv("ENABLE_REMEDIATION", "false").lower() == "true"
        and os.getenv("DRY_RUN_MODE", "true").lower() != "true"
    )


def _record_finops_action(
    action_type: str,
    resource_id: str | None,
    details: dict | str,
    *,
    reap_action: str | None = None,
    authorized_by: str = "finops-api",
    status: str = "SUCCESS",
) -> None:
    """Best-effort persistence of a FinOps action into action_logs and,
    when ``reap_action`` is given, reap_actions.

    ActionLog.resource_id / ReapAction.resource_id are FKs into
    legacy_resources which Go-scanned IDs never populate, so the real ID is
    embedded in the details payload and the FK column stays NULL.
    """

    def _write() -> None:
        db = SessionLocal()
        try:
            details_str = details if isinstance(details, str) else json.dumps(details)
            db.add(
                ActionLog(
                    resource_id=None,
                    action_type=action_type,
                    status=status,
                    details=json.dumps({"resource_id": resource_id, "details": details_str}),
                )
            )
            if reap_action:
                db.add(
                    ReapAction(
                        resource_id=None,
                        action=reap_action,
                        authorized_by=f"{authorized_by}:{resource_id or '-'}",
                    )
                )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    try:
        _write()
    except Exception as exc:
        logger.warning("finops audit persistence failed (%s): %s", action_type, exc)

@router.get("/api/finops/budget/data")
async def get_budget_data(request: Request):
    """Get comprehensive budget pacing data for the financial dashboard."""
    logger = get_logger("budget_api")
    try:
        budget_threshold = float(settings_state.get("budget_threshold", 1000.0) or 1000.0)

        # Get actual spend data from Azure Collector if available
        def _fetch_cost_data():
            c = get_azure_collector()
            return c.get_cost_vs_budget()

        try:
            cost_data = await asyncio.to_thread(_fetch_cost_data)
            cumulative_spend = cost_data.get("cumulative_spend", 0)
            budget_pace = cost_data.get("budget_pace", 0)
            daily_spend = cost_data.get("daily_spend", [])
        except Exception as e:
            logger.error("Failed to fetch cost data from Azure", context={"error": str(e)})
            error_response = handle_exception(
                e,
                ErrorCategory.CLOUD_PROVIDER,
                context={"endpoint": "/api/finops/budget/data"},
                user_message="Unable to fetch budget data from Azure. Please check your Azure credentials and connection.",
            )
            return JSONResponse(status_code=503, content=error_response)

        # Calculate burn rate and forecast
        burn_rate = cumulative_spend / 30  # Simplified calculation
        forecast = burn_rate * 30

        return jsonify(
            {
                "status": "success",
                "data": {
                    "budget_cap": budget_threshold,
                    "current_spend": cumulative_spend,
                    "burn_rate": burn_rate,
                    "forecast": forecast,
                    "utilization_percent": (cumulative_spend / budget_threshold * 100)
                    if budget_threshold > 0
                    else 0,
                    "daily_spend": daily_spend,
                    "budget_pace": budget_pace,
                },
            }
        )
    except Exception as e:
        error_response = handle_exception(
            e,
            ErrorCategory.INTERNAL,
            context={"endpoint": "/api/finops/budget/data"},
            user_message="Failed to retrieve budget data. Please try again.",
        )
        return JSONResponse(status_code=500, content=error_response)

@router.post("/api/finops/budget/threshold", dependencies=[Depends(require_mutation_auth)])
async def update_budget_threshold(request: Request):
    """Direct endpoint to update budget threshold."""
    try:
        data = (await request.json() if await request.body() else {}) or {}
        threshold = data.get("threshold")
        if not threshold:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "Threshold is required"}
            )

        settings_state["budget_threshold"] = float(threshold)
        persist_settings_state()
        return jsonify(
            {
                "status": "success",
                "message": f"Budget threshold updated to ${threshold}",
                "threshold": float(threshold),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/budget/chart")
async def get_budget_chart_data(request: Request):
    """Get chart data for budget pacing visualization."""
    try:

        def _fetch_chart_data():
            c = get_azure_collector()
            return c.get_cost_vs_budget_chart()

        try:
            chart_data = await asyncio.to_thread(_fetch_chart_data)
        except Exception as e:
            logger.error("Failed to fetch chart data from Azure", context={"error": str(e)})
            error_response = handle_exception(
                e,
                ErrorCategory.CLOUD_PROVIDER,
                context={"endpoint": "/api/finops/budget/chart"},
                user_message="Unable to fetch budget chart data from Azure. Please check your Azure credentials and connection.",
            )
            return JSONResponse(status_code=503, content=error_response)

        return {"status": "success", "chart": chart_data}
    except Exception as e:
        error_response = handle_exception(
            e,
            ErrorCategory.INTERNAL,
            context={"endpoint": "/api/finops/budget/chart"},
            user_message="Failed to retrieve budget chart data. Please try again.",
        )
        return JSONResponse(status_code=500, content=error_response)

@router.get("/api/finops/commitments/data")
async def get_commitments_data(request: Request):
    """Get active commitment portfolio and recommendations."""
    try:

        def _fetch_commitments():
            c = get_azure_collector()
            return c.get_active_commitments(), c.get_ri_coverage(), c.get_ri_recommendations()

        try:
            commitments, coverage, recommendations = await asyncio.to_thread(_fetch_commitments)
        except Exception as e:
            logger.error("Failed to fetch commitments data from Azure", context={"error": str(e)})
            error_response = handle_exception(
                e,
                ErrorCategory.CLOUD_PROVIDER,
                context={"endpoint": "/api/finops/commitments/data"},
                user_message="Unable to fetch commitments data from Azure. Please check your Azure credentials and connection.",
            )
            return JSONResponse(status_code=503, content=error_response)

        return jsonify(
            {
                "status": "success",
                "data": {
                    "active_commitments": commitments,
                    "coverage_analysis": coverage,
                    "recommendations": recommendations,
                },
            }
        )
    except Exception as e:
        error_response = handle_exception(
            e,
            ErrorCategory.INTERNAL,
            context={"endpoint": "/api/finops/commitments/data"},
            user_message="Failed to retrieve commitments data. Please try again.",
        )
        return JSONResponse(status_code=500, content=error_response)

@router.get("/api/finops/issues/data")
async def get_issues_data(request: Request):
    """Get cost governance issues requiring action."""
    try:

        def _fetch_issues():
            c = get_azure_collector()
            return c.get_cost_governance_issues()

        try:
            issues = await asyncio.to_thread(_fetch_issues)
        except Exception as e:
            logger.error("Failed to fetch issues data from Azure", context={"error": str(e)})
            error_response = handle_exception(
                e,
                ErrorCategory.CLOUD_PROVIDER,
                context={"endpoint": "/api/finops/issues/data"},
                user_message="Unable to fetch issues data from Azure. Please check your Azure credentials and connection.",
            )
            return JSONResponse(status_code=503, content=error_response)

        return jsonify(
            {
                "status": "success",
                "data": {
                    "issues": issues,
                    "total_count": len(issues),
                    "by_severity": {
                        "critical": sum(1 for i in issues if i["severity"] == "Critical"),
                        "warning": sum(1 for i in issues if i["severity"] == "Warning"),
                        "info": sum(1 for i in issues if i["severity"] == "Info"),
                    },
                },
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/issues/remediate", dependencies=[Depends(require_mutation_auth)])
async def remediate_issue(request: Request):
    """Execute remediation action on a cost governance issue."""
    try:
        data = (await request.json() if await request.body() else {}) or {}
        issue_id = data.get("issue_id")
        action = data.get("action")

        if not issue_id or not action:
            return JSONResponse(
                status_code=400,
                content={"status": "error", "message": "Issue ID and action are required"},
            )

        resource_id = data.get("resource_id")
        resource_type = data.get("resource_type", "")

        def _remediate():
            """Execute the remediation against the cloud provider when the
            payload identifies a concrete resource; otherwise record the
            remediation decision for audit."""
            result: dict = {"executed": False}
            if resource_id:
                c = get_azure_collector()
                result = c.execute_reap(resource_id, resource_type or "virtualmachine")
                result["executed"] = True
            _record_finops_action(
                "ISSUE_REMEDIATE",
                resource_id or issue_id,
                {"issue_id": issue_id, "action": action, "result": result},
                reap_action=action,
                authorized_by="issues-remediate",
                status="SUCCESS" if result.get("status") in ("success", "dry_run") else "FAILED",
            )
            return result

        result = await asyncio.to_thread(_remediate)

        return jsonify(
            {
                "status": "success",
                "message": f"Issue {issue_id} remediated with action: {action}",
                "issue_id": issue_id,
                "action": action,
                "resource_id": resource_id,
                "result": result,
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/commitments/simulate")
async def simulate_commitment_api(request: Request):
    """Enhanced commitment simulation with real calculations."""
    try:
        data = (await request.json() if await request.body() else {}) or {}
        provider = data.get("provider", "AWS")
        commitment_type = data.get("type", "Savings Plan")
        term = int(data.get("term", 1))  # years
        payment = data.get("payment", "no_upfront")
        hourly_spend = float(data.get("hourly_spend", 5.0))

        # Calculate estimated savings based on commitment type
        if commitment_type == "Savings Plan":
            base_discount = 0.30 if term == 1 else 0.54
        else:
            base_discount = 0.40 if term == 1 else 0.72

        upfront_bonus = 0.0
        if payment == "all_upfront":
            upfront_bonus = 0.05
        elif payment == "partial_upfront":
            upfront_bonus = 0.02

        total_discount = base_discount + upfront_bonus
        annual_savings = hourly_spend * 24 * 365 * total_discount
        roi_months = 12 / total_discount if total_discount > 0 else 0

        return jsonify(
            {
                "status": "success",
                "simulation": {
                    "provider": provider,
                    "type": commitment_type,
                    "term": term,
                    "payment": payment,
                    "hourly_commit": hourly_spend,
                    "discount_rate": f"{total_discount * 100:.1f}%",
                    "annual_savings": round(annual_savings, 2),
                    "roi_months": round(roi_months, 1),
                },
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/commitments/purchase", dependencies=[Depends(require_mutation_auth)])
async def purchase_commitment_api(request: Request):
    """Purchase a commitment based on simulation results."""
    try:
        data = (await request.json() if await request.body() else {}) or {}
        simulation = data.get("simulation")

        if not simulation:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "Simulation data required"}
            )

        provider = str(simulation.get("provider", "azure")).lower()
        commitment_type = str(
            simulation.get("type", simulation.get("commitment_type", "Savings Plan"))
        )
        term_years = int(simulation.get("term", 1) or 1)
        hourly_commit = float(simulation.get("hourly_commit", 0.0) or 0.0)
        commitment_id = f"commit-{int(time.time())}"

        def _persist_commitment():
            db = SessionLocal()
            try:
                db.add(
                    CloudCommitment(
                        id=commitment_id,
                        provider_type=provider,
                        commitment_type=commitment_type,
                        hourly_commitment=hourly_commit,
                        status="ACTIVE",
                        expiration_date=datetime.now(UTC) + timedelta(days=365 * term_years),
                    )
                )
                db.add(
                    ActionLog(
                        resource_id=None,
                        action_type="COMMITMENT_PURCHASE",
                        status="SUCCESS",
                        details=json.dumps(
                            {"resource_id": commitment_id, "details": {"simulation": simulation}}
                        ),
                    )
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        await asyncio.to_thread(_persist_commitment)

        return jsonify(
            {
                "status": "success",
                "message": "Commitment recorded (provider purchase requires cloud credentials)",
                "commitment_id": commitment_id,
                "estimated_savings": simulation.get("annual_savings", 0),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/policy/simulate")
async def simulate_policy_api(request: Request):
    """Simulate policy application with cost impact."""
    try:
        data = (await request.json() if await request.body() else {}) or {}
        aggressiveness = int(data.get("aggressiveness", 50))
        spot_adoption = int(data.get("spot_adoption", 30))

        # Calculate estimated savings based on parameters.
        # Base the model on actual current-month spend (live collector →
        # CostHistory fallback) rather than a hardcoded figure.
        async def _current_monthly_spend() -> float:
            def _fetch() -> float:
                try:
                    c = get_azure_collector()
                    spend = c.get_cost_vs_budget().get("cumulative_spend")
                    if spend:
                        return float(spend)
                except Exception:
                    pass
                try:
                    db = SessionLocal()
                    try:
                        return float(
                            db.query(func.sum(CostHistory.cost)).scalar() or 0.0
                        )
                    finally:
                        db.close()
                except Exception:
                    return 0.0

            return await asyncio.to_thread(_fetch)

        base_monthly_spend = await _current_monthly_spend()

        # Higher aggressiveness + higher spot adoption = more savings
        savings_multiplier = (aggressiveness / 100) * 0.6 + (spot_adoption / 100) * 0.4
        monthly_savings = base_monthly_spend * savings_multiplier * 0.35

        # Calculate carbon offset (rough estimate)
        carbon_offset_kg = monthly_savings * 0.224  # kg CO2 per $ cloud spend
        trees_equivalent = carbon_offset_kg / 20  # ~20kg CO2 offset per tree

        return jsonify(
            {
                "status": "success",
                "simulation": {
                    "policy_aggressiveness": aggressiveness,
                    "spot_adoption": spot_adoption,
                    "base_monthly_spend": round(base_monthly_spend, 2),
                    "monthly_savings": round(monthly_savings, 2),
                    "savings_percentage": round(savings_multiplier * 35, 1),
                    "carbon_offset_kg": round(carbon_offset_kg, 1),
                    "trees_equivalent": round(trees_equivalent, 1),
                },
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/policy/apply", dependencies=[Depends(require_mutation_auth)])
async def apply_policy_api(request: Request):
    """Apply a governance policy — persisted to app_settings so it survives
    restarts, and recorded in the action log."""
    try:
        data = (await request.json() if await request.body() else {}) or {}
        policy = data.get("policy")
        if not policy:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "policy payload is required"}
            )

        policy_id = f"policy-{int(time.time())}"

        def _persist_policy():
            db = SessionLocal()
            try:
                row = db.get(AppSetting, "governance_policy")
                if row is None:
                    row = AppSetting(key="governance_policy", value={})
                    db.add(row)
                policies = dict(row.value or {})
                policies[policy_id] = {**(policy if isinstance(policy, dict) else {"policy": policy}), "applied_at": datetime.now(UTC).isoformat()}
                row.value = policies
                db.add(
                    ActionLog(
                        resource_id=None,
                        action_type="POLICY_APPLY",
                        status="SUCCESS",
                        details=json.dumps({"resource_id": policy_id, "details": policy}),
                    )
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        await asyncio.to_thread(_persist_policy)

        return jsonify(
            {
                "status": "success",
                "message": "Governance policy applied and persisted",
                "policy_id": policy_id,
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/metrics/add", dependencies=[Depends(require_mutation_auth)])
async def add_business_metric(request: Request):
    try:
        data = (await request.json() if await request.body() else {}) or {}
        name = data.get("metric_name")
        value = data.get("value")
        unit = data.get("unit")

        if not name or value is None or not unit:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "All fields are required."}
            )

        def _save_metric():
            db = SessionLocal()
            try:
                metric = BusinessMetric(
                    metric_name=name.upper().replace(" ", "_"), value=float(value), unit=unit
                )
                db.add(metric)
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        await asyncio.to_thread(_save_metric)
        return JSONResponse(
            status_code=201,
            content={"status": "success", "message": f"Metric '{name}' recorded successfully."},
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/tags/health")
async def tag_health(request: Request):
    try:
        def _fetch_tag_health():
            session = SessionLocal()
            try:
                resources = session.query(Resource).all()
                unallocated = [r for r in resources if r.is_unallocated]
                total = len(resources)
                count = len(unallocated)
                rate = (total - count) / total * 100 if total > 0 else 100
                return {
                    "total": total,
                    "count": count,
                    "rate": rate,
                    "missing": [
                        {"resource": r.name, "type": r.type, "missing": "Owner, Project"}
                        for r in unallocated
                    ],
                }
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

        data = await asyncio.to_thread(_fetch_tag_health)
        return jsonify(
            {
                "status": "success",
                "total_resources": data["total"],
                "compliant_count": data["total"] - data["count"],
                "unallocated_count": data["count"],
                "compliance_rate": round(data["rate"], 1),
                "unallocated_spend": 0.0,
                "missing_tags_summary": data["missing"],
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/anomalies")
async def anomalies(request: Request):
    try:

        def _get_anomalies():
            c = get_azure_collector()
            return c.get_anomaly_data()

        data = await asyncio.to_thread(_get_anomalies)
        return jsonify(
            {
                "status": "success",
                "services": data,
                "spike_count": sum(1 for d in data if d["is_anomaly"]),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/anomalies/triage")
async def anomalies_triage(request: Request):
    try:
        data = (await request.json() if await request.body() else {}) or {}
        service = data.get("service", "Unknown")
        cost = float(data.get("cost", 0.0))
        deviation = data.get("deviation", "Unknown")

        if not service:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "Missing service name"}
            )

        from reaper.engine.copilot.engine import AnomalyTriager

        triager = AnomalyTriager()
        playbook = triager.generate_triage_playbook(service, cost, deviation)

        return {"status": "success", "playbook": playbook}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/unit-economics")
async def unit_economics(request: Request):
    try:
        def _fetch_unit_economics():
            session = SessionLocal()
            try:
                db_metrics = (
                    session.query(BusinessMetric).order_by(BusinessMetric.date.desc()).limit(10).all()
                )
                actual = (
                    session.query(func.sum(CostHistory.cost))
                    .filter(CostHistory.cost_type == "ACTUAL")
                    .scalar()
                    or 10000.0
                )
                amortized = (
                    session.query(func.sum(CostHistory.cost))
                    .filter(CostHistory.cost_type == "AMORTIZED")
                    .scalar()
                    or 7500.0
                )
                return db_metrics, float(actual), float(amortized)
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

        db_metrics, actual, amortized = await asyncio.to_thread(_fetch_unit_economics)

        metrics = []
        for m in db_metrics:
            divisor = 1000 if "1K" in m.unit else (1000000 if "1M" in m.unit else 1)
            unit_count = m.value / divisor
            metric_spend = actual * 0.25
            metrics.append(
                {
                    "metric": m.metric_name.replace("_", " ").title(),
                    "unit": m.unit,
                    "count": m.value,
                    "total_spend": round(metric_spend, 2),
                    # pyrefly: ignore [no-matching-overload]
                    "cost_per_unit": round(metric_spend / max(unit_count, 1), 4),
                    "trend": 8.5,
                }
            )

        return jsonify(
            {
                "status": "success",
                "metrics": metrics,
                "total_actual_spend": round(actual, 2),
                "total_amortized_spend": round(amortized, 2),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/ri-advisor")
async def ri_advisor(request: Request):
    try:

        def _get_candidates():
            c = get_azure_collector()
            return c.get_ri_sp_candidates()

        candidates = await asyncio.to_thread(_get_candidates)
        return jsonify(
            {
                "status": "success",
                "candidates": candidates,
                "total_annual_savings": round(sum(c["annual_savings"] for c in candidates), 2),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/cold-storage")
async def cold_storage(request: Request):
    try:

        def _get_buckets():
            c = get_azure_collector()
            return c.get_cold_storage_candidates()

        buckets = await asyncio.to_thread(_get_buckets)
        return jsonify(
            {
                "status": "success",
                "buckets": buckets,
                "total_monthly_savings": round(sum(b["monthly_savings"] for b in buckets), 2),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/modernization")
async def modernization(request: Request):
    try:

        def _get_suggestions():
            c = get_azure_collector()
            return c.get_modernization_candidates()

        suggestions = await asyncio.to_thread(_get_suggestions)
        return jsonify(
            {
                "status": "success",
                "suggestions": suggestions,
                "total_annual_savings": round(sum(s["annual_savings"] for s in suggestions), 2),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/policy-violations")
async def policy_violations(request: Request):
    try:

        def _get_violations():
            c = get_azure_collector()
            return c.get_policy_violations()

        violations = await asyncio.to_thread(_get_violations)
        return jsonify(
            {
                "status": "success",
                "violations": violations,
                "critical_count": sum(1 for v in violations if v["severity"] == "HIGH"),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/budget/status")
async def budget_status(request: Request):
    try:

        def _get_budget_status():
            c = get_azure_collector()
            return c.get_budget_status()

        budgets = await asyncio.to_thread(_get_budget_status)
        return {"status": "success", "budgets": budgets}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/budget/killswitch", dependencies=[Depends(require_mutation_auth)])
async def budget_killswitch(request: Request):
    """Budget kill-switch: when spend or forecast breaches the configured
    threshold, downsize the idle VM fleet (via AzureRemediator, which is
    dry-run gated) and persist an audit trail."""
    try:
        data = (await request.json() if await request.body() else {}) or {}
        sub_name = data.get("subscription", "Unknown")
        threshold = float(settings_state.get("budget_threshold", 1000.0) or 1000.0)

        def _run_killswitch():
            c = get_azure_collector()
            cost = c.get_cost_vs_budget()
            spend = float(cost.get("cumulative_spend") or 0.0)
            forecast = float(cost.get("forecast") or 0.0)
            breached = spend > threshold or forecast > threshold * 1.1

            idle = c.get_idle_vms(cpu_threshold=5.0) if breached else []

            from reaper.remediators.azure_remediator import AzureRemediator

            remediator = AzureRemediator()
            stopped: list[dict] = []
            monthly_savings = 0.0
            for vm in idle:
                result = remediator.downsize_vm(vm["id"])
                outcome = result.get("status", "error")
                if outcome in ("success", "dry_run"):
                    stopped.append(
                        {
                            "name": vm.get("name"),
                            "id": vm.get("id"),
                            "action": "downsize",
                            "result": outcome,
                            "message": result.get("message", ""),
                        }
                    )
                    monthly_savings += float(vm.get("cost") or 0.0)
                    _record_finops_action(
                        "KILLSWITCH_DOWNSIZE",
                        vm.get("id"),
                        {"vm": vm.get("name"), "result": result},
                        reap_action="DOWNSIZE",
                        authorized_by=f"killswitch:{sub_name}",
                        status="SUCCESS" if outcome == "success" else "DRY_RUN",
                    )
                else:
                    stopped.append(
                        {
                            "name": vm.get("name"),
                            "id": vm.get("id"),
                            "action": "downsize",
                            "result": "error",
                            "message": result.get("message", ""),
                        }
                    )

            return {
                "breached": breached,
                "spend": spend,
                "forecast": forecast,
                "threshold": threshold,
                "remediation_enabled": _is_remediation_enabled(),
                "vms": stopped,
                "monthly_savings": round(monthly_savings, 2),
            }

        outcome = await asyncio.to_thread(_run_killswitch)

        return jsonify(
            {
                "status": "success",
                "message": (
                    f"Kill-switch complete for {sub_name}: "
                    f"{'budget breached — ' if outcome['breached'] else ''}"
                    f"{len(outcome['vms'])} idle VM(s) processed"
                    + ("" if outcome["remediation_enabled"] else " (dry-run: no real changes applied)")
                ),
                "vms_stopped": outcome["vms"],
                "breached": outcome["breached"],
                "current_spend": outcome["spend"],
                "forecast": outcome["forecast"],
                "budget_threshold": outcome["threshold"],
                "estimated_savings": f"${outcome['monthly_savings'] / 30:.2f}/day",
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/burn-rate-forecast")
async def burn_rate_forecast(request: Request):
    try:

        def _get_forecast():
            c = get_azure_collector()
            return c.get_burn_rate_forecast()

        forecast = await asyncio.to_thread(_get_forecast)
        return {"status": "success", "forecast": forecast}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/virtual-tags")
async def virtual_tags(request: Request):
    try:

        def _get_virtual_tags():
            c = get_azure_collector()
            return c.get_virtual_tags()

        virtual_tags = await asyncio.to_thread(_get_virtual_tags)
        return {"status": "success", "virtual_tags": virtual_tags}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/greenops")
async def greenops(request: Request):
    try:
        return jsonify(
            {
                "status": "success",
                "recommendations": await asyncio.to_thread(
                    _run_collector, "get_greenops_recommendations"
                ),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.post("/api/finops/approve-reap", dependencies=[Depends(require_mutation_auth)])
async def approve_reap(request: Request):
    try:
        data = (await request.json() if await request.body() else {}) or {}
        res_id, res_type = data.get("resource_id"), data.get("resource_type")
        if not res_id:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "Missing resource_id"}
            )

        def _execute_reap():
            c = get_azure_collector()
            return c.execute_reap(res_id, res_type)

        return await asyncio.to_thread(_execute_reap)
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/arbitrage")
async def get_arbitrage(request: Request):
    try:
        sku = request.query_params.get("sku")
        region = request.query_params.get("region")
        price = float(request.query_params.get("price", 0.0))

        if not sku or not region or not price:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "Missing parameters"}
            )

        arb = RegionalArbitrage()
        result = arb.analyze_arbitrage(sku, region, price)
        return {"status": "success", "recommendation": result}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/utilization")
async def utilization(request: Request):
    try:

        def _get_utilization():
            c = get_azure_collector()
            return c.get_utilization_report()

        report = await asyncio.to_thread(_get_utilization)
        formatted_report = []
        for vm in report:
            waste = 1.0 - (vm["usage"] / 100.0) if vm["usage"] < 100 else 0
            formatted_report.append(
                {
                    "name": vm["name"],
                    "rg": vm["rg"],
                    "waste_coefficient": waste,
                    "monthly_cost": 150.0,
                    "is_protected": False,
                    "status": "CRITICAL" if waste > 0.9 else "NORMAL",
                }
            )
        return {"status": "success", "report": formatted_report}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})

@router.get("/api/finops/spot-prediction")
async def spot_prediction(request: Request):
    try:
        from reaper.engine.core.workload import SpotAdvisor

        instance_id = request.query_params.get("instance_id", "vm-spot-worker-01")
        region = request.query_params.get("region", "eastus")
        sku = request.query_params.get("sku", "Standard_D4s_v5")

        advisor_risk = SpotAdvisor().get_interruption_risk(sku, region)
        base_prob = float(str(advisor_risk.get("interruption_probability", "20%")).rstrip("%")) / 100.0

        def _float_param(name: str, default: float) -> float:
            raw = request.query_params.get(name)
            if raw is None or raw == "":
                return default
            return float(raw)

        telemetry = {
            "price_volatility": round(_float_param("price_volatility", min(base_prob * 1.2, 1.0)), 2),
            "demand_index": round(_float_param("demand_index", base_prob), 2),
            "region_capacity": round(_float_param("region_capacity", max(10.0, (1.0 - base_prob) * 100.0)), 2),
        }
        predictor = SpotEvictionPredictor()
        result = predictor.monitor_and_trigger(instance_id, region, telemetry)
        result["advisor"] = advisor_risk
        return {"status": "success", "prediction": result}
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})


def _load_k8s_clusters_from_snapshot() -> tuple[list[dict] | None, list[dict] | None]:
    """Build KubernetesOptimizer cluster inputs from DB snapshot if K8s/AKS clusters exist."""
    from reaper.engine.models.resources import CloudResource

    db = SessionLocal()
    try:
        rows = (
            db.query(CloudResource)
            .filter(
                (CloudResource.provider == "k8s")
                | (CloudResource.resource_type.ilike("%aks%"))
                | (CloudResource.resource_type.ilike("%kubernetes%"))
                | (CloudResource.resource_type.ilike("%managedclusters%"))
            )
            .all()
        )
    finally:
        db.close()

    if not rows:
        return None, None

    bp_clusters: list[dict] = []
    hib_clusters: list[dict] = []
    for row in rows:
        attrs = row.cost_attributes or {}
        name = str(attrs.get("name") or row.id.rsplit("/", 1)[-1])
        rg = str(attrs.get("resource_group") or attrs.get("rg") or row.region or "default")
        nodes = attrs.get("nodes")
        if isinstance(nodes, list) and nodes:
            bp_clusters.append({"cluster_name": name, "resource_group": rg, "nodes": nodes})
        else:
            node_count = max(1, int(attrs.get("node_count") or 1))
            cpu_val = float(attrs.get("cpu_utilization", attrs.get("usage", 30.0)))
            mem_val = float(attrs.get("memory_utilization", 40.0))
            bp_clusters.append(
                {
                    "cluster_name": name,
                    "resource_group": rg,
                    "nodes": [
                        {
                            "name": f"{name}-node-{idx + 1}",
                            "cpu_util": cpu_val,
                            "mem_util": mem_val,
                            "status": "Ready",
                        }
                        for idx in range(node_count)
                    ],
                }
            )
        tags = attrs.get("tags") or {}
        env_raw = str(tags.get("env") or tags.get("environment") or attrs.get("environment") or "Dev")
        env = "Prod" if "prod" in env_raw.lower() else ("Sandbox" if "sandbox" in env_raw.lower() else "Dev")
        monthly_cost = float(attrs.get("estimated_cost") or 0.0)
        hib_clusters.append(
            {
                "cluster_name": name,
                "env": env,
                "cost_per_hour": round(monthly_cost / 730.0, 4) if monthly_cost > 0 else 1.0,
                "status": str(attrs.get("status") or "Running"),
            }
        )
    return bp_clusters, hib_clusters


@router.get("/api/finops/k8s/bin-packing")
async def k8s_bin_packing(request: Request):
    try:
        from reaper.engine.core.workload import KubernetesOptimizer

        bp_clusters, _ = await asyncio.to_thread(_load_k8s_clusters_from_snapshot)
        optimizer = KubernetesOptimizer()
        return {
            "status": "success",
            "source": "snapshot" if bp_clusters else "default",
            "bin_packing": optimizer.get_bin_packing_assessment(clusters=bp_clusters),
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})


@router.get("/api/finops/k8s/hibernation")
async def k8s_hibernation(request: Request):
    try:
        from reaper.engine.core.workload import KubernetesOptimizer

        _, hib_clusters = await asyncio.to_thread(_load_k8s_clusters_from_snapshot)
        optimizer = KubernetesOptimizer()
        return {
            "status": "success",
            "source": "snapshot" if hib_clusters else "default",
            "hibernation": optimizer.get_hibernation_status(clusters=hib_clusters),
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})


@router.get("/api/finops/ai-tokens")
async def ai_token_tracking(request: Request):
    try:
        from reaper.engine.ai_backends.manager import get_backend_manager
        from reaper.engine.models.resources import ChatConversation

        def _fetch_ai_usage():
            db = SessionLocal()
            try:
                convs = db.query(ChatConversation).all()
                return len(convs), sum(len((c.query_text or "") + (c.response_text or "")) for c in convs)
            finally:
                db.close()

        conv_count, total_chars = await asyncio.to_thread(_fetch_ai_usage)
        backend_info = get_backend_manager().get_backend_info()
        est_tokens = total_chars // 4

        allocations: list[dict] = []
        if est_tokens > 0:
            est_cost = round((est_tokens / 1_000_000) * 1.5, 4)
            allocations.append(
                {
                    "provider": backend_info.get("backend_type", "gemini"),
                    "model": "configured-backend",
                    "department": "AI-Copilot-Sessions",
                    "conversations": conv_count,
                    "tokens_consumed": est_tokens,
                    "total_cost_usd": est_cost,
                }
            )

        total_ai_spend = sum(item["total_cost_usd"] for item in allocations)
        return jsonify(
            {
                "status": "success",
                "backend": backend_info,
                "conversations_recorded": conv_count,
                "allocations": allocations,
                "total_ai_spend_usd": round(total_ai_spend, 4),
            }
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(e)})



