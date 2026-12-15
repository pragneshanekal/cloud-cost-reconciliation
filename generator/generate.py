"""Deterministic synthetic billing data, Oct–Dec 2026.

Writes to ``data/raw/``:

  aws_cur/usage_date=YYYY-MM-DD/part-0.parquet      CUR 2.0-shaped line items
  gcp_billing/usage_date=YYYY-MM-DD/part-0.jsonl    BigQuery billing export rows
  invoices/invoices.csv                             provider invoices (truth)
  legacy/cloudzero_cost_by_team.csv                 legacy tool export, team x month
  bets/bets_daily.csv                               bets placed per day
  budgets/budgets.csv                               finance budget, team x month
  _manifest.json                                    row counts + planted-trap sizes

All money is generated as integer micro-dollars so totals are exact; files carry
dollars with at most 6 decimals. Invoices and the legacy export are computed here,
in Python, independently of the SQL models that must reproduce them.

Planted traps (documented in README):
  * GCP credits are nested in usage rows (``credits``) AND the feed also emits
    separate per-day credit summary lines that mirror them. Summing everything
    counts every GCP credit twice.
  * GCP usage on the last day of a month can arrive late and carry the next
    ``invoice.month``.
  * Tags: correct, sloppy (case/whitespace/alias keys) and missing.
  * Legacy tool: pre-credit cost, strict tag matching into its own "Untagged"
    bucket, and last-day-of-month usage booked to the next month.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import shutil
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SEED = 20261001
START = date(2026, 10, 1)
END = date(2026, 12, 31)
DAYS = [START + timedelta(d) for d in range((END - START).days + 1)]
MONTHS = ["2026-10", "2026-11", "2026-12"]

TEAMS = ["sportsbook", "trading", "payments", "identity", "data-platform", "growth"]
# Sloppy tag values our allocation rules understand (seed: dbt/seeds/team_aliases.csv)
# but the legacy tool does not.
TEAM_ALIASES = {
    "sportsbook": ["Sportsbook", "sports-book"],
    "trading": ["Trading", "trading "],
    "payments": ["Payments", "pmts"],
    "identity": ["Identity", "idp"],
    "data-platform": ["Data-Platform", "dataplatform"],
    "growth": ["Growth", "mktg-growth"],
}
ENVS = ["prod", "staging", "dev"]

AWS_PAYER = "111111111111"
AWS_ACCOUNTS = {  # account -> env
    "210000000001": "prod", "210000000002": "prod", "210000000003": "prod",
    "220000000001": "staging", "220000000002": "staging",
    "230000000001": "dev", "230000000002": "dev", "230000000003": "dev",
}
# product_code: (usage_type, unit, unit price $, share of resources, bet elasticity)
AWS_SERVICES = {
    "AmazonEC2": ("BoxUsage:m6i.2xlarge", "Hrs", 0.384, 0.34, 0.7),
    "AmazonEKS": ("AmazonEKS-Hours:perCluster", "Hrs", 0.10, 0.05, 0.6),
    "AmazonRDS": ("InstanceUsage:db.r6g.2xl", "Hrs", 0.95, 0.12, 0.4),
    "AmazonS3": ("TimedStorage-ByteHrs", "GB-Mo", 0.023, 0.14, 0.1),
    "AWSLambda": ("Lambda-GB-Second", "GB-Seconds", 0.0000166667, 0.10, 0.9),
    "AmazonDynamoDB": ("ReadCapacityUnit-Hrs", "ReadCapacityUnit-Hrs", 0.00013, 0.09, 0.8),
    "AmazonCloudFront": ("DataTransfer-Out-Bytes", "GB", 0.085, 0.05, 0.8),
    "AmazonElastiCache": ("NodeUsage:cache.r6g.large", "Hrs", 0.206, 0.06, 0.5),
    "AmazonMSK": ("Kafka.m5.large", "Hrs", 0.21, 0.05, 0.6),
}
AWS_CREDITED = {"AmazonEC2", "AmazonRDS", "AmazonEKS"}  # migration credit program

GCP_BILLING_ACCOUNT = "01A2B3-C4D5E6-F7A8B9"
GCP_PROJECTS = {  # project -> env
    "sb-prod-core": "prod", "sb-prod-data": "prod", "sb-prod-edge": "prod",
    "sb-stg-core": "staging", "sb-stg-data": "staging",
    "sb-dev-sandbox": "dev", "sb-dev-ml": "dev",
}
# service: (service_id, sku_id, sku_desc, unit, unit price, share, bet elasticity)
GCP_SERVICES = {
    "Compute Engine": ("6F81-5844-456A", "CP-COMPUTEENGINE-N2", "N2 Instance Core running", "hour", 0.031611, 0.30, 0.7),
    "Kubernetes Engine": ("CCD8-9BF1-090E", "CP-GKE-CLUSTER", "Regional Kubernetes Clusters", "hour", 0.10, 0.12, 0.6),
    "BigQuery": ("24E6-581D-38E5", "CP-BQ-ANALYSIS", "Analysis", "tebibyte", 6.25, 0.16, 0.3),
    "Cloud Storage": ("95FF-2EF5-5EA1", "CP-GCS-STANDARD", "Standard Storage US Multi-region", "gibibyte month", 0.026, 0.14, 0.1),
    "Cloud SQL": ("9662-B51E-5089", "CP-CLOUDSQL-PG", "Cloud SQL for PostgreSQL: Regional - vCPU", "hour", 0.0826, 0.10, 0.4),
    "Pub/Sub": ("A1E8-BE35-7EBC", "CP-PUBSUB-THROUGHPUT", "Message Delivery Basic", "tebibyte", 40.0, 0.08, 0.9),
    "Cloud Run": ("152E-C115-5142", "CP-CLOUDRUN-CPU", "CPU Allocation Time", "vCPU-second", 0.000024, 0.10, 0.9),
}
# Nested GCP credit programs: id -> (name, type, services, rate, months)
GCP_CREDIT_PROGRAMS = {
    "sud-compute": ("Sustained Usage Discount", "SUSTAINED_USAGE_DISCOUNT",
                    {"Compute Engine"}, 0.18, set(MONTHS)),
    "promo-q4-bigquery": ("BigQuery Q4 Promotion", "PROMOTION",
                          {"BigQuery"}, 0.25, {"2026-10", "2026-11"}),
    "free-tier-cloudrun": ("Free Tier", "FREE_TIER", {"Cloud Run"}, 0.05, set(MONTHS)),
    "cud-gke": ("Committed Use Discount: GKE", "COMMITTED_USAGE_DISCOUNT",
                {"Kubernetes Engine"}, 0.12, {"2026-11", "2026-12"}),
}

N_AWS_RESOURCES = 2000
N_GCP_RESOURCES = 1500
# share of resources by tag quality (cost-weighted shares are checked below)
TAG_QUALITY_P = {"clean": 0.79, "sloppy": 0.10, "untagged": 0.11}
GCP_LATE_ARRIVAL_P = 0.35  # share of last-day-of-month GCP usage rows invoiced next month

MICRO = 1_000_000


def micros_to_str(m: int) -> str:
    return str(Decimal(m) / MICRO)


def round_cents(m: int) -> Decimal:
    return (Decimal(m) / MICRO).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def month_of(d: date) -> str:
    return d.strftime("%Y-%m")


def next_month(m: str) -> str:
    y, mo = map(int, m.split("-"))
    return f"{y + (mo == 12)}-{(mo % 12) + 1:02d}"


def is_last_day(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


# ----------------------------------------------------------------------------- bets
def nfl_multiplier(d: date) -> float:
    wd = d.weekday()  # Mon=0
    if d == date(2026, 11, 26):  # Thanksgiving triple-header
        return 2.6
    if d == date(2026, 12, 25):  # Christmas games
        return 2.2
    return {6: 3.3, 0: 1.6, 3: 1.5, 5: 1.35}.get(wd, 1.0)


def gen_bets(rng: np.random.Generator) -> dict[date, int]:
    out = {}
    for i, d in enumerate(DAYS):
        base = 820_000 * (1 + 0.003 * i)
        noise = rng.lognormal(0, 0.06)
        out[d] = int(base * nfl_multiplier(d) * noise)
    return out


# ------------------------------------------------------------------------ resources
@dataclass
class Resource:
    provider: str
    rid: str
    scope: str  # AWS account / GCP project
    env: str
    service: str
    team: str
    tag_quality: str  # clean | sloppy | untagged
    tags: dict[str, str]
    base_micros: float  # expected daily cost before multipliers
    elasticity: float
    first_day: int
    last_day: int


def make_tags(rng, provider: str, team: str, svc: str, env: str, quality: str) -> dict[str, str]:
    p = "user_" if provider == "aws" else ""
    svc_tag = svc.lower().replace(" ", "-").replace("/", "")
    if quality == "clean":
        return {f"{p}team": team, f"{p}service": svc_tag, f"{p}env": env}
    if quality == "sloppy":
        kind = rng.integers(0, 3)
        if kind == 0:  # alias value under the right key
            return {f"{p}team": str(rng.choice(TEAM_ALIASES[team])), f"{p}env": env}
        if kind == 1:  # capitalised key
            key = f"{p}Team" if provider == "aws" else "team_name"
            return {key: team, f"{p}env": env}
        return {f"{p}owner": team, f"{p}service": svc_tag}  # owner instead of team
    # untagged: maybe an env tag, never a team
    return {f"{p}env": env} if rng.random() < 0.5 else {}


def gen_resources(rng, provider: str) -> list[Resource]:
    if provider == "aws":
        services, scopes, n = AWS_SERVICES, AWS_ACCOUNTS, N_AWS_RESOURCES
        shares = np.array([v[3] for v in services.values()])
        scale = 30.0
    else:
        services, scopes, n = GCP_SERVICES, GCP_PROJECTS, N_GCP_RESOURCES
        shares = np.array([v[5] for v in services.values()])
        scale = 20.0
    svc_names = list(services)
    scope_names = list(scopes)
    team_w = np.array([0.30, 0.20, 0.15, 0.10, 0.17, 0.08])
    out = []
    for i in range(n):
        svc = svc_names[rng.choice(len(svc_names), p=shares / shares.sum())]
        scope = scope_names[rng.integers(0, len(scope_names))]
        env = scopes[scope]
        team = TEAMS[rng.choice(len(TEAMS), p=team_w)]
        quality = rng.choice(list(TAG_QUALITY_P), p=list(TAG_QUALITY_P.values()))
        env_mult = {"prod": 1.0, "staging": 0.35, "dev": 0.2}[env]
        base = rng.lognormal(np.log(scale), 1.0) * env_mult * MICRO
        elasticity = (services[svc][4] if provider == "aws" else services[svc][6]) * (env == "prod")
        first = 0 if rng.random() < 0.85 else int(rng.integers(1, len(DAYS) - 7))
        last = len(DAYS) - 1 if rng.random() < 0.92 else int(rng.integers(first + 5, len(DAYS)))
        if provider == "aws":
            rid = f"arn:aws:{svc.lower()}:us-east-1:{scope}:resource/r-{i:05d}"
        else:
            rid = f"//{svc.lower().replace(' ', '')}.googleapis.com/projects/{scope}/r-{i:05d}"
        out.append(Resource(provider, rid, scope, env, svc, team, str(quality),
                            make_tags(rng, provider, team, svc, env, quality),
                            base, elasticity, first, last))
    return out


def daily_cost_matrix(rng, resources: list[Resource], bets: dict[date, int]) -> np.ndarray:
    """micro-dollars, shape (n_resources, n_days); 0 where the resource doesn't exist."""
    b = np.array([bets[d] for d in DAYS], dtype=float)
    bet_ratio = b / b.mean()
    trend = 1 + 0.0015 * np.arange(len(DAYS))
    base = np.array([r.base_micros for r in resources])[:, None]
    el = np.array([r.elasticity for r in resources])[:, None]
    noise = rng.lognormal(0, 0.05, size=(len(resources), len(DAYS)))
    m = base * trend[None, :] * (1 + el * (bet_ratio[None, :] - 1)) * noise
    alive = np.zeros_like(m, dtype=bool)
    for i, r in enumerate(resources):
        alive[i, r.first_day:r.last_day + 1] = True
    return np.where(alive, np.round(m), 0).astype(np.int64)


