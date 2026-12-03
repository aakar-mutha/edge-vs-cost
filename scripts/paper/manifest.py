"""Provenance manifest: commit, code/paper hashes, and a hash of every output under runs/paper/.

Run last, after all E-scripts:

    uv run python scripts/paper/manifest.py

Works without local vendor data (`data/` absent: key inputs that are missing are listed as
absent) and in a repository with no commits yet. The zero-vendor-data replication output
`runs/paper/e16_standalone/` is regenerable scratch and is excluded.
"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "scripts/paper")
from common import RUNS, file_hash  # noqa: E402

PAPER_DOCS = ["docs/paper/main.tex", "docs/paper/fig_null.tex", "docs/paper/references.bib",
              "docs/paper/preregistration_2026-12-07.md", "docs/paper/preregistration_2026-12-07.sha256",
              "docs/DATA_AVAILABILITY.md", "docs/PREREGISTRATION_GUIDE.md"]
ENGINE = ["cpp/engine.cpp", "cpp/engine.h", "src/edge_vs_cost/engine.py"]
INPUTS = ["data/panel/panel.npz", "configs/sectors.yaml"]
EXCLUDE_DIRS = {"e16_standalone"}


def provenance() -> str:
    """Commit (and dirty flag); quiet and explicit when git is missing or has no commits."""
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    except OSError:
        return "commit unknown (git not available)"
    if r.returncode != 0:
        inside = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
        return ("commit unknown (repository has no commits yet)" if inside.returncode == 0
                else "commit unknown (not a git repository)")
    dirty = subprocess.run(["git", "diff", "--quiet", "HEAD"], capture_output=True).returncode != 0
    return f"commit {r.stdout.strip()}{' + uncommitted changes' if dirty else ''}"


def _table(title: str, files) -> list[str]:
    lines = ["", f"## {title}", "", "| file | sha256 (12) |", "|---|---|"]
    lines += [f"| {Path(f).as_posix()} | {file_hash(f)} |" for f in files]
    return lines


def main():
    lines = ["# Paper outputs manifest", "", f"Built {datetime.now():%Y-%m-%d %H:%M}; {provenance()}."]
    lines += _table("Scripts", sorted(Path("scripts/paper").glob("*.py")) + sorted(Path("scripts").glob("*.py")))
    lines += _table("Configs", sorted(p for p in Path("configs").glob("*") if p.is_file()))
    lines += _table("Engine", [f for f in ENGINE if Path(f).exists()])
    lines += _table("Paper", [f for f in PAPER_DOCS if Path(f).exists()])
    lines += ["", "## Key inputs", "", "| file | sha256 (12) |", "|---|---|"]
    lines += [f"| {f} | {file_hash(f) if Path(f).exists() else 'absent (local vendor data)'} |" for f in INPUTS]
    lines += ["", "## Outputs", "", "| file | bytes | modified | sha256 (12) |", "|---|---|---|---|"]
    outs = sorted(p for p in RUNS.rglob("*") if p.is_file() and p.name != "MANIFEST.md"
                  and not EXCLUDE_DIRS.intersection(p.relative_to(RUNS).parts[:-1]))
    for f in outs:
        st = f.stat()
        lines.append(f"| {f.as_posix()} | {st.st_size} | "
                     f"{datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M} | {file_hash(f)} |")
    (RUNS / "MANIFEST.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} lines -> {RUNS / 'MANIFEST.md'}")


if __name__ == "__main__":
    main()
