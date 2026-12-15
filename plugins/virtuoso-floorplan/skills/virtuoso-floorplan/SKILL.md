---
name: virtuoso-floorplan
description: 从用户指定的 Cadence Virtuoso 实例构建受控工作副本与混合信号版图工作台，支持原理图双向联动、多层布线与 Guard Ring 叠加、已有 OA 版图反向导入、递归 DRC 预检，以及带原生节距贴合校准与可选独立 Agent 双审闭环的 Virtuoso 版图生成。
---

# Virtuoso Floorplan `v1.2.0`

工具脚本位于本文件相对路径 `../../scripts/`。内置零依赖、零端口、零调度槽位 CIW 邮箱通道 [fp_link.py](../../scripts/fp_link.py)，无需第三方桥接仓库即可直连 Virtuoso CIW。用户工作区建在项目设计目录或用户指定的本地路径，插件安装目录仅作只读代码来源。完整 CLI 参见 [连接、工艺与全流程手册](../../GUIDE.md)，面向用户的端到端操作说明见 [用户操作手册](../../../../docs/USER_MANUAL.md)。

## 1. 启动引导：连通内置 CIW 通道 + 建受控副本 + 收集签核 Rulefile

1. **核对连接与目标**：优先使用内置 `--mailbox` 通道（若用户尚未加载 `fp_link.il`，先跑 `floorplan.py link-init --remote-dir <dir> --ssh <host>` 给出 `load("...")` 并在用户加载后用 `link-status` 核对实时 PID；也兼容用户已有的 `--connection` 或 `--adapter`）。绝不连接用户的个人窗口。内置 `--mailbox` 模式走共享 NFS 目录、占用 **0 个额外 LSF/Slurm 槽位**；若用户改用 `--adapter` 且遇到集群槽位满，可建议切回内置 `--mailbox` 或离线 `export-script`。
2. **明确告知并默认先建受控工作副本**：新设计在首次接入时，**先向用户说明原件绝对只读不动，默认用 `floorplan.py capture --mailbox <dir> --create-replica --agent-tag <tag>`（或 `prepare-replica`）在同库克隆 `<TOP>_<agent>` 副本**，并以该副本启动网页工作台。后续补 dummy、改原理图、布线、落 OA 与 `eval-skill` 全程在同一副本与同一端口完成。
3. **提前收集并持久化签核规则与工艺配置**：若用户计划落片与签核，在建台阶段即请用户提供 `drc_rules`、`antenna_rules`、`lvs_rules`、`pex_rules`（及并行线程上限 `max_threads`）写入 `profile.json` 的 `signoff` 与 `metal_rules` 段（同步保存在工作区 `dist/signoff-config.json`）。对未标定原语向用户确认器件类型、端子别名与 `res_margin_um`/`seg_sp_um`/`abut_pitch_um` 实测节距。
4. **初排核查与打开工作台**：用 `node scripts/engine.js WORK report - --all` 核查各层连接、HPWL、重心、dummy 与碰撞，再用 `bridge.py --work WORK serve --open` 启动本地网页（已启动时核对 `bridge.py --work WORK status`）。

## 2. 绑定队列与监听四类协作请求

- **异步后台模式（Antigravity 等支持后台唤醒的宿主）**：打开网页时直接 `bind` 并在后台启动 `bridge.py --work WORK wait --seconds 600`（或 `--until-request`），用户无需额外喊口令即可直接点击网页按钮。
- **同步轮询模式（Codex 等）**：用户说“开始版图”时执行 `bridge.py --work WORK bind`，循环执行 `bridge.py --work WORK wait --seconds 45`；空结果继续等待。
- 非 Codex 宿主传入 `--chat-id <会话ID> --agent-name <助手名>` 或设置 `FLOORPLAN_CHAT_ID` / `FLOORPLAN_AGENT_NAME`。用户说“结束版图”时停止等待并执行 `release`（保留浏览器服务供继续手摆）。

