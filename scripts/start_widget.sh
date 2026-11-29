#!/bin/bash
# 启动/重启桌面挂件
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
pkill -f "scripts/widget_app.py" 2>/dev/null
sleep 1
open -a "$ROOT/widget/特勤收益.app"
