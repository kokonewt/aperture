@echo off

rem Needs: pip install pyinstaller pywebview pillow piexif geocoder
rem and tools\install_raw.bat once, for RAW support, subject masks and AI Denoise in Develop.
rem The app.spec file holds the bundled data (ui, locales, fonts, icon).
pyinstaller --noconfirm app.spec

pause
