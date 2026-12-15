@echo off
rem Build a standalone pkcap folder in dist\pkcap (requires: pip install pyinstaller pillow)
setlocal
cd /d "%~dp0"
python tools_make_icon.py || exit /b 1
python -m PyInstaller --noconfirm --clean --windowed --onedir --name pkcap ^
  --icon assets\pkcap.ico ^
  --add-data "pkcap\icon.png;pkcap" ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtPdf --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization ^
  --exclude-module tkinter ^
  pkcap.pyw || exit /b 1
rem Drop files a widgets app does not need
del /q dist\pkcap\_internal\PySide6\opengl32sw.dll 2>nul
rmdir /s /q dist\pkcap\_internal\PySide6\translations 2>nul
rem Bundle ffmpeg.exe if it can be found, so the folder runs on machines without ffmpeg
for /f "delims=" %%F in ('where ffmpeg 2^>nul') do (
  copy /y "%%F" dist\pkcap\ffmpeg.exe >nul
  goto :done
rem Licence texts must travel with the binaries
copy /y LICENSE dist\pkcap\LICENSE.txt >nul
copy /y THIRD_PARTY_NOTICES.txt dist\pkcap\ >nul
xcopy /y /i /q licenses dist\pkcap\licenses >nul
)
echo ffmpeg.exe not found on PATH - copy it into dist\pkcap yourself.
:done
rem Licence texts must travel with the binaries
copy /y LICENSE dist\pkcap\LICENSE.txt >nul
copy /y THIRD_PARTY_NOTICES.txt dist\pkcap\ >nul
xcopy /y /i /q licenses dist\pkcap\licenses >nul
echo Built dist\pkcap\pkcap.exe
