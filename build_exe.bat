@echo off
REM ============================================================
REM  Build MinecraftServerLauncher.exe with PyInstaller.
REM  Run this on Windows with Python 3.10+ installed.
REM ============================================================
setlocal

where python >nul 2>nul
if errorlevel 1 (
  echo Python not found on PATH. Install Python 3.10+ from python.org first.
  exit /b 1
)

echo Installing build dependency (PyInstaller)...
python -m pip install --quiet --upgrade pyinstaller || (echo pip install failed & exit /b 1)

echo Building EXE...
python -m PyInstaller --noconfirm --onefile --windowed ^
  --name MinecraftServerLauncher ^
  launcher.py

echo.
if exist "dist\MinecraftServerLauncher.exe" (
  echo  DONE -> dist\MinecraftServerLauncher.exe
) else (
  echo  Build did not produce the exe. Check the output above.
  exit /b 1
)
endlocal
