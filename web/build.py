"""Assemble the self-contained GitHub Pages site in web/dist."""

from importlib.metadata import distribution
from hashlib import sha256
from io import BytesIO
import json
import sys
import subprocess
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

from ocotillo import libraries, package_dir


WEB = Path(__file__).resolve().parent
DIST = WEB / "dist"


# pyodide/pyodide#6628, merge 88df10c. Replace with npm before 2027-02-14.
CORE_URL = "https://nightly.link/pyodide/pyodide/actions/runs/49679309146/core-build-Linux.zip"
CORE_SHA256 = "ec50ee7a085b8de8fa5240c8715ab8ae39737bc075c218de2292f00c80d3d7c5"


def install_runtime(runtime):
    cache = WEB / "build" / f"{CORE_SHA256}.zip"
    if cache.exists():
        data = cache.read_bytes()
    else:
        with urlopen(CORE_URL, timeout=120) as response:
            data = response.read()
    if sha256(data).hexdigest() != CORE_SHA256:
        raise ValueError(f"Unexpected Pyodide archive checksum, check {cache} and {CORE_URL}")
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
    with ZipFile(BytesIO(data)) as core:
        info = json.loads(core.read("pyodide-lock.json"))["info"]
        python = ".".join(map(str, sys.version_info[:2]))
        if not info["python"].startswith(python + "."):
            raise ValueError(f"Build with Python {info['python']} (same major/minor required)")
        # CI ships only a small test catalog. Keep the full ABI-compatible wheel index.
        package = WEB / "node_modules" / "pyodide-314"
        version = json.loads((package / "package.json").read_bytes())["version"]
        lock = json.loads((package / "pyodide-lock.json").read_bytes())
        if any(info[key] != lock["info"][key] for key in ("python", "abi_version", "arch")):
            raise ValueError("Pyodide core and package index disagree")
        for name in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip"):
            core.extract(name, runtime)
    for record in lock["packages"].values():
        record["file_name"] = f"https://cdn.jsdelivr.net/pyodide/v{version}/full/{record['file_name']}"
    (runtime / "pyodide-lock.json").write_text(json.dumps(lock))


def build(*, catalog_dir=WEB / "akku", dist=DIST, documentation=True):
    """Bundle Python sources so the browser can import the prebuilt libraries."""
    version = json.loads((WEB / "package.json").read_bytes())["replPyodide"]
    release = dist / f"pyodide-{version}"
    # The browser's Python isn't the one the tests run on, so it has a cache
    # of its own.
    libraries.configure(
        library_path=[WEB], build_dir=WEB.parent / ".scheme-build" / release.name
    )
    install_runtime(release / "pyodide")

    catalog = (catalog_dir / "catalog.json").read_bytes()
    packages = dist / "akku"
    packages.mkdir(exist_ok=True)
    current = set()
    with ZipFile(catalog_dir / "archives.zip") as releases:
        for record in json.loads(catalog).values():
            digest = record["sha256"]
            blob = releases.read(digest + ".tgz")
            if sha256(blob).hexdigest() != digest:
                raise ValueError(f"Akku release checksum mismatch for {record['url']}")
            (packages / (digest + ".tgz")).write_bytes(blob)
            current.add(digest)
    (packages / "catalog.json").write_bytes(catalog)
    for previous in packages.glob("*.tgz"):
        if previous.stem not in current:
            previous.unlink()

    with ZipFile(release / "scheme.zip", "w", ZIP_DEFLATED) as archive:
        # The browser loads these as they are, without compiling anything.
        with TemporaryDirectory() as temporary:
            sources = [WEB / "web_repl.sld", *libraries.bundled_libraries().values()]
            for module in libraries.build(sources, temporary):
                archive.write(module, module.name)
        archive.write(WEB / "browser_console.py", "browser_console.py")
        archive.write(WEB / "scheme_packages.py", "scheme_packages.py")
        archive.writestr("akku-catalog.json", catalog)
        archive.write(WEB / "web_repl.sld", "web_repl.sld")
        package = package_dir()
        for source in sorted(package.rglob("*")):
            if source.suffix in {".py", ".sld", ".scm"}:
                archive.write(source, source.relative_to(package.parent))
        for name in ("urllib3", "pywhatwgurl", "idna"):
            dependency = distribution(name)
            for entry in dependency.files:
                if ".." not in entry.parts and "__pycache__" not in entry.parts:
                    archive.write(dependency.locate_file(entry), str(entry))

    font = WEB / "node_modules" / "@fontsource-variable" / "lexend-deca"
    copyfile(font / "files" / "lexend-deca-latin-wght-normal.woff2", dist / "lexend-deca.woff2")
    copyfile(font / "LICENSE", dist / "lexend-deca-LICENSE.txt")
    for name in ("favicon.png", "logo.png", "social-card.png", "style.css"):
        copyfile(WEB / name, dist / name)

    copyfile(package_dir() / "browser_workers.js", release / "browser_workers.js")
    for name in ("repl.js", "demos.js", "worker.js"):
        copyfile(WEB / name, release / name)
    html = (WEB / "index.html").read_text().replace("./repl.js", f"./{release.name}/repl.js")
    (dist / "index.html").write_text(html)
    if documentation:
        subprocess.run(
            [sys.executable, "-m", "web.build_docs", str(dist.resolve() / "docs")],
            cwd=WEB.parent, check=True,
        )


if __name__ == "__main__":
    build()
