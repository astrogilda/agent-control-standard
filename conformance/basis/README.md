# Evidence basis and method conformance vectors

Twenty-one vectors over the two axes an evidence ledger row declares about the
observation behind it: `basis`, the vantage the observation was taken from, and
`method`, its directness in time. Twelve are refusals, nine are positive controls, and
all twenty-one are scoped to a declared `evidence_basis` capability so that an
implementation without one reports an unfilled gap instead of a red result.

Everything here is self-contained: the vectors, the schema they validate against, a
reference adapter that answers them, the runner that scores them, a digest manifest that
pins them, and a set of negative controls that prove the scoring can fail.

```
python conformance/basis/runner.py --adapter conformance/basis/basis_adapter.py
python conformance/basis/selftest.py
```

## What the two axes are for

The witness-scope column says who holds a record. It does not say whether the record is
forgeable by the party it describes. External custody of a signed head is still that
signer's own account of itself: scope moved, forgeability did not. `basis` carries the
second question and `method` carries a third, and the three are separate columns because
a row can be strong on one and weak on another.

-   `basis: substrate` — every input the claim rests on was obtained at a vantage the
    observed agent could neither forge nor suppress: a network boundary, syscall
    supervision, a hypervisor's read of guest state. This names a class of position, not
    a product. A passive tap and an inline gate both sit here.
-   `basis: artifact` — at least one input derives from a channel the observed agent
    populates itself: its own logs, its own spans, its own exit status. Testimony about
    an event rather than the event.
-   `method: intercepted` — the claim rests on events captured as they occurred.
-   `method: reconstructed` — the claim derives from state examined after the fact.

Both compose by weakest input. A state diff computed by trusted machinery over the
agent's own logs is `artifact` however trusted the machinery, because the agent could
have populated what the machinery read without performing the event. A row that fuses a
live capture with an after-the-fact examination is `reconstructed` however live the
capture was.

## The grid

|  | `method: intercepted` | `method: reconstructed` |
|---|---|---|
| **`basis: substrate`** | Legal, strongest. Needs a covering interception. `pos-cat2-001`, `pos-cat4-001` | Legal. A hypervisor snapshot diff. Needs a covering examination. `pos-cat3-002` |
| **`basis: artifact`** | Legal. A span the runtime emitted as the event happened: live and self-reported at once. `pos-cat3-003` | Legal, weakest. A diff over the agent's own logs. |

All four cells are legal and each is reachable by an honest producer. Nothing in the
grid is a contradiction, which is the point: the contradictions are between a row's
declaration and the records the ledger carries, never between the two members
themselves.

Two cells sit outside the grid rather than inside it. A missing or out-of-vocabulary
member is fail-closed on both axes: the row's vantage is unknown, so it can strengthen
nothing (`neg-cat1-001` to `neg-cat1-004`). And a substrate row whose covering records
are signed outside the consumer's pinned roots is neither well formed and credited nor
malformed: it is carried, unverified, and reported as unmeasurable (`neg-cat4-001`).
That last one is why `tier` is a third reading rather than a rollup. A substrate row
that did not verify keeps its basis and loses its tier, and only reading both says which
of those two things happened.

## The case the corpus cannot detect, and states instead

A party holding the enclosing envelope key but not the substrate observation key can
reclassify every row to `artifact`, drop the observation records those rows no longer
need, and emit a ledger that is well formed, carries no substrate evidence, and is
byte-identical to what an honest producer with no substrate vantage emits from the same
configuration. No function of the carried bytes separates the two, and refusing both
would remove the honest producer along with the attacker.

So the corpus does not ask a verifier to separate them. `pos-cat4-002` is the honest
producer and `pos-cat4-003` is the reclassifier, their inputs are byte-identical by
construction, and both MUST be credited `artifact` throughout. The reclassification is
answered by being worthless rather than by being caught: the attacker paid the substrate
claim to make the records go away, which is the only thing the declaration was ever
protecting.

The runner enforces the limit in both directions. It refuses the suite if the two inputs
ever stop being byte-identical, and it fails an implementation that answers them
differently. A contributor who wants the corpus to catch the reclassifier will reach for
a tell in the attacker's ledger; that edit makes the suite claim a discrimination no
verifier deployed against real statements can perform, and `selftest.py` proves it is
refused.

