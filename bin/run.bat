@echo off
rem Hospital shift planner. Author: Oliver Pecka, school project, AI used for assistance
cd /d "%~dp0.."
rem Windows starts Python with the command py or python. Use py only if it really works.
py -3 --version >nul 2>nul
if errorlevel 1 (
    python src\main.py
) else (
    py -3 src\main.py
)
if errorlevel 1 pause
