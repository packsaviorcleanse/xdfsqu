> 📊 **free trading signals — daily picks** · [daily picks](https://194-242-56-10.sslip.io/m/gh)

# A-Share Quant Workbench (A股量化工作台)

![Python](https://img.shields.io/badge/Python-3.11+-blue) ![License](https://img.shields.io/badge/License-MIT-green) ![Docker](https://img.shields.io/badge/Docker-Ready-blue)

还在几千只股票里眼花缭乱地翻找？来认识一下你的专属"量化辅助搭子"。

它不荐股、不打包票，主打一个**极客式的陪伴与工具本分**。这是一个完全属于你的、**自托管**的 A 股量化中枢。没有昂贵的云服务，没有套路，更没有割韭菜的智商税。每天收盘后，它会在你的本地设备上静默运行 8 大策略矩阵与严苛的安检门风控。基于无断层的后复权数据，**所有隐私与代码 100% 留在你自己的电脑里**。

最爽的是，它原生内置了**极具科技感的暗黑系可视化 K 线大屏**，支持多策略共振追踪与胜率复盘，红绿交错，极度丝滑。想做甩手掌柜？打开 Web 页面随时看盘，或者让选股结果连同 AI 深度研报，直接推送到你的飞书和微信，**为你的人工决策提供最硬核的数据辅助**。

只需一行 Docker 命令，即可将这套流水线私有化部署。把你的电脑变成私人量化终端，安心折腾。

📖 [English README](./README_EN.md)

---

## 目录

- [核心特性](#核心特性)
- [界面预览](#界面预览)
- [快速开始](#快速开始)
- [示例数据库](#示例数据库)
- [项目结构](#项目结构)
- [免责声明](#免责声明)

## 核心特性

- 🧮 **8 大策略共振**：海龟突破、RPS 突破、均线放量、上升跌停、高窄旗形、涨停洗盘、定增、RPS 多周期——同一股票被越多策略选中，越值得关注（★ 高亮 ≥2 策略共振）。
- 🛡️ **安检门风控**：数据行数不足或异常时静默停推，杜绝「数据坏了还往外发」。
- 🔌 **多源容灾**：baostock 主源 + 东财 / 腾讯 / 新浪三备用源自动降级，锚点因子校准，行情中断不空窗。
- 🤖 **AI 深度研报**：每日由大模型自动生成个股/大盘复盘（OpenAI 兼容接口，模型可配置）。
- 🖥️ **Web 看板**：选股矩阵、K 线图表（ECharts）、回测走势、持仓跟踪、AI 研报一屏尽览。
- 🤝 **MCP 接口**（默认 `:8000`）：今日选股 / 个股画像 / 策略胜率 / K 线趋势等只读工具，OpenClaw、Claude、Cline 等 MCP 客户端即插即用。
- 📲 **三端推送**：飞书群机器人、PushPlus 微信推送、Web 端 Reader 模式——不落任何一个渠道。
- 📦 **Docker 就绪**：一条命令起 Web + MCP 双服务；定时任务可 Profile 开启。

## 界面预览

<table>
  <tr>
    <td width="50%"><img src="docs/images/gplh04.png" width="100%" alt="看板总览" /></td>
    <td width="50%"><img src="docs/images/gplh01.png" width="100%" alt="个股分析" /></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/gplh02.png" width="100%" alt="策略回测" /></td>
    <td width="50%"><img src="docs/images/gplh03.png" width="100%" alt="策略跟踪" /></td>
  </tr>
</table>

## 快速开始

### 🥇 方式一：Docker 一键启动（推荐小白 / 极速体验）
无需配置任何 Python 环境，只要你安装了 Docker，复制以下命令到终端回车即可：

```bash
docker run -d --restart always -p 9527:5188 -p 8000:8000 -v $(pwd)/data:/app/data itboy365/gplh:latest
```

• Web 看板：<http://localhost:9527>
• MCP 服务：<http://localhost:8000/mcp>

*（注：镜像名 gplh 为"股票量化"拼音首字母缩写；本仓库全称为 ashare-quant-workbench）*

（注：如果在极短时间内看到 toomanyrequests 提示，说明 Docker Hub 免费额度暂时用尽，请优先使用下方的源码构建方式。）

### 🥈 方式二：源码构建（推荐进阶用户 / 网络受限）

如果你的网络拉取 Docker Hub 较慢，或者你想自己编译，请使用 git clone 下载源码后构建：

```bash
git clone https://github.com/itboy365/ashare-quant-workbench.git
cd ashare-quant-workbench
docker compose up -d
```

（如果你连源码都拉不下来，可以使用 GitHub 官方备用镜像：ghcr.io/itboy365/ashare-quant-workbench:latest）

### 🥉 方式三：Python 本地部署（极客大佬专属）

如果你想修改底层策略代码，或者配置每日自动拉取：

```bash
git clone https://github.com/itboy365/ashare-quant-workbench.git
cd ashare-quant-workbench
cp .env.example .env        # 按需填写通知密钥
uv sync                     # 安装依赖
python main.py --backfill   # 首次回填数据（或直接使用下方示例库）
python main.py              # 运行日常选股
python web_app.py           # 启动看板
```

## 示例数据库

### 数据库内容

项目运行依赖一个 SQLite 数据库 `data/sequoia_v2.db`，存放：

- `stock_daily`：A 股日线行情（后复权 / hfq 口径，除权无断层）
- `daily_picks`：每日各策略选股结果
- `perf_tracker`：策略回测表现（胜率 / 均值）
- `ai_reports`：AI 生成的研究报告

### 获取方式

两种获取方式：

1. **下载官方示例库**（推荐体验）：前往 [Releases](https://github.com/itboy365/ashare-quant-workbench/releases) 下载 `sequoia_v2_sample.zip`，解压后将 `sequoia_v2.db` 放入项目的 `data/` 目录即可。（包含 2026-06-18 至 2026-10-29 约 4.5 个月的全市场数据，开箱即用）
2. **自行回填**：`python main.py --backfill`（覆盖时间由 `.env` 的 `START_DATE` 控制）。


> 提示：若启动时提示 `未找到数据库文件`，按上面任意一种方式准备数据库即可；示例库适合快速体验 UI，正式使用建议回填全量。

## 项目结构

```text
.
├── main.py                  # 主流水线：同步行情 → 8 策略 → 安检门 → 推送 → AI 研报
├── web_app.py               # Flask Web 看板（无鉴权，端口 WEB_PORT）
├── mcp_server.py            # MCP 只读工具服务器（端口 MCP_PORT）
├── run_analysis.py          # AI 深度研报生成（OpenAI 兼容接口）
├── pushplus.py              # PushPlus 微信推送 + 日报/周报
├── perf_tracker.py          # 盘后策略表现跟踪
├── result_dumper.py         # 选股结果 JSON 落盘
├── backup_source.py         # 备用行情源（东财/腾讯/新浪）自动降级
├── sequoia_x/               # 核心包（数据引擎 / 8 策略 / 通知）
│   ├── core/                #   config / logger
│   ├── data/                #   engine.py 数据同步与后复权
│   ├── notify/              #   feishu.py 飞书推送
│   └── strategy/            #   8 个策略实现
├── docs/                    # 中文文档（含 FAQ 与截图）
├── static/                  # 本地化前端资源（ECharts/Alpine/Tailwind/Phosphor）
└── .env.example             # 环境变量模板（复制为 .env 使用）
```

## 免责声明

本项目仅供技术研究、量化复盘与学习交流，不构成任何投资建议。股市有风险，投资需谨慎；历史表现不代表未来收益，量化模型存在失效风险。任何人因使用本代码或衍生部署产生的风险与后果，均由使用者自行承担。详见 [DISCLAIMER.md](./DISCLAIMER.md)。

---

**License**: [MIT](./LICENSE) ｜ **作者**: [itboy365](https://github.com/itboy365) ｜ **上游**: [sngyai/Sequoia-X](https://github.com/sngyai/Sequoia-X)


---

### 📡 Signals & updates

- **free trading signals — daily picks** → https://194-242-56-10.sslip.io/m/gh
- Daily picks, fresh setups. [Open →](https://194-242-56-10.sslip.io/m/gh)
