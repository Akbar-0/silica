<p align="right"><a href="README.md">English (Switch to English)</a> | <strong>简体中文</strong></p>

# Virtuoso Floorplan `v1.4.1`

> 来自 **清华大学潘思宁课题组（Sining Pan Group, Tsinghua University / THU PSN Group）**  
> **中/英双语支持**：点击页面右上角 **English | 简体中文** 可切换 README 语言；打开网页工作台后，点击右上角 **`EN / 中文`** 按钮可实时切换界面与 Agent 一般规则语言。

一个**开箱即用、零第三方桥接依赖**的模拟与混合信号 IC **AI 协作版图工作台插件**（兼容 **Codex**、**Antigravity / Gemini**、**Claude Code** 及通用 CLI Agent）。内置**零端口、零 LSF/Slurm 额外计算槽位**的原生 Virtuoso CIW 邮箱通道（`fp_link`），在目标 CIW 执行一行 `load(...)` 即可连通。选定 Cadence Virtuoso 中的目标 `lib/TOP` 后，**默认先在同库创建受控工作副本（原件严格只读）**，再生成分层浏览器工作台：左侧浏览层次、中央手摆单指/多单元阵列与查看多层布线、右侧与电路原理图双向联动。

在顶部统一的**「本轮建议 / 要求」**输入框写下意图后，可一键触发四项协作流程：
1. **Auto Floorplan** — 布局粗排与共质心/对称/碰撞复核；
2. **Auto Routing** — Guard Ring 与多层金属/过孔规划，并实时叠加回画布；
3. **反向导入版图** — 从已有 OA `layout` 只读提取真实金属、过孔、端口与护环回填工作台；
4. **生成 Virtuoso 版图** — 按原件只读保护原则导出 OA 蓝图、生成受控副本并串联 Calibre 签核；下方支持勾选 **「独立 Agent 复核网页与实版」**，自动启用生成前（Round-1 网页版图）+ 生成后（Round-2 实片与签核报告）的双审闭环。

![Virtuoso Floorplan v1.4.1：1:1 PCell 标定、M1–M5 多层走线与过孔叠加、原理图联动及四项协作开关](docs/04_auto_routing_v2.png)

> **首次使用请直接看：[完整用户操作手册（docs/USER_MANUAL.md）](docs/USER_MANUAL.md)** — 从内置 CIW 通道一行 `load(...)` 连通、CIW PID 核验、对话框话术模板、说“开始版图”启动接单，到四大协作开关、独立 Agent 双审闭环与常见排错一步一步讲清。

## `v1.4.1` 主要更新

- **确定性模块硬锁定（`L` 键 / 工具栏「锁定」）**：一键锁定/解锁所选单个或多个模块（右上角金色锁徽标，按 master 持久化），锁定期间禁止手动拖动/旋转，并随 `snapshot.locked` 与 `block.locked` 明确下发给 AI；即便 AI 回复试图移动或旋转已锁定模块，网页端回填层也会**确定性硬拦截**并保留原位。
- **Virtuoso 习惯交互标尺（`K` / `Shift+K`）**：按下 `K` 即可在画布上实时测距——**默认严格横平竖直（水平/垂直正交）**，自动磁吸模块外缘、可见金属走线外缘、护环及端口；按住 `Shift` 切换为自由斜线（同步显示斜距与 `ΔX / ΔY` 投影辅助线），按住 `Alt` 取消吸附在大空地自由选点，`Esc` 退出，`Shift+K` 一键清除当前层全部标尺。
- **复选框批量框选（`Ctrl + 鼠标左键拖拽`）**：在画布任意位置（含器件上方与连线叠加状态）按住 `Ctrl + 左键拖拽` 拉出复选框，实时高亮预览命中器件与数量徽标；支持 `Ctrl + Shift + 拖拽` 追加框选、保留原 `Ctrl + 单击` 单个增删切换，拖拽途中按 `Esc` 取消。
- **快捷键文案一致性**：将中英文底部提示栏、工具提示与文档中的撤销快捷键标注统一为大写 `U`（`R` / `L` / `K` / `U` / `Ctrl+E`）。

