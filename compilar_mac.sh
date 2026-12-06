#!/bin/bash
# Genera "LoL Buddy.app" y su .zip en una Mac (Intel o chip Apple: sale para la Mac donde se compila).
# Necesita: pip install pyinstaller pillow.  Uso: bash compilar_mac.sh [nombre.zip]
# GitHub Actions lo corre solo al publicar una version (.github/workflows/mac.yml).
set -euo pipefail
cd "$(dirname "$0")"
ZIP="${1:-LoL-Buddy-mac.zip}"
rm -rf build-mac "dist-mac"
HERE="$PWD"   # rutas absolutas: PyInstaller lee las relativas desde la carpeta del .spec
python3 -m PyInstaller --noconfirm --windowed --name "LoL Buddy" --icon "$HERE/icono.ico" \
  --osx-bundle-identifier com.rubenelizalde.lolbuddy \
  --add-data "$HERE/ui.html:." --add-data "$HERE/icono.ico:." \
  --distpath "$HERE/dist-mac" --workpath "$HERE/build-mac" --specpath "$HERE/build-mac" "$HERE/app.py"
APP="dist-mac/LoL Buddy.app"
# Sin icono en el Dock: la ventana es la del navegador; LoL Buddy corre de fondo.
plutil -replace LSUIElement -bool YES "$APP/Contents/Info.plist"
# Firma local (ad hoc) para que macOS la deje abrir tras cambiar el Info.plist
codesign --force --deep --sign - "$APP"
ditto -c -k --sequesterRsrc --keepParent "$APP" "$ZIP"
echo "Listo: $APP y $ZIP"
