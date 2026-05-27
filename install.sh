#!/bin/bash
set -e
echo "=== LPX 工具箱安裝 ==="

# 建議用虛擬環境
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
    echo "✓ 建立虛擬環境 .venv"
fi

source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

echo ""
echo "=== 安裝完成 ==="
echo "啟動方式："
echo "  source .venv/bin/activate"
echo "  python src/main.py"