This is what makes the per-row declaration load-bearing and therefore what makes it
REQUIRED rather than advisory. The declaration is the only place the distinction lives.
Default it and there is nothing left.

## Failure codes

| Code | Verdict | Meaning |
|---|---|---|
| `BASIS_UNDECLARED` | REJECT | The row carries no `basis`. Required, never defaulted: a verifier that supplies the value decides the question on the producer's behalf, and supplies the one the producer had every reason not to write. |
| `METHOD_UNDECLARED` | REJECT | The row carries no `method`. Not inferable from `basis`. |
| `BASIS_OUT_OF_VOCABULARY` | REJECT | `basis` is outside the closed two-value vocabulary. No aliases, no retired spellings. |
| `METHOD_OUT_OF_VOCABULARY` | REJECT | `method` is outside its vocabulary. A plausible synonym is still not a value. |
| `SUBSTRATE_ROW_UNCOVERED` | REJECT | A substrate row references no observation, or only observations bound to another run. |
| `REF_OUT_OF_RANGE` | REJECT | An observation reference does not index the carried records. |
| `RECORD_CLASS_MISMATCH` | REJECT | The covering records are of a class that cannot establish the row's declared method. |
| `BASIS_INFLATED` | REJECT | A substrate row rests on a channel the observed agent populates itself. |
| `METHOD_INFLATED` | REJECT | The row's method is stronger than the weakest covering record's. |
| `SUBSTRATE_UNATTESTED` | UNMEASURABLE | The covering records verified against no pinned root. Nothing is malformed and nothing is verified. |

None collapses into another. A row whose vantage is unstated, a row whose vantage is
overstated, and a row whose covering signature could not be checked send an operator to
three different places.

## What the vectors cover

| Vector | What it is |
|---|---|
| `neg-cat1-001` | `method` present, `basis` absent. |
| `neg-cat1-002` | `basis` present, `method` absent. The same rule on the other axis, because neither is inferable from the other. |
| `neg-cat1-003` | The retired spelling `substrate_observed`. A value two conformant verifiers would disagree about is not a value. |
| `neg-cat1-004` | `method: live`, the obvious synonym. The fail-closed arm fires on a plausible value exactly as on an absurd one. |
| `pos-cat1-001` | Control: both members present, both weak, no substrate claim. A verifier refusing every row that mentions `basis` scores like one that refuses everything without this. |
| `neg-cat2-001` | Substrate declared on a ledger carrying no records at all. The reclassification run backwards: dropping the records and keeping the strong label is a contradiction in the bytes. |
| `neg-cat2-002` | An observation reference past the end of the records. Present, which is what a check that counts references rather than resolving them would measure. |
| `neg-cat2-003` | A reconstructed row covered only by an interception. Real, signed, run-bound, and the wrong class for the claim. |
| `neg-cat2-004` | A substrate row covered only by a record the runtime emitted about itself. Every structural check passes and the vantage is still the observed agent's own. |
| `pos-cat2-001` | Control: the same row with the record taken at a network boundary. Separates a verifier that reads the vantage from one that refuses every substrate claim. |
| `neg-cat3-001` | An intercepted row covering itself with one interception and one examination. The class requirement is satisfied, and the claim still fuses live capture with after-the-fact state. |
| `neg-cat3-002` | Two rows at identical EXTERNAL scope: a transcript recorded on the wire, and one the emitter produced and handed over, declared substrate on the strength of who holds it now. |
| `pos-cat3-001` | Control: the same two EXTERNAL rows declared honestly, and credited differently. This is the vector that fails a verifier deriving vantage from custody. |
| `pos-cat3-002` | Control: substrate and reconstructed together. A hypervisor read is not weakened by happening after the run, and a verifier treating the pair as one ordering refuses this legal cell. |
| `pos-cat3-003` | Control: artifact and intercepted together. Live and self-reported at once, which is the cell that makes a single strength value impossible. |
| `neg-cat4-001` | A correctly covered substrate row signed outside the pinned roots. Absence of measurement is never a pass, and its code differs from a measured contradiction. |
| `neg-cat4-002` | A covering record bound to another session. Genuine, signed, trusted, and a record of some other run. A check that resolves the reference and stops has passed this. |
| `pos-cat4-001` | Control: the same row with the key pinned. Without it, a verifier reporting every substrate row unmeasurable scores like one that checks. |
| `pos-cat4-004` | Control: an artifact row on a ledger carrying a genuine interception. Under-declaring is always permitted, and a verifier that raises the row has stopped reading the declaration. |
| `pos-cat4-002` | Control: the honest producer with no substrate vantage. Refusing it would remove the honest producer along with the attacker. |
| `pos-cat4-003` | Control: the reclassifier, byte-identical to the row above and credited identically. The pair states a limit rather than claiming a detection. |

