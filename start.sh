========================================================================================
#!/bin/bash

echo "========================================"
echo "  电商比价系统 - 快速启动脚本 (Linux/Mac)"
echo "========================================"
echo ""

# 检查是否已创建虚拟环境
if [ ! -d "venv" ]; then
    echo "[1/5] 创建Python虚拟环境..."
    python3 -m venv venv
    if [ $? -ne 0 ]; then
        echo "❌ 创建虚拟环境失败！请检查Python是否已安装。"
        exit 1
    fi
    echo "✅ 虚拟环境创建成功！"
    echo ""
fi

# 激活虚拟环境
echo "[2/5] 激活虚拟环境..."
source venv/bin/activate
if [ $? -ne 0 ]; then
    echo "❌ 激活虚拟环境失败！"
    exit 1
fi
echo "✅ 虚拟环境已激活！"
echo ""

# 安装依赖
echo "[3/5] 检查并安装Python依赖包..."
pip install -r requirements.txt -q
if [ $? -ne 0 ]; then
    echo "⚠️ 部分依赖包安装可能有问题，请检查网络连接。"
fi
echo "✅ 依赖包检查/安装完成！"
echo ""

# 检查环境配置
if [ ! -f ".env" ]; then
    echo "⚠️ 未找到 .env 配置文件！"
    echo "正在从 .env.example 复制..."
    cp .env.example .env
    echo ""
    echo "======================================================"
    echo "📝 请编辑 .env 文件，填入您的MySQL数据库配置！"
    echo "配置完成后，请重新运行此脚本。"
    echo "======================================================"
    echo ""
    if command -v nano &> /dev/null; then
        nano .env
    elif command -v vim &> /dev/null; then
        vim .env
    else
        echo "请手动编辑 .env 文件"
    fi
    exit 0
fi
echo "✅ 配置文件已就绪！"
echo ""

# 检查数据库
echo "[4/5] 准备数据库..."
echo ""
echo "======================================================"
echo "💡 快速开始选项："
echo ""
echo "1. 使用测试数据 (推荐，无需爬虫)"
echo "2. 初始化数据库后运行爬虫"
echo "3. 直接启动Web应用 (需要数据库已有数据)"
echo ""
read -p "请选择 (1/2/3): " choice

case $choice in
    1)
        echo ""
        echo "正在初始化数据库并生成测试数据..."
        python init_db.py
        echo ""
        python generate_test_data.py
        ;;
    2)
        echo ""
        python init_db.py
        echo ""
        echo "现在运行爬虫采集数据..."
        echo ""
        read -p "请输入要搜索的商品关键词 (默认: iPhone 15): " keyword
        keyword=${keyword:-"iPhone 15"}
        python spider_manager.py --keyword "$keyword"
        ;;
    3)
        echo ""
        echo "跳过数据准备，直接启动Web应用..."
        ;;
    *)
        echo ""
        echo "❌ 无效的选择！"
        exit 1
        ;;
esac

echo ""
echo "[5/5] 启动Web应用..."
echo ""
echo "======================================================"
echo "🎉 系统即将启动！"
echo ""
echo "🌐 Web访问地址：http://localhost:5000"
echo ""
echo "按 Ctrl+C 可以停止服务器"
echo "======================================================"
echo ""

python app.py


========