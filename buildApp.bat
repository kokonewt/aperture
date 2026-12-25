@echo off

rem Needs: pip install pyinstaller pywebview pillow piexif geocoder
rem The app.spec file holds the bundled data (ui, locales, fonts, icon).
pyinstaller --noconfirm app.spec

pause
