"""One-command replication driver.

    uv run python scripts/paper/run_all.py                    # synthetic (default): no vendor data
    uv run python scripts/paper/run_all.py --mode synthetic --fast   # CI smoke run, < 30 s
    uv run python scripts/paper/run_all.py --mode full        # every experiment; needs data/

--mode synthetic (needs nothing outside this repository):
  1. C++ engine: check the shared library loads; if it is missing and a compiler is available,
     build it (cpp/build.bat on Windows, `make -C cpp` elsewhere). Without it, E16 still runs
     its fill replay and skips only the Engine Sharpe metrics.
  2. Verify docs/paper/preregistration_2026-12-07.md against its .sha256 file.
  3. E16 --standalone: synthetic bars calibrated from runs/paper/e16/calibration.csv, written to
     runs/paper/e16_standalone/ (never overwrites runs/paper/e16/).
       default: --reps 20 --shuffles 20 on the published calendar (reproduces the paper's ~0
                random-walk null and ~77% bid-ask-bounce reproduction; a few minutes)
       --fast:  --reps 3 --shuffles 8 on the out-of-sample calendar (seconds)
  4. verify_paper_numbers.py: headline numbers in docs/paper/main.tex vs runs/paper/ outputs.

--mode full (needs licensed local data under data/; see docs/DATA_AVAILABILITY.md):
  E1..E18 in dependency order (E15 reads E10/E13; E16 reads E10/E13/E15; E17 reads E15),
  then fig_null.py and manifest.py.

Exit code 0 iff every step succeeds.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "scripts" / "paper"
PREREG = ROOT / "docs" / "paper" / "preregistration_2026-12-07.md"
PREREG_SHA = PREREG.with_suffix(".sha256")
DATA = ROOT / "data"
DATA_DOC = "docs/DATA_AVAILABILITY.md"

FULL_SEQUENCE = [
    "e1_term_structure.py", "e2_inference.py", "e3_tb_walkforward.py", "e4_classical_placebos.py",
    "e5_sectors.py", "e6_factor_attribution.py", "e7_futures.py", "e8_residual_ml.py",
    "e9_forward.py", "e10_limit_entry.py", "e11_close_execution.py", "e12_m4_panel.py",
    "e13_null_sectors.py", "e14_surface.py", "e15_fill_spread.py", "e16_synthetic_null.py",
    "e17_fill_decomposition.py", "e18_skipbar_decay.py", "fig_null.py", "manifest.py",
]


def _env() -> dict:
    env = os.environ.copy()
    src = str(ROOT / "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _run(cmd: list[str], label: str) -> bool:
    print(f"\n$ {' '.join(cmd)}", flush=True)
    t = time.time()
    rc = subprocess.run(cmd, cwd=ROOT, env=_env()).returncode
    print(f"[{label}] exit {rc} in {time.time() - t:.1f}s", flush=True)
    return rc == 0


def _py(script: str, *args: str) -> list[str]:
    return [sys.executable, str((PAPER / script).relative_to(ROOT)), *args]


# ---------------------------------------------------------------------------------------------
def _engine_loads() -> tuple[bool, str]:
    code = ("import ctypes, sys; from edge_vs_cost.engine import DLL; "
            "sys.exit(3) if not DLL.exists() else ctypes.CDLL(str(DLL)); print(DLL)")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=_env(), capture_output=True, text=True)
    if r.returncode == 0:
        return True, r.stdout.strip()
    return False, "library not built" if r.returncode == 3 else (r.stderr.strip().splitlines() or ["load failed"])[-1]


def _build_engine() -> bool:
    if platform.system() == "Windows":
        bat = ROOT / "cpp" / "build.bat"
        if not bat.exists():
            return False
        print(f"  building with {bat.relative_to(ROOT)} (MSVC) ...", flush=True)
        r = subprocess.run(["cmd", "/c", str(bat)], cwd=ROOT, capture_output=True, text=True)
    else:
        if not shutil.which("make") or not (shutil.which(os.environ.get("CXX", "c++"))
                                            or shutil.which("g++") or shutil.which("clang++")):
            print("  no make/C++ compiler on PATH; cannot build", flush=True)
            return False
        print("  building with make -C cpp ...", flush=True)
        r = subprocess.run(["make", "-C", "cpp"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        print("  build failed:\n" + "\n".join(("    " + ln) for ln in (r.stdout + r.stderr).splitlines()[-10:]))
    return r.returncode == 0


def step_engine() -> bool:
    ok, info = _engine_loads()
    if ok:
        print(f"[engine] C++ engine loads: {info}")
        return True
    print(f"[engine] C++ engine unavailable ({info}); attempting a build.", flush=True)
    if _build_engine():
        ok, info = _engine_loads()
        print(f"[engine] {'built and loads: ' + info if ok else 'built but does not load: ' + info}")
        if ok:
            return True
    print("[engine] WARNING: continuing without the C++ engine; E16 will report the fill replay "
          "(A, fill rates) but skip the Engine Sharpe metrics. Build it with `make -C cpp` "
          "or cpp\\build.bat.")
    return True   # not fatal: the headline E16 replay does not need the engine


def step_prereg() -> bool:
    if not PREREG.exists() or not PREREG_SHA.exists():
        print(f"[prereg] FAIL: missing {PREREG.relative_to(ROOT)} or its .sha256")
        return False
    expected, name = PREREG_SHA.read_text(encoding="utf-8").split()[:2]
    actual = hashlib.sha256(PREREG.read_bytes()).hexdigest()
    ok = name.lstrip("*") == PREREG.name and actual == expected.lower()
    print(f"[prereg] {PREREG.relative_to(ROOT).as_posix()} sha256 {actual} "
          f"{'matches' if ok else 'DOES NOT MATCH'} {PREREG_SHA.name} ({expected})")
    return ok


def run_synthetic(fast: bool) -> int:
    t0 = time.time()
    print(f"run_all --mode synthetic{' --fast' if fast else ''}: zero vendor data "
          f"({'data/ present but unused' if DATA.exists() else 'data/ absent'}).")
    results = {"engine": step_engine(), "prereg": step_prereg()}
    e16_args = (["--reps", "3", "--shuffles", "8", "--calendar", "oos"] if fast
                else ["--reps", "20", "--shuffles", "20"])
    results["e16_standalone"] = _run(_py("e16_synthetic_null.py", "--standalone", *e16_args, "--seed", "16"),
                                     "e16 --standalone")
    results["verify_paper_numbers"] = _run(_py("verify_paper_numbers.py"), "verify_paper_numbers")
    print("\nSummary:")
    for k, v in results.items():
        print(f"  {k:<22} {'PASS' if v else 'FAIL'}")
    ok = all(results.values())
    print(f"run_all --mode synthetic: {'OK' if ok else 'FAILED'} in {time.time() - t0:.1f}s")
    return 0 if ok else 1


def run_full() -> int:
    if not DATA.is_dir():
        print(f"--mode full needs the licensed local data under {DATA.relative_to(ROOT)}/, which is "
              f"absent.\nSee {DATA_DOC} for how to obtain/rebuild it (Kotak Neo 1-minute bars and "
              f"the public NSE bhavcopies via scripts/paper/fetch_paper_data.py).\nWithout vendor data, "
              f"run: uv run python scripts/paper/run_all.py --mode synthetic", file=sys.stderr)
        return 2
    t0 = time.time()
    if not step_engine() or not _engine_loads()[0]:
        print("--mode full requires the C++ engine; build it with `make -C cpp` or cpp\\build.bat.",
              file=sys.stderr)
        return 1
    if not step_prereg():
        return 1
    for script in FULL_SEQUENCE:
        if not _run(_py(script), script):
            print(f"run_all --mode full: FAILED at {script} after {time.time() - t0:.1f}s", file=sys.stderr)
            return 1
    ok = _run(_py("verify_paper_numbers.py"), "verify_paper_numbers")
    print(f"run_all --mode full: {'OK' if ok else 'numbers differ from the paper'} in {time.time() - t0:.1f}s")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["synthetic", "full"], default="synthetic")
    ap.add_argument("--fast", action="store_true", help="synthetic mode: small E16 run for CI")
    args = ap.parse_args()
    if args.mode == "full" and args.fast:
        ap.error("--fast applies only to --mode synthetic")
    return run_synthetic(args.fast) if args.mode == "synthetic" else run_full()


if __name__ == "__main__":
    sys.exit(main())
