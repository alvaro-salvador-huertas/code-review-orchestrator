"""Build CRO's Ubuntu 24.04 package from a clean source archive, without pip."""

import argparse
from email.parser import Parser
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from zipfile import ZipFile

PACKAGING = Path(__file__).resolve().parent
SOURCE = PACKAGING.parent
sys.path[:0] = [str(PACKAGING), str(SOURCE / "tools")]
import install_desktop
import notices
from upstream import read_verified


EPOCH = 1704067200  # Fixed across equivalent source trees and merge commits.
WHEELS = (
    (
        "https://files.pythonhosted.org/packages/df/78/"
        "1b2bc96e720c17b35f8d6f54a13d32fbcd4cb8a8fc4a3dba8741711a3ab0/"
        "pyside6_essentials-6.10.3-cp39-abi3-manylinux_2_34_x86_64.whl",
        "5fb32b48010f513335a2166ac3df279c5996fb96402fd91a4875fc717fe55de0",
        "pyside6_essentials-6.10.3.dist-info/METADATA",
        (
            "PySide6/__init__.py", "PySide6/libpyside6.abi3.so.6.10",
            "PySide6/QtCore.abi3.so", "PySide6/QtGui.abi3.so", "PySide6/QtWidgets.abi3.so",
            *(f"PySide6/Qt/lib/libQt6{module}.so.6"
              for module in ("Core", "DBus", "Gui", "Svg", "Widgets", "XcbQpa")),
            *(f"PySide6/Qt/lib/libicu{part}.so.73" for part in ("data", "i18n", "uc")),
            "PySide6/Qt/plugins/platforms/libqxcb.so",
            "PySide6/Qt/plugins/platforms/libqoffscreen.so",
            "PySide6/Qt/plugins/imageformats/libqsvg.so",
        ),
    ),
    (
        "https://files.pythonhosted.org/packages/1b/c5/"
        "cbc20e31c0d7c47adeb5a6557991ce0eaab7a0288ee3b6aa25edaf3215d7/"
        "shiboken6-6.10.3-cp39-abi3-manylinux_2_34_x86_64.whl",
        "99e8ac3319a2c93a4a8f8bb4512d71a9d43bc9f226f094a80a728d6dcc3e4826",
        "shiboken6-6.10.3.dist-info/METADATA",
        ("shiboken6/__init__.py", "shiboken6/Shiboken.abi3.so",
         "shiboken6/libshiboken6.abi3.so.6.10"),
    ),
)
LICENSES = {
    "GPL-3": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
    "LGPL-3": "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118",
}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as target:
        target.write(data)


def bundle_qt(app, docs, cache):
    destination = docs / "notices"
    destination.mkdir(parents=True)
    for url, digest, metadata, members in WHEELS:
        with ZipFile(io.BytesIO(read_verified(url, digest, cache))) as archive:
            for member in members:
                write(app / member, archive.read(member))
            write(destination / (metadata.split(".dist-info/")[0] + ".txt"),
                  archive.read(metadata))
    for name, digest in LICENSES.items():
        path = Path("/usr/share/common-licenses") / name
        if sha256(path) != digest:
            raise ValueError(f"Unexpected license text in {path}")
        write(destination / name, path.read_bytes())
    notices.generate(destination, cache)
    if "PySide6" not in (destination / "THIRD-PARTY.txt").read_text(encoding="utf-8"):
        raise ValueError("Missing third-party notices")


