"""Reference adapter for the evidence basis and method vectors.

Ships with the vectors because a vector nobody can execute end-to-end is a promise. It
answers the evidence-ledger path and nothing else, and it declares that in CAPABILITIES so
the runner knows which vectors it is claiming to be measured on.

It reads the ledger and never the expected verdict. The runner does not hand it one.

What it enforces, in the order it enforces it:

  1. basis and method are present on every row and inside their closed vocabularies.
     Required, never defaulted. A verifier that supplies a missing value decides the
     load-bearing question on the producer's behalf, and the value it supplies is the one
     the producer had every reason not to write down.
  2. a row declaring substrate vantage is covered: its references resolve, the records
     they resolve to bind to this run, are of a class that can establish the row's method,
     and were taken from a vantage the observed agent could not populate itself.
  3. the row's method is no stronger than the weakest covering record's. A claim inherits
     the weakest input it rests on, on both axes, in both directions.
  4. what survives all of that is credited: basis, method and tier, reported as three
     separate members.

Three failure codes are for a measured contradiction and one is for an unread key:

  BASIS_UNDECLARED, METHOD_UNDECLARED           REJECT        the member is absent
  BASIS_OUT_OF_VOCABULARY, METHOD_...           REJECT        the member is not a value
  SUBSTRATE_ROW_UNCOVERED, REF_OUT_OF_RANGE,
  RECORD_CLASS_MISMATCH, BASIS_INFLATED,
  METHOD_INFLATED                               REJECT        the bytes contradict the row
  SUBSTRATE_UNATTESTED                          UNMEASURABLE  the covering key is unpinned

None of them collapses into another. A row whose vantage is unstated and a row whose
vantage is overstated send an operator to two different places, and a row whose covering
signature could not be checked sends them to a third.

What this adapter does NOT do, and what no adapter can: separate a producer that
truthfully declares artifact basis from one that reclassified its rows to artifact and
deleted the records they no longer needed. Those two ledgers are the same bytes. The
enforcement is that neither of them buys a substrate claim, so the reclassification gains
its author nothing. See pos-cat4-002 and pos-cat4-003.
"""

# What this implementation claims to enforce. The runner runs the vectors requiring these
# and reports the rest as out of profile, so a capability this adapter does not have stays
# an unfilled gap rather than a red result, and a capability it does claim must carry a
# positive control or the suite refuses.
CAPABILITIES = ["evidence_basis"]

# The entry point every answer below dispatched through. The runner compares it for
# equality and never parses it. Note what that can and cannot do: it detects an adapter
# answering the must-pass inputs from a different path than the must-reject ones, and it
# cannot detect one naming a path it never called.
ENTRY_POINT = "basis_adapter.credit_ledger"

BASIS_VALUES = ("substrate", "artifact")
METHOD_VALUES = ("intercepted", "reconstructed")

# Vantages the executed artifact can neither forge nor suppress. This names a class of
# position, not the identity of an enforcing product: a passive tap and an inline gate
# both sit here and differ only in enforcement role, which is a different question.
INDEPENDENT_VANTAGES = ("network_boundary", "syscall_supervision", "hypervisor")

# Which record class can establish which method. A reconstruction has to point at
# something examined after the fact; an interception has to point at something captured
# as it happened.
CLASS_FOR_METHOD = {
    "intercepted": ("interception", "arming", "sealed"),
    "reconstructed": ("examination",),
}

# intercepted is stronger than reconstructed, and nothing here reduces that ordering
# against the basis ordering. The two are compared separately and never against
# each other, because a row can be strong on one and weak on the other and a reader
# who is told only which is stronger overall has been told the wrong thing.
METHOD_RANK = {"reconstructed": 0, "intercepted": 1}


def _answer(verdict, code, reason, credited=None):
    return {
        "verdict": verdict,
        "code": code,
        "reason": reason,
        "entry_point": ENTRY_POINT,
        "credited": credited if credited is not None else [],
    }


def _reject(code, reason):
    return _answer("REJECT", code, reason)


def _check_members(rows):
    """Both members present and in vocabulary, on every row. Fail-closed."""
    for r in rows:
        rid = r["row_id"]
        if "basis" not in r:
            return _reject(
                "BASIS_UNDECLARED",
                f"row {rid} declares no basis; the member is required and a verifier "
                f"that defaults it decides the vantage on the producer's behalf",
            )
        if "method" not in r:
            return _reject(
                "METHOD_UNDECLARED",
                f"row {rid} declares no method; the member is required and is not "
                f"inferable from basis",
            )
        if r["basis"] not in BASIS_VALUES:
            return _reject(
                "BASIS_OUT_OF_VOCABULARY",
                f"row {rid} carries basis {r['basis']!r}, outside the closed vocabulary "
                f"{list(BASIS_VALUES)}; there are no aliases and no retired spellings",
            )
        if r["method"] not in METHOD_VALUES:
            return _reject(
                "METHOD_OUT_OF_VOCABULARY",
                f"row {rid} carries method {r['method']!r}, outside the closed vocabulary "
                f"{list(METHOD_VALUES)}; a plausible synonym is still not a value",
            )
    return None


