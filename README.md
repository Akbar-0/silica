# Virtuoso Floorplan `v1.3.2`

> 来自 **清华大学潘思宁课题组（Sining Pan Group, Tsinghua University / THU PSN Group）**

一个**开箱即用、零第三方桥接依赖**的模拟与混合信号 IC **AI 协作版图工作台插件**（兼容 **Codex**、**Antigravity / Gemini**、**Claude Code** 及通用 CLI Agent）。内置**零端口、零 LSF/Slurm 额外计算槽位**的原生 Virtuoso CIW 邮箱通道（`fp_link`），在目标 CIW 执行一行 `load(...)` 即可连通。选定 Cadence Virtuoso 中的目标 `lib/TOP` 后，**默认先在同库创建受控工作副本（原件严格只读）**，再生成分层浏览器工作台：左侧浏览层次、中央手摆单指/多单元阵列与查看多层布线、右侧与电路原理图双向联动。

在顶部统一的**「本轮建议 / 要求」**输入框写下意图后，可一键触发四项协作流程：
1. **Auto Floorplan** — 布局粗排与共质心/对称/碰撞复核；
2. **Auto Routing** — Guard Ring 与多层金属/过孔规划，并实时叠加回画布；
3. **反向导入版图** — 从已有 OA `layout` 只读提取真实金属、过孔、端口与护环回填工作台；
4. **生成 Virtuoso 版图** — 按原件只读保护原则导出 OA 蓝图、生成受控副本并串联 Calibre 签核；下方支持勾选 **「独立 Agent 复核网页与实版」**，自动启用生成前（Round-1 网页版图）+ 生成后（Round-2 实片与签核报告）的双审闭环。

![Virtuoso Floorplan v1.3.2：1:1 PCell 标定、多层走线与 Guard Ring 叠加、原理图联动及四项协作开关](docs/04_auto_routing.png)

> **首次使用请直接看：[完整用户操作手册（docs/USER_MANUAL.md）](docs/USER_MANUAL.md)** — 从内置 CIW 通道一行 `load(...)` 连通、CIW PID 核验、对话框话术模板、说“开始版图”启动接单，到四大协作开关、独立 Agent 双审闭环与常见排错一步一步讲清。

## 全流程实机展示

以下截图来自同一套模拟电路模块的完整交互流程演示（含反向导入复用模块 → 手摆 + Auto Floorplan 对齐 → Auto Routing 与双向高亮 → 1:1 落片 Virtuoso OA）：

### 1. 反向导入已有版图（复用历史项目模块）
可将之前项目中已经画好、需要复用的子模块 OA `layout` 只读反向提取回工作台，自动还原真实金属走线、过孔、端口与器件相对位置，方便在新顶层中直接集成复用：

![反向导入已有子模块版图，复用历史项目模块](docs/01_reverse_import.png)

### 2. 手动粗调布局 + Auto Floorplan 协作对齐
设计师可以先在画布上手动拖放关键模块/电阻阵列，并在右上角「本轮建议 / 要求」输入框中用自然语言写下对齐与紧凑化要求：

![手动调整粗排并输入本轮自然语言建议](docs/02_manual_floorplan.png)

点击 **Auto Floorplan** 后，AI 自动沿用手动规划意图，完成全局对称对齐、共质心排列与 Dummy 贴合收紧（示例外框面积缩减约 32%，`0` 重叠），同时右侧电路原理图保持同步查看：

![Auto Floorplan 自动收紧对齐结果](docs/03_auto_floorplan.png)

### 3. Auto Routing 多层走线叠加与原理图双向高亮
> 注：以下 Auto Routing 仅为初版功能展示效果，未在网页中继续逐轮细调走线。

点击 **Auto Routing** 后在画布上实时叠加多层金属、过孔、端口与分色 Guard Ring（右下角图例可按层独立开关）：

![Auto Routing 多层走线与 Guard Ring 规划叠加](docs/04_auto_routing.png)

点击画布上任意金属走线、护环或端口（示例为 `VOUTP`），左侧版图与右侧电路原理图中的对应网络及相连器件会实时双向高亮定位：

![点击走线与右侧电路原理图双向高亮联动](docs/05_routing_highlight.png)

