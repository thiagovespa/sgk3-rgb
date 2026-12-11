#!/bin/sh
# Gera dist/sgk3-rgb-<versão>-1.<dist>.noarch.rpm. Precisa de rpm-build,
# python3-devel, systemd-rpm-macros e desktop-file-utils (rode num Fedora).
# Uso: packaging/build-rpm.sh   (a partir da raiz do repositório)
set -eu
VER=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
TOP=$(mktemp -d)
trap 'rm -rf "$TOP"' EXIT
mkdir -p "$TOP/SOURCES" "$TOP/SPECS" dist
# Mesmo conteúdo do arquivo da tag no GitHub, mas a partir da cópia local.
tar --transform "s,^\.,sgk3-rgb-$VER," --exclude=./.git --exclude=./dist \
    --exclude=./build --exclude='*.egg-info' --exclude=__pycache__ \
    -czf "$TOP/SOURCES/sgk3-rgb-$VER.tar.gz" .
sed "s/@VERSION@/$VER/" packaging/sgk3-rgb.spec > "$TOP/SPECS/sgk3-rgb.spec"
rpmbuild -bb --define "_topdir $TOP" "$TOP/SPECS/sgk3-rgb.spec"
cp "$TOP"/RPMS/noarch/*.rpm dist/