收到请求后读取 `snapshot.action`、`snapshot.actionOptions`、`snapshot.userGuidance`、`snapshot.selected`、`snapshot.blocks` 及 `snapshot.master`，完成后执行 `bridge.py --work WORK reply ID CLAIM --file answer.json`：

### 动作 A：`action == "floorplan"`（Auto Floorplan）
- 优先保留合理手摆；按源漏、栅、体及负载核实差分对、镜像支路、dummy 角色（`dummyDevices`）与标准单元行折返，核对同型共栅共井 MOS 行零空隙紧贴（异 Vt 注入管保留适当净空）。
- 若用户要求添加原件中不存在的 MOS/电阻 dummy，直接在**当前受控工作副本**原理图补齐、运行 `schCheck` 确认 `(0 0)` 并 `dbPurge` 保证 `0 .cdslck`，同步工作区后再回填对称坐标。
- 回复 JSON：`{"moves":[{"path":"...","x":...,"y":...}],"orientations":{"...":0},"reason":"..."}`。

### 动作 B：`action == "routing"`（Auto Routing）
- **务必基于本次实时 `snapshot.blocks` 的最新坐标**生成 Guard Ring（含体端直连）、多层金属、Via 与 Port，写入 `dist/routing-plan.js`（或内联 `answer.routing`），并运行 `node scripts/check_routing.js WORK`（自动加载 `dist/signoff-config.json` 中的 `metal_rules`）确保递归跨层次 `0` 违例。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"..."}`。

### 动作 C：`action == "reverse_import"`（反向导入已有版图）
- 严格只读（`"r"`）打开目标已有 OA `layout`，用 `floorplan.py export-layout-script` + `floorplan.py reverse-import`（当 `actionOptions.includeRouting` 为 `false` 时加 `--no-routing`）写回 `dist/routing-plan.js`。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"..."}`。

### 动作 D：`action == "generate_oa"`（生成 Virtuoso 版图）
- **实时快照真值 + 原生节距校准**：将本次收到的实时 `snapshot` 存盘，**必须通过 `floorplan.py oa-blueprint --work WORK --master MASTER --snapshot snapshot.json --out oa_blueprint.json` 导出蓝图**（绝不依赖可能过期的磁盘 `physical-plan.js`！）。实例化 PCell 时优先采用蓝图中的 `oaAlignedCenter`：
  - 紧贴 MOS 行按 `abutment.mosGroups` 的统一共扩散节距对齐；
  - 电阻与电阻 dummy 叠层按 `abutment.resistorGroups` 的原生 `w + segSp` 精确贴合，杜绝电阻 dummy 与主电阻脱节。
- **原件只读保护**：仅写入受控副本 `<orig>_<agent>`（确保 `0 .cdslck`），优先读取蓝图 `signoffConfig` 中预填的 DRC/Antenna/LVS/PEX rulefile（若缺失则提醒用户补全）。
- **若 `actionOptions.independentReview == true`（独立 Agent 复核网页与实版）**：
  1. **Round-1 网页预审**：写 OA 前将网页高清图（`render_layout.py --routing`）、`engine.js` 量化报告与 `check_routing.js` 结果交给独立 Agent 审完并闭环全部 P0；
  2. **OA 实片生成与签核**：落片并执行 Calibre Main DRC、Antenna DRC、LVS、显式电源 ERC、xRC PEX，核验 `0 .cdslck` 与原件零改动；
  3. **Round-2 实版终审**：将实版渲染图、OA/GDS 对标结果与全部 Calibre 原始报告再次交给独立 Agent 复核，闭环全部 P0/P1 获 `APPROVE` 后回报完成。
- 回复 JSON：`{"moves":[],"oaResult":{"lib":"...","cell":"...","view":"layout","independentReview":true,"verdict":"APPROVE"},"reason":"..."}`。
