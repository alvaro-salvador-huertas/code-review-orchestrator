# Build CRO Desktop for Ubuntu 24.04 amd64

Use a trusted checkout on Ubuntu 24.04 amd64 with Python 3.12, Git, dpkg,
base-files, desktop-file-utils, tar and ca-certificates. Build as an ordinary
user. The following Bash commands select a committed tree and create a fresh
output directory outside the checkout.

```bash
set -euo pipefail
test -z "$(git status --porcelain)"
commit=$(git rev-parse --verify 'HEAD^{commit}')
tree=$(git rev-parse --verify "$commit^{tree}")
work=$(mktemp -d)
mkdir "$work/src"
git archive "$commit" | tar -xf - -C "$work/src"
python3 -ISB "$work/src/packaging/build_deb.py" "$work/out" \
    --commit "$commit" --tree "$tree"
cd "$work/out"
sha256sum --strict --check SHA256SUMS
dpkg-deb --info cro-desktop_2.4.0_amd64.deb
dpkg-deb --contents cro-desktop_2.4.0_amd64.deb
pwd
```

Keep `build.json` with the build evidence. It records the supplied Git IDs,
hashes of the actual inputs and package files, tool versions, upstream URLs
and the resulting SHA-256. A source archive has no Git database to authenticate
the IDs, so derive them from the same commit used for `git archive`.
`SHA256SUMS` covers the installer. To check a rebuild, use a fresh directory
and compare both installers with `cmp`. Git IDs stay outside the package.
The builder fixes file modes, ownership, timestamps and single-threaded XZ
compression. Use the same dpkg and liblzma versions when comparing builds.

## Inputs and desktop integration

- [build_deb.py](build_deb.py) selects application files from the
  [local installer's list](../tools/install_desktop.py). It excludes the
  local installer itself. The project license goes in the package documentation.
- Ubuntu Noble's package indexes lack the PySide6 bindings. The builder reads
  the official [PySide6 Essentials](https://pypi.org/project/PySide6-Essentials/6.10.3/#files)
  and [shiboken6](https://pypi.org/project/shiboken6/6.10.3/#files) Linux x86-64
  wheels. It copies only the listed Python files, shared libraries, plugins
  and metadata. No pip or virtual environment participates in installation.
- [control](control) declares Python, Git, fonts, desktop tools and system
  libraries. Enable Ubuntu's Universe repository for `libxcb-cursor0`.
  Qt uses X11, including XWayland on GNOME Wayland, and the SVG image plugin
  for CRO's controls. The offscreen backend supports headless checks.
- [notices.py](notices.py) lists the Qt Base, Qt SVG and Qt for Python source
  archives and the ICU license. It extracts attribution texts. The source
  archives stay out of the installer. See
  `/usr/share/doc/cro-desktop/notices/THIRD-PARTY.txt` for source links,
  third-party terms and instructions to replace the shared libraries.
  The package includes GPLv3 and LGPLv3 texts from Ubuntu's base-files.
- Every downloaded input is SHA-256 pinned. For an offline build, add
  `--wheels /absolute/path/to/cache` to the build command. Put both original
  wheels and all four notice inputs there, using each URL's last path component
  as its filename, including `LICENSE` for ICU. A missing file or digest
  mismatch stops the build. Installation and startup run no downloader.

The [desktop entry](org.cro.ReviewDesktop.desktop) calls
`/usr/bin/cro-desktop` directly. The [launcher](cro-desktop) runs Ubuntu's
Python with the bundled application and Qt under `/usr/lib/cro-desktop`.
It leaves the checkout CLI and any user-level launcher untouched.
A previous `org.cro.ReviewDesktop.desktop` in the user's applications folder
takes precedence over the system entry. To select the system copy, move the
old user entry to a backup outside that folder and reopen the menu. Moving
it back restores the previous selection.

## Installation checks

[check_install.sh](check_install.sh) is only for a disposable GitHub-hosted
Ubuntu runner. It checks installation, the user launcher conflict, package
hashes, library resolution and a graphical launch, then exercises
[the installed application](check_app.py) in a temporary home with a synthetic
repository and a fake reviewer. The smoke test opens both demos, follows
a verified citation, corrects a pasted question, retries after an invalid
folder and verifies that a change in Git status invalidates the current
authorization. The user must return to the preview and start a fresh attempt.

After the clean install, reinstall and purge, the runner downloads the
official v2.3.0 installer and checks its pinned SHA-256 before installation.
It saves a synthetic preview using that version and upgrades to 2.4.0 with
APT. It launches the system menu entry by ID, checks both demos and reopens
the old preview in read-only mode. The runner compares file hashes across
the upgrade, reinstallation and removal. Compare the logged installer
SHA-256 with the one in `SHA256SUMS` before distributing that build.