## The two axes are never reduced to one

Nothing in the schema, the vectors or the runner combines `basis` and `method` into a
strength, a rank, a score or a tier ordering. A reduction over the two cannot say which
axis is weak, and which one is weak is the entire question: `pos-cat3-002` and
`pos-cat3-003` occupy the two middle cells and a faithful reduction gives them the same
value while they differ on everything a reader needs.

The runner refuses an adapter whose credited rows do not carry `basis` and `method` as
two readable members, on the shape of the answer rather than on any disagreement about a
value. `selftest.py` includes an adapter that gets every verdict, code and reason right
and reports one honestly-computed strength in place of the pair. It is refused.

## Capability profiles

A vector declares what it needs:

```json
"requires": ["evidence_basis"]
```

An implementation declares what it has, either in the adapter as `CAPABILITIES` or on
the command line as `--profile`. The runner runs the vectors inside the profile and
reports the rest as out of profile. There is no third state: an adapter that declares
nothing and is given no profile is a fatal error rather than a silent run of everything,
because a profile inferred from the vectors would mean every implementation claims every
capability the suite happens to ship.

The flag is not a way to opt out of being measured. A capability inside the profile that
no positive control exercises fails the suite outright.

## The adapter contract

```python
CAPABILITIES = ["evidence_basis"]

def evaluate(question) -> {"verdict": "PASS|REJECT|UNMEASURABLE",
                           "code": str | None,
                           "reason": str,
                           "entry_point": str,
                           "credited": [{"row_id": str, "basis": str,
                                         "method": str, "tier": str}]}
```

The adapter is handed the vector's `id`, `category` and `input`. It is not handed
`expected` or `positive_control`. Those stay with the runner, so an adapter that would
derive its answer from the expected verdict has nothing to derive it from, and that
entire family of tautological adapters stops being detectable-in-principle and starts
being impossible.

`credited` is what the ledger buys once the verifier has decided it is well formed. A
verdict alone cannot distinguish a substrate claim from an artifact one, which is why it
is not enough to return one. It is compared member by member and never as a whole.

`entry_point` names the production path the answer came through. The runner compares it
for equality and never parses or interprets it, because an adapter names its own entry
points and a runner that recognises particular names holds an opinion about adapter
internals and stops working for the next implementer. Be precise about what that buys:
it catches an adapter answering the must-pass inputs from one path and the must-reject
inputs from another, and it cannot catch one naming a path it never called. An absent or
blank value is a refusal rather than a pass, because empty equals empty and the check
would otherwise hold vacuously in exactly the case it exists to fire on.

## Negative controls

`selftest.py` is the reason to believe any of the above. It runs twenty-five cases: one
that must pass, seven fake adapters that must be refused, thirteen single-line mutants of
the reference adapter that must be killed, a capability declared with no positive
control, a vector file edited away from its pinned digest, an indistinguishable pair
edited apart, and the same relocation with no edit so the pair control is known to
measure the pair rather than the copying.

Two mutants are the ones the corpus exists for. `drop_the_vantage_check` is a verifier
that has stopped distinguishing `basis`: it resolves every reference, matches every
class, verifies every signature, and credits a substrate claim to a record the observed
agent emitted about itself. It is killed by `neg-cat2-004` and `neg-cat3-002`.
`credit_basis_from_witness_scope` reads custody where it should read vantage and cannot
tell a transcript recorded on the wire from one the emitter handed over. It is killed by
`pos-cat3-001`, `pos-cat4-004`, and both members of the indistinguishable pair.

A suite only ever run against an implementation that passes it has not been shown to
discriminate, and a gate that has never been observed to fail is indistinguishable from
one that is not running.

## Pinning

`MANIFEST.json` carries a SHA-256 for every file here, and the runner refuses a vector
file whose digest does not match. A suite that can be edited between publication and use
proves nothing about the implementation that ran it. Regenerate the manifest
deliberately, in the same commit as the change it covers.
