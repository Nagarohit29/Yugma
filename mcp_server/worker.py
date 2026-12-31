"""One request per isolated Linux worker. Read only projected values over stdin."""

import ctypes as ct
import errno
import json
import sys

import pandas as pd

from app.analytics import GROUPS, MEASURES, Plan
from app.catalog import MONEY


def confine():
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (6, 6))
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    lib = ct.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ct.c_void_p
    ctx = ct.c_void_p(lib.seccomp_init(0x00050000 | errno.EPERM))
    if not ctx:
        raise RuntimeError("Cannot create isolation policy")
    # Fail closed. No open, socket, process creation, or execution.
    for name in [
        "read",
        "write",
        "close",
        "fstat",
        "lseek",
        "brk",
        "mmap",
        "munmap",
        "madvise",
        "mprotect",
        "mremap",
        "futex",
        "rt_sigreturn",
        "rt_sigaction",
        "rt_sigprocmask",
        "sigaltstack",
        "getpid",
        "gettid",
        "sched_yield",
        "clock_gettime",
        "getrandom",
        "exit",
        "exit_group",
    ]:
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr < 0 or lib.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0) != 0:
            raise RuntimeError("Cannot configure isolation policy")
    if lib.seccomp_load(ctx) != 0:
        raise RuntimeError("Cannot isolate worker")


def calculate(plan, frames):
    source, value, op, _ = MEASURES[plan.measure]
    df = frames[source].copy()
    for _, other, key in plan.sources()[1]:
        df = df.merge(frames[other], on=key, how="inner")
    if plan.period:
        df = df[df.date.str.startswith(plan.prefixes, na=False)]
    if plan.status:
        df = df[df.order_status == plan.status]
    if plan.measure == "reviews":
        counts = pd.to_numeric(df.review_score).value_counts()
        return [{"label": str(score), "value": int(counts.get(score, 0))} for score in range(1, 6)]
    if plan.measure == "one_star":
        df = df[df.review_score == "1"]
    if plan.measure == "bestsellers":
        products = df.groupby("product_id", sort=True)
        units = products.order_id.count().sort_values(ascending=False, kind="stable")
        revenue = products.price.sum(min_count=1)
        rows = [
            {
                "label": str(k),
                "value": int(v),
                "revenue": None if pd.isna(revenue[k]) else float(revenue[k]),
            }
            for k, v in units.head(plan.top).items()
        ]
        return disclose_ties(rows, units)
    if plan.measure == "rating":
        df.review_score = pd.to_numeric(df.review_score)
    if plan.measure == "late":
        df = df.dropna(subset=["order_delivered_customer_date", "order_estimated_delivery_date"])
        actual = pd.to_datetime(df.order_delivered_customer_date).dt.date
        estimated = pd.to_datetime(df.order_estimated_delivery_date).dt.date
        df["late"] = (actual > estimated) * 100
        value = "late"
    return aggregate(df, plan, value, op)


def disclose_ties(rows, values):
    """Count peers beyond the displayed prefix using the full sorted values."""
    limit = len(rows)
    if limit and len(values) > limit:
        omitted = int(values.iloc[limit:].eq(values.iloc[limit - 1]).sum())
        if omitted:
            rows[-1]["ties_omitted"] = omitted
    return rows


def aggregate(df, plan, value, op):
    target = df
    if plan.group == "city":
        target = df.groupby(["customer_city", "customer_state"], sort=True)
    elif plan.group:
        label = df[GROUPS[plan.group][1]]
        if plan.group in ("year", "month"):
            label = label.str[: 4 if plan.group == "year" else 7]
        df["label"] = label
        target = df.groupby("label", sort=True)
    series = target[value]
    if plan.shows_sample_size:
        stats = series.agg(value="mean", sample_size="count")
        ranked = stats.sort_values("value", ascending=False, kind="stable")
        rows = [
            {
                "label": group_label(plan, key),
                "value": None if pd.isna(mean) else float(mean),
                "sample_size": int(n),
            }
            for key, mean, n in ranked.head(plan.top).itertuples(name=None)
        ]
        return disclose_ties(rows, ranked["value"])
    result = series.sum(min_count=1) if op == "sum" else getattr(series, op)()
    if plan.group:
        result = result.sort_values(ascending=False, kind="stable")
        rows = [
            {"label": group_label(plan, k), "value": None if pd.isna(v) else float(v)}
            for k, v in result.head(plan.top).items()
        ]
        return disclose_ties(rows, result)
    return [{"value": None if pd.isna(result) else float(result)}]


def group_label(plan, key):
    return f"{key[0]} ({key[1]})" if plan.group == "city" else str(key)


def main():
    confine()
    args = json.load(sys.stdin)
    frames = {}
    for name, table in args["tables"].items():
        df = pd.DataFrame(table["rows"], columns=table["columns"])
        for col in MONEY.intersection(df.columns):
            df[col] = pd.to_numeric(df[col])
        if "purchased_at" in df:
            # Olist's alternate DD/MM/YYYY timestamps, normalized without guessing locale.
            raw = df.pop("purchased_at")
            df["date"] = raw.where(
                raw.str[2] != "/", raw.str[6:10] + "-" + raw.str[3:5] + "-" + raw.str[:2] + raw.str[10:]
            )
        frames[name] = df
    print(json.dumps(calculate(Plan(**args["plan"]), frames), allow_nan=False))


if __name__ == "__main__":
    main()