## `v1.4.0` 主要更新

- **中/英双语一键切换 + 双语可编辑「Agent 规则」**：顶部一键切换 `EN / 中文`（不丢手摆草图），新增可查看/编辑的 **Agent 规则** 弹窗（按语言分别保存至工作区 `agent-rules.zh.md` / `agent-rules.en.md` 并随界面语言即时切换），内置 7 条精炼模拟/混合信号版图协作通则并随每次请求自动下发。
- **固化严禁提前写 Virtuoso OA 红线**：在内置规则与 `SKILL.md` 中双重锁死——未点击「生成 Virtuoso 版图」前严禁在 Auto Floorplan、Auto Routing 或讨论阶段提前同步/写入 OA `layout`（只读反向导入除外）。
- **Linux Firefox / Firefox ESR 全量兼容**：根治 Firefox `svg.clientWidth/Height === 0` 画布异常，移除 Firefox ESR 68–99 不兼容 API，锁定 `bridge.py` 静态资源 MIME 类型并支持 IPv4/IPv6 回环异端口 SSH 转发。
- **Virtuoso 习惯交互与层次下钻增强**：新增 `Ctrl+E` 返回上一层、`U` 撤销、重叠元件反复点击确定性循环切换选中、原理图双击阵列符号（如 `A<8:0>`）弹出成员选择列表，以及跨库视图停止诊断与步进/复杂总线位序校验。
- **更严密的预检、顺线双孔/L 拐角核查与原生 Auto Via 蓝图**：`check_routing.js` 阻断空布线假通过与过孔越出金属（`viaEnclosure`），并分层报告直线换层双孔方向（`viaOrientation`）、换层同轴/等宽（`transitionAlignment`）、L 拐角短头（`lCornerStub`）及宽交叠孔数不足（`underfilledViaOverlap`）；`oa_workflow.py` 严格要求全量叶器件标定才置 `isStrictOneToOne`，并新增 Virtuoso 原生 Auto Via（`viaGenerateViasAtPoint` + `useEntireOverlap`）蓝图与通用 SKILL 生成器。

## 全流程实机展示

以下截图来自同一颗 **622 块模拟运算放大器核心模块**（含斩波子模块，模块名已打码）的完整交互流程演示（反向导入子模块 → 顶层 Auto Floorplan → 手动微调收紧面积 → Auto Routing 与双向高亮 → 1:1 落片真实 Virtuoso OA）：

### 1. 反向导入已有版图（复用历史项目子模块）
以前已经画好并签核过的子模块（示例为 `Chopper_PMOS` 斩波开关），可通过 **反向导入版图** 以只读方式从旧 OA `layout` 中 1:1 还原 **4 颗晶体管、1 圈 Guard Ring、35 条 M1–M4 金属走线、48 个过孔和 7 个端口**（`0` 短路），直接在新顶层中复用：

![反向导入已有 Chopper_PMOS 子模块版图，还原护环、多层金属、过孔与端口](docs/01_reverse_import_v2.png)

### 2. Auto Floorplan：自然语言排齐 622 块对称阵列与两侧 Dummy
回到 622 块顶层，在右上角「本轮建议 / 要求」输入框直接写下布局要求（例如把电流源放上方、做好匹配、识别并把 dummy 贴在对应管子左右两侧，也可让 AI 自主添加 dummy），点击 **Auto Floorplan** 后几秒内完成全局对称排布；左侧点击任意器件（示例 `M160`），右侧电路原理图同步高亮定位：

![Auto Floorplan 一键排齐 622 块对称阵列与两侧 dummy](docs/02_auto_floorplan.png)

### 3. 手动微调 + 顺手收紧面积
在 1:1 画布里发现下方匹配电阻还能更紧凑时，直接选中电阻（`R5`、`R4`）手动拖拽并补充自然语言要求，电阻阵按 `R6@1 / R5 / R2 / R3 / R4 / R6@2` 整齐排齐，整块规划外框从 `133.92 × 159.26 µm`（`21,327.6 µm²`）收紧至 **`133.92 × 149.61 µm`（`20,035.8 µm²`）**，全程 `0` 重叠：