# ----------------------------------------------------------------------------- AWS
AWS_REFUNDS = [  # (day, account, product, micros, description)
    (date(2026, 10, 22), "210000000001", "AmazonEC2", -3_480_250_000, "SLA credit: EC2 us-east-1 impairment 2026-10-20"),
    (date(2026, 11, 18), "210000000002", "AmazonRDS", -1_912_600_000, "Refund: RDS Multi-AZ billing error"),
    (date(2026, 12, 9), "210000000003", "AmazonCloudFront", -756_040_000, "Refund: CloudFront duplicate request charges"),
]


def migration_credit_rate(m: str) -> float:
    return {"2026-10": 0.20, "2026-11": 0.20, "2026-12": 0.10}[m]


def gen_aws(rng, resources, cost) -> tuple[dict[date, pa.Table], dict]:
    tables = {}
    totals = {m: 0 for m in MONTHS}
    legacy_items = []  # (usage_date, tags, gross micros) for usage rows
    credit_total = 0
    for j, d in enumerate(DAYS):
        m = month_of(d)
        bp_start = f"{m}-01T00:00:00Z"
        rows = {k: [] for k in [
            "bill_bill_type", "bill_billing_entity", "bill_billing_period_start_date",
            "bill_billing_period_end_date", "bill_invoice_id", "bill_payer_account_id",
            "identity_line_item_id", "line_item_line_item_type", "line_item_line_item_description",
            "line_item_usage_account_id", "line_item_usage_start_date", "line_item_usage_end_date",
            "line_item_product_code", "line_item_usage_type", "line_item_resource_id",
            "line_item_usage_amount", "pricing_unit", "line_item_unblended_rate",
            "line_item_unblended_cost", "line_item_net_unblended_cost", "line_item_currency_code",
            "resource_tags"]}
        y, mo = d.year, d.month
        bp_end = date(y + (mo == 12), mo % 12 + 1, 1).isoformat() + "T00:00:00Z"

        def add(kind, desc, acct, product, usage_type, rid, amount, unit, rate, micros, tags):
            nonlocal rows
            rows["bill_bill_type"].append("Anniversary")
            rows["bill_billing_entity"].append("AWS")
            rows["bill_billing_period_start_date"].append(bp_start)
            rows["bill_billing_period_end_date"].append(bp_end)
            rows["bill_invoice_id"].append(f"EUINUS{m.replace('-', '')}-AWS")
            rows["bill_payer_account_id"].append(AWS_PAYER)
            rows["identity_line_item_id"].append(f"{d.isoformat()}-{len(rows['identity_line_item_id']):06d}-{kind[:2].lower()}")
            rows["line_item_line_item_type"].append(kind)
            rows["line_item_line_item_description"].append(desc)
            rows["line_item_usage_account_id"].append(acct)
            rows["line_item_usage_start_date"].append(d.isoformat() + "T00:00:00Z")
            rows["line_item_usage_end_date"].append((d + timedelta(1)).isoformat() + "T00:00:00Z")
            rows["line_item_product_code"].append(product)
            rows["line_item_usage_type"].append(usage_type)
            rows["line_item_resource_id"].append(rid)
            rows["line_item_usage_amount"].append(amount)
            rows["pricing_unit"].append(unit)
            rows["line_item_unblended_rate"].append(rate)
            v = micros / MICRO
            rows["line_item_unblended_cost"].append(v)
            rows["line_item_net_unblended_cost"].append(v)
            rows["line_item_currency_code"].append("USD")
            rows["resource_tags"].append(list(tags.items()))

        for i, r in enumerate(resources):
            c = int(cost[i, j])
            if c <= 0:
                continue
            ut, unit, price, *_ = AWS_SERVICES[r.service]
            amount = round(c / MICRO / price, 6)
            add("Usage", f"${price} per {unit} for {ut}", r.scope, r.service, ut, r.rid,
                amount, unit, str(price), c, r.tags)
            totals[m] += c
            legacy_items.append((d, r.tags, c))
            if r.service in AWS_CREDITED and r.env == "prod":
                cr = -int(round(c * migration_credit_rate(m)))
                add("Credit", "AWS Migration Acceleration Program credit", r.scope, r.service, ut,
                    r.rid, 0.0, unit, "", cr, r.tags)
                totals[m] += cr
                credit_total += cr
        for (rd, acct, product, micros, desc) in AWS_REFUNDS:
            if rd == d:
                add("Refund", desc, acct, product, "", "", 0.0, "", "", micros, {})
                totals[m] += micros
                credit_total += micros

        schema = pa.schema([(k, pa.string()) for k in rows if k not in (
            "line_item_usage_amount", "line_item_unblended_cost", "line_item_net_unblended_cost",
            "resource_tags")] + [
            ("line_item_usage_amount", pa.float64()),
            ("line_item_unblended_cost", pa.float64()),
            ("line_item_net_unblended_cost", pa.float64()),
            ("resource_tags", pa.map_(pa.string(), pa.string())),
        ])
        tables[d] = pa.table({f.name: rows[f.name] for f in schema}, schema=schema)
    return tables, {"totals": totals, "legacy_items": legacy_items, "credits_and_refunds": credit_total}


