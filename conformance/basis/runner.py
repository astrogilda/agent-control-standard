#!/usr/bin/env python3
"""Capability-scoped conformance runner for the evidence basis and method vectors.

Runs one implementation adapter against a vector suite and refuses on:

  - any verdict, failure-code or reason mismatch, positive controls included;
  - any per-row credit mismatch on basis, on method, or on tier, compared as three
    separate members;
  - any adapter answer whose credited rows do not carry basis and method as two readable
    members, whatever else they carry;
  - any category, inside the declared profile, that carries no positive control;
  - any capability declared in the profile that no positive control exercises;
  - any adapter answer naming no entry point, or naming an empty one;
  - any category whose positive controls resolved through a different entry point than
    its negative vectors;
  - any declared indistinguishable pair whose inputs are not byte-identical, or whose
    answers differ.

Four properties are worth stating plainly, because a runner that overstates what it
checks is worse than one that checks less.

The adapter never sees the answer key. It is handed the vector's id, category and input,
and nothing else. `expected`, `credited` and `positive_control` stay with the runner. An
adapter that derives its answer from the expected verdict therefore cannot answer at all,
which removes that whole family of tautological adapters rather than trying to detect one.

The entry point is compared for equality and never parsed. An adapter names its own entry
points, so the moment a runner recognises particular names it holds an opinion about
adapter internals and stops working for the next implementer. The predicate is sameness of
path, not identity of path. What this catches is an adapter answering the must-pass inputs
from one path and the must-reject inputs from another. What it cannot catch is an adapter
naming a path it never called.

Basis and method are compared as two members and never reduced to one. This is not a
stylistic preference. A verifier that has stopped telling the two axes apart still emits a
combined value that matches, because the combination is where the information was lost; it
is the separate members that go wrong and can be seen to. For the same reason the runner
refuses an answer that reports a single strength, rank or tier in place of the pair, even
when that answer would otherwise agree with every expectation in the suite.

A declared indistinguishable pair is a limit the suite states about itself. Two ledgers
the specification says no verifier can separate must be carried as byte-identical inputs
and must receive equal answers. The check exists so the corpus cannot quietly acquire a
discrimination the mechanism does not have: an editor who makes one member of the pair
differ in order to "catch" the attacker breaks the suite instead of improving it.

Usage:
    python runner.py --adapter path/to/adapter.py [--profile evidence_basis]
                     [--vectors vectors/basis_vectors.json]
"""
import argparse
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
MANIFEST = HERE / "MANIFEST.json"

EXIT_OK = 0
EXIT_FAILURES = 1
EXIT_SUITE_INVALID = 2

# The two members a credited row must carry separately. Named here once so that the
# refusal below and the comparison below cannot drift apart into a runner that demands
# the pair and then scores something else.
AXES = ("basis", "method")


def load_adapter(path: Path):
    # An adapter spanning several files must be able to import its siblings.
    sys.path.insert(0, str(path.resolve().parent))
    spec = importlib.util.spec_from_file_location("acs_basis_adapter", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "evaluate"):
        sys.exit(f"FATAL: adapter {path} exposes no evaluate(vector)")
    return mod


def verify_digest(path: Path) -> str | None:
    """Return a complaint when the file does not match its pinned digest.

    A vector suite that can be edited between publication and use proves nothing about the
    implementation that ran it. Absent manifest entries are a refusal, never a pass.
    """
    if not MANIFEST.exists():
        return f"no manifest at {MANIFEST}; the suite is unpinned"
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    name = path.resolve().name
    pinned = entries.get(name)
    if pinned is None:
        return f"{name} is not pinned in {MANIFEST.name}"
    actual = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != pinned:
        return f"{name} digest {actual} does not match pinned {pinned}"
    return None


def is_positive_control(vector) -> bool:
    """A declared flag is not a positive control; only an expected PASS is.

    One definition, so that every site deciding which vectors are the controls decides
    alike. Counting them in one place and bucketing them in another is how a suite ends up
    certifying a category that holds no must-pass input.
    """
    return bool(vector.get("positive_control")) and vector["expected"]["verdict"] == "PASS"