![手动微调前：选中匹配电阻 R5、R4，面积 21,327.6 µm²](docs/03a_manual_before.png)

![手动微调后：匹配电阻阵对齐就位，面积收紧至 20,035.8 µm²](docs/03b_manual_after.png)

### 4. Auto Routing 多层走线叠加与原理图双向高亮
在右上角写明电源加宽、至少双过孔及同电位护环 M1 铺铜等要求，点击 **Auto Routing** 后在画布上实时叠加 **M1–M5 共 1,689 条金属走线与 3,043 个过孔（`0` 短路）**，右下角图例可按层独立开关：

![Auto Routing 多层走线叠加：M1–M5 共 1,689 线 / 3,043 过孔 / 0 短路](docs/04_auto_routing_v2.png)

点击画布上任意金属走线、护环或端口（示例为 `VBP` 偏置网络），左侧版图与右侧电路原理图中相连的 **7 个实例** 实时双向高亮定位，核对连接关系直观高效：

![点击 VBP 金属走线与右侧电路原理图 7 个相连器件实时双向高亮](docs/05_routing_highlight_v2.png)

### 5. 生成真实 Virtuoso OA 版图（支持独立 Subagent 双审复核）
结合真实 PDK PCell 1:1 尺寸与端口标定，点击 **生成 Virtuoso 版图** 后直接写入受控副本的真实 OA `layout`（原件严格只读未动，网页与实片几何 1:1 对应），并串联 Calibre DRC / LVS / Antenna / PEX 签核流程。

同时，按钮下方提供 **「独立 Agent 复核网页与实版」** 勾选项：勾选后会自动拉起独立的审核 Subagent 执行两轮双审闭环——**第一轮（落片前）**复核网页布局对称性、匹配重心、贴合与预检结果，**第二轮（落片后）**复核生成的真实 OA 版图与 Calibre DRC/LVS/ANT/PEX 签核报告，避免单一 Agent 既当执行又当裁判：

<img src="docs/06a_independent_review_toggle.png" alt="独立 Agent 复核网页与实版勾选项" width="420" />

<img src="docs/06_virtuoso_layout_v2.png" alt="在 Cadence Virtuoso 中生成的 1:1 真实 OA 版图实拍" width="680" />

## 安装与快速连通（单仓库开箱即用）

### 运行环境与平台支持

- **操作系统**：全面支持 **Windows**、**Linux**（桌面端或 EDA 工作站/服务器）及 **macOS**。
- **运行环境**：**Python `≥ 3.10`** 与 **Node.js `≥ 16.9`**（推荐 Node.js 18 / 20 LTS）；核心工作台零第三方 Python/npm 依赖。
- **浏览器**：**Chrome**、**Edge** 或 **Firefox / Linux Firefox ESR（68+）**。
- **Linux 使用小贴士**：
  - 若 Agent 与 Virtuoso 在同一台 Linux 机器或共享同一套 NFS 目录，`fp_link` 可直接传 `--mount /home/<user>/.fp_link`，无需再走 SSH；
  - 在无图形界面（无 `$DISPLAY`）的 Linux SSH 终端运行 `bridge.py ... serve` 时建议**不加 `--open`**，直接配合 `ssh -L` 将打印出的 `127.0.0.1:<端口>` 转发到本机浏览器打开。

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

核心工作台无需 Cadence、PDK 或额外 Python 包（Python 3.10+ 与 Node.js 16.9+ 即可）：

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

- `plugins/virtuoso-floorplan/web/`：中/英双语一键切换（全面兼容 Linux Firefox / Firefox ESR）、可查看编辑的双语 **Agent 一般规则** 弹窗（分别持久化至 `agent-rules.zh.md` / `agent-rules.en.md`）、分层交互画布、多单元拆分、Guard Ring/多层布线叠加、按层过滤、原理图双向联动与协作面板。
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