# ----------------------------------------------------------------------------- GCP
GCP_ADJUSTMENTS = [  # genuine standalone adjustments: (day, project, service, micros, id, desc, type)
    (date(2026, 11, 12), "sb-prod-data", "Cloud SQL", -1_850_000_000, "sla-2026-11-cloudsql",
     "SLA credit: Cloud SQL regional outage 2026-11-10", "SLA_VIOLATION"),
    (date(2026, 12, 16), "sb-prod-core", "Compute Engine", 312_400_000, "corr-2026-12-gce-egress",
     "Billing correction: under-billed network egress", "BILLING_CORRECTION"),
]


def gen_gcp(rng, resources, cost) -> tuple[dict[date, list[dict]], dict]:
    days_rows: dict[date, list[dict]] = {}
    invoice_totals: dict[str, int] = {}
    mirror_total = 0
    nested_total = 0
    legacy_items = []
    late_by_month: dict[str, int] = {}
    for j, d in enumerate(DAYS):
        m = month_of(d)
        rows = []
        mirrors: dict[tuple, int] = {}
        for i, r in enumerate(resources):
            c = int(cost[i, j])
            if c <= 0:
                continue
            sid, sku, sku_desc, unit, price, *_ = GCP_SERVICES[r.service]
            inv_month = m
            late = is_last_day(d) and rng.random() < GCP_LATE_ARRIVAL_P
            if late:
                inv_month = next_month(m)
            credits = []
            for cid, (name, ctype, svcs, rate, months) in GCP_CREDIT_PROGRAMS.items():
                if r.service in svcs and m in months:
                    amt = -int(round(c * rate))
                    credits.append({"name": name, "amount": amt / MICRO, "full_name": name,
                                    "id": cid, "type": ctype})
                    # the separate summary line is per invoice month, like the rows it repeats
                    key = (r.scope, r.service, cid, inv_month)
                    mirrors[key] = mirrors.get(key, 0) + amt
                    nested_total += amt
            if late:
                late_by_month[m] = late_by_month.get(m, 0) + c + sum(int(round(x["amount"] * MICRO)) for x in credits)
            net = c + sum(int(round(x["amount"] * MICRO)) for x in credits)
            invoice_totals[inv_month] = invoice_totals.get(inv_month, 0) + net
            legacy_items.append((d, r.tags, c))
            rows.append({
                "billing_account_id": GCP_BILLING_ACCOUNT,
                "service": {"id": sid, "description": r.service},
                "sku": {"id": sku, "description": sku_desc},
                "usage_start_time": d.isoformat() + "T00:00:00Z",
                "usage_end_time": (d + timedelta(1)).isoformat() + "T00:00:00Z",
                "project": {"id": r.scope, "name": r.scope},
                "labels": [{"key": k, "value": v} for k, v in r.tags.items()],
                "location": {"region": "us-east1"},
                "resource": {"name": r.rid, "global_name": r.rid},
                "cost": c / MICRO,
                "currency": "USD",
                "usage": {"amount": round(c / MICRO / price, 6), "unit": unit},
                "credits": credits,
                "invoice": {"month": inv_month.replace("-", "")},
                "cost_type": "regular",
                "adjustment_info": None,
            })
        # Separate credit summary lines that MIRROR the nested credits (the trap).
        for (proj, svc, cid, inv_m), amt in sorted(mirrors.items()):
            name, ctype, *_ = GCP_CREDIT_PROGRAMS[cid]
            sid, *_ = GCP_SERVICES[svc]
            rows.append({
                "billing_account_id": GCP_BILLING_ACCOUNT,
                "service": {"id": sid, "description": svc},
                "sku": {"id": f"CREDIT-{cid}", "description": f"Credit: {name}"},
                "usage_start_time": d.isoformat() + "T00:00:00Z",
                "usage_end_time": (d + timedelta(1)).isoformat() + "T00:00:00Z",
                "project": {"id": proj, "name": proj},
                "labels": [],
                "location": {"region": "us-east1"},
                "resource": None,
                "cost": amt / MICRO,
                "currency": "USD",
                "usage": {"amount": 0.0, "unit": unit},
                "credits": [],
                "invoice": {"month": inv_m.replace("-", "")},
                "cost_type": "adjustment",
                "adjustment_info": {"id": cid, "description": f"Credit line: {name}",
                                    "mode": "AUTOMATIC", "type": ctype},
            })
            mirror_total += amt
        for (ad, proj, svc, micros, aid, desc, atype) in GCP_ADJUSTMENTS:
            if ad == d:
                sid, *_ = GCP_SERVICES[svc]
                rows.append({
                    "billing_account_id": GCP_BILLING_ACCOUNT,
                    "service": {"id": sid, "description": svc},
                    "sku": {"id": f"ADJ-{aid}", "description": desc},
                    "usage_start_time": d.isoformat() + "T00:00:00Z",
                    "usage_end_time": (d + timedelta(1)).isoformat() + "T00:00:00Z",
                    "project": {"id": proj, "name": proj},
                    "labels": [],
                    "location": {"region": "us-east1"},
                    "resource": None,
                    "cost": micros / MICRO,
                    "currency": "USD",
                    "usage": {"amount": 0.0, "unit": "adjustment"},
                    "credits": [],
                    "invoice": {"month": m.replace("-", "")},
                    "cost_type": "adjustment",
                    "adjustment_info": {"id": aid, "description": desc, "mode": "MANUAL_ADJUSTMENT", "type": atype},
                })
                invoice_totals[m] = invoice_totals.get(m, 0) + micros
        days_rows[d] = rows
    return days_rows, {"invoice_totals": invoice_totals, "mirror_total": mirror_total,
                       "nested_total": nested_total, "legacy_items": legacy_items,
                       "late_by_usage_month": late_by_month}


