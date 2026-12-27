@echo off
chcp 65001 >nul
title prompt-builder
rem PB_PYTHON に Python のパスを入れると、その Python で起動します（無ければ PATH の python）。
if defined PB_PYTHON (set "PY=%PB_PYTHON%") else (set "PY=python")
"%PY%" -I "%~dp0server.py" --open
pause
