@echo off

pyinstaller --noconsole --onefile --icon=icon.ico --add-data "resources/icons;resources/icons" --add-data "resources/fonts;resources/fonts" --add-data "locales;locales" app.py

pause
