"""Infrastructure-as-Code cost estimation for shift-left FinOps.

Parses real deployment plans/templates and produces monthly cost deltas:

- **Terraform plan JSON** — ``terraform show -json tfplan.plan`` output
  (``resource_changes`` with ``change.actions`` and ``before``/``after``).
- **ARM template JSON** — output of ``az bicep build`` or authored ARM/Bicep
  compiled templates (``resources`` array).
- **CloudFormation** — JSON or YAML templates (``Resources`` mapping).

Costs are estimated through :class:`CostCalculator`'s price book first, then a
built-in fallback table of typical on-demand monthly rates (flagged as
estimates).  Resource families with no reliable price signal are reported with
``priced=False`` rather than silently zeroed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from reaper.engine.core.calculator import CostCalculator

_HOURS_PER_MONTH = 730.0


# ---------------------------------------------------------------------------
# Result model
# ---------------------------------------------------------------------------


@dataclass
class IacChange:
    address: str
    provider: str  # azure | aws | gcp | unknown
    resource_type: str  # raw type string from the source format
    action: str  # CREATE | UPDATE | DELETE | REPLACE | NO-OP
    sku: str | None = None
    region: str | None = None
    monthly_cost_current: float = 0.0
    monthly_cost_new: float = 0.0
    priced: bool = True
    advisory: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def monthly_delta(self) -> float:
        return round(self.monthly_cost_new - self.monthly_cost_current, 2)


@dataclass
class IacEstimate:
    source_format: str
    source_file: str
    changes: list[IacChange]
    generated_at: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    @property
    def total_current(self) -> float:
        return round(sum(c.monthly_cost_current for c in self.changes), 2)

    @property
    def total_new(self) -> float:
        return round(sum(c.monthly_cost_new for c in self.changes), 2)

    @property
    def total_delta(self) -> float:
        return round(self.total_new - self.total_current, 2)

    @property
    def unpriced_count(self) -> int:
        return sum(1 for c in self.changes if not c.priced)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_format": self.source_format,
            "source_file": self.source_file,
            "generated_at": self.generated_at,
            "summary": {
                "resources": len(self.changes),
                "total_current_monthly": self.total_current,
                "total_projected_monthly": self.total_new,
                "total_delta_monthly": self.total_delta,
                "unpriced_resources": self.unpriced_count,
            },
            "changes": [
                {
                    "address": c.address,
                    "provider": c.provider,
                    "resource_type": c.resource_type,
                    "action": c.action,
                    "sku": c.sku,
                    "region": c.region,
                    "monthly_cost_current": c.monthly_cost_current,
                    "monthly_cost_new": c.monthly_cost_new,
                    "monthly_delta": c.monthly_delta,
                    "priced": c.priced,
                    "advisory": c.advisory,
                    "notes": c.notes,
                }
                for c in self.changes
            ],
        }

    def to_markdown(self) -> str:
        lines = [
            "### 🚀 CLOUD-REAPER IaC COST ESTIMATE",
            f"*Source: `{self.source_file}` ({self.source_format}) · generated {self.generated_at}*",
            "",
            "| Resource | Action | Current $/mo | Projected $/mo | Delta $/mo | Advisory |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for c in self.changes:
            delta = c.monthly_delta
            delta_str = f"+${delta:.2f}" if delta >= 0 else f"-${abs(delta):.2f}"
            sku = f" `{c.sku}`" if c.sku else ""
            note = " ⚠️ unpriced" if not c.priced else ""
            lines.append(
                f"| `{c.address}`{sku}{note} | **{c.action}** | "
                f"${c.monthly_cost_current:.2f} | ${c.monthly_cost_new:.2f} | "
                f"**{delta_str}** | {c.advisory} |"
            )
        total_delta = self.total_delta
        delta_total = f"+${total_delta:.2f}" if total_delta >= 0 else f"-${abs(total_delta):.2f}"
        lines += [
            f"| **TOTAL** | - | **${self.total_current:.2f}** | **${self.total_new:.2f}** | **{delta_total}** | {len(self.changes)} resource(s) changed |",
            "",
            "---",
            "*Estimates use the local price book where available, otherwise typical on-demand list prices. Verify against your cloud's pricing calculator before committing.*",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Format detection & parsing
# ---------------------------------------------------------------------------


def detect_format(doc: Any) -> str | None:
    """Identify terraform-plan / arm / cloudformation document shape."""
    if not isinstance(doc, dict):
        return None
    if isinstance(doc.get("resource_changes"), list):
        return "terraform"
    if isinstance(doc.get("resources"), list):
        return "arm"
    if isinstance(doc.get("Resources"), dict):
        return "cloudformation"
    return None


def load_template(path: str | Path) -> tuple[dict[str, Any], str]:
    """Load a plan/template file (JSON or YAML) and detect its format."""
    p = Path(path)
    text = p.read_text()
    doc: Any = None
    errors: list[Exception] = []
    for loader in (json.loads, yaml.safe_load):
        try:
            doc = loader(text)
            break
        except Exception as exc:
            errors.append(exc)
    if doc is None:
        raise ValueError(f"Could not parse {p} as JSON or YAML") from (
            errors[-1] if errors else None
        )
    fmt = detect_format(doc)
    if fmt is None:
        raise ValueError(
            f"Unrecognized IaC format in {p} — expected Terraform plan JSON "
            "(resource_changes), ARM template (resources), or CloudFormation (Resources)"
        )
    return doc, fmt


_TF_ACTION_MAP = {
    ("create",): "CREATE",
    ("delete",): "DELETE",
    ("update",): "UPDATE",
    ("no-op",): "NO-OP",
    ("read",): "NO-OP",
}


def _tf_action(actions: list[str]) -> str:
    key = tuple(sorted(actions))
    if key in (("create", "delete"), ("delete", "create")):
        return "REPLACE"
    return _TF_ACTION_MAP.get(key, "UPDATE")


def _iter_terraform(doc: dict[str, Any]):
    for rc in doc.get("resource_changes", []):
        if rc.get("mode", "managed") != "managed":
            continue  # skip data sources
        change = rc.get("change") or {}
        actions = change.get("actions") or []
        action = _tf_action(actions)
        if action == "NO-OP":
            continue
        before = change.get("before") or {}
        after = change.get("after") or {}
        yield {
            "address": rc.get("address", f'{rc.get("type", "?")}.{rc.get("name", "?")}'),
            "provider_name": rc.get("provider_name", ""),
            "type": rc.get("type", ""),
            "action": action,
            "before": before,
            "after": after,
            "region": after.get("region") or after.get("location") or before.get("region"),
        }


def _iter_arm(doc: dict[str, Any]):
    for res in doc.get("resources", []):
        rtype = res.get("type", "")
        # Skip nested deployment shells — their inner resources are inlined
        # under properties.template and are not directly billable addresses.
        if rtype == "Microsoft.Resources/deployments":
            continue
        props = res.get("properties") or {}
        sku = res.get("sku") or {}
        yield {
            "address": f'{rtype}/{res.get("name", "?")}',
            "provider_name": "",
            "type": rtype,
            "action": "CREATE",
            "before": {},
            "after": {**props, "_sku_name": sku.get("name"), "_location": res.get("location")},
            "region": res.get("location"),
        }


def _iter_cloudformation(doc: dict[str, Any]):
    for name, res in (doc.get("Resources") or {}).items():
        rtype = res.get("Type", "")
        props = res.get("Properties") or {}
        yield {
            "address": name,
            "provider_name": "",
            "type": rtype,
            "action": "CREATE",
            "before": {},
            "after": props,
            "region": props.get("Region") or props.get("AvailabilityZone"),
        }


_PARSERS = {
    "terraform": _iter_terraform,
    "arm": _iter_arm,
    "cloudformation": _iter_cloudformation,
}


# ---------------------------------------------------------------------------
# Provider / type normalization
# ---------------------------------------------------------------------------


def _detect_provider(provider_name: str, rtype: str) -> str:
    pn = (provider_name or "").lower()
    rt = (rtype or "").lower()
    if "hashicorp/aws" in pn or rt.startswith("aws_") or rt.startswith("aws::"):
        return "aws"
    if "hashicorp/azurerm" in pn or "azure" in pn or rt.startswith("azurerm_") or rt.startswith("microsoft."):
        return "azure"
    if "hashicorp/google" in pn or "gcp" in pn or rt.startswith("google_") or "googleapis.com" in rt:
        return "gcp"
    if rt.startswith("aws::"):
        return "aws"
    return "unknown"


def _norm_type(rtype: str) -> str:
    """Normalize a resource type to a lowercase alnum string for rule matching."""
    return re.sub(r"[^a-z0-9]", "", (rtype or "").lower())


# ---------------------------------------------------------------------------
# Pricing — price book first, fallback table second
# ---------------------------------------------------------------------------

# Ordered (substring, estimator) rules evaluated against _norm_type().
# Estimators receive (attrs: dict, sku: str|None) and return USD/month or None.


def _g(v, *keys, default=None):
    for k in keys:
        if isinstance(v, dict) and k in v and v[k] is not None:
            return v[k]
    return default


def _deep_find(obj: Any, wanted: str, _depth: int = 0) -> Any:
    """Recursively search nested dicts for a key (case-insensitive)."""
    if _depth > 6 or not isinstance(obj, dict):
        return None
    wanted_l = wanted.lower()
    for k, v in obj.items():
        if isinstance(k, str) and k.lower() == wanted_l and v is not None:
            return v
    for v in obj.values():
        if isinstance(v, dict):
            found = _deep_find(v, wanted, _depth + 1)
            if found is not None:
                return found
    return None


def _size_gb(attrs: dict) -> float:
    val = (
        _deep_find(attrs, "disk_size_gb")
        or _deep_find(attrs, "diskSizeGB")
        or _deep_find(attrs, "size")
        or _deep_find(attrs, "volume_size")
        or _deep_find(attrs, "size_gb")
    )
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def _aws_instance_monthly(attrs: dict) -> float:
    """Estimate EC2 cost from instance_type using family base rates x size mult."""
    itype = str(_g(attrs, "instance_type", "instanceType", default="") or "").lower()
    family_bases = {
        "t": 0.0104, "m": 0.096, "c": 0.085, "r": 0.15, "x": 0.55, "z": 0.30,
        "i": 0.38, "p": 0.55, "g": 0.75, "inf": 1.50, "trn": 0.13, "u": 0.28,
        "d": 0.70, "h": 0.55, "vt": 0.04,
    }
    size_mult = {
        "nano": 0.25, "micro": 0.4, "small": 0.7, "medium": 1.0, "large": 2.0,
        "xlarge": 4.0, "2xlarge": 8.0, "3xlarge": 12.0, "4xlarge": 16.0,
        "6xlarge": 24.0, "8xlarge": 32.0, "9xlarge": 36.0, "10xlarge": 40.0,
        "12xlarge": 48.0, "16xlarge": 64.0, "18xlarge": 72.0, "24xlarge": 96.0,
        "32xlarge": 128.0, "48xlarge": 192.0, "metal": 64.0,
    }
    m = re.match(r"([a-z]+)(\d*)\.([a-z0-9]+)", itype)
    if not m:
        return 45.0  # generic mid-size fallback
    fam = m.group(1)
    size = m.group(3)
    base = family_bases.get(fam, family_bases.get(fam.rstrip("0123456789"), 0.08))
    return round(base * _HOURS_PER_MONTH * size_mult.get(size, 1.0), 2)


def _aws_ebs_monthly(attrs: dict) -> float:
    vtype = str(_g(attrs, "volume_type", "volumeType", default="") or "gp3").lower()
    size = _size_gb(attrs) or 30.0
    rates = {"gp3": 0.08, "gp2": 0.10, "io1": 0.125, "io2": 0.125, "st1": 0.045, "sc1": 0.015, "standard": 0.05}
    rate = next((r for k, r in rates.items() if k in vtype), 0.08)
    return round(rate * size, 2)


def _azure_disk_monthly(attrs: dict) -> float:
    acct_type = str(
        _deep_find(attrs, "storageAccountType")
        or _deep_find(attrs, "storage_account_type")
        or _g(attrs, "_sku_name", "sku_name", "skuName")
        or ""
    ).lower()
    size = _size_gb(attrs) or 128.0
    if "premium" in acct_type or "ssd" in acct_type:
        rate = 0.15
    elif "standard" in acct_type and ("ssd" in acct_type or "_e" in acct_type):
        rate = 0.10
    else:
        rate = 0.05  # Standard HDD
    return round(rate * size, 2)


def _azure_vm_monthly(attrs: dict, sku: str | None) -> float | None:
    size = str(sku or _g(attrs, "size", "vm_size", default="") or "").lower()
    if not size:
        return None
    # Burstable B-series are much cheaper
    if size.startswith("standard_b"):
        return 30.0
    fam_map = {"d": 70.0, "e": 85.0, "f": 45.0, "b": 30.0}
    for prefix, cost in fam_map.items():
        if f"standard_{prefix}" in size.replace("-", "_") or f"_{prefix}" in size:
            return cost
    return 70.0


def _azure_app_service_monthly(attrs: dict) -> float:
    sku_name = str(_g(attrs, "_sku_name", "sku_name", "skuName", "name", default="") or "").lower()
    tier_costs = {"free": 0.0, "shared": 0.0, "basic": 13.0, "standard": 73.0, "premium": 146.0, "isolated": 200.0}
    for tier, cost in tier_costs.items():
        if tier in sku_name:
            return cost
    # P-series premium v3 plans
    if re.search(r"p[0-9]v?3", sku_name):
        return 146.0
    if re.search(r"s[0-9]", sku_name):
        return 73.0
    return 73.0


def _gcp_machine_monthly(attrs: dict) -> float:
    mt = str(_g(attrs, "machine_type", "machineType", default="") or "")
    mt = mt.rsplit("/", 1)[-1].lower()
    table = {
        "e2-micro": 7.0, "e2-small": 14.0, "e2-medium": 25.0,
        "e2-standard-2": 49.0, "e2-standard-4": 98.0,
        "n1-standard-1": 24.0, "n1-standard-2": 49.0, "n1-standard-4": 98.0,
        "n2-standard-2": 49.0, "n2-standard-4": 98.0,
        "n2d-standard-2": 45.0, "n2d-standard-4": 90.0,
        "c2-standard-4": 125.0, "c2d-standard-4": 115.0,
        "e2-highcpu-2": 25.0, "e2-highcpu-4": 50.0,
        "e2-highmem-2": 33.0, "e2-highmem-4": 66.0,
    }
    if mt in table:
        return table[mt]
    m = re.match(r"([a-z0-9]+)-(standard|highcpu|highmem)-(\d+)", mt)
    if m:
        fam, kind, cores = m.group(1), m.group(2), int(m.group(3))
        base = {"e2": 0.034, "n1": 0.047, "n2": 0.048, "n2d": 0.045, "c2": 0.06, "c2d": 0.055}.get(fam, 0.05)
        mult = {"standard": 4, "highcpu": 2, "highmem": 8}.get(kind, 4)
        return round(base * cores * mult * _HOURS_PER_MONTH / 4, 2)
    return 30.0


def _gcp_sql_monthly(attrs: dict) -> float:
    tier = str(_g(attrs, "tier", "settings_tier", default="") or "").lower()
    table = {
        "db-f1-micro": 7.0, "db-g1-small": 26.0, "db-n1-standard-1": 50.0,
        "db-n1-standard-2": 100.0, "db-custom-1-3840": 30.0,
    }
    if tier in table:
        return table[tier]
    if "custom" in tier:
        return 50.0
    return 50.0


# (provider, normalized-type substring, estimator)
# Rule needles match against _norm_type() output (lowercase, non-alnum stripped),
# so "azurerm_managed_disk" becomes "azurermmanageddisk" — needles must use the
# normalized spelling.  Order matters: more specific needles first.
_AZURE_RULES: list[tuple[str, Any]] = [
    ("datadiskattachment", lambda a, s: 0.0),
    ("virtualmachineextension", lambda a, s: 0.0),
    ("virtualmachine", lambda a, s: _pricebook_or(a, s, "azure", "compute", _azure_vm_monthly(a, s))),
    ("manageddisk", lambda a, s: _azure_disk_monthly(a)),
    ("computedisks", lambda a, s: _azure_disk_monthly(a)),
    ("publicipprefix", lambda a, s: 0.0),
    ("publicip", lambda a, s: 3.65),
    ("natgateway", lambda a, s: 33.0),
    ("applicationgateway", lambda a, s: 200.0),
    ("loadbalancer", lambda a, s: 20.0),
    ("serverfarm", lambda a, s: _azure_app_service_monthly(a)),
    ("appserviceplan", lambda a, s: _azure_app_service_monthly(a)),
    ("functionapp", lambda a, s: 5.0),
    ("sqldatabase", lambda a, s: _pricebook_or(a, s, "azure", "paas", 15.0)),
    ("sqlserver", lambda a, s: _pricebook_or(a, s, "azure", "paas", 30.0)),
    ("storageaccount", lambda a, s: 2.0),
    ("snapshot", lambda a, s: round(0.05 * (_size_gb(a) or 128.0), 2)),
    ("image", lambda a, s: 5.0),
    ("keyvault", lambda a, s: 1.0),
    ("containerregistry", lambda a, s: 5.0),
    ("servicebusnamespace", lambda a, s: 10.0),
    ("eventhubnamespace", lambda a, s: 11.0),
    ("rediscache", lambda a, s: 16.0),
    ("loganalyticsworkspace", lambda a, s: 25.0),
    ("applicationinsights", lambda a, s: 5.0),
    ("cdnprofile", lambda a, s: 50.0),
    ("frontdoor", lambda a, s: 50.0),
    ("virtualnetworkgatewayconnection", lambda a, s: 0.0),
    ("vpngateway", lambda a, s: 140.0),
    ("virtualnetworkgateway", lambda a, s: 140.0),
    ("privateendpoint", lambda a, s: 7.3),
    ("kubernetescluster", lambda a, s: 0.0),
    ("cognitive", lambda a, s: 10.0),
    ("datafactory", lambda a, s: 25.0),
    ("logicapp", lambda a, s: 0.0),
    ("apimanagement", lambda a, s: 50.0),
    ("cosmosdb", lambda a, s: 25.0),
    ("automationaccount", lambda a, s: 5.0),
    ("recoveryservicesvault", lambda a, s: 2.0),
    ("backupvault", lambda a, s: 2.0),
    ("networkwatcher", lambda a, s: 0.0),
    ("virtualnetwork", lambda a, s: 0.0),
    ("networksecuritygroup", lambda a, s: 0.0),
    ("routetable", lambda a, s: 0.0),
    ("subnet", lambda a, s: 0.0),
]

# NOTE: specific rules must precede the generic "instance" rule — CFN types
# like AWS::RDS::DBInstance normalize to "awsrdsdbinstance" which also
# contains "instance".
_AWS_RULES: list[tuple[str, Any]] = [
    ("dbinstance", lambda a, s: 50.0),
    ("rds", lambda a, s: 50.0),
    ("elasticache", lambda a, s: 15.0),
    ("cachecluster", lambda a, s: 15.0),
    ("instance", lambda a, s: _pricebook_or(a, s, "aws", "ec2", _aws_instance_monthly(a))),
    ("ebsvolume", lambda a, s: _pricebook_or(a, s, "aws", "ebs", _aws_ebs_monthly(a))),
    ("volume", lambda a, s: _aws_ebs_monthly(a)),
    ("ebssnapshot", lambda a, s: round(0.05 * (_size_gb(a) or 8.0), 2)),
    ("s3bucket", lambda a, s: 1.0),
    ("s3", lambda a, s: 1.0),
    ("loadbalancer", lambda a, s: 20.0),
    ("natgateway", lambda a, s: 35.0),
    ("lambdafunction", lambda a, s: 1.0),
    ("lambda", lambda a, s: 1.0),
    ("ekscluster", lambda a, s: 73.0),
    ("ecscluster", lambda a, s: 5.0),
    ("ec2capacityreservation", lambda a, s: 0.0),
    ("vpcendpoint", lambda a, s: 7.0),
    ("cloudfrontdistribution", lambda a, s: 10.0),
    ("cloudfront", lambda a, s: 10.0),
    ("route53zone", lambda a, s: 0.5),
    ("route53", lambda a, s: 0.5),
    ("dynamodbtable", lambda a, s: 1.0),
    ("sqsqueue", lambda a, s: 1.0),
    ("snstopic", lambda a, s: 1.0),
    ("secretsmanagersecret", lambda a, s: 0.4),
    ("ecrrepository", lambda a, s: 1.0),
    ("elasticbeanstalk", lambda a, s: 30.0),
    ("redshift", lambda a, s: 100.0),
    ("emrcluster", lambda a, s: 100.0),
    ("mskcluster", lambda a, s: 100.0),
    ("opensearchdomain", lambda a, s: 50.0),
    ("elasticsearchdomain", lambda a, s: 50.0),
    ("vpc", lambda a, s: 0.0),
    ("subnet", lambda a, s: 0.0),
    ("securitygroup", lambda a, s: 0.0),
    ("routetable", lambda a, s: 0.0),
    ("internetgateway", lambda a, s: 0.0),
    ("eip", lambda a, s: 3.65),
    ("elasticip", lambda a, s: 3.65),
]

# Free GCP compute resources must precede "computeinstance" — e.g.
# google_compute_instance_group_manager normalizes to a string that also
# contains "computeinstance".
_GCP_RULES: list[tuple[str, Any]] = [
    ("computeinstancegroupmanager", lambda a, s: 0.0),
    ("computeinstancetemplate", lambda a, s: 0.0),
    ("computenetwork", lambda a, s: 0.0),
    ("computesubnetwork", lambda a, s: 0.0),
    ("computefirewall", lambda a, s: 0.0),
    ("computehealthcheck", lambda a, s: 0.0),
    ("computeurlmap", lambda a, s: 18.0),
    ("computeinstance", lambda a, s: _pricebook_or(a, s, "gcp", "compute", _gcp_machine_monthly(a))),
    ("computesnapshot", lambda a, s: round(0.026 * (_size_gb(a) or 100.0), 2)),
    ("computedisk", lambda a, s: round(0.04 * (_size_gb(a) or 100.0), 2)),
    ("containercluster", lambda a, s: 73.0),
    ("gke", lambda a, s: 73.0),
    ("sqldatabaseinstance", lambda a, s: _gcp_sql_monthly(a)),
    ("sqlinstance", lambda a, s: _gcp_sql_monthly(a)),
    ("storagebucket", lambda a, s: 1.0),
    ("storage", lambda a, s: 1.0),
    ("computeaddress", lambda a, s: 3.65),
    ("computeforwardingrule", lambda a, s: 18.0),
    ("redisinstance", lambda a, s: 30.0),
    ("memorystore", lambda a, s: 30.0),
    ("cloudfunctionsfunction", lambda a, s: 1.0),
    ("function", lambda a, s: 1.0),
    ("pubsubtopic", lambda a, s: 1.0),
    ("pubsubsubscription", lambda a, s: 1.0),
    ("filestoreinstance", lambda a, s: 15.0),
    ("composerenvironment", lambda a, s: 50.0),
    ("bigquerydataset", lambda a, s: 0.0),
    ("bigquery", lambda a, s: 0.0),
    ("artifactregistryrepository", lambda a, s: 1.0),
]

_RULES = {"azure": _AZURE_RULES, "aws": _AWS_RULES, "gcp": _GCP_RULES}

# Resource families that never incur direct cost — surface as $0 with a note.
_FREE_NOTE = "No direct charge (free tier / control-plane only)"

_ADVISORIES = {
    "azure": {
        "virtualmachine": "Rightsize SKU or move dev workloads to B-series burstable",
        "managedisk": "Delete unattached disks or downgrade Premium→Standard SSD",
        "publicip": "Release unused public IPs (~$3.65/mo each)",
        "natgateway": "NAT gateways bill hourly + data processing — review necessity",
        "loadbalancer": "Idle LBs still bill ~$20/mo — consolidate or delete",
        "applicationgateway": "App Gateway is expensive — ensure WAF/throughput justify cost",
        "appserviceplan": "Isolated/Premium plans are costly — right-size tier & capacity",
        "sqldatabase": "Consider serverless or lower DTU tier if utilization is low",
        "storageaccount": "Enable lifecycle management to cool/archive old blobs",
        "kubernetescluster": "AKS control plane is free — node costs billed separately",
        "vpngateway": "VPN gateways bill ~$140/mo — evaluate ExpressRoute/VNet peering",
    },
    "aws": {
        "instance": "Use Spot for fault-tolerant workloads or RI/SP for steady-state",
        "ebsvolume": "Delete unattached volumes; gp3 is cheaper than gp2 for most workloads",
        "dbinstance": "Reserved Instances or Aurora Serverless may reduce DB spend",
        "s3bucket": "Enable lifecycle policies; monitor storage class distribution",
        "loadbalancer": "Idle ALB/NLB still bills ~$20/mo",
        "natgateway": "NAT Gateway data processing charges add up — review flows",
        "ekscluster": "EKS control plane is $0.10/hr — ensure cluster utilization justifies it",
        "eip": "Unattached Elastic IPs bill $0.005/hr",
    },
    "gcp": {
        "computeinstance": "Consider Spot VMs or committed-use discounts for steady workloads",
        "containercluster": "GKE cluster fee is $0.10/hr — node pools billed separately",
        "sqldatabaseinstance": "Cloud SQL rightsizing or smaller tier may cut cost",
        "storagebucket": "Set lifecycle rules to Nearline/Coldline/Archive",
        "computeaddress": "Unused static IPs bill ~$3.65/mo",
        "computeforwardingrule": "Forwarding rules + data processing add up",
    },
}


_CALC: dict[str, CostCalculator | None] = {"instance": None}


def _calculator() -> CostCalculator:
    if _CALC["instance"] is None:
        _CALC["instance"] = CostCalculator()
    return _CALC["instance"]


def _estimate_cost(provider: str, ntype: str, attrs: dict, sku: str | None) -> tuple[float, bool, str]:
    """Return (monthly_usd, priced, note) for a normalized resource."""
    rules = _RULES.get(provider, [])
    for needle, est in rules:
        if needle in ntype:
            try:
                value = est(attrs, sku)
            except Exception:
                value = None
            if value is None:
                return 0.0, False, "no reliable price estimate"
            cost = round(float(value), 2)
            if cost == 0.0:
                return 0.0, True, _FREE_NOTE
            return cost, True, ""
    return 0.0, False, "resource type not in pricing rules"


def _advisory_for(provider: str, ntype: str) -> str:
    for needle, text in _ADVISORIES.get(provider, {}).items():
        if needle in ntype:
            return text
    return "Review SKU/region for savings opportunities"


# ---------------------------------------------------------------------------
# SKU / attribute extraction per provider
# ---------------------------------------------------------------------------


def _extract_sku(provider: str, _ntype: str, attrs: dict) -> str | None:
    if provider == "azure":
        keys = ["size", "vm_size", "vmSize", "storage_account_type", "sku_name", "skuName", "_sku_name", "sku", "tier"]
    elif provider == "aws":
        keys = ["instance_type", "instanceType", "dbinstanceclass", "volume_type", "volumeType", "instance_class", "instanceClass", "engine", "sku"]
    elif provider == "gcp":
        keys = ["machine_type", "machineType", "tier", "settings_tier", "_sku_name"]
    else:
        keys = ["sku", "size", "instance_type", "machine_type"]

    for key in keys:
        val = _g(attrs, key)
        if val is None:
            val = _deep_find(attrs, key)
        if val:
            s = str(val)
            # GCP machine_type may be a partial URL; ARM vmSize is nested
            return s.rsplit("/", 1)[-1]
    return None


def _pricebook_lookup(provider: str, category: str, sku: str | None) -> float:
    """Direct price-book probe used by estimators (bypasses fallback chain)."""
    if not sku:
        return 0.0
    try:
        return _calculator().calculate_monthly_cost(provider, category, str(sku).lower())
    except Exception:
        return 0.0


def _pricebook_or(attrs, sku, provider, category, fallback):
    """Try the price book via CostCalculator, else evaluate the fallback."""
    if sku:
        monthly = _pricebook_lookup(provider, category, sku)
        if monthly and monthly > 0:
            return monthly
    if callable(fallback):
        return fallback(attrs, sku)
    return fallback


# ---------------------------------------------------------------------------
# Estimator
# ---------------------------------------------------------------------------


class IacCostEstimator:
    """Estimate monthly cost deltas from IaC plan/template documents."""

    def __init__(self, calculator: CostCalculator | None = None):
        _CALC["instance"] = calculator or CostCalculator()

    def estimate_file(self, path: str | Path) -> IacEstimate:
        doc, fmt = load_template(path)
        return self.estimate_document(doc, fmt, source_file=str(path))

    def estimate_document(
        self, doc: dict[str, Any], fmt: str | None = None, source_file: str = "<memory>"
    ) -> IacEstimate:
        fmt = fmt or detect_format(doc)
        if fmt is None or fmt not in _PARSERS:
            raise ValueError(f"Unsupported or unrecognized IaC format: {fmt}")

        changes: list[IacChange] = []
        for item in _PARSERS[fmt](doc):
            change = self._estimate_item(item)
            if change is not None:
                changes.append(change)

        return IacEstimate(source_format=fmt, source_file=source_file, changes=changes)

    def _estimate_item(self, item: dict[str, Any]) -> IacChange | None:
        provider = _detect_provider(item.get("provider_name", ""), item.get("type", ""))
        ntype = _norm_type(item.get("type", ""))
        action = item.get("action", "CREATE")
        after = item.get("after") or {}
        before = item.get("before") or {}
        sku = _extract_sku(provider, ntype, after) or _extract_sku(provider, ntype, before)

        # Skip obviously non-billable resource types early
        if provider == "unknown":
            return IacChange(
                address=item["address"],
                provider="unknown",
                resource_type=item.get("type", ""),
                action=action,
                sku=sku,
                region=item.get("region"),
                priced=False,
                advisory="Unrecognized provider — cost not estimated",
                notes=["provider could not be determined from resource type"],
            )

        if action == "DELETE":
            cost, priced, note = _estimate_cost(provider, ntype, before or after, sku)
            return IacChange(
                address=item["address"], provider=provider, resource_type=item.get("type", ""),
                action="DELETE", sku=sku, region=item.get("region"),
                monthly_cost_current=cost, monthly_cost_new=0.0,
                priced=priced, advisory=_advisory_for(provider, ntype), notes=[note] if note else [],
            )

        if action in ("UPDATE", "REPLACE"):
            cur, priced_cur, _ = _estimate_cost(provider, ntype, before, _extract_sku(provider, ntype, before))
            new, priced_new, note = _estimate_cost(provider, ntype, after, sku)
            return IacChange(
                address=item["address"], provider=provider, resource_type=item.get("type", ""),
                action=action, sku=sku, region=item.get("region"),
                monthly_cost_current=cur, monthly_cost_new=new,
                priced=priced_cur and priced_new,
                advisory=_advisory_for(provider, ntype),
                notes=[note] if note else [],
            )

        # CREATE
        cost, priced, note = _estimate_cost(provider, ntype, after, sku)
        notes = [note] if note else []
        if not priced:
            notes.append("verify pricing manually — no matching price-book entry")
        return IacChange(
            address=item["address"], provider=provider, resource_type=item.get("type", ""),
            action="CREATE", sku=sku, region=item.get("region"),
            monthly_cost_current=0.0, monthly_cost_new=cost,
            priced=priced, advisory=_advisory_for(provider, ntype), notes=notes,
        )
