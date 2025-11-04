@echo off

REM This batch file starts the screenshot processor.
REM It assumes the script is in the same directory.

REM To run silently in the background, change 'python.exe' to 'pythonw.exe'.

echo Starting screenshot_processor.py...

REM Use python.exe to see console output for debugging.
python.exe screenshot_processor.py

pause

REM To run silently, comment out the lines above and uncomment the line below.
REM pythonw.exe screenshot_processor.py
