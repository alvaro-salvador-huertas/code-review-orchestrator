#!/usr/bin/env bash
# Exclusivo del runner desechable. El escritorio y el doble se ejecutan sin privilegios.
set -euo pipefail
umask 022
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && $EUID -ne 0 ]]
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 && $(dpkg --print-architecture) == amd64 ]]
[[ ! -e /usr/lib/cro-desktop && ! -e /usr/bin/cro-desktop ]]
[[ $(git rev-parse HEAD) == "$GITHUB_SHA" && -z $(git status --porcelain) ]]
tree=$(git rev-parse 'HEAD^{tree}')
echo "CRO_SOURCE_COMMIT=$GITHUB_SHA CRO_SOURCE_TREE=$tree"

sudo apt-get update
sudo apt-get install --yes --no-install-recommends desktop-file-utils
work=$(mktemp -d /tmp/cro-install.XXXXXXXX)
home="$work/home"
mkdir "$work/source" "$home" "$home/runtime"
chmod 700 "$home" "$home/runtime"
git archive HEAD | tar -xf - -C "$work/source"
cd "$work/source"
clean=(env -i HOME="$home" PATH=/usr/bin:/bin LANG=C.UTF-8 XDG_RUNTIME_DIR="$home/runtime")
"${clean[@]}" /usr/bin/python3 -ISB packaging/build_deb.py "$work/deb" --commit "$GITHUB_SHA" --tree "$tree"
(cd "$work/deb" && sha256sum --strict --check SHA256SUMS)
# _apt necesita leer el instalador. Solo esta copia del paquete sale del directorio privado.
pool=$(mktemp -d /tmp/cro-apt.XXXXXXXX)
chmod 755 "$pool"
install -m 644 "$work"/deb/*.deb "$pool/"
packages=("$pool"/*.deb)
[[ ${#packages[@]} -eq 1 ]]
deb=${packages[0]}
[[ $(dpkg-deb -f "$deb" Package) == cro-desktop ]]
(cd "$pool" && sha256sum --strict --check "$work/deb/SHA256SUMS")
echo "CRO_DEB_SHA256=$(sha256sum "$deb" | cut -d' ' -f1)"

entry=org.cro.ReviewDesktop.desktop
desktop="/usr/share/applications/$entry"
shadow="$home/.local/share/applications/$entry"
mkdir -p "$(dirname "$shadow")"
cat > "$shadow" <<EOF
[Desktop Entry]
Type=Application
Name=CRO anterior de prueba
Exec=/usr/bin/touch "$home/user-entry-launched"
Terminal=false
EOF
sha256sum "$shadow" > "$work/shadow.sha256"
"${clean[@]}" /usr/bin/python3 -B packaging/check_app.py --fixture "$home"
cp packaging/check_app.py "$home/"
cd "$home"
mv "$work/source" "$work/archived"

verify_install() {
    dpkg-query -W cro-desktop
    [[ $(dpkg-query -W -f='${Version}' cro-desktop) == 2.4.0 ]]
    desktop-file-validate "$desktop"
    sha256sum --quiet --check "$work/shadow.sha256"
    /usr/bin/python3 -ISB - "$work/deb/build.json" <<'PYTHON'
import hashlib, json, pathlib, sys
files = json.loads(pathlib.Path(sys.argv[1]).read_bytes())["files"]
for name, digest in files.items():
    if name == "DEBIAN/control":
        continue
    path = pathlib.Path("/") / name
    assert name.startswith("usr/") and path.is_file() and not path.is_symlink(), name
    assert path.stat().st_uid == 0 and not path.stat().st_mode & 0o022, name
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == digest, name
print("Los archivos instalados coinciden con el manifiesto del paquete.")
PYTHON
}

sudo apt-get install --yes --no-install-recommends "$deb"
verify_install
# Comprobar las dependencias antes de añadir la infraestructura de la pantalla virtual.
while IFS= read -r -d '' library; do
    dependencies=$("${clean[@]}" ldd "$library")
    if [[ $dependencies == *"not found"* ]]; then
        echo "Biblioteca sin resolver en $library"
        exit 1
    fi
done < <(find /usr/lib/cro-desktop -type f -name '*.so*' -print0)
sudo apt-get install --yes --no-install-recommends xvfb xauth openbox xdotool wmctrl \
    libgtk-3-bin libglib2.0-bin dbus-daemon
exercise_desktop() {
    "${clean[@]}" timeout 180s xvfb-run -a -s '-screen 0 1366x768x24' dbus-run-session -- bash -euo pipefail -s -- "$@" <<'DISPLAY'
openbox --sm-disable &
wm=$!
trap 'kill "$wm" 2>/dev/null || true' EXIT
timeout 15s bash -c 'until wmctrl -m >/dev/null 2>&1; do sleep 0.1; done'
# La entrada de usuario gana por ID. GIO permite probar la del sistema por su ruta.
if (( $# )); then
    # Tras actualizar, comprobar también el acceso por ID sin una entrada de usuario.
    XDG_DATA_HOME="$HOME/system-only" gtk-launch org.cro.ReviewDesktop
else
    gtk-launch org.cro.ReviewDesktop
    timeout 15s bash -c 'until [[ -f user-entry-launched ]]; do sleep 0.1; done'
    gio launch /usr/share/applications/org.cro.ReviewDesktop.desktop
fi
window=$(timeout 30s xdotool search --sync --onlyvisible --limit 1 --name '^Code Review Orchestrator')
pid=$(xdotool getwindowpid "$window")
mapfile -d '' -t args < "/proc/$pid/cmdline"
[[ ${args[0]} == /usr/bin/python3 && ${args[2]} == /usr/lib/cro-desktop/cro && ${args[3]} == gui ]]
grep -Fq '/usr/lib/cro-desktop/PySide6/QtWidgets.abi3.so' "/proc/$pid/maps"
echo "Ventana visible desde la entrada de sistema con el Qt del paquete."
wmctrl -ic "$window"
timeout 15s tail --pid="$pid" -f /dev/null

if command -v codex >/dev/null; then exit 1; fi
export PATH="$HOME/bin:/usr/bin:/bin"
[[ $(command -v codex) == "$HOME/bin/codex" ]]
/usr/bin/python3 -ISB check_app.py /usr/lib/cro-desktop "$@"
DISPLAY
}
exercise_desktop

test -d proyecto
views=(cro-vista-*/vista.json)
reports=(cro-revision-*/registro/resultado.json)
[[ ${#views[@]} -eq 1 && -s ${views[0]} && ${#reports[@]} -eq 1 && -s ${reports[0]} ]]
find proyecto base.git cro-vista-* cro-revision-* "$shadow" -type f -print0 | xargs -0 sha256sum > "$work/private.sha256"
reinstall_and_remove() {
    sudo apt-get install --yes --no-install-recommends --reinstall "$deb"
    verify_install
    sha256sum --quiet --check "$work/private.sha256"
    sudo apt-get purge --yes cro-desktop
    [[ ! -e /usr/bin/cro-desktop && ! -e /usr/lib/cro-desktop && ! -e $desktop ]]
    sha256sum --quiet --check "$work/private.sha256"
    echo "La reinstalación y la retirada conservaron el proyecto, la vista, el registro y la entrada de usuario."
}
reinstall_and_remove

# Actualización real desde la publicación anterior, solo en este runner desechable.
old="$pool/cro-desktop_2.3.0_amd64.deb"
curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --retry 3 --max-time 120 --output "$old" \
    https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/download/v2.3.0/cro-desktop_2.3.0_amd64.deb
echo "8233355c56544abc944a49672c9e8c3a63da08dd381e1ec04626c4f3cd67e26a  $old" | sha256sum --strict --check -
dpkg --compare-versions "$(dpkg-deb -f "$deb" Version)" gt "$(dpkg-deb -f "$old" Version)"
sudo apt-get install --yes --no-install-recommends "$old"
[[ $(dpkg-query -W -f='${Version}' cro-desktop) == 2.3.0 ]]
previous=$("${clean[@]}" /usr/bin/python3 -ISB check_app.py --save-previous /usr/lib/cro-desktop)
[[ -s $previous && $previous != "$home/${views[0]}" ]]
sha256sum "$previous" calls.jsonl >> "$work/private.sha256"
sudo apt-get install --yes --no-install-recommends "$deb"
verify_install
sha256sum --quiet --check "$work/private.sha256"
exercise_desktop "$previous"
sha256sum --quiet --check "$work/private.sha256"
reinstall_and_remove
