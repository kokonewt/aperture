@echo off

pyinstaller --noconsole --onefile --icon=icon.ico --add-data "resources/icons;resources/icons" --add-data "resources/fonts;resources/fonts" app.py

pause
