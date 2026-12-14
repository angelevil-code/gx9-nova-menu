@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
echo ================================
echo   GX9 换 LUT（卡插电脑即可）
echo ================================
echo.
python tools\card_look.py list
if errorlevel 1 goto :end
echo.
set /p LOOK=请输入 look 名字（例如 gold-200，直接回车退出）: 
if "%LOOK%"=="" goto :end
python tools\card_look.py set %LOOK%
if errorlevel 1 (
  echo.
  echo 失败：名字打错了？上面列表里的名字要一字不差。
  goto :end
)
echo.
echo 完成。接下来：
echo   1) 在资源管理器里右键卡 -^> 安全弹出
echo   2) 卡插相机 -^> 开机（没反应就关机再开一次）
echo.
:end
pause