# -------------------------------------------------------------------------- legacy
def legacy_team(tags: dict[str, str]) -> str:
    """Legacy tool: exact key 'team' (AWS 'user_team'), exact known value, else Untagged."""
    v = tags.get("user_team", tags.get("team"))
    return v if v in TEAMS else "Untagged"


def legacy_month(d: date) -> str:
    """Legacy ingestion window books the last calendar day into the following month."""
    return next_month(month_of(d)) if is_last_day(d) else month_of(d)


def gen_legacy(items) -> list[dict]:
    agg: dict[tuple[str, str], int] = {}
    for d, tags, gross in items:
        key = (legacy_month(d), legacy_team(tags))
        agg[key] = agg.get(key, 0) + gross
    out = []
    for (m, team), micros in sorted(agg.items()):
        if m in MONTHS:  # the export was pulled for Oct–Dec 2026
            out.append({"month": m, "team": team, "cost_usd": str(round_cents(micros))})
    return out


# ------------------------------------------------------------------------- budgets
def gen_budgets(rng, aws_res, gcp_res) -> list[dict]:
    out = []
    expected = {t: 0.0 for t in TEAMS}
    for r in aws_res + gcp_res:
        expected[r.team] += r.base_micros / MICRO
    for m in MONTHS:
        days = calendar.monthrange(2026, int(m[-2:]))[1]
        for t in TEAMS:
            # Actuals are net of credits and lose untagged spend to Unallocated
            # (~20% below gross tagged cost), so budgets are set on that net basis
            # with a +/-12% band: some team-months land over budget, some under.
            factor = rng.uniform(0.70, 0.94)
            out.append({"team": t, "month": m,
                        "budget_usd": f"{round(expected[t] * days * factor, -3):.2f}"})
    return out


