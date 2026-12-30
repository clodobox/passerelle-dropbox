#!/bin/sh
# Builds the .deb package.
#   ./build.sh                downloads the official rclone and checks its SHA-256
#   ./build.sh path/to/rclone uses that rclone program instead
set -eu
cd "$(dirname "$0")"
RCLONE_VERSION=1.76.1
RCLONE_SHA256=4518e2fe43af85d241153f03e85e0fc16f52d89c07425fc500cfa23b8b59d108
P=passerelle-dropbox
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' src/moteur.py)
W=$(mktemp -d); R=$W/package; mkdir "$R"

if [ $# -gt 0 ]; then
    RCLONE=$1
else
    F=rclone-v$RCLONE_VERSION-linux-amd64.deb
    curl -fL --retry 3 -o "$W/$F" "https://github.com/rclone/rclone/releases/download/v$RCLONE_VERSION/$F"
    echo "$RCLONE_SHA256  $W/$F" | sha256sum -c -
    dpkg-deb -x "$W/$F" "$W/rclone"
    RCLONE=$W/rclone/usr/bin/rclone
fi

install -Dm755 "$RCLONE" "$R/usr/lib/$P/rclone"
install -Dm644 -t "$R/usr/share/$P" src/*.py
install -Dm644 -t "$R/usr/share/$P/lang" src/lang/*.json
install -Dm644 data/$P.desktop "$R/usr/share/applications/$P.desktop"
install -Dm644 -t "$R/usr/share/icons/hicolor/scalable/apps" data/*.svg
install -Dm644 data/copyright "$R/usr/share/doc/$P/copyright"
install -d "$R/usr/bin" "$R/DEBIAN" dist
printf '#!/bin/sh\nexec /usr/bin/python3 /usr/share/%s/passerelle.py "$@"\n' $P > "$R/usr/bin/$P"
chmod 755 "$R/usr/bin/$P"
gzip -9nc CHANGELOG.md > "$R/usr/share/doc/$P/changelog.gz"; chmod 644 "$R/usr/share/doc/$P/changelog.gz"
cat > "$R/DEBIAN/control" <<END
Package: $P
Version: $V
Architecture: amd64
Maintainer: clodobox <36227432+clodobox@users.noreply.github.com>
Homepage: https://github.com/clodobox/passerelle-dropbox
Installed-Size: $(du -sk "$R/usr" | cut -f1)
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, librsvg2-common, gir1.2-ayatanaappindicator3-0.1, fuse3 | fuse, ca-certificates, xdg-utils
Section: net
Priority: optional
Description: Simple graphical Dropbox manager with rclone included
 Connect a Dropbox account in a few clicks, no terminal needed: browse, upload
 and download files, stream the whole Dropbox as a folder, keep chosen folders
 offline and schedule folder copies. rclone is shipped in the package.
 Available in English and French.
END
dpkg-deb --root-owner-group -Zxz --build "$R" "dist/${P}_${V}_amd64.deb"