def stage(root, cache):
    app = root / "usr/lib/cro-desktop"
    docs = root / "usr/share/doc/cro-desktop"
    for name in install_desktop.FILES:
        if name not in ("tools/install_desktop.py", "LICENSE"):
            write(app / name, (SOURCE / name).read_bytes())
    write(docs / "copyright", (SOURCE / "LICENSE").read_bytes() +
          b"\nThe MIT license above covers CRO. Qt, PySide6, shiboken6 and their\n"
          b"dependencies have separate terms. See notices/THIRD-PARTY.txt,\n"
          b"notices/LGPL-3, notices/GPL-3 and the wheel metadata in notices/.\n")
    entry = root / "usr/share" / install_desktop.ENTRY
    write(entry, (PACKAGING / entry.name).read_bytes())
    subprocess.run(["desktop-file-validate", entry], check=True)
    write(root / "usr/share/icons/hicolor/256x256/apps/org.cro.ReviewDesktop.png",
          (app / install_desktop.DESKTOP / "mark.png").read_bytes())
    launcher = root / "usr/bin/cro-desktop"
    write(launcher, (PACKAGING / launcher.name).read_bytes())
    bundle_qt(app, docs, cache)
    size = sum((p.stat().st_size + 1023) // 1024 if p.is_file() else 1 for p in root.rglob("*"))
    control = (PACKAGING / "control").read_text() + f"Installed-Size: {size}\n"
    write(root / "DEBIAN/control", control.encode())
    for path in (root, *root.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"Unexpected package entry {path}")
        path.chmod(0o755 if path.is_dir() or path == launcher else 0o644)
        os.utime(path, (EPOCH, EPOCH))
    return Parser().parsestr(control)


def build(args):
    inputs = [SOURCE / item for item in install_desktop.FILES]
    inputs.extend(PACKAGING / name for name in ("build_deb.py", "notices.py", "upstream.py",
                                               "control", "cro-desktop",
                                               Path(install_desktop.ENTRY).name))
    for src in inputs:
        if src.resolve(strict=True) != src or not src.is_file():
            raise ValueError(f"Expected a regular source file at {src}")
    hashes = {str(src.relative_to(SOURCE)): sha256(src) for src in inputs}
    out = args.destination.resolve()
    out.mkdir(mode=0o700)
    env = dict(PATH=os.defpath, LC_ALL="C", SOURCE_DATE_EPOCH=str(EPOCH))
    with tempfile.TemporaryDirectory(dir=out) as temp:
        root = Path(temp)
        fields = stage(root, args.wheels)
        if any(sha256(SOURCE / name) != digest for name, digest in hashes.items()):
            raise ValueError("Source changed during packaging")
        artifact = out / "{Package}_{Version}_{Architecture}.deb".format_map(fields)
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", "--threads-max=1",
                        "-Zxz", "-z6", root, artifact], check=True, env=env)
        payload = {str(f.relative_to(root)): sha256(f) for f in root.rglob("*") if f.is_file()}

    manifest = {
        "source_commit": args.commit, "source_tree": args.tree,
        "package": artifact.name, "sha256": sha256(artifact), "epoch": EPOCH,
        "architecture": fields["Architecture"], "os": platform.freedesktop_os_release()["PRETTY_NAME"],
        "python": platform.python_version(),
        "tools": subprocess.check_output(
            ["dpkg-query", "-W", "base-files", "dpkg", "liblzma5", "desktop-file-utils"],
            env=env, text=True).splitlines(),
        "sources": hashes, "notice_sources": notices.SOURCES, "licenses": LICENSES,
        "wheels": {url: digest for url, digest, _, _ in WHEELS},
        "files": payload,
    }
    write(out / "build.json", (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    checksum = f"{manifest['sha256']}  {artifact.name}\n"
    write(out / "SHA256SUMS", checksum.encode())
    print(checksum, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new output directory outside the sources")
    parser.add_argument("--wheels", type=Path, help="offline cache for wheels and upstream notices")
    parser.add_argument("--commit", help="full commit ID of the input archive, for build.json")
    parser.add_argument("--tree", help="full tree ID of the input archive, for build.json")
    args = parser.parse_args()
    if args.commit is not None or args.tree is not None:
        if (not install_desktop.SHA.fullmatch(args.commit or "") or
                not install_desktop.SHA.fullmatch(args.tree or "") or len(args.tree) != len(args.commit)):
            parser.error("supply both --commit and --tree as full hexadecimal Git IDs")
    if args.destination.resolve().is_relative_to(SOURCE):
        parser.error("choose a new destination outside the source directory")
    os_info = platform.freedesktop_os_release()
    if (os_info["ID"], os_info["VERSION_ID"], platform.machine()) != ("ubuntu", "24.04", "x86_64"):
        parser.error("build on Ubuntu 24.04 amd64")
    build(args)


if __name__ == "__main__":
    main()