# ---------------------------------------------------------------------------- main
def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(out: Path) -> dict:
    rng = np.random.default_rng(SEED)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    bets = gen_bets(rng)
    aws_res = gen_resources(rng, "aws")
    gcp_res = gen_resources(rng, "gcp")
    aws_cost = daily_cost_matrix(rng, aws_res, bets)
    gcp_cost = daily_cost_matrix(rng, gcp_res, bets)

    aws_tables, aws_meta = gen_aws(rng, aws_res, aws_cost)
    gcp_rows, gcp_meta = gen_gcp(rng, gcp_res, gcp_cost)

    n_aws = n_gcp = 0
    for d, t in aws_tables.items():
        p = out / "aws_cur" / f"usage_date={d.isoformat()}" / "part-0.parquet"
        p.parent.mkdir(parents=True)
        pq.write_table(t, p, compression="zstd")
        n_aws += t.num_rows
    for d, rows in gcp_rows.items():
        p = out / "gcp_billing" / f"usage_date={d.isoformat()}" / "part-0.jsonl"
        p.parent.mkdir(parents=True)
        with p.open("w") as f:
            for r in rows:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
        n_gcp += len(rows)

    invoices = []
    for m in MONTHS:
        invoices.append({"provider": "AWS", "billing_account_id": AWS_PAYER,
                         "invoice_id": f"EUINUS{m.replace('-', '')}-AWS", "invoice_month": m,
                         "currency": "USD", "amount_usd": str(round_cents(aws_meta["totals"][m]))})
        invoices.append({"provider": "GCP", "billing_account_id": GCP_BILLING_ACCOUNT,
                         "invoice_id": f"GCP-{m.replace('-', '')}-0001", "invoice_month": m,
                         "currency": "USD", "amount_usd": str(round_cents(gcp_meta["invoice_totals"][m]))})
    write_csv(out / "invoices" / "invoices.csv", invoices)
    write_csv(out / "legacy" / "cloudzero_cost_by_team.csv",
              gen_legacy(aws_meta["legacy_items"] + gcp_meta["legacy_items"]))
    write_csv(out / "bets" / "bets_daily.csv",
              [{"date": d.isoformat(), "bets_placed": n} for d, n in bets.items()])
    write_csv(out / "budgets" / "budgets.csv", gen_budgets(rng, aws_res, gcp_res))

    # Sanity: untagged share of usage cost must be realistic (8–15%).
    gross = sum(c for *_, c in aws_meta["legacy_items"] + gcp_meta["legacy_items"])
    res = aws_res + gcp_res
    mat = np.vstack([aws_cost, gcp_cost])
    untagged = int(mat[[r.tag_quality == "untagged" for r in res]].sum())
    share = untagged / gross
    assert 0.08 <= share <= 0.15, f"untagged share {share:.3f} outside 8–15%"

    manifest = {
        "seed": SEED,
        "period": [START.isoformat(), END.isoformat()],
        "rows": {"aws_cur": n_aws, "gcp_billing": n_gcp},
        "untagged_share_of_usage_cost": round(share, 4),
        "gcp_mirror_credit_lines_usd": str(Decimal(gcp_meta["mirror_total"]) / MICRO),
        "gcp_nested_credits_usd": str(Decimal(gcp_meta["nested_total"]) / MICRO),
        "gcp_late_arriving_net_usd_by_usage_month": {
            k: str(Decimal(v) / MICRO) for k, v in sorted(gcp_meta["late_by_usage_month"].items())},
    }
    (out / "_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw", type=Path)
    a = ap.parse_args()
    print(json.dumps(main(a.out), indent=2))
