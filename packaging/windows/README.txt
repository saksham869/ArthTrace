ArthTrace for Windows
=====================

To start ArthTrace, double-click ArthTrace.bat. A black window opens, and then ArthTrace opens in your browser.
Keep the window open while you work. To stop ArthTrace, close the window.

Only this computer can reach ArthTrace. It does not listen on your network, and it sends nothing to the
internet. Your cases are kept in the folder "ArthTrace data" in your user folder. In ArthTrace, Settings makes a
backup of it as one zip, which restores on another computer: keep it as safely as your other client files.

The first time, Windows may say it protected your PC, because the file came from the internet. Click
"More info", then "Run anyway".

Nothing else needs installing. Two tools are used when they are on this computer:
- Tesseract OCR reads scanned PDFs. Install it with the Windows installer from
  https://github.com/UB-Mannheim/tesseract/wiki, keeping English: ArthTrace finds it where the installer puts
  it, and its Settings page says whether it does. Without it, ArthTrace refuses a scan and says how to give it a
  reading made on another computer.
- LibreOffice checks the formulas in each working paper. Without it, the working paper is still made.

A new version: unzip it beside this one and start its ArthTrace.bat. Your cases stay in "ArthTrace data".

BUILD.txt names the version of ArthTrace in this folder and every package it carries.
