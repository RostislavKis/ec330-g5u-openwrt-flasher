@echo off
chcp 65001 >nul
setlocal

set "BASE=%~dp0"
set "PYDIR=%BASE%python"
set "PYEXE=%PYDIR%\python.exe"
set "PYTAR=%BASE%python-standalone.tar.gz"
set "GETPIP=%BASE%get-pip.py"

echo ============================================
echo  EC330-G5u Flasher — установщик окружения
echo ============================================

if exist "%PYEXE%" (
    echo [OK] Python уже установлен, пропускаем загрузку.
    goto :check_tkinter
)

echo.
echo [1/4] Загрузка Python 3.11 portable (включает tkinter, ~25 МБ)...
powershell -NoProfile -Command ^
  "Invoke-WebRequest -Uri 'https://github.com/indygreg/python-build-standalone/releases/download/20240224/cpython-3.11.8+20240224-x86_64-pc-windows-msvc-install_only.tar.gz' -OutFile '%PYTAR%' -UseBasicParsing" ^
  2>&1
if not exist "%PYTAR%" (
    echo [ОШИБКА] Не удалось скачать Python. Проверьте подключение к интернету.
    pause
    exit /b 1
)
echo [OK] Python скачан.

echo.
echo [2/4] Распаковка Python в папку python\...
"%SystemRoot%\System32\tar.exe" -xzf "%PYTAR%" -C "%BASE%"
if not exist "%PYEXE%" (
    echo [ОШИБКА] Не удалось распаковать Python. Требуется Windows 10 или новее.
    pause
    exit /b 1
)
del "%PYTAR%"
echo [OK] Python распакован.

echo.
echo [3/4] Загрузка get-pip.py и установка pip...
powershell -NoProfile -Command ^
  "Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%GETPIP%' -UseBasicParsing" ^
  2>&1
if not exist "%GETPIP%" (
    echo [ОШИБКА] Не удалось скачать get-pip.py.
    pause
    exit /b 1
)
"%PYEXE%" "%GETPIP%" --no-warn-script-location
if errorlevel 1 (
    echo [ОШИБКА] Установка pip завершилась с ошибкой.
    pause
    exit /b 1
)
del "%GETPIP%"
echo [OK] pip установлен.

echo.
echo [4/4] Установка зависимостей (paramiko)...
"%PYEXE%" -m pip install paramiko --no-warn-script-location
if errorlevel 1 (
    echo [ОШИБКА] Установка paramiko завершилась с ошибкой.
    pause
    exit /b 1
)
echo [OK] Зависимости установлены.

:check_tkinter
echo.
echo [ПРОВЕРКА] Проверка tkinter...
"%PYEXE%" -c "import tkinter" 2>nul
if errorlevel 1 (
    echo [ОШИБКА] tkinter недоступен в Python.
    echo         Удалите папку python\ и запустите launcher.bat снова.
    pause
    exit /b 1
)
echo [OK] tkinter доступен.

:run
echo.
echo [ЗАПУСК] Запуск GUI-приложения...
"%PYEXE%" "%BASE%gui.py"
if errorlevel 1 (
    echo.
    echo [ОШИБКА] gui.py завершился с кодом ошибки.
    pause
    exit /b 1
)

endlocal
