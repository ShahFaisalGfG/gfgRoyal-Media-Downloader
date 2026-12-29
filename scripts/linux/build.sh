#!/bin/sh
# Build gfgRoyal Media Downloader for Linux: the app folder, the AppImage, and the .deb, in build/linux/.
#
# Run it in the container (scripts/linux/Dockerfile), whose Ubuntu 22.04 libraries are old enough for
# every distribution the app supports:
#   docker build -f scripts/linux/Dockerfile -t gfgmd-linux .
#   docker run --rm -v "$PWD:/src" gfgmd-linux sh scripts/linux/build.sh
set -eu
cd "$(dirname "$0")/../.."
files=scripts/linux/files
out=build/linux
name=gfgRoyal-Media-Downloader
version=$(python3 scripts/read_meta.py | python3 -c 'import json, sys; print(json.load(sys.stdin)["Version"])')

if [ -e gfgmd/config/update_staging.py ]; then
    echo "gfgmd/config/update_staging.py is a local test file; delete it first." >&2
    exit 1
fi
rm -rf "$out"
mkdir -p "$out"
# Off the mounted folder, which is slow and keeps no permissions when it is a folder of Windows.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

python3 -m PyInstaller --noconfirm --clean --distpath "$work/dist" --workpath "$work/pyinstaller" \
    "scripts/linux/$name.spec"
app="$work/dist/$name"
strip --strip-unneeded "$app/_internal/libpython3.12.so.1.0"
mkdir "$app/licenses"
# The licence of each library the build took from this system.
mkdir "$app/licenses/Linux"
for library in "$app"/_internal/lib*.so* "$app"/_internal/PySide6/lib*.so*; do
    [ -f "$library" ] || continue
    package=$(dpkg -S "*/$(basename "$library")" 2>/dev/null | head -n 1 | cut -d: -f1)
    if [ -n "$package" ]; then cp -L "/usr/share/doc/$package/copyright" "$app/licenses/Linux/$package.txt"; fi
done
cp LICENSE "$app/LICENSE.txt"
cp THIRD_PARTY_NOTICES.md "$app/"
python3 scripts/make_readme_html.py --repo-url https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader \
    --sibling LICENSE=LICENSE.txt --out-dir "$app/docs"

echo "Checking the build"
if find "$app" -xtype l | grep .; then echo "These links lead nowhere"; exit 1; fi
if find "$app" -name 'libreadline*' | grep .; then echo "GPL library in the build"; exit 1; fi
QT_QPA_PLATFORM=offscreen timeout 180 "$app/$name" --self-test "$work/self-test.txt" || { cat "$work/self-test.txt"; exit 1; }
cat "$work/self-test.txt"
[ "$("$app/gfgmd" --version)" = "gfgmd $version" ]
"$app/gfgmd" skill show --json > /dev/null

icons() {  # icons <folder>: the app's icon in the sizes desktops look for
    for size in 16 24 32 48 256; do
        install -Dm644 "gfgmd/assets/icons/Square44x44Logo.targetsize-$size.png" "$1/hicolor/${size}x$size/apps/gfgmd.png"
    done
}

echo "Packing the AppImage"
appdir="$work/AppDir"
cp -r "$app" "$appdir"
install -m755 "$files/AppRun" "$appdir/AppRun"
install -m644 "$files/gfgmd.desktop" "$appdir/gfgmd.desktop"
install -m644 gfgmd/assets/icons/Square44x44Logo.targetsize-256.png "$appdir/gfgmd.png"
ln -s gfgmd.png "$appdir/.DirIcon"
desktop-file-validate "$appdir/gfgmd.desktop"
appimage="$out/${name}_${version}_x86_64.AppImage"
mksquashfs "$appdir" "$work/app.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet -no-progress
cat /opt/appimage-runtime "$work/app.squashfs" > "$appimage"
chmod 755 "$appimage"

echo "Packing the .deb"
deb="$work/deb"
mkdir -p "$deb/opt" "$deb/usr/bin" "$deb/DEBIAN"
cp -r "$app" "$deb/opt/$name"
ln -s "/opt/$name/gfgmd" "$deb/usr/bin/gfgmd"
sed "s|^Exec=|Exec=/opt/$name/|" "$files/gfgmd.desktop" > "$work/gfgmd.desktop"
install -Dm644 "$work/gfgmd.desktop" "$deb/usr/share/applications/gfgmd.desktop"
install -Dm644 "$files/apparmor" "$deb/opt/$name/apparmor"
for script in postinst prerm; do install -m755 "$files/$script" "$deb/DEBIAN/$script"; done
install -Dm644 LICENSE "$deb/usr/share/doc/gfgmd/copyright"
icons "$deb/usr/share/icons"
desktop-file-validate "$deb/usr/share/applications/gfgmd.desktop"
sed -e "s/@VERSION@/$version/" -e "s/@SIZE@/$(du -sk "$deb/opt" | cut -f1)/" "$files/control" > "$deb/DEBIAN/control"
chmod -R u=rwX,go=rX "$deb"
chmod 755 "$deb/DEBIAN/postinst" "$deb/DEBIAN/prerm"
dpkg-deb --root-owner-group -Zxz --build "$deb" "$out/gfgmd_${version}_amd64.deb"

ls -l "$out"
