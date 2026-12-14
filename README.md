# Virtuoso Floorplan `v1.1.0`

一个面向模拟与混合信号 IC 设计的 **AI 协作版图工作台插件**（兼容 **Codex**、**Antigravity / Gemini**、**Claude Code** 及通用 CLI Agent）。选定 Cadence Virtuoso 中的目标 `lib/TOP` 后，**默认先在同库创建受控工作副本（原件严格只读）**，再生成分层浏览器工作台：左侧浏览层次、中央手摆单指/多单元阵列与查看多层布线、右侧与电路原理图双向联动。

在顶部统一的**「本轮建议 / 要求」**输入框写下意图后，可一键触发四项协作流程：
1. **Auto Floorplan** — 布局粗排与共质心/对称/碰撞复核；
2. **Auto Routing** — Guard Ring 与多层金属/过孔规划，并实时叠加回画布；
3. **反向导入版图** — 从已有 OA `layout` 只读提取真实金属、过孔、端口与护环回填工作台；
4. **生成 Virtuoso 版图** — 按原件只读保护原则导出 OA 蓝图、生成受控副本并串联 Calibre 签核；下方支持勾选 **「独立 Agent 复核网页与实版」**，自动启用生成前（Round-1 网页版图）+ 生成后（Round-2 实片与签核报告）的双审闭环。

![Virtuoso Floorplan v1.1.0：原理图联动、Guard Ring 与多层走线叠加、图层过滤及四项协作开关](docs/demo.png)

> **首次使用请直接看：[完整用户操作手册（docs/USER_MANUAL.md）](docs/USER_MANUAL.md)** — 从 Virtuoso Bridge 连接、CIW PID 核验、对话框话术模板、说“开始版图”启动接单，到四大协作开关、独立 Agent 双审闭环与常见排错一步一步讲清。

## v1.1.0 核心能力与改版亮点

- **开局即建受控工作副本（全程同副本、不切端口）**：`floorplan.py capture --create-replica`（或 `prepare-replica`）在选定 `TOP` 时即告知用户并在同库克隆 `<TOP>_<agent>` 副本（原件严格只读），后续补 dummy、改原理图、布线与生成 OA 都在同一副本与同一网页端口连贯完成。
- **提前绑定 DRC / LVS / Antenna / PEX Rulefile 与工艺金属规则**：`profile.json` 支持 `signoff` 与 `metal_rules` 配置段，随工作区持久化至 `dist/signoff-config.json`，`audit-routing` 与 `oa-blueprint` 自动继承，避免落片时才临时找规则文件。
- **实时快照真值 + MOS/电阻原生节距贴合校准**：`oa_workflow.py --snapshot` 直接读取网页最新手摆与 `Auto Floorplan` 坐标（杜绝读到过期磁盘文件），并自动识别 MOS 零间距紧贴行（`abut_pitch_um`）与电阻/Dummy 叠层（按原件真实 `w + segSp` 计算 `oaAlignedCenter`），解决实片电阻 dummy 与 MOS 阵列对不齐的痛点。
- **多层布线与 Guard Ring 可视化叠加**：新增「显示/隐藏连线」开关与交互式图例，点击图例按钮即可按层独立显隐 `GuardRing / M1..Mn / Via / Port`；点击画布中任意金属线、护环或端口即可与原理图双向高亮整条网络（支持总线表达式展开）。
- **四项协作开关复用同一建议框**：`Auto Floorplan`、`Auto Routing`、`反向导入版图`（附「含护环与金属连线」选项）、`生成 Virtuoso 版图`（附「独立 Agent 复核网页与实版」选项）统一走本地 SQLite 协作队列，支持热刷新布线覆盖层（`/api/routing`）及长等待静默监听（`wait --seconds 3600` / `--until-request`）。
- **多单元无源器件拆分**：除 MOS 单指（`copies × fingers`）外，支持在工艺配置中对电容/电阻阵列开启 `split_units`（`unitArray` / `capUnits`），按单元独立手摆与贴边吸附。
- **无头工程工具链（Headless Toolchain）**：
  - `scripts/engine.js`：输出外框、纵横比、信号网 HPWL、Top-N 最长网、器件重心（centroids）与零重叠门禁导出；
  - `scripts/fp_lib.py`：8 朝向 `pose_for_topleft`、`place_abba_rows` 共质心排布与差分重心失配审计；
  - `scripts/check_routing.js`：基于可配置工艺规则的**递归跨层次布线 & DRC 预检**（最小线宽、异网短路/间距、过孔间距、跨层子块展平）；
  - `scripts/render_layout.py`：无头高分辨率 PNG 渲染器（可选 `matplotlib`，支持叠加 Guard Ring/金属走线、标准单元电源轨朝向标、dummy 阴影与关键网飞线）；
  - `scripts/reverse_import.py`：只读 SKILL 导出已有 OA `layout`，用正交多边形水平扫描线精确拆矩形并写入 `routing-plan.js`；
  - `scripts/oa_workflow.py`：原件只读保护命名（`<orig>_<agent>`）、Web→OA 坐标蓝图导出、Calibre 5/6 步签核清单与独立双审包。
- **多 AI 助手兼容**：解除单一宿主限制，`bridge.py` 支持 `FLOORPLAN_CHAT_ID` / `CODEX_THREAD_ID` / `ANTIGRAVITY_CONVERSATION_ID` / `CLAUDE_SESSION_ID` / `--chat-id` 与 `--agent-name`。

## 安装与前置依赖

