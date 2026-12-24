@echo off
rem ArthTrace on this computer. Double-click to start it: it opens in your browser, and only this computer can
rem reach it. Cases are kept in "ArthTrace data" in your user folder. Close this window to stop ArthTrace.
title ArthTrace
"%~dp0python\python.exe" -m arth_service.desktop --screens "%~dp0screens" --data "%USERPROFILE%\ArthTrace data" %*
if errorlevel 1 pause
