"""Generate notices from upstream release metadata, without unpacking archives to disk."""

import io
import json
from pathlib import Path
import posixpath
import tarfile

from upstream import read_verified


QT_DOWNLOAD = "https://download.qt.io/"
QT_MIRRORS = ("https://qt.mirror.constant.com/", "https://ftp.fau.de/qtproject/")
QT = QT_DOWNLOAD + "archive/qt/6.10/6.10.3/submodules/"
SOURCES = {
    QT + "qtbase-everywhere-src-6.10.3.tar.xz":
        "383dc907816338f0cba72088a524c07458dfc69ce684ca9132fcc4fe91c24b0b",
    QT + "qtsvg-everywhere-src-6.10.3.tar.xz":
        "b3223fe005f6a4c7f21f34e4ee6ce0094737cff9503ba15bbb171ac18794f76d",
    "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.3-src/"
    "pyside-setup-everywhere-src-6.10.3.tar.xz":
        "2c7462fe0cecb5b8ac0a3d92014b8d0b88bd4d9f8646709dab5286d9416f45bc",
    "https://raw.githubusercontent.com/unicode-org/icu/release-73-2/icu4c/LICENSE":
        "f3005e195ff74d8812cc1f182a1c446fab678d70a10e3dada497585befee5416",
}

INTRO = """CRO Desktop · third-party software

CRO's MIT license covers the application. This distribution uses unmodified
shared libraries from Qt Base, Qt SVG, PySide6 and Shiboken 6.10.3 under
GNU LGPL version 3. Copyright The Qt Company Ltd and other contributors.
The full LGPLv3 and GPLv3 texts accompany this file. No warranty.
ICU 73.2 and other third-party contributions retain their own terms below.

You may replace the libraries with compatible modified versions and reverse
engineer for debugging modifications. No signature or hash check is performed
at run time. To use your own build without affecting the system installation,
copy /usr/lib/cro-desktop to a writable directory, replace the corresponding
shared objects in PySide6, PySide6/Qt or shiboken6, and from that directory
run /usr/bin/python3 -EsSB cro gui. See the upstream build instructions
included in the source archives. Find CRO sources and build instructions at
https://github.com/alvaro-salvador-huertas/code-review-orchestrator

Corresponding sources (free downloads)
https://github.com/unicode-org/icu/releases/download/release-73-2/icu4c-73_2-src.tgz
"""

# Include upstream notices conservatively across the modules in the binary
# distribution. Some optional backends are not used on every machine.
SKIP = ("src/plugins/platforms/cocoa/", "src/test", "src/3rdparty/android/",
        "src/3rdparty/gradle/", "src/3rdparty/wintab/", "src/3rdparty/wasm/",
        "src/3rdparty/D3D12", "src/3rdparty/wayland/")
EXTRA = ("LICENSES/Apache-2.0.txt", "LICENSES/CC0-1.0.txt", "LICENSES/Unicode-3.0.txt",
         "LICENSES/LicenseRef-SHA1-Public-Domain.txt", "LICENSES/MPL-2.0.txt",
         "src/3rdparty/libjpeg/LICENSE", "src/3rdparty/libjpeg/README.ijg",
         "src/3rdparty/freetype/docs/FTL.TXT")


def attribution(blob, base):
    files = {}
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r|xz") as archive:
        for item in archive:
            name = item.name.partition("/")[2]
            if not item.isfile() or name.startswith(SKIP):
                continue
            if (name in EXTRA or name.startswith(("src/", "sources/")) and
                    (name.endswith(("qt_attribution.json", "bufferprocs_py37.h",
                                    "PSF-3.7.0.txt", "CC0_LICENSE", "BRG_ENDIAN_LICENSE")) or
                     Path(name).name.lower().startswith(("licen", "copying", "zlib-licen",
                                                         "bdf-licen", "pcf-licen", "psl-licen")))):
                files[name] = archive.extractfile(item).read()
    notices = []
    terms = set(EXTRA if base else ())
    for name in sorted(files):
        if not name.endswith("/qt_attribution.json"):
            continue
        data = json.loads(files[name], strict=False)
        for info in data if isinstance(data, list) else [data]:
            notices.append(json.dumps(info, ensure_ascii=False, indent=2))
            if info.get("LicenseFile"):
                terms.add(posixpath.normpath(posixpath.join(posixpath.dirname(name), info["LicenseFile"])))
    for path in sorted(terms):
        notices.extend([path, files[path].decode("utf-8")])
    return notices


def generate(destination, cache):
    texts = [INTRO, *[f"{u}\nSHA-256 {h}" for u, h in SOURCES.items()],
             "This software is based in part on the work of the Independent JPEG Group."]
    for url, digest in SOURCES.items():
        name = Path(url).name
        mirrors = ()
        if url.startswith(QT_DOWNLOAD):
            mirrors = tuple(prefix + url.removeprefix(QT_DOWNLOAD) for prefix in QT_MIRRORS)
        data = read_verified(url, digest, cache, mirrors)
        texts.append(name)
        if name == "LICENSE":
            texts.append(data.decode())
        else:
            texts.extend(attribution(data, name.startswith("qtbase-")))
    (destination / "THIRD-PARTY.txt").write_text("\n\n".join(texts) + "\n", encoding="utf-8")
