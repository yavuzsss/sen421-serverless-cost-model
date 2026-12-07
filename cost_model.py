"""Serverless vs always-on cost model for the campus event-ticketing API (SEN421 Topic 12).

All unit prices come from prices_eu-central-1.json (written by extract_prices.py from
AWS's official price files). Every workload number below is an ASSUMPTION of the case
study and is listed in the report's assumptions table.

Run:  python cost_model.py            -> prints the key numbers, writes results/*.csv
      python cost_model.py --figures  -> also writes the report figures (needs matplotlib)
"""
import argparse
import csv
import json
import math
import os
from dataclasses import dataclass, replace

HERE = os.path.dirname(os.path.abspath(__file__))
HOURS = 730.0                      # hours per month used by AWS pricing examples
SECONDS = HOURS * 3600.0

with open(os.path.join(HERE, "prices_eu-central-1.json"), encoding="utf-8") as f:
    _P = {k: v["usd"] for k, v in json.load(f)["items"].items()}


@dataclass(frozen=True)
class Case:
    # Workload (assumptions)
    requests_month: float = 3.0e6   # base-case monthly API requests
    par: float = 10.0               # peak-to-average request-rate ratio
    read_share: float = 0.8         # share of requests that read (rest write)
    resp_kb: float = 4.0            # average response size, KB
    req_kb: float = 1.0             # average request size, KB
    log_bytes: float = 200.0        # application log bytes per request
    # FaaS
    mem_mb: float = 512.0           # Lambda memory size
    dur_ms: float = 120.0           # mean billed duration per invocation
    free_tier: bool = True          # Lambda monthly free tier (1M req, 400k GB-s)
    # Always-on
    cpu_ms: float = 10.0            # CPU time per request on a server (vCPU-ms)
    util: float = 0.6               # target peak CPU utilisation
    ebs_gb: float = 20.0            # root volume per EC2 instance
    t4g_vcpu: float = 2.0           # t4g.small vCPUs
    t4g_baseline: float = 0.20      # t4g.small baseline utilisation per vCPU (AWS docs)
    task_vcpu: float = 0.25         # Fargate task size
    task_gb: float = 0.5
    alb_ipv4: int = 2               # public IPv4 addresses held by an internet-facing ALB (one per AZ)
    ops_usd: float = 0.0            # optional monthly operations effort charged to always-on options


def rates(c, R):
    avg = R / SECONDS
    return avg, avg * c.par


# ---------------------------------------------------------------- alternatives
def lambda_part(c, R):
    req = _P["lambda_request"] * max(R - (1e6 if c.free_tier else 0), 0)
    gbs = R * (c.mem_mb / 1024.0) * (c.dur_ms / 1000.0)
    billable = max(gbs - (4e5 if c.free_tier else 0), 0)
    t1 = 7.5e9
    comp = _P["lambda_gbs_arm_tier1"] * min(billable, t1) + _P["lambda_gbs_arm_tier2"] * max(billable - t1, 0)
    return req, comp


def faas_apigw(c, R):
    req, comp = lambda_part(c, R)
    gw = _P["apigw_http_request"] * min(R, 3e8) + _P["apigw_http_request_over300m"] * max(R - 3e8, 0)
    return {"compute": req + comp, "front_door": gw, "storage": 0.0, "ipv4": 0.0, "ops": 0.0}


def faas_url(c, R):
    req, comp = lambda_part(c, R)
    return {"compute": req + comp, "front_door": 0.0, "storage": 0.0, "ipv4": 0.0, "ops": 0.0}


def vm_single_capacity(c):
    """Highest monthly request volume one t4g.small can serve (peak CPU and credit balance)."""
    peak_ok = c.t4g_vcpu * c.util / (c.cpu_ms / 1000.0)          # req/s at peak
    avg_ok = c.t4g_vcpu * c.t4g_baseline / (c.cpu_ms / 1000.0)   # req/s on average
    return min(peak_ok / c.par, avg_ok) * SECONDS


def vm_single(c, R):
    if R > vm_single_capacity(c):
        return None
    return {"compute": _P["ec2_t4g_small_hour"] * HOURS, "front_door": 0.0,
            "storage": c.ebs_gb * _P["ebs_gp3_gb_month"], "ipv4": _P["public_ipv4_hour"] * HOURS,
            "ops": c.ops_usd}


