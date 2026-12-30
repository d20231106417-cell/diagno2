@echo off
cd /d "%~dp0"
call venv\Scripts\activate.bat
pip install -r requirements-extra.txt
python -m pytest tests -q
pause
