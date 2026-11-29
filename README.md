# 三角洲行动 · 特勤处制造收益面板

把游戏内交易行的实时价格聚合起来，算出四个制造台（工作台 / 防具台 / 技术中心 / 制药台）每个配方的每小时利润，做成三个可用的东西：

- 电脑上的完整看板（本地 HTML）
- 桌面置顶小挂件（macOS 原生窗口）
- 手机端 PWA（在线链接，可添加到主屏幕）

## 数据说明

数据源是公开的第三方行情站 [shushu.fan](https://shushu.fan/chi/profitRank)，服务端每 3 分钟抓一次；源站按约 10 分钟一档发布，且存在多个 CDN 副本，脚本会多重采样并保留最新批次，避免抓到旧数据。

**关键提醒**：两家公开数据源的**名次一致，但绝对值差 20–40%**。这里的数字是行情站的毛利润口径，材料涨价会直接吃掉利润，下单前请以游戏内交易行实际到手价为准。

面板显示的 `更新 HH:MM · N分前` 是源站批次时间，超过 20 分钟会变黄——那是源站停更，不是抓取出错。

## 目录结构

```
.
├── app/                      # 手机端 PWA 服务
│   ├── server.py             # 纯标准库 HTTP 服务，提供 /api/data
│   ├── index.html            # 移动端页面
│   ├── manifest.webmanifest  # PWA 清单
│   ├── make_icons.py         # 生成图标（纯标准库）
│   └── icon-*.png
├── scripts/
│   ├── fetch_manufacture.py  # 抓数据 + 生成看板与挂件页面
│   ├── dashboard_template.html
│   ├── widget_template.html
│   ├── widget_app.py         # 桌面挂件本体（PyObjC + WKWebView）
│   ├── build_widget.sh       # 打包桌面挂件 .app
│   └── start_widget.sh       # 启动 / 重启挂件
├── widget/                   # 桌面挂件产物
└── data/                     # 数据快照（运行脚本后生成）
```

## 快速开始

### 1. 刷新数据 + 生成看板

```bash
python3 scripts/fetch_manufacture.py
```

产出根目录的 `制造收益看板.html`，以及 `widget/特勤收益挂件.html`、`data/manufacture_latest.{json,csv}`。

### 2. 桌面挂件（仅 macOS）

依赖系统 Python 的 PyObjC（需要安装 Command Line Tools）：

```bash
bash scripts/build_widget.sh   # 首次打包
bash scripts/start_widget.sh   # 启动 / 重启
```

挂件特性：无边框置顶、可拖动、四台切换、收货间隔 6/8/12/24h、制造等级切换、每 10 分钟自动刷新、右上角 × 关闭。

### 3. 手机端

本地启动：

```bash
cd app && PORT=8000 python3 server.py
```

浏览器打开 `http://localhost:8000`。服务端每 3 分钟抓一次行情，前端每 60 秒取一次最新结果。

在线版本已部署为 PWA，打开链接后「添加到主屏幕」即可全屏使用，不依赖你的电脑开机。

## 实现方式

- 没有第三方 Python 依赖，全部用标准库。
- 源站是 Next.js 页面，数据在 `self.__next_f.push([1,"..."])` 载荷里；也支持直接请求 `RSC: 1` 通道，体积减半且缓存键不同。
- 抓取时对字符串块逐个 `json.loads` 后拼接，用字符串感知的括号匹配提取 `stations`，避免整体替换转义破坏 JSON。
- 桌面挂件用 PyObjC + WKWebView 的无边框置顶窗口，不占 Dock；页面通过 `webkit.messageHandlers` 与原生层通信（拖拽 / 关闭）。

## 已知问题

- 本机若移除了 Command Line Tools，系统 `/usr/bin/python3` 将无法启动，桌面挂件也会跟着失效；重装 CLT 后恢复。
- 手机端在线链接是公开的，任何人拿到都能访问。