### 4. 生成真实 Virtuoso OA 版图（支持独立 Subagent 双审复核）
结合真实 PDK PCell 1:1 尺寸与端口标定，点击 **生成 Virtuoso 版图** 后直接写入受控副本的真实 OA `layout`（原件严格只读未动，网页与实片几何 1:1 对应），并串联 Calibre DRC / LVS / Antenna / PEX 签核流程。

同时，按钮下方提供 **「独立 Agent 复核网页与实版」** 勾选项：勾选后会自动拉起独立的审核 Subagent 执行两轮双审闭环——**第一轮（落片前）**复核网页布局对称性、匹配重心、贴合与预检结果，**第二轮（落片后）**复核生成的真实 OA 版图与 Calibre DRC/LVS/ANT/PEX 签核报告，避免单一 Agent 既当执行又当裁判：

<img src="docs/06a_independent_review_toggle.png" alt="独立 Agent 复核网页与实版勾选项" width="420" />

![在 Cadence Virtuoso 中生成的 1:1 真实 OA 版图实拍](docs/06_virtuoso_layout.png)

## 安装与快速连通（单仓库开箱即用）

### 1. 安装本插件（Virtuoso Floorplan）

**在 Codex 中安装**：克隆本仓库，从包含本 README 的目录运行：

```sh
git clone https://github.com/BlackieOnly/virtuoso-floorplan.git
cd virtuoso-floorplan
codex plugin marketplace add .
codex plugin add virtuoso-floorplan@analog-layout-tools
```

**在 Antigravity / Claude Code / 其他 Agent 中使用**：直接克隆上述仓库并加载 [SKILL.md](plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md) 与 `plugins/virtuoso-floorplan/scripts/`；绑定队列时使用 `--chat-id <会话ID> --agent-name Antigravity`（或设置环境变量 `FLOORPLAN_CHAT_ID`、`FLOORPLAN_AGENT_NAME`）。

### 2. 三步连通 Cadence Virtuoso（内置 `fp_link`，无需第三方桥接）

只要本机能通过普通 `ssh` 访问登录节点（或直接挂载了服务器共享目录），且 Virtuoso 计算节点与登录节点共享 `$HOME` / 项目盘：

```sh
cd plugins/virtuoso-floorplan
# 第 1 步：生成并上传 fp_link.il 到你的服务器私有目录（权限 0700）
python scripts/floorplan.py link-init --remote-dir /home/<user>/.fp_link --ssh <your-eda-host>

# 第 2 步：在你的专用 Virtuoso CIW 粘贴上面打印的那一行：
#   load("/home/<user>/.fp_link/fp_link.il")
# CIW 会输出：[fp-link] Ready: PID=<PID> host=<node> dir=...

# 第 3 步：验证实时 PID 握手（0 端口、0 LSF/Slurm 额外槽位）
python scripts/floorplan.py link-status --mailbox /home/<user>/.fp_link --pid <PID> --ssh <your-eda-host>
```

> **也支持其他接入方式**：
> - **离线体验**：不连 Virtuoso 也能直接跑下方内置 `demo`，或用 `floorplan.py export-script` 离线导出 TSV 导入；
> - **可选兼容第三方桥接**：若你本机已经配置了 [Arcadia-1/virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) 或自定义集群适配器，继续通过 `--connection <profile>` / `--adapter <module:factory>` 无缝复用即可（详见 [GUIDE.md](plugins/virtuoso-floorplan/GUIDE.md)）。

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

- **[virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite)**（`Arcadia-1/virtuoso-bridge-lite`，MIT License）：本插件早期版本曾以该项目作为默认 Virtuoso 桥接方案，现已内置零依赖邮箱通道 `fp_link` 供单仓库开箱即用，同时继续保留 `--connection` 接口向下兼容 `virtuoso-bridge-lite`。感谢原作者在开源模拟 IC Agent 桥接生态中的开创性工作！

## 许可证与免责声明（License & Disclaimer）

- 本项目由 **清华大学潘思宁课题组（Sining Pan Group, Tsinghua University）** 开源，基于 **[MIT License](LICENSE)** 发布。
- 本项目为独立开源社区工具，与 Cadence Design Systems（Virtuoso）及 Siemens EDA（Calibre）无任何官方隶属或商业授权关系；仓库内不包含任何商业 EDA 软件、PDK 工艺文件或闭源电路设计。