def resolve_profile(args, adapter) -> list[str]:
    """The capabilities an implementation claims to have.

    Given explicitly, or read from the adapter. Never inferred from the vectors: inferring
    it would mean every implementation declares every capability the suite happens to
    ship, which is the opposite of what the flag is for.
    """
    if args.profile is not None:
        return [c.strip() for c in args.profile.split(",") if c.strip()]
    declared = getattr(adapter, "CAPABILITIES", None)
    if declared is None:
        sys.exit(
            "FATAL: adapter declares no CAPABILITIES and no --profile was given. "
            "An undeclared profile is not an empty one, and guessing it would run "
            "vectors against a capability the implementation never claimed."
        )
    return list(declared)


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def check_pairs(vectors) -> list[str]:
    """Every declared indistinguishable pair resolves and is byte-identical on input."""
    by_id = {v["id"]: v for v in vectors}
    complaints = []
    for v in vectors:
        other_id = v.get("indistinguishable_from")
        if other_id is None:
            continue
        other = by_id.get(other_id)
        if other is None:
            complaints.append(f"{v['id']} names {other_id}, which is not in the suite")
            continue
        if canonical(v["input"]) != canonical(other["input"]):
            complaints.append(
                f"{v['id']} and {other_id} are declared indistinguishable and their "
                f"inputs differ. The pair exists to record that no verifier can separate "
                f"them; an input that differs makes the suite claim a discrimination the "
                f"mechanism does not have."
            )
    return complaints


def ask(adapter, vector):
    """Hand the adapter the question without the answer."""
    question = {"id": vector["id"], "category": vector["category"], "input": vector["input"]}
    return adapter.evaluate(question) or {}


def credit_complaint(out, expected_credit):
    """Compare the credited rows member by member, never as a combined value."""
    got = out.get("credited")
    if not isinstance(got, list):
        return "adapter reported no credited rows; a verdict alone does not say what the ledger buys"
    for entry in got:
        if not isinstance(entry, dict):
            return f"credited entry {entry!r} is not an object"
        missing = [a for a in AXES if a not in entry]
        if missing:
            # A combined strength, rank or score in place of the pair is refused here even
            # when it would agree with the suite, because the combination is exactly where
            # the information about which axis is weak was lost.
            return (
                f"credited row {entry.get('row_id')!r} carries no {missing}; basis and "
                f"method are reported separately or not at all, and a single reduced "
                f"value cannot say which axis is weak"
            )
    if expected_credit is None:
        return None
    got_by_row = {e.get("row_id"): e for e in got}
    for exp in expected_credit:
        rid = exp["row_id"]
        actual = got_by_row.get(rid)
        if actual is None:
            return f"no credit reported for row {rid!r}"
        for member in ("basis", "method", "tier"):
            if actual.get(member) != exp[member]:
                return (
                    f"row {rid} credited {member} {actual.get(member)!r} != expected "
                    f"{exp[member]!r}"
                )
    extra = sorted(set(got_by_row) - {e["row_id"] for e in expected_credit})
    if extra:
        return f"credit reported for rows the vector does not carry: {extra}"
    return None


