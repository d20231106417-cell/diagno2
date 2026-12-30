@echo off
cd /d "%~dp0"
echo ===== Diagno: first-time setup and start =====
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.11 or 3.12 from python.org and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
if not exist venv (
  echo Creating virtual environment...
  python -m venv venv
)
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Install failed. If the error mentions "shap" or "numba", delete the line "shap>=0.45" from requirements.txt and run this file again.
  pause
  exit /b 1
)
echo.
echo Starting Diagno. The first start trains the AI model (about 10-30 seconds).
start "" cmd /c "timeout /t 20 >nul & start http://127.0.0.1:8000"
uvicorn app.main:app --port 8000
pause