def alb(c, R):
    avg, _ = rates(c, R)
    gb_per_hour = avg * (c.req_kb + c.resp_kb) * 1e3 * 3600 / 1e9
    lcu = max(avg / 25.0, gb_per_hour / 1.0)  # new connections/s (1 per request) or processed GB/h
    return _P["alb_hour"] * HOURS + _P["alb_lcu_hour"] * lcu * HOURS, c.alb_ipv4 * _P["public_ipv4_hour"] * HOURS


def vm_ha_count(c, R):
    avg, peak = rates(c, R)
    s = c.cpu_ms / 1000.0
    return max(2, math.ceil(peak * s / (c.t4g_vcpu * c.util)), math.ceil(avg * s / (c.t4g_vcpu * c.t4g_baseline)))


def vm_ha(c, R):
    n = vm_ha_count(c, R)
    lb, lb_ip = alb(c, R)
    return {"compute": n * _P["ec2_t4g_small_hour"] * HOURS, "front_door": lb,
            "storage": n * c.ebs_gb * _P["ebs_gp3_gb_month"],
            "ipv4": lb_ip + n * _P["public_ipv4_hour"] * HOURS,   # instances keep a public IPv4 (no NAT)
            "ops": c.ops_usd, "n": n}


def fargate_count(c, R):
    _, peak = rates(c, R)
    return max(2, math.ceil(peak * (c.cpu_ms / 1000.0) / (c.task_vcpu * c.util)))


def fargate(c, R):
    n = fargate_count(c, R)
    lb, lb_ip = alb(c, R)
    task = (c.task_vcpu * _P["fargate_arm_vcpu_hour"] + c.task_gb * _P["fargate_arm_gb_hour"]) * HOURS
    return {"compute": n * task, "front_door": lb, "storage": 0.0,
            "ipv4": lb_ip + n * _P["public_ipv4_hour"] * HOURS, "ops": c.ops_usd, "n": n}


def common(c, R):
    """Costs identical in every alternative (excluded from the comparison, reported once)."""
    reads, writes = R * c.read_share, R * (1 - c.read_share)
    ddb = reads * _P["ddb_read_request_unit"] + writes * _P["ddb_write_request_unit"]
    logs = R * c.log_bytes / 1e9 * _P["cw_logs_ingest_gb"]
    dto_gb = R * c.resp_kb * 1e3 / 1e9
    dto = max(dto_gb - 100.0, 0) * _P["dto_internet_gb"]   # 100 GB/month free, all services
    return {"dynamodb": ddb, "logs": logs, "dto": dto, "dto_gb": dto_gb}


ALTS = {
    "A1 FaaS (API Gateway)": faas_apigw,
    "A1b FaaS (function URL)": faas_url,
    "A2 VM (single)": vm_single,
    "A3 VM-HA (ASG+ALB)": vm_ha,
    "A4 Containers (Fargate+ALB)": fargate,
}


def total(fn, c, R):
    b = fn(c, R)
    if b is None:
        return None
    return sum(v for k, v in b.items() if k != "n")


def break_even(c, alt, faas=faas_apigw, lo=1e4, hi=5e9):
    """Smallest monthly volume at which the FaaS option costs at least as much as `alt`.
    Returns None if FaaS stays cheaper over the alternative's whole feasible range."""
    grid = [lo * (hi / lo) ** (i / 4000) for i in range(4001)]
    prev = None
    for R in grid:
        a = total(alt, c, R)
        if a is None:
            return None
        if total(faas, c, R) >= a:
            if prev is None:
                return R
            # bisection between prev and R
            x0, x1 = prev, R
            for _ in range(60):
                m = math.sqrt(x0 * x1)
                am = total(alt, c, m)
                if am is not None and total(faas, c, m) >= am:
                    x1 = m
                else:
                    x0 = m
            return x1
        prev = R
    return None


def fmt_m(R):
    return "none (FaaS always cheaper)" if R is None else f"{R / 1e6:.1f} M"


