@echo off
rem Genera "LoL Buddy.exe" a partir del codigo. Necesita: pip install pyinstaller
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --noconsole --name "LoL Buddy" --icon "%~dp0icono.ico" ^
  --add-data "%~dp0ui.html;." --add-data "%~dp0icono.ico;." ^
  --distpath "%~dp0." --workpath "%TEMP%\lolauto-build" --specpath "%TEMP%\lolauto-build" "%~dp0app.py"
if errorlevel 1 (echo. & echo Error al compilar. & pause & exit /b 1)
echo.
echo Listo: LoL Buddy.exe
pause
