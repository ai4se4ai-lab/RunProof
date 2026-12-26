"""Build the release files, then test exactly those files outside the checkout.

python -m devtools.release             build into dist/ and check
python -m devtools.release --no-build  check the files that are already in dist/
"""

from __future__ import annotations

import gzip
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path

from runproof._version import __version__

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
FORBIDDEN = (".jsonl", ".env", ".pyc", ".coverage")
FORBIDDEN_PARTS = (".runproof", ".runproof-lab", ".venv", "docs/idea", "__pycache__")
REQUIRED = (
    "runproof/py.typed",
    "runproof/schemas/trace-v1.schema.json",
    "runproof/_assets/skill/SKILL.md",
    "runproof/_assets/skill/references/ci.md",
)


def run(*command: str | Path, cwd: Path = ROOT, env: dict[str, str] | None = None, code: int = 0) -> str:
    result = subprocess.run(list(map(str, command)), cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if result.returncode != code:
        sys.exit(f"{' '.join(map(str, command))}\nexit {result.returncode}\n{result.stdout}{result.stderr}")
    return result.stdout


def bundle(name: str, source: Path) -> Path:
    """A reproducible archive: sorted names, fixed times and owners."""
    target = DIST / f"runproof-{name}-{__version__}.tar.gz"
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as archive:
        for path in sorted(p for p in source.rglob("*") if p.is_file()):
            info = tarfile.TarInfo(f"runproof-{name}/{path.relative_to(source).as_posix()}")
            data = path.read_bytes()
            info.size, info.mode, info.mtime = len(data), 0o644, 0
            archive.addfile(info, io.BytesIO(data))
    with target.open("wb") as handle, gzip.GzipFile(filename="", fileobj=handle, mode="wb", mtime=0) as packed:
        packed.write(raw.getvalue())
    return target


def build() -> None:
    shutil.rmtree(DIST, ignore_errors=True)
    run(sys.executable, "-m", "devtools.build_bundles", "--check")
    run(sys.executable, "-m", "build", "--outdir", DIST)
    for name in ("claude-code", "agent-plugin", "gemini-cli"):
        bundle(name, ROOT / "integrations/bundles" / name)
    bundle("skill", ROOT / "integrations/skills")


def names(path: Path) -> list[str]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            return archive.namelist()
    with tarfile.open(path) as archive:
        return archive.getnames()


def check_contents() -> None:
    for path in sorted(p for p in DIST.iterdir() if p.name != "SHA256SUMS"):
        listed = names(path)
        bad = [n for n in listed if n.endswith(FORBIDDEN) or any(f"/{part}/" in f"/{n}/" for part in FORBIDDEN_PARTS)]
        if bad:
            sys.exit(f"{path.name} contains files that must not be published: {bad}")
        if path.suffix == ".whl":
            missing = [n for n in REQUIRED if n not in listed]
            stray = [n for n in listed if not n.startswith(("runproof/", f"runproof-{__version__}.dist-info/"))]
            if missing or stray:
                sys.exit(f"{path.name}: missing {missing}, unexpected {stray}")
        print(f"  {path.name}: {len(listed)} files, {path.stat().st_size / 1024:.0f} KiB")


def check_install(artifact: Path) -> None:
    """Install without dependencies, then work from an empty directory with an empty home and no network."""
    with tempfile.TemporaryDirectory() as directory:
        place = Path(directory)
        venv.create(place / "env", with_pip=True)
        bin_dir = place / "env" / ("Scripts" if os.name == "nt" else "bin")
        python = bin_dir / "python"
        isolated = artifact.suffix == ".whl"
        run(python, "-m", "pip", "install", "-q", *(["--no-index"] if isolated else []), artifact, cwd=place)
        work, home = place / "work", place / "home"
        work.mkdir()
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "TEMP", "TMP", "PATHEXT")}
        env |= {"HOME": str(home), "USERPROFILE": str(home), "PATH": str(bin_dir)}
        runproof = bin_dir / "runproof"
        assert __version__ in run(runproof, "--version", cwd=work, env=env)
        demo = run(python, "-m", "runproof", "demo", cwd=work, env=env)
        assert "22.22% less" in demo and "FAIL" in demo
        gates = ("--require-complete", "--max-new-failures", "0")
        folder = work / "runproof-demo"
        run(runproof, "compare", folder / "baseline.jsonl", folder / "candidate.jsonl", *gates, cwd=work, env=env)
        run(
            runproof, "compare", folder / "baseline.jsonl", folder / "shortcut.jsonl", *gates, cwd=work, env=env, code=1
        )
        run(runproof, "agent", "demo", cwd=work, env=env)
        assert not list(home.iterdir()), "the installed package wrote to the home directory"
        run(python, "-m", "pip", "uninstall", "-q", "-y", "runproof", cwd=place)
        left = [p for p in (place / "env").rglob("runproof*") if "__pycache__" not in p.parts]
        assert not left, f"files left after uninstall: {left}"
    print(f"  {artifact.name}: install, demo, gates and uninstall work")


def main() -> None:
    if "--no-build" not in sys.argv:
        build()
    print("Contents")
    check_contents()
    wheel, source = next(DIST.glob("*.whl")), next(DIST.glob("runproof-[0-9]*.tar.gz"))
    run(sys.executable, "-m", "twine", "check", "--strict", wheel, source)
    print("Metadata: passed\nInstallation")
    check_install(wheel)
    check_install(source)
    files = sorted(p for p in DIST.iterdir() if p.name != "SHA256SUMS")
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in files]
    (DIST / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")
    print(f"Wrote {len(files)} checksums to dist/SHA256SUMS")


if __name__ == "__main__":
    main()
