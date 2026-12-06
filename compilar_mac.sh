#!/bin/bash
# Genera "LoL Buddy.app" (y LoL-Buddy-mac.zip) en una Mac. Necesita: pip install pyinstaller pillow
# GitHub Actions lo corre solo al publicar una version (.github/workflows/mac.yml).
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build-mac "dist-mac"
python3 -m PyInstaller --noconfirm --windowed --name "LoL Buddy" --icon icono.ico \
  --osx-bundle-identifier com.rubenelizalde.lolbuddy \
  --add-data "ui.html:." --add-data "icono.ico:." \
  --distpath dist-mac --workpath build-mac --specpath build-mac app.py
APP="dist-mac/LoL Buddy.app"
# Sin icono en el Dock: la ventana es la del navegador; LoL Buddy corre de fondo.
plutil -replace LSUIElement -bool YES "$APP/Contents/Info.plist"
# Firma local (ad hoc) para que macOS la deje abrir tras cambiar el Info.plist
codesign --force --deep --sign - "$APP"
ditto -c -k --sequesterRsrc --keepParent "$APP" LoL-Buddy-mac.zip
echo "Listo: $APP y LoL-Buddy-mac.zip"
