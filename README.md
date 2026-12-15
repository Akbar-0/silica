# Virtuoso Floorplan `v1.3.0`

一个**开箱即用、零第三方桥接依赖**的模拟与混合信号 IC **AI 协作版图工作台插件**（兼容 **Codex**、**Antigravity / Gemini**、**Claude Code** 及通用 CLI Agent）。内置**零端口、零 LSF/Slurm 额外计算槽位**的原生 Virtuoso CIW 邮箱通道（`fp_link`），在目标 CIW 执行一行 `load(...)` 即可连通。选定 Cadence Virtuoso 中的目标 `lib/TOP` 后，**默认先在同库创建受控工作副本（原件严格只读）**，再生成分层浏览器工作台：左侧浏览层次、中央手摆单指/多单元阵列与查看多层布线、右侧与电路原理图双向联动。

在顶部统一的**「本轮建议 / 要求」**输入框写下意图后，可一键触发四项协作流程：
1. **Auto Floorplan** — 布局粗排与共质心/对称/碰撞复核；
2. **Auto Routing** — Guard Ring 与多层金属/过孔规划，并实时叠加回画布；
3. **反向导入版图** — 从已有 OA `layout` 只读提取真实金属、过孔、端口与护环回填工作台；
4. **生成 Virtuoso 版图** — 按原件只读保护原则导出 OA 蓝图、生成受控副本并串联 Calibre 签核；下方支持勾选 **「独立 Agent 复核网页与实版」**，自动启用生成前（Round-1 网页版图）+ 生成后（Round-2 实片与签核报告）的双审闭环。

![Virtuoso Floorplan v1.3.0：1:1 PCell 标定、多层走线与 Guard Ring 叠加、原理图联动及四项协作开关](docs/04_auto_routing.png)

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
> **说明**：下方 Auto Routing 与最终实片中的连线效果目前仅为**功能展示性质**，用于演示多层走线规划、Guard Ring 叠加、图层过滤与原理图双向高亮联动，**尚未经过多轮器件级实连及签核 DRC/LVS 收敛迭代**。

点击 **Auto Routing** 后在画布上实时叠加多层金属、过孔、端口与分色 Guard Ring（右下角图例可按层独立开关）：

![Auto Routing 多层走线与 Guard Ring 规划叠加（展示性质）](docs/04_auto_routing.png)

点击画布上任意金属走线、护环或端口（示例为 `VOUTP`），左侧版图与右侧电路原理图中的对应网络及相连器件会实时双向高亮定位：

![点击走线与右侧电路原理图双向高亮联动](docs/05_routing_highlight.png)

### 4. 生成真实 Virtuoso OA 版图（1:1 实测标定落片）
结合 `v1.3.0` 的 `calibrate-pcells` 1:1 真实 PDK PCell 尺寸与端口标定，点击 **生成 Virtuoso 版图** 后直接写入受控副本的真实 OA `layout`（原件严格只读未动，网页与实片几何严格 1:1 对应；同样注：图中布线当前为展示性质，未经过多轮 DRC/LVS 收口迭代）：

![在 Cadence Virtuoso 中生成的 1:1 真实 OA 版图实拍](docs/06_virtuoso_layout.png)

## v1.3.0 核心能力与改版亮点

- **1:1 真实 PDK PCell 标定（`floorplan.py calibrate-pcells --apply`）**：建台后直接在 Virtuoso 临时内存 cell 中探查所有唯一叶器件 PCell 的**真实 `bBox`、真实 `terminals` 金属层/端口框及内部金属极板阻挡层**（如 MIM 电容的 `M5` 底板与 `M6` 顶板），自动清理临时 cell（`0` 残留、`0 .cdslck`）并写入 `dist/pcell-calibration.json`，让网页画布与 Virtuoso OA **严格 1:1 等尺寸**，从源头彻底根治「网页与实片尺寸脱节、搬到 Virtuoso 走线全歪」的问题。
- **器件内部极板短路 + 断网/悬空端点强校验（`check_routing.js`）**：升级递归校验器，除原有线宽/间距/过孔/跨层次短路检查外，新增 ① **器件内部金属极板短路拦截（`device_plate_short`）**（自动拦住异网 `M5`/`M6` 横穿 MIM 电容极板）；② **并查集同网连通性检查（`openNet`）**；③ **悬空端点检查（`floatingDrop`）**；并将反向导入 GDS 内部自带的 `IMPORTED` 多边形提示独立分类，不掩盖顶层真实违例。
- **原子配置重建与前端渲染升级（`rebuild-profile` + `web/app.js` + `web/schematic.js`）**：中途修改 `profile.json`（如开启 `split_units` 或写入 PCell 标定）时一键 `floorplan.py rebuild-profile` 同步重建 `design.js`、`schematic-data.js` 与所有修订号，彻底根治原理图消失与 `bridge.py` 缓存过期报 HTTP 400；`app.js` 升级 `GUARD_NW`/`GUARD_NWELL`/`GUARD_ISO`/`GUARD_PSUB` 分色渲染、端口标签自动避障错排与缩放分级显示；`reverse_import.py` 修复 SKILL 多余括号；`eval-skill --file` 兼容 Windows UTF-8 BOM。
- **内置零依赖 / 零端口 / 零调度槽位 CIW 通道（`fp_link`）**：不再强制安装任何第三方桥接仓库！基于 Cadence 公开标准 SKILL API（`ipcGetPid` / `ipcBeginProcess` / `errsetstring`）与 POSIX `/bin/sh` 实现私有目录（`0700`）原子邮箱通信——**无需开放 TCP 端口、无需 SSH 隧道、在 LSF/Slurm 集群下占用 0 个额外计算槽位**（满槽照常连通），且天然兼容 `csh`/`tcsh`/`bash` 登录 shell 与无 Python 的计算节点。仍向下兼容 `--connection`（`virtuoso-bridge-lite`）和自定义 `--adapter`。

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

- 本项目基于 **[MIT License](LICENSE)** 开源。
- 本项目为独立开源社区工具，与 Cadence Design Systems（Virtuoso）及 Siemens EDA（Calibre）无任何官方隶属或商业授权关系；仓库内不包含任何商业 EDA 软件、PDK 工艺文件或闭源电路设计。
