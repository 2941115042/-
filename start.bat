========================================================================================
@echo off
chcp 65001 > nul
echo ========================================
echo   电商比价系统 - 快速启动脚本 (Windows)
echo ========================================
echo.

REM 检查是否已创建虚拟环境
if not exist "venv" (
    echo [1/5] 创建Python虚拟环境...
    python -m venv venv
    if errorlevel 1 (
        echo ❌ 创建虚拟环境失败！请检查Python是否已安装。
        pause
        exit /b 1
    )
    echo ✅ 虚拟环境创建成功！
    echo.
)

REM 激活虚拟环境
echo [2/5] 激活虚拟环境...
call venv\Scripts\activate
if errorlevel 1 (
    echo ❌ 激活虚拟环境失败！
    pause
    exit /b 1
)
echo ✅ 虚拟环境已激活！
echo.

REM 安装依赖
echo [3/5] 检查并安装Python依赖包...
pip install -r requirements.txt -q
if errorlevel 1 (
    echo ⚠️ 部分依赖包安装可能有问题，请检查网络连接。
)
echo ✅ 依赖包检查/安装完成！
echo.

REM 检查环境配置
if not exist ".env" (
    echo ⚠️  未找到 .env 配置文件！
    echo 正在从 .env.example 复制...
    copy .env.example .env
    echo.
    echo ======================================================
    echo 📝 请编辑 .env 文件，填入您的MySQL数据库配置！
    echo 配置完成后，请重新运行此脚本。
    echo ======================================================
    echo.
    notepad .env
    pause
    exit /b 0
)
echo ✅ 配置文件已就绪！
echo.

REM 检查数据库
echo [4/5] 准备数据库...
echo.
echo ======================================================
echo 💡 快速开始选项：
echo.
echo 1. 使用测试数据 (推荐，无需爬虫)
echo 2. 初始化数据库后运行爬虫
echo 3. 直接启动Web应用 (需要数据库已有数据)
echo.
set /p choice="请选择 (1/2/3): "

if "%choice%"=="1" (
    echo.
    echo 正在初始化数据库并生成测试数据...
    python init_db.py
    echo.
    python generate_test_data.py
    goto start_web
)

if "%choice%"=="2" (
    echo.
    python init_db.py
    echo.
    echo 现在运行爬虫采集数据...
    echo.
    set /p keyword="请输入要搜索的商品关键词 (默认: iPhone 15): "
    if "%keyword%"=="" set keyword="iPhone 15"
    python backend\spider_manager.py --keyword %keyword%
    goto start_web
)

if "%choice%"=="3" (
    echo.
    echo 跳过数据准备，直接启动Web应用...
    goto start_web
)

echo.
echo ❌ 无效的选择！
pause
exit /b 1

:start_web
echo.
echo [5/5] 启动Web应用...
echo.
echo ======================================================
echo 🎉 系统即将启动！
echo.
echo 🌐 Web访问地址：http://localhost:5000
echo.
echo 按 Ctrl+C 可以停止服务器
echo ======================================================
echo.

python app.py

pause


========