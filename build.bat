@echo off
setlocal

cd /d "%~dp0"
if errorlevel 1 (
	echo [ERROR] Could not switch to the repository directory.
	exit /b 1
)

echo ====================================================
echo Building Taskbar Metering Executable via PyInstaller
echo ====================================================

set "PYTHON_CMD="
set "PYINSTALLER_CMD="

if exist ".venv\Scripts\python.exe" set "PYTHON_CMD=.venv\Scripts\python.exe"
if not defined PYTHON_CMD if exist "venv\Scripts\python.exe" set "PYTHON_CMD=venv\Scripts\python.exe"
if not defined PYTHON_CMD set "PYTHON_CMD=python"

"%PYTHON_CMD%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
	echo [ERROR] PyInstaller is not available for "%PYTHON_CMD%".
	echo         Install it in that environment: "%PYTHON_CMD%" -m pip install -r requirements-build.txt
	exit /b 1
)

set "PYINSTALLER_CMD=%PYTHON_CMD% -m PyInstaller"

REM Clean up previous build outputs
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

REM Single-file windowed build (no spec file needed)
%PYINSTALLER_CMD% --noconfirm --clean --onefile --windowed --name taskbar_meter --icon assets\taskbar_metering.ico main.py

if errorlevel 1 (
	echo ====================================================
	echo Build FAILED.
	echo ====================================================
	exit /b 1
)

echo ====================================================
echo Build Complete! Output executable is in the dist/ folder.
echo ====================================================
exit /b 0

