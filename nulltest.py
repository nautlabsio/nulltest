#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
nulltest.py — does this result beat luck?

Give it a CSV of trade results in R (multiples of risk). It runs five checks
and prints a verdict for each:

  WIN_RATE          exact two-sided binomial vs 50 %, Wilson 95 % interval (info only)
  TOTAL_R_VS_ZERO   bootstrap 95 % interval on the mean R per trade
  DRAWDOWN_PATH     is the worst drawdown worse than random orderings of the same trades?
  PLACEBO           same number of trades drawn at random from a "universe" of
                    random-entry results: does the strategy beat random entry?
  MULTIPLICITY      Bonferroni: does the result survive the number of settings tried?

USAGE

  python3 nulltest.py --trades trades.csv --col r_multiple \
      --universe random_entries.csv --universe-col r_multiple \
      --configs-tried 40 --label "my idea" --json out.json

  python3 nulltest.py --selftest

  Exit code is 0 for every verdict including FAIL. Non-zero exit means the
  TOOL failed, never that the STRATEGY failed.

  CANNOT TELL is not a pass. It means an input was not supplied.

  Every run is seeded (--seed 0 by default) so the same input gives the same
  number twice. --seed -1 uses fresh randomness.

stdlib only. no numpy, no scipy, no vendor, no network.
"""

import argparse
import csv
import json
import math
import os
import random
import sys
from datetime import datetime, timezone
from fractions import Fraction

DD_REPS = 10000
PLACEBO_REPS = 5000
BOOT_REPS = 10000
ALPHA = 0.05
Z95 = 1.96

PASS, FAIL, INFO, CANNOT = "PASS", "FAIL", "INFO", "?  "


# ---------------------------------------------------------------- statistics

def binom_tail_ge(k, n):
    """P(X >= k) for X ~ Binomial(n, 0.5). Exact, integer arithmetic."""
    return float(Fraction(sum(math.comb(n, i) for i in range(k, n + 1)), 1 << n))


def binom_tail_le(k, n):
    """P(X <= k) for X ~ Binomial(n, 0.5). Exact, integer arithmetic."""
    return float(Fraction(sum(math.comb(n, i) for i in range(0, k + 1)), 1 << n))


def binom_two_sided(k, n):
    return min(1.0, 2.0 * min(binom_tail_le(k, n), binom_tail_ge(k, n)))


def wilson(k, n, z=Z95):
    ph = k / n
    d = 1.0 + z * z / n
    centre = (ph + z * z / (2 * n)) / d
    half = z / d * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))
    return [centre - half, centre + half]


def max_drawdown(rs):
    """Equity is the running sum of R. Peak starts at 0.0, so a losing
    opening counts against the path. Returns <= 0.0."""
    eq = 0.0
    peak = 0.0
    worst = 0.0
    for r in rs:
        eq += r
        if eq > peak:
            peak = eq
        d = eq - peak
        if d < worst:
            worst = d
    return worst


def percentile(sorted_xs, q):
    """Linear-interpolated percentile of an already-sorted list, q in [0,1]."""
    if not sorted_xs:
        return None
    if len(sorted_xs) == 1:
        return sorted_xs[0]
    pos = q * (len(sorted_xs) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_xs) - 1)
    frac = pos - lo
    return sorted_xs[lo] * (1 - frac) + sorted_xs[hi] * frac


# --------------------------------------------------------------------- tests

def t_win_rate(rs):
    n = len(rs)
    wins = sum(1 for r in rs if r > 0)
    wr = wins / n
    p = binom_two_sided(wins, n)
    ci = wilson(wins, n)
    verdict = "DIFFERS FROM CHANCE" if p < ALPHA else "INDISTINGUISHABLE FROM CHANCE"
    side = "above" if wr > 0.5 else "below"
    note = ("%d/%d wins, %s 50%%. Two-sided p=%.4f. A LOW win rate is not a "
            "fault — it is normal for trend systems. Judge money on "
            "TOTAL_R, not on this." % (wins, n, side, p))
    return {"test": "WIN_RATE", "n": n, "wins": wins, "win_rate": wr,
            "p_value": p, "ci95": ci, "verdict": verdict, "note": note}, INFO


def t_total_r_vs_zero(rs, rng):
    n = len(rs)
    total = math.fsum(rs)
    mean = total / n
    means = []
    for _ in range(BOOT_REPS):
        s = rng.choices(rs, k=n)
        means.append(math.fsum(s) / n)
    means.sort()
    ci = [percentile(means, 0.025), percentile(means, 0.975)]
    positive = ci[0] > 0.0
    verdict = "POSITIVE" if positive else "NOT DISTINGUISHABLE FROM ZERO"
    note = "CI on MEAN R per trade. If it straddles 0, total R is noise."
    return {"test": "TOTAL_R_VS_ZERO", "n": n, "total_R": total,
            "mean_R": mean, "mean_R_ci95": ci, "verdict": verdict,
            "note": note}, (PASS if positive else FAIL)


def t_drawdown_path(rs, rng, reps=DD_REPS):
    observed = max_drawdown(rs)
    shuffled = list(rs)
    sims = []
    worse = 0
    for _ in range(reps):
        rng.shuffle(shuffled)
        m = max_drawdown(shuffled)
        sims.append(m)
        if m <= observed:
            worse += 1
    sims.sort()
    med = percentile(sims, 0.5)
    p = worse / reps
    clustered = p < ALPHA
    verdict = "LOSSES ARE CLUSTERED" if clustered else "PATH IS TYPICAL"
    note = ("observed max DD %.2fR vs random-order median %.2fR. Only %.1f%% "
            "of random orderings were this bad or worse."
            % (observed, med, p * 100))
    return {"test": "DRAWDOWN_PATH", "reps": reps, "observed_mdd": observed,
            "random_median_mdd": med, "p_value": p, "verdict": verdict,
            "note": note}, (FAIL if clustered else PASS)


def t_placebo(rs, universe, rng, reps=PLACEBO_REPS):
    """Same trade COUNT, random entries drawn from the universe. THE KEY TEST."""
    n = len(rs)
    observed = math.fsum(rs)
    sims = []
    beat = 0
    for _ in range(reps):
        tot = math.fsum(rng.choices(universe, k=n))
        sims.append(tot)
        if tot >= observed:
            beat += 1
    sims.sort()
    p = beat / reps
    beats = p < ALPHA
    verdict = "BEATS RANDOM ENTRY" if beats else "DOES NOT BEAT RANDOM ENTRY"
    note = ("random entry matched or beat this result %.1f%% of the time"
            % (p * 100))
    return {"test": "PLACEBO", "n": n, "reps": reps,
            "observed_total_R": observed, "p_value": p,
            "random_median": percentile(sims, 0.5),
            "random_p95": percentile(sims, 0.95),
            "verdict": verdict, "note": note}, (PASS if beats else FAIL)


def t_multiplicity(rs, configs_tried):
    n = len(rs)
    wins = sum(1 for r in rs if r > 0)
    p_raw = binom_tail_ge(wins, n)
    p_bonf = min(1.0, p_raw * configs_tried)
    survives = p_bonf < ALPHA
    verdict = "SURVIVES the search" if survives else "DOES NOT SURVIVE the search"
    note = ('trying %d configs yields ~%d "significant" results at p<0.05 '
            "BY CHANCE ALONE" % (configs_tried, round(configs_tried * ALPHA)))
    return {"test": "MULTIPLICITY", "configs_tried": configs_tried,
            "p_raw": p_raw, "p_bonferroni": p_bonf, "verdict": verdict,
            "note": note}, (PASS if survives else FAIL)


# ----------------------------------------------------------------------- io

def read_col(path, col, what):
    if not os.path.exists(path):
        die("%s not found: %s" % (what, path))
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if rd.fieldnames is None:
            die("%s has no header row: %s" % (what, path))
        if col not in rd.fieldnames:
            die("%s has no column %r. columns present: %s"
                % (what, col, ",".join(rd.fieldnames)))
        out = []
        for i, row in enumerate(rd, start=2):
            raw = (row.get(col) or "").strip()
            if raw == "":
                continue
            try:
                out.append(float(raw))
            except ValueError:
                die("%s line %d: column %r is not a number: %r"
                    % (path, i, col, raw))
    if not out:
        die("%s: column %r is empty (0 usable rows): %s" % (what, col, path))
    return out


def die(msg):
    sys.stderr.write("nulltest: %s\n" % msg)
    raise SystemExit(2)


def emit(status, name, line):
    print("[%s] %-16s %s" % (status, name, line))


# --------------------------------------------------------------------- main

def run(a):
    rs = read_col(a.trades, a.col, "--trades")
    rng = random.Random(a.seed)
    n = len(rs)
    total = math.fsum(rs)

    print("n=%d   total R %+.3f   win rate %.1f%%   max DD %.2fR"
          % (n, total, 100.0 * sum(1 for r in rs if r > 0) / n, max_drawdown(rs)))

    tests = []

    t, st = t_win_rate(rs)
    tests.append(t)
    emit(st, "WIN_RATE", "%s (%d/%d, two-sided p=%.4f)"
         % (t["verdict"].lower(), t["wins"], n, t["p_value"]))

    t, st = t_total_r_vs_zero(rs, rng)
    tests.append(t)
    emit(st, "TOTAL_R_VS_ZERO", "mean-R 95%% CI = %+.3f .. %+.3f  -> %s"
         % (t["mean_R_ci95"][0], t["mean_R_ci95"][1], t["verdict"]))

    t, st = t_drawdown_path(rs, rng)
    tests.append(t)
    emit(st, "DRAWDOWN_PATH", "%.2fR vs random-order median %.2fR: %s (p=%.4f)"
         % (t["observed_mdd"], t["random_median_mdd"],
            t["verdict"].lower(), t["p_value"]))

    if a.universe:
        universe = read_col(a.universe, a.universe_col, "--universe")
        t, st = t_placebo(rs, universe, rng)
        tests.append(t)
        emit(st, "PLACEBO", "%s (p=%.4f, n_universe=%d)"
             % (t["verdict"].lower(), t["p_value"], len(universe)))
    else:
        emit(CANNOT, "PLACEBO", "needs --universe")

    if a.configs_tried is not None:
        t, st = t_multiplicity(rs, a.configs_tried)
        tests.append(t)
        emit(st, "MULTIPLICITY", "%s (p_raw=%.6g, bonferroni=%.6g over %d configs)"
             % (t["verdict"], t["p_raw"], t["p_bonferroni"], a.configs_tried))
    else:
        emit(CANNOT, "MULTIPLICITY", "needs --configs-tried")

    if not a.universe or a.configs_tried is None:
        print("CANNOT TELL IS NOT A PASS. The two tests that matter were "
              "not supplied their inputs.")

    out = {"label": a.label, "at": datetime.now(timezone.utc).isoformat(),
           "n": n, "total_R": total, "tests": tests}
    if a.json:
        d = os.path.dirname(os.path.abspath(a.json))
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
        print("json -> %s" % a.json)
    return 0


# ------------------------------------------------------------------ selftest

REFERENCE_CASES = [
    # (wins, n, p_two_sided, ci_lo, ci_hi, p_raw)  reference values
    # for the exact binomial and Wilson formulas
    (410, 774, 0.10571149173747808,
     0.4944925266894129, 0.5646454777577651, 0.05285574586873904),
    (939, 1741, 0.0011105188176326998, None, None, 0.0005552594088163499),
    (133, 277, 0.5480229576556952, None, None, None),
]


def selftest():
    fails = []

    def ck(name, ok, detail=""):
        print("  [%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
        if not ok:
            fails.append(name)

    print("A. reference values (deterministic formulas)")
    for wins, n, p2, lo, hi, praw in REFERENCE_CASES:
        got = binom_two_sided(wins, n)
        ck("binom_two_sided %d/%d" % (wins, n), abs(got - p2) < 1e-11,
           "got %.17g want %.17g" % (got, p2))
        if praw is not None:
            g = binom_tail_ge(wins, n)
            ck("binom_tail_ge %d/%d" % (wins, n), abs(g - praw) < 1e-11,
               "got %.17g want %.17g" % (g, praw))
        if lo is not None:
            c = wilson(wins, n)
            ck("wilson %d/%d" % (wins, n),
               abs(c[0] - lo) < 1e-12 and abs(c[1] - hi) < 1e-12,
               "got [%.17g, %.17g]" % (c[0], c[1]))

    print("B. max_drawdown on small known paths")
    ck("max_drawdown sign", max_drawdown([1.0, -3.0, 1.0]) == -3.0)
    ck("max_drawdown losing open", max_drawdown([-2.0, 5.0]) == -2.0)
    ck("max_drawdown all up", max_drawdown([1.0, 1.0, 1.0]) == 0.0)

    print("C. PLANTED FAULTS — the tool must go RED, not green")
    rng = random.Random(7)
    universe = [rng.gauss(0.0, 1.0) for _ in range(4000)]

    # C1 false-positive RATE. A single random 'strategy' crosses p<0.05
    # about 5% of the time BY CONSTRUCTION, so asserting that one draw is
    # never crowned is a badly specified check, not a strict one. Draw many
    # and hold the RATE to its nominal size.
    trials, crowned = 200, 0
    for i in range(trials):
        fake = rng.choices(universe, k=200)
        t, _ = t_placebo(fake, universe, random.Random(1000 + i), reps=400)
        if t["verdict"] == "BEATS RANDOM ENTRY":
            crowned += 1
    rate = crowned / trials
    ck("C1 false-positive rate on %d random strategies stays near 5%%" % trials,
       rate <= 0.12, "crowned %d/%d = %.1f%% (nominal 5%%)"
       % (crowned, trials, rate * 100))

    # C2 a real edge must be detected, or the test is decoration.
    edged = [x + 0.45 for x in rng.choices(universe, k=300)]
    t, _ = t_placebo(edged, universe, random.Random(1), reps=2000)
    ck("C2 a planted +0.45R edge IS detected",
       t["verdict"] == "BEATS RANDOM ENTRY", "p=%.4f" % t["p_value"])

    # C3 losses deliberately clustered at the front must be caught.
    clustered = [-1.0] * 40 + [0.5] * 200
    t, _ = t_drawdown_path(clustered, random.Random(1), reps=2000)
    ck("C3 planted loss cluster IS caught",
       t["verdict"] == "LOSSES ARE CLUSTERED", "p=%.4f" % t["p_value"])

    # C4 noise must not be called positive.
    noise = [rng.gauss(0.0, 1.0) for _ in range(400)]
    t, _ = t_total_r_vs_zero(noise, random.Random(1))
    ck("C4 zero-mean noise is NOT called positive",
       t["verdict"] == "NOT DISTINGUISHABLE FROM ZERO",
       "CI %+.3f..%+.3f" % tuple(t["mean_R_ci95"]))

    # C5 multiplicity must kill a p=0.01 result found after 108 tries.
    #     108 * 0.01 > 0.05, so it must NOT survive.
    lucky = [1.0] * 63 + [-1.0] * 37          # 63/100, p_raw ~ 0.006
    t, _ = t_multiplicity(lucky, 108)
    ck("C5 a lucky config does not survive 108 tries",
       t["verdict"] == "DOES NOT SURVIVE the search",
       "p_raw=%.5f bonf=%.4f" % (t["p_raw"], t["p_bonferroni"]))

    # C6 the same result with configs_tried=1 MUST survive, or C5 proved
    #     nothing about multiplicity and only that the tool always says no.
    t, _ = t_multiplicity(lucky, 1)
    ck("C6 the same result survives when only 1 config was tried",
       t["verdict"] == "SURVIVES the search",
       "bonf=%.5f" % t["p_bonferroni"])

    print("D. determinism — same seed twice, same number")
    a1, _ = t_placebo(edged, universe, random.Random(99), reps=500)
    a2, _ = t_placebo(edged, universe, random.Random(99), reps=500)
    ck("D1 seeded placebo is reproducible", a1["p_value"] == a2["p_value"])

    print("")
    if fails:
        print("SELFTEST FAILED: %d check(s) — %s" % (len(fails), ", ".join(fails)))
        return 1
    print("SELFTEST OK")
    return 0


def main():
    ap = argparse.ArgumentParser(
        description="Does this result beat luck? CANNOT TELL is not a pass.")
    ap.add_argument("--trades")
    ap.add_argument("--col", default="r_multiple")
    ap.add_argument("--universe")
    ap.add_argument("--universe-col", dest="universe_col", default="r_multiple")
    ap.add_argument("--configs-tried", dest="configs_tried", type=int)
    ap.add_argument("--label", default="unlabelled")
    ap.add_argument("--json")
    ap.add_argument("--seed", type=int, default=0,
                    help="RNG seed. Default 0 = reproducible. -1 = entropy.")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.trades:
        die("--trades is required (or use --selftest)")
    if a.seed == -1:
        a.seed = None
    return run(a)


if __name__ == "__main__":
    sys.exit(main())