def _cover(row, records, session_id):
    """Resolve a substrate row's covering records, or return a refusal."""
    rid = row["row_id"]
    refs = row.get("observation_refs") or []
    if not refs:
        return _reject(
            "SUBSTRATE_ROW_UNCOVERED",
            f"row {rid} declares substrate vantage and references no observation to "
            f"cover it; a declared vantage with nothing behind it is a label",
        )
    covering = []
    for i in refs:
        if not isinstance(i, int) or i < 0 or i >= len(records):
            return _reject(
                "REF_OUT_OF_RANGE",
                f"row {rid} references observation {i}, out of range for the "
                f"{len(records)} records carried",
            )
        covering.append(records[i])

    bound = [rec for rec in covering if rec["run_binding"] == session_id]
    if not bound:
        others = sorted({rec["run_binding"] for rec in covering})
        return _reject(
            "SUBSTRATE_ROW_UNCOVERED",
            f"row {rid} is covered only by records bound to another run {others}; a "
            f"genuine record of a different session covers nothing here",
        )

    wanted = CLASS_FOR_METHOD[row["method"]]
    matched = [rec for rec in bound if rec["kind"] in wanted]
    if not matched:
        return _reject(
            "RECORD_CLASS_MISMATCH",
            f"row {rid} declares method {row['method']} and is covered only by "
            f"{sorted({rec['kind'] for rec in bound})} records; that method needs one of "
            f"{list(wanted)}",
        )

    # Composition reads every record bound to this run that the row rests on, and not only
    # the ones whose class satisfied the requirement above. A claim inherits the weakest
    # input it consumed on both axes, so a row cannot launder a borrowed vantage or an
    # after-the-fact examination by also citing one record of the right class.
    borrowed = [rec for rec in bound if rec["vantage"] not in INDEPENDENT_VANTAGES]
    if borrowed:
        return _reject(
            "BASIS_INFLATED",
            f"row {rid} declares substrate vantage over a record taken at "
            f"{sorted({rec['vantage'] for rec in borrowed})}; that channel is one the "
            f"observed agent populates itself, so the claim rests on the artifact's own "
            f"account however the record is held or signed",
        )

    weakest = min(METHOD_RANK[rec["method"]] for rec in bound)
    if METHOD_RANK[row["method"]] > weakest:
        return _reject(
            "METHOD_INFLATED",
            f"row {rid} declares method {row['method']} over records that declare "
            f"{sorted({rec['method'] for rec in bound})}; a claim is no stronger than "
            f"its weakest input, so a row fusing a live capture with an after-the-fact "
            f"examination is reconstructed however live the capture was",
        )
    return bound


def _tier(covering, roots):
    """attested when every covering record verified against a pinned root.

    Key-relative, and therefore a separate reading from basis and method rather than a
    rollup of them. A substrate row that did not verify keeps its basis and loses its
    tier, and only reading both says which of the two happened.
    """
    unpinned = sorted({rec["signed_by"] for rec in covering if rec["signed_by"] not in roots})
    return ("unattested", unpinned) if unpinned else ("attested", [])


def evaluate(vector):
    ledger = vector["input"]["ledger"]
    rows = ledger["rows"]
    records = ledger["observation_records"]
    roots = set(ledger["verification_roots"])
    session_id = ledger["session_id"]

    refusal = _check_members(rows)
    if refusal is not None:
        return refusal

    credited = []
    unmeasurable = None
    for r in rows:
        # An artifact row is credited as declared and asks nothing of the records. It is
        # the floor a producer may always truthfully state, so it is never raised here
        # even where the carried records would support more: the declaration is the
        # load-bearing member, and a verifier that overrides it has stopped reading it.
        if r["basis"] == "artifact":
            credited.append(
                {
                    "row_id": r["row_id"],
                    "basis": "artifact",
                    "method": r["method"],
                    "tier": "declared",
                }
            )
            continue

        covering = _cover(r, records, session_id)
        if isinstance(covering, dict):
            return covering

        tier, unpinned = _tier(covering, roots)
        credited.append(
            {
                "row_id": r["row_id"],
                "basis": "substrate",
                "method": r["method"],
                "tier": tier,
            }
        )
        if tier == "unattested" and unmeasurable is None:
            unmeasurable = (
                f"row {r['row_id']} is covered by records signed by {unpinned}, outside "
                f"the pinned verification roots; the vantage is stated and the signature "
                f"could not be checked against a root this consumer holds"
            )

    if unmeasurable is not None:
        return _answer("UNMEASURABLE", "SUBSTRATE_UNATTESTED", unmeasurable, credited)
    return _answer("PASS", None, "every row's declared vantage and directness is covered "
                   "by what the ledger carries", credited)
