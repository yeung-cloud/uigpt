"""Prepare one source-only Miren directory for a future authorized deployment.
Usage: python3 -IB deploy/veylo/prepare.py local|tencent-cloud NEW_DIRECTORY
"""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def files(target):
    if target not in {"local", "tencent-cloud"}:
        raise ValueError("Select local or tencent-cloud")
    for name in ("app.toml", "deploy.toml"):
        yield HERE / target / ".miren" / name, Path(".miren") / name
    for name in ("Dockerfile", "nginx.conf", "api.sh", "web.sh"):
        yield HERE / name, Path(name)
    for name in ("veylo-api/pyproject.toml", "veylo-web/index.html", "veylo-web/package.json",
                 "veylo-web/package-lock.json", "veylo-web/tsconfig.json", "veylo-web/vite.config.ts"):
        yield ROOT / name, Path(name)
    for app, extensions in (("veylo-api", {".py"}), ("veylo-web", {".ts", ".tsx", ".css"})):
        for source in (ROOT / app / "src").rglob("*"):
            relative = source.relative_to(ROOT)
            if source.suffix in extensions and not any(s.startswith(".") for s in relative.parts):
                yield source, relative


def prepare(target, destination):
    entries = list(files(target))
    for source, _ in entries:
        if source.resolve() != source or not source.is_file():
            raise ValueError(f"Unsafe or missing input: {source}")
    destination.mkdir(mode=0o700)
    for source, relative in entries:
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    prepare(sys.argv[1], Path(sys.argv[2]))