### 1. 安装本插件（Virtuoso Floorplan）

**在 Codex 中安装**：下载仓库或解压源码包，从包含本 README 的目录运行：

```sh
git clone https://github.com/BlackieOnly/virtuoso-floorplan.git
cd virtuoso-floorplan
codex plugin marketplace add .
codex plugin add virtuoso-floorplan@analog-layout-tools
```

**在 Antigravity / Claude Code / 其他 Agent 中使用**：直接克隆上述仓库并加载 [SKILL.md](plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md) 与 `plugins/virtuoso-floorplan/scripts/`；绑定队列时使用 `--chat-id <会话ID> --agent-name Antigravity`（或设置环境变量 `FLOORPLAN_CHAT_ID`、`FLOORPLAN_AGENT_NAME`）。

### 2. 安装前置桥接工具：`virtuoso-bridge-lite`（在线连接 Virtuoso 必需）

本插件的**在线模式**（自动克隆副本、只读采集原理图、反向导入已有 OA layout、生成受控 Virtuoso 版图）依赖开源桥接工具 **[Arcadia-1/virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite)**（[官方文档](https://virtuoso-bridge.tokenzhang.com/guide/) / [中文文档](https://virtuoso-bridge.tokenzhang.com/guide/?lang=zh)）。

可直接按以下命令一并下载并初始化 `virtuoso-bridge-lite`：

```sh
git clone https://github.com/Arcadia-1/virtuoso-bridge-lite.git
cd virtuoso-bridge-lite
# 推荐使用 uv（也可使用 python -m venv .venv && pip install -e .）
uv venv .venv && source .venv/bin/activate
uv pip install -e .

virtuoso-bridge init user@host   # 按提示写入 ~/.virtuoso-bridge/.env
virtuoso-bridge start            # 准备桥接并按终端提示在目标 Virtuoso CIW 中执行 load("...")
virtuoso-bridge status           # 确认桥接就绪
```

> **仅体验演示或离线使用？** 如果暂时不连接 Virtuoso，不需要安装 `virtuoso-bridge-lite`：可以直接跑下方的内置 `demo`，或通过 `floorplan.py export-script` 导出只读 SKILL 脚本在 CIW 手动运行后离线导入。若你的服务器采用 LSF/Slurm 等专用集群拓扑，也可按 [GUIDE.md](plugins/virtuoso-floorplan/GUIDE.md) 接入自定义适配器。

## 两分钟体验

核心工作台无需 Cadence、PDK 或额外 Python 包（Python 3.10+ 与 Node.js 18+ 即可）：

```sh
cd plugins/virtuoso-floorplan
python scripts/floorplan.py demo --work workspaces/demo
python scripts/floorplan.py audit-routing --work workspaces/demo
python scripts/bridge.py --work workspaces/demo serve --open
```

1. 依次进入 `receiver → A`，点击布局画布工具栏的 **显示连线**，即可看到 `GR_PSUB_PAIR` 护环、体端直连虚线与 `M1/M2/M3` 差分走线；
2. 点击右下角图例中的 `M1` / `M2` / `M3` / `Via` / `GuardRing` 可按层独立显隐；
3. 点击任意金属走线（例如 `P` 或 `OUT`）或原理图符号 `QA`，两边同步高亮对应网络与四个单指；
4. 在「本轮建议 / 要求」输入意见后，可分别体验 **Auto Floorplan**、**Auto Routing**、**反向导入版图** 与 **生成 Virtuoso 版图（含独立 Agent 复核开关）**。

## 连接自己的设计

- **新手/日常使用（对话框怎么下指令、怎么连 Virtuoso Bridge、四个按钮怎么配合）**：看 [完整用户操作手册](docs/USER_MANUAL.md)
- **CLI 参数、工艺 `profile.json` 与脚本接口参考**：看 [连接、工艺与全流程手册](plugins/virtuoso-floorplan/GUIDE.md)
- **AI Agent 执行规范**：看 [Agent 协作技能](plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md)

## 开发与测试

- `plugins/virtuoso-floorplan/web/`：分层交互画布、多单元拆分、Guard Ring/多层布线叠加、按层过滤、原理图双向联动与协作面板。
- `plugins/virtuoso-floorplan/scripts/`：OA 只读采集、快照建模、无头量化引擎、程序化布局原语、递归跨层次 DRC 预检、已有版图反向导入、PNG 渲染器、OA/Calibre 蓝图与本地队列桥接。
- `plugins/virtuoso-floorplan/examples/demo/`：独立构造的混合信号与示例布线演示工程；发布源码不包含任何真实项目、PDK 或凭据。

运行全套单元测试与 Playwright 浏览器端到端回归：

```sh
python -B -m unittest discover -s tests -v
node tests/browser.cjs
```

## 致谢（Acknowledgements）

- **[virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite)**（`Arcadia-1/virtuoso-bridge-lite`，MIT License）：本插件在线连接 Cadence Virtuoso CIW、进行只读原理图采集、已有 OA 版图反向导入及受控版图回写所依赖的默认桥接方案。感谢原作者开源提供稳定简洁的 Virtuoso 桥接协议与客户端实现！

## 许可证与免责声明（License & Disclaimer）

- 本项目基于 **[MIT License](LICENSE)** 开源。
- 本项目为独立开源社区工具，与 Cadence Design Systems（Virtuoso）及 Siemens EDA（Calibre）无任何官方隶属或商业授权关系；仓库内不包含任何商业 EDA 软件、PDK 工艺文件或闭源电路设计。
