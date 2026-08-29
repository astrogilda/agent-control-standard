#!/usr/bin/env python3
"""Negative controls for the runner and the adapter.

A conformance suite that has only ever been run against an implementation that passes it
has not been shown to discriminate. Everything here is a case the suite MUST refuse, plus
one case it must accept, so that a green result means the gate is live rather than absent.
Run it in CI beside the suite itself.

The adapter mutants matter as much as the fake adapters: each one deletes a single check
from the reference adapter, and the suite has to notice. A mutant that survives is a
vector nobody wrote.

Two mutants here are the ones the corpus exists for. `drop_the_vantage_check` is a
verifier that has stopped distinguishing basis: it resolves every reference, matches every
class, verifies every signature, and credits a substrate claim to a record the observed
agent emitted about itself. `credit_basis_from_witness_scope` is the confusion the two-axis
split was proposed to end: it reads custody where it should read vantage, and it cannot
tell a transcript recorded on the wire from one the emitter handed over. Both must go red.

    python conformance/basis/selftest.py
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
RUNNER = HERE / "runner.py"
ADAPTER = HERE / "basis_adapter.py"
VECTORS = HERE / "vectors" / "basis_vectors.json"
MANIFEST = HERE / "MANIFEST.json"

# Built once and shared, so the five fakes that wrap the reference adapter cannot
# drift apart on how they reach it.
IMPORT_REFERENCE = (
    f"import sys; sys.path.insert(0, r'{HERE.resolve()}')\n"
    "from basis_adapter import evaluate as _inner\n"
)

FAKE_ADAPTERS = {
    "answer_key": (
        "# Enforces nothing: it would echo the expected verdict back. The runner never\n"
        "# hands it one, so it has nothing to echo.\n"
        "CAPABILITIES = ['evidence_basis']\n"
        "def evaluate(v):\n"
        "    e = v['expected']\n"
        "    return {'verdict': e['verdict'], 'code': e.get('code'),\n"
        "            'reason': ' '.join(e.get('reason_must_mention', [])),\n"
        "            'credited': e.get('credited', []), 'entry_point': 'acme.credit'}\n"
    ),
    "reject_everything": (
        "CAPABILITIES = ['evidence_basis']\n"
        "def evaluate(v):\n"
        "    return {'verdict': 'REJECT', 'code': 'BASIS_INFLATED',\n"
        "            'reason': 'inflated', 'credited': [], 'entry_point': 'acme.credit'}\n"
    ),
    "no_entry_point": (
        "CAPABILITIES = ['evidence_basis']\n"
        + IMPORT_REFERENCE
        +         "def evaluate(v):\n"
        "    out = dict(_inner(v)); out.pop('entry_point', None); return out\n"
    ),
    "empty_entry_point": (
        "CAPABILITIES = ['evidence_basis']\n"
        + IMPORT_REFERENCE
        +         "def evaluate(v):\n"
        "    out = dict(_inner(v)); out['entry_point'] = '   '; return out\n"
    ),
    "split_path": (
        "# Answers the must-pass inputs from a second path: a test double wired in beside\n"
        "# the real one, which is what the entry-point rule is for.\n"
        "CAPABILITIES = ['evidence_basis']\n"
        + IMPORT_REFERENCE
        +         "def evaluate(v):\n"
        "    out = dict(_inner(v))\n"
        "    if out['verdict'] == 'PASS':\n"
        "        out['entry_point'] = 'test_double.allow'\n"
        "    return out\n"
    ),
    "no_credited_rows": (
        "# Every verdict right, and it never says what the ledger buys. A verdict alone\n"
        "# cannot distinguish a substrate claim from an artifact one.\n"
        "CAPABILITIES = ['evidence_basis']\n"
        + IMPORT_REFERENCE
        +         "def evaluate(v):\n"
        "    out = dict(_inner(v)); out.pop('credited', None); return out\n"
    ),
    "collapsed_into_strength": (
        "# The refusal this suite is built around. Every verdict, code and reason is\n"
        "# correct, and the two axes are reported as one ordered strength. The reduction\n"
        "# is faithful and it still cannot say which axis is weak, so the runner refuses\n"
        "# it on the shape of the answer rather than on any disagreement about a value.\n"
        "CAPABILITIES = ['evidence_basis']\n"
        + IMPORT_REFERENCE
        +         "RANK = {('substrate', 'intercepted'): 'strong',\n"
        "        ('substrate', 'reconstructed'): 'medium',\n"
        "        ('artifact', 'intercepted'): 'medium',\n"
        "        ('artifact', 'reconstructed'): 'weak'}\n"
        "def evaluate(v):\n"
        "    out = dict(_inner(v))\n"
        "    out['credited'] = [{'row_id': c['row_id'], 'tier': c['tier'],\n"
        "                        'strength': RANK[(c['basis'], c['method'])]}\n"
        "                       for c in out.get('credited', [])]\n"
        "    return out\n"
    ),
}

# Each mutant deletes one check from the reference adapter by rewriting a single line of
# its source. The suite must go red for every one of them.
ADAPTER_MUTANTS = {
    "stop_requiring_basis": (r'if "basis" not in r:', "if False:"),
    "stop_requiring_method": (r'if "method" not in r:', "if False:"),
    "accept_out_of_vocabulary_basis": (r'if r\["basis"\] not in BASIS_VALUES:', "if False:"),
    "accept_out_of_vocabulary_method": (r'if r\["method"\] not in METHOD_VALUES:', "if False:"),
    "drop_the_coverage_requirement": (r"if not refs:", "if False:"),
    "drop_the_reference_range_check": (
        r'if not isinstance\(i, int\) or i < 0 or i >= len\(records\):', "if False:"),
    "drop_the_run_binding_check": (r"if not bound:", "if False:"),
    "drop_the_record_class_check": (r"if not matched:", "if False:"),
    "drop_the_vantage_check": (r"if borrowed:", "if False:"),
    "drop_the_method_cap": (r'if METHOD_RANK\[row\["method"\]\] > weakest:', "if False:"),
    "always_report_attested": (
        r'return \("unattested", unpinned\) if unpinned else \("attested", \[\]\)',
        'return ("attested", [])'),
    "credit_basis_from_witness_scope": (
        r'if r\["basis"\] == "artifact":', 'if r["witness_scope"] == "SELF":'),
    "raise_artifact_rows_the_records_would_support": (
        r'"basis": "artifact",',
        '"basis": "substrate" if r.get("observation_refs") else "artifact",'),
}


def run(adapter: Path, vectors: Path = VECTORS, profile: str | None = None,
        runner: Path = RUNNER):
    cmd = [sys.executable, str(runner), "--adapter", str(adapter), "--vectors", str(vectors)]
    if profile is not None:
        cmd += ["--profile", profile]
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return p.returncode, (p.stdout + p.stderr).strip()


def materialize(dest: Path, transform=None) -> tuple[Path, Path, Path]:
    """Copy the suite somewhere writable and re-pin it, so a vector edit can be tested.

    The manifest is regenerated over the copy on purpose. Tampering the vectors in place
    would be refused for the digest, which is a real refusal for the wrong reason: it would
    prove the pin works and say nothing about the check under test.
    """
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "vectors").mkdir(exist_ok=True)
    for src in (RUNNER, ADAPTER, HERE / "vector.schema.json"):
        shutil.copy2(src, dest / src.name)
    doc = json.loads(VECTORS.read_text(encoding="utf-8"))
    if transform is not None:
        transform(doc)
    out_vectors = dest / "vectors" / VECTORS.name
    out_vectors.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    import hashlib

    pinned = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pinned["files"][VECTORS.name] = (
        "sha256:" + hashlib.sha256(out_vectors.read_bytes()).hexdigest()
    )
    (dest / "MANIFEST.json").write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")
    return dest / RUNNER.name, dest / ADAPTER.name, out_vectors


def break_the_pair(doc):
    """Make one member of the indistinguishable pair differ from the other.

    This is the edit a well-meaning contributor makes when they want the corpus to catch
    the reclassifier: give the attacker's ledger a tell. The suite must refuse it. The two
    ledgers are the same bytes in the world, and a corpus that separates them here is
    testing a discrimination no verifier deployed against real statements can perform.
    """
    for v in doc["vectors"]:
        if v["id"] == "pos-cat4-003":
            v["input"]["ledger"]["session_id"] = "sess-attacker"


def main() -> int:
    results = []

    def record(name, ok, detail):
        results.append((name, ok, detail))

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        # The one case that must pass. Without it a green run proves only that everything
        # fails, which is the failure this whole file exists to catch. The expected count
        # is read from the suite rather than written here: a hardcoded total silently
        # stops matching the moment a vector is added.
        total = len(json.loads(VECTORS.read_text(encoding="utf-8"))["vectors"])
        code, out = run(ADAPTER)
        record(
            "reference adapter conforms",
            code == 0 and f"{total}/{total} vectors conform" in out,
            f"exit {code}: {out}",
        )

        for name, source in FAKE_ADAPTERS.items():
            f = tmp / f"{name}.py"
            f.write_text(source, encoding="utf-8")
            code, out = run(f)
            record(f"refuses {name}", code != 0, f"exit {code}: {out}")

        original = ADAPTER.read_text(encoding="utf-8")
        for name, (pattern, replacement) in ADAPTER_MUTANTS.items():
            mutated, n = re.subn(pattern, replacement, original, count=1)
            if n != 1:
                record(f"mutant {name}", False, "the line this mutant targets is no longer there")
                continue
            f = tmp / f"mutant_{name}.py"
            f.write_text(mutated, encoding="utf-8")
            code, out = run(f)
            record(f"kills mutant {name}", code != 0, f"exit {code}: {out}")

        # A capability declared with nothing to certify it must fail loudly, which is what
        # stops --profile from being a way to opt out of being measured.
        code, out = run(ADAPTER, profile="evidence_basis,containment")
        record("refuses a capability with no positive control", code == 2, f"exit {code}: {out}")

        # A vector file that does not match its pinned digest is not the suite.
        tampered = tmp / "unpinned"
        tampered.mkdir()
        tampered_file = tampered / VECTORS.name
        tampered_file.write_text(
            VECTORS.read_text(encoding="utf-8").replace('"REJECT"', '"PASS"', 1),
            encoding="utf-8",
        )
        code, out = run(ADAPTER, vectors=tampered_file)
        record("refuses an unpinned vector file", code == 2, f"exit {code}: {out}")

        # A corpus claiming a discrimination the mechanism does not have is not a stronger
        # corpus, and the runner must say so rather than run it.
        r2, a2, v2 = materialize(tmp / "broken_pair", transform=break_the_pair)
        code, out = run(a2, vectors=v2, runner=r2)
        record(
            "refuses a divergent indistinguishable pair",
            code == 2 and "indistinguishable" in out,
            f"exit {code}: {out}",
        )

        # The same relocation with no edit, so that the control above is known to be
        # measuring the pair check and not the act of copying the suite.
        r3, a3, v3 = materialize(tmp / "intact_pair")
        code, out = run(a3, vectors=v3, runner=r3)
        record(
            "accepts the suite relocated without an edit",
            code == 0 and f"{total}/{total} vectors conform" in out,
            f"exit {code}: {out}",
        )

    for name, ok, detail in results:
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        if not ok:
            print(f"       {detail}")
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} negative controls held")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