# ---------------------------------------------------------------- outputs
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--figures", action="store_true")
    a = ap.parse_args()
    out = os.path.join(HERE, "results")
    os.makedirs(out, exist_ok=True)
    base = Case()
    R0 = base.requests_month

    print(f"Base case: {R0 / 1e6:.1f} M requests/month, avg {R0 / SECONDS:.2f} req/s, "
          f"peak {R0 / SECONDS * base.par:.1f} req/s")
    with open(os.path.join(out, "base_case.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["alternative", "compute", "front_door", "storage", "public_ipv4", "ops", "instances", "total_usd"])
        for name, fn in ALTS.items():
            b = fn(base, R0)
            row = [name] + [round(b[k], 2) for k in ("compute", "front_door", "storage", "ipv4", "ops")] + \
                  [b.get("n", 1 if "A2" in name else "-"), round(total(fn, base, R0), 2)]
            w.writerow(row)
            print("  ", row)
    cm = common(base, R0)
    print("  common:", {k: round(v, 3) for k, v in cm.items()})
    print(f"  A2 single-VM capacity limit: {vm_single_capacity(base) / 1e6:.1f} M req/month")

    # Break-even table: with and without free tier, both FaaS front doors
    rows = []
    for ft in (True, False):
        c = replace(base, free_tier=ft)
        for fname, ffn in (("A1", faas_apigw), ("A1b", faas_url)):
            for name in ("A2 VM (single)", "A3 VM-HA (ASG+ALB)", "A4 Containers (Fargate+ALB)"):
                be = break_even(c, ALTS[name], ffn)
                rows.append([fname, name, ft, None if be is None else round(be / 1e6, 2),
                             None if be is None else round(be / SECONDS, 2)])
    with open(os.path.join(out, "break_even.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["faas", "versus", "free_tier", "break_even_M_req_month", "break_even_avg_req_s"])
        w.writerows(rows)
    print("Break-even points (M requests/month, avg req/s):")
    for r in rows:
        print("  ", r)

    # Marginal cost per million requests above the free tier
    c = replace(base, free_tier=False)
    m_gw = (total(faas_apigw, c, 2e6) - total(faas_apigw, c, 1e6))
    m_url = (total(faas_url, c, 2e6) - total(faas_url, c, 1e6))
    print(f"Marginal FaaS cost per 1M requests: API GW {m_gw:.3f} USD, function URL {m_url:.3f} USD")
    print(f"  API Gateway share of A1 marginal cost: {(m_gw - m_url) / m_gw * 100:.0f} %")

    # Sensitivity 1: memory x duration -> break-even A1 vs A2
    mems = [128, 256, 512, 1024, 2048]
    durs = [25, 50, 100, 120, 200, 400, 800]
    grid = []
    for m in mems:
        row = []
        for d in durs:
            be = break_even(replace(base, mem_mb=m, dur_ms=d), vm_single)
            row.append(be)
        grid.append(row)
    with open(os.path.join(out, "sensitivity_mem_dur.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["mem_mb \\ dur_ms"] + durs)
        for m, row in zip(mems, grid):
            w.writerow([m] + ["none" if v is None else round(v / 1e6, 2) for v in row])
    print("Sensitivity A1 vs A2 (M req/month), rows=memory, cols=duration", durs)
    for m, row in zip(mems, grid):
        print(f"  {m:5d}", ["none" if v is None else round(v / 1e6, 1) for v in row])

    # Sensitivity 2: peak-to-average ratio -> break-even A1 vs A3/A4
    pars = [1, 2, 3, 5, 7, 10, 15, 20, 30, 40, 50]
    par_rows = []
    for p in pars:
        c = replace(base, par=p)
        par_rows.append([p] + [break_even(c, ALTS[n]) for n in
                               ("A2 VM (single)", "A3 VM-HA (ASG+ALB)", "A4 Containers (Fargate+ALB)")])
    with open(os.path.join(out, "sensitivity_par.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["par", "A1_vs_A2", "A1_vs_A3", "A1_vs_A4"])
        for r in par_rows:
            w.writerow([r[0]] + ["none" if v is None else round(v / 1e6, 2) for v in r[1:]])
    print("Sensitivity to PAR (M req/month):")
    for r in par_rows:
        print("  ", [r[0]] + ["none" if v is None else round(v / 1e6, 1) for v in r[1:]])

    # Operations effort: break-even shift per 10 USD/month charged to the always-on option
    for ops in (0, 10, 25, 50):
        be = break_even(replace(base, ops_usd=ops), vm_single)
        print(f"  ops {ops:3d} USD/month -> A1 vs A2 break-even {fmt_m(be)}")

    if a.figures:
        import sys
        sys.path.insert(0, HERE)
        import figures
        figures.make_all(base, mems, durs, grid, pars, par_rows)


if __name__ == "__main__":
    main()