def check_vector(adapter, vector, entry_points, answers):
    """Return a complaint string, or None when the vector conforms."""
    try:
        out = ask(adapter, vector)
    except Exception as e:  # noqa: BLE001 - an adapter crash is a failure, never a skip
        return f"adapter raised {type(e).__name__}: {e}"
    answers[vector["id"]] = out

    ep = out.get("entry_point")
    if not isinstance(ep, str) or not ep.strip():
        # Empty equals empty, so an absent value would satisfy the equality check below
        # while measuring no path at all.
        return "adapter reported no entry point; the equality check would hold vacuously"
    entry_points[vector["category"]]["pos" if is_positive_control(vector) else "neg"].add(ep)

    exp = vector["expected"]
    if out.get("verdict") != exp["verdict"]:
        return f"verdict {out.get('verdict')!r} != expected {exp['verdict']!r}"
    if out.get("code") != exp.get("code"):
        return f"code {out.get('code')!r} != expected {exp.get('code')!r}"
    reason = (out.get("reason") or "").lower()
    for needle in exp.get("reason_must_mention", []):
        if needle.lower() not in reason:
            return f"reason does not mention {needle!r}: {reason[:120]!r}"
    # Credit is checked on every non-REJECT answer. A rejected ledger is invalid and buys
    # nothing, so there is nothing to credit and nothing to compare.
    if exp["verdict"] != "REJECT":
        return credit_complaint(out, exp.get("credited"))
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True, type=Path)
    ap.add_argument("--vectors", type=Path, default=HERE / "vectors" / "basis_vectors.json")
    ap.add_argument(
        "--profile",
        help="comma-separated capabilities this implementation claims; "
        "defaults to the adapter's CAPABILITIES",
    )
    args = ap.parse_args()

    complaint = verify_digest(args.vectors)
    if complaint:
        print(f"SUITE INVALID: {complaint}")
        return EXIT_SUITE_INVALID

    vectors = json.loads(args.vectors.read_text(encoding="utf-8"))["vectors"]

    pair_complaints = check_pairs(vectors)
    if pair_complaints:
        print("SUITE INVALID: declared indistinguishable pairs do not hold:")
        for line in pair_complaints:
            print(f"  {line}")
        return EXIT_SUITE_INVALID

    adapter = load_adapter(args.adapter)
    profile = set(resolve_profile(args, adapter))

    in_profile, out_of_profile = [], []
    for v in vectors:
        needed = set(v.get("requires", []))
        (in_profile if needed <= profile else out_of_profile).append(v)

    # A declared capability with no positive control fails loudly. A capability an
    # implementation does not claim is silent, which is the whole point of the flag: a
    # declared gap stops being prose and an undeclared one stops being an excuse.
    uncontrolled = sorted(
        c
        for c in profile
        if not any(c in set(v.get("requires", [])) for v in in_profile if is_positive_control(v))
    )
    if uncontrolled:
        print(f"SUITE INVALID: capabilities declared with no positive control: {uncontrolled}")
        print("A capability certified only by refusals cannot be told from one that refuses everything.")
        return EXIT_SUITE_INVALID

    cats = defaultdict(lambda: {"neg": 0, "pos": 0})
    for v in in_profile:
        cats[v["category"]]["pos" if is_positive_control(v) else "neg"] += 1
    missing = [c for c, k in sorted(cats.items()) if k["pos"] == 0]
    if missing:
        print(f"SUITE INVALID: categories without a positive control: {missing}")
        return EXIT_SUITE_INVALID

    failures = []
    entry_points = defaultdict(lambda: {"pos": set(), "neg": set()})
    answers = {}
    for v in in_profile:
        complaint = check_vector(adapter, v, entry_points, answers)
        if complaint:
            failures.append((v["id"], complaint))

    # Byte-identical inputs must receive equal answers. A deterministic adapter satisfies
    # this for free, which is the point: the requirement is on the suite and on any
    # implementation tempted to reach outside the carried bytes for a tiebreak.
    for v in in_profile:
        other_id = v.get("indistinguishable_from")
        if other_id is None or other_id not in answers or v["id"] not in answers:
            continue
        if canonical(answers[v["id"]]) != canonical(answers[other_id]):
            failures.append(
                (
                    v["id"],
                    (
                        f"answered differently from {other_id} on a byte-identical "
                        f"input; the two ledgers carry the same bytes, so a "
                        f"difference is a tiebreak taken from outside them"
                    ),
                )
            )

    for c, k in sorted(entry_points.items()):
        if k["pos"] and k["neg"] and k["pos"] != k["neg"]:
            failures.append(
                (
                    f"cat{c}",
                    (
                        f"positive controls resolved through {sorted(k['pos'])} but "
                        f"negative vectors through {sorted(k['neg'])}; the gate "
                        f"certified a different code path than the one negatively "
                        f"tested"
                    ),
                )
            )

    print(
        f"{len(in_profile) - len(failures)}/{len(in_profile)} vectors conform "
        f"({sum(k['pos'] for k in cats.values())} positive controls across "
        f"{len(cats)} categories, profile {sorted(profile)})"
    )
    for v in out_of_profile:
        print(f"  OUT OF PROFILE {v['id']}: requires {sorted(set(v.get('requires', [])) - profile)}")
    for vid, why in failures:
        print(f"  FAIL {vid}: {why}")
    return EXIT_FAILURES if failures else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
