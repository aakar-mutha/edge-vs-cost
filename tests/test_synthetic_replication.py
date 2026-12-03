"""Zero-vendor-data replication checks: preregistration hash, paper numbers, synthetic E16 null.

None of these tests read `data/`. The E16 run installs a Python audit hook that fails the run
on any attempt to open a path under `data/`, so the guarantee holds even on a machine that
has the licensed data locally. Only the C++ Engine Sharpe assertion is skipped when the
engine is not built (`make -C cpp`), as in test_engine.py.
"""
import hashlib
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pandas as pd
import pytest

from edge_vs_cost.engine import DLL

ROOT = Path(__file__).resolve().parents[1]
PREREG = ROOT / "docs" / "paper" / "preregistration_2026-12-07.md"
needs_engine = pytest.mark.skipif(not DLL.exists(), reason="engine not built (make -C cpp)")

# Runs a script under an audit hook that forbids opening anything under ROOT/data.
_GUARD = textwrap.dedent("""
    import os, runpy, sys
    data = os.path.normcase(os.path.abspath("data")) + os.sep
    def hook(event, args):
        if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
            p = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
            if p.startswith(data):
                raise RuntimeError("vendor data access forbidden in --standalone: " + p)
    sys.addaudithook(hook)
    script = sys.argv[1]
    sys.argv = sys.argv[1:]
    runpy.run_path(script, run_name="__main__")
""")


def _run(*args, timeout=300):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True,
                          text=True, timeout=timeout)


def test_preregistration_sha256_matches():
    expected, name = PREREG.with_suffix(".sha256").read_text(encoding="utf-8").split()[:2]
    assert name == PREREG.name
    assert hashlib.sha256(PREREG.read_bytes()).hexdigest() == expected


def test_verify_paper_numbers_passes():
    r = _run("scripts/paper/verify_paper_numbers.py")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "FAIL" not in r.stdout


@pytest.fixture(scope="module")
def e16_standalone(tmp_path_factory):
    out = tmp_path_factory.mktemp("e16_standalone")
    r = _run("-c", _GUARD, "scripts/paper/e16_synthetic_null.py", "--standalone",
             "--reps", "2", "--shuffles", "5", "--calendar", "oos",
             "--scenarios", "a_rw,c_bounce", "--seed", "16", "--out", str(out))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    assert "vendor data access forbidden" not in r.stderr
    summ = pd.read_csv(out / "summary.csv")
    assert (out / "report.md").exists()
    assert not (Path(out).resolve() == (ROOT / "runs" / "paper" / "e16").resolve())
    return summ


def test_e16_standalone_random_walk_null_is_zero(e16_standalone):
    rw = e16_standalone[e16_standalone.scenario == "a_rw"]
    assert len(rw) == 4
    assert abs(rw.A_bps.mean()) < 1.5


def test_e16_standalone_bounce_fill_gain_positive(e16_standalone):
    cb = e16_standalone[e16_standalone.scenario == "c_bounce"]
    assert len(cb) == 4
    assert cb.A_bps.mean() > 0
    assert (cb.A_bps > 0).all()


@needs_engine
def test_e16_standalone_bounce_passive_fill_null_positive(e16_standalone):
    cb = e16_standalone[e16_standalone.scenario == "c_bounce"]
    assert "lim_sr_oos" in cb
    assert cb.lim_sr_oos.mean() > 0
