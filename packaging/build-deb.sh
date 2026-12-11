#!/bin/sh
# Gera dist/sgk3-rgb_<versão>_all.deb. Precisa só de dpkg-deb (rode num Debian/Ubuntu).
# Uso: packaging/build-deb.sh   (a partir da raiz do repositório)
set -eu
VER=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
ST=$(mktemp -d)
trap 'rm -rf "$ST"' EXIT

install -Dm644 sgk3.py      "$ST/usr/lib/python3/dist-packages/sgk3.py"
install -Dm644 sgk3_gui.py  "$ST/usr/lib/python3/dist-packages/sgk3_gui.py"
for cmd in sgk3:sgk3 sgk3-gui:sgk3_gui; do
    name=${cmd%%:*}; mod=${cmd#*:}
    mkdir -p "$ST/usr/bin"
    printf '#!/usr/bin/python3\nimport sys\nfrom %s import main\nsys.exit(main())\n' "$mod" > "$ST/usr/bin/$name"
    chmod 755 "$ST/usr/bin/$name"
done
install -Dm644 70-sgk3.rules "$ST/usr/lib/udev/rules.d/70-sgk3.rules"
install -Dm644 data/io.github.thiagovespa.sgk3.desktop \
    "$ST/usr/share/applications/io.github.thiagovespa.sgk3.desktop"
install -Dm644 README.md   "$ST/usr/share/doc/sgk3-rgb/README.md"
install -Dm644 PROTOCOL.md "$ST/usr/share/doc/sgk3-rgb/PROTOCOL.md"
install -Dm644 LICENSE     "$ST/usr/share/doc/sgk3-rgb/copyright"

mkdir -p "$ST/DEBIAN"
SIZE=$(du -sk "$ST/usr" | cut -f1)
cat > "$ST/DEBIAN/control" <<CTRL
Package: sgk3-rgb
Version: $VER
Architecture: all
Maintainer: Thiago Vespa <thiago@thiagovespa.com.br>
Installed-Size: $SIZE
Depends: python3 (>= 3.10)
Recommends: python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.5)
Section: utils
Priority: optional
Homepage: https://github.com/thiagovespa/sgk3-rgb
Description: Sharkoon SKILLER MECH SGK3 keyboard configuration
 Lighting effects, per-key colours, macros, key remapping and a gamer
 profile for the Sharkoon SKILLER MECH SGK3 (USB 0c45:8513), stored in the
 keyboard itself. Includes the sgk3 command-line tool, the sgk3-gui GTK 4
 interface (needs the recommended packages) and a udev rule that gives the
 logged-in user access to the keyboard's configuration interface only.
CTRL
for s in postinst postrm; do
    printf '#!/bin/sh\nset -e\nif command -v udevadm >/dev/null 2>&1; then\n    udevadm control --reload-rules || true\n    udevadm trigger --subsystem-match=hidraw || true\nfi\n' > "$ST/DEBIAN/$s"
    chmod 755 "$ST/DEBIAN/$s"
done

mkdir -p dist
dpkg-deb --root-owner-group --build "$ST" "dist/sgk3-rgb_${VER}_all.deb"
