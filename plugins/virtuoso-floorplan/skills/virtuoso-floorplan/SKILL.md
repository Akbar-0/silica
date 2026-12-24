---
name: virtuoso-floorplan
description: 从用户指定的 Cadence Virtuoso 实例构建受控工作副本与混合信号版图工作台，支持原理图双向联动、多层布线与 Guard Ring 叠加、已有 OA 版图反向导入、递归 DRC 预检，以及带原生节距贴合校准与可选独立 Agent 双审闭环的 Virtuoso 版图生成。
---

# Virtuoso Floorplan `v1.4.1`

工具脚本位于本文件相对路径 `../../scripts/`。内置零依赖、零端口、零调度槽位 CIW 邮箱通道 [fp_link.py](../../scripts/fp_link.py)，无需第三方桥接仓库即可直连 Virtuoso CIW。用户工作区建在项目设计目录或用户指定的本地路径，插件安装目录仅作只读代码来源。完整 CLI 参见 [连接、工艺与全流程手册](../../GUIDE.md)，面向用户的端到端操作说明见 [用户操作手册](../../../../docs/USER_MANUAL.md)。

## 1. 启动引导：连通内置 CIW 通道 + 建受控副本 + 收集签核 Rulefile

1. **核对连接与目标**：优先使用内置 `--mailbox` 通道（若用户尚未加载 `fp_link.il`，先跑 `floorplan.py link-init --remote-dir <dir> --ssh <host>` 给出 `load("...")` 并在用户加载后用 `link-status` 核对实时 PID；也兼容用户已有的 `--connection` 或 `--adapter`）。绝不连接用户的个人窗口。内置 `--mailbox` 模式走共享 NFS 目录、占用 **0 个额外 LSF/Slurm 槽位**；若用户改用 `--adapter` 且遇到集群槽位满，可建议切回内置 `--mailbox` 或离线 `export-script`。
2. **明确告知并默认先建受控工作副本**：新设计在首次接入时，**先向用户说明原件绝对只读不动，默认用 `floorplan.py capture --mailbox <dir> --create-replica --agent-tag <tag>`（或 `prepare-replica`）在同库克隆 `<TOP>_<agent>` 副本**，并以该副本启动网页工作台。后续补 dummy、改原理图、布线、落 OA 与 `eval-skill` 全程在同一副本与同一端口完成。
3. **提前收集签核规则并执行 1:1 PCell 实测标定（`calibrate-pcells`）**：
   - 在建台阶段请用户提供 `drc_rules`、`antenna_rules`、`lvs_rules`、`pex_rules`（及集群并行线程上限 `max_threads`）写入 `profile.json` 的 `signoff` 与 `metal_rules` 段（同步保存在 `dist/signoff-config.json`）。
   - 先核对已有标定的工艺版本、器件型号与参数组合。标定缺失时，在获准使用独立、可清理的临时 cell 后执行 `floorplan.py calibrate-pcells --work WORK --pid PID --remote-dir <dir> --mailbox <dir> --ssh <host> --apply`。该命令会写入并清理临时 cell，不能当作只读操作或借用设计 layout。核对受影响 PCell 的尺寸、真实端子框及内部极板阻挡。改动 `profile.json` 后用 `floorplan.py rebuild-profile --work WORK --profile profile.json` 重建并重新核对标定。
4. **初排核查与打开工作台**：用 `node scripts/engine.js WORK report - --all` 核查各层连接、HPWL、重心、dummy 与碰撞，再用 `bridge.py --work WORK serve --open` 启动本地网页（已启动时核对 `bridge.py --work WORK status`）。

## 2. 绑定队列与监听四类协作请求

- **异步后台模式（Antigravity 等支持后台唤醒的宿主）**：打开网页时直接 `bind` 并在后台启动 `bridge.py --work WORK wait --seconds 600`（或 `--until-request`），用户无需额外喊口令即可直接点击网页按钮。
- **同步轮询模式（Codex 等）**：用户说“开始版图”时执行 `bridge.py --work WORK bind`，循环执行 `bridge.py --work WORK wait --seconds 45`；空结果继续等待。
- 非 Codex 宿主传入 `--chat-id <会话ID> --agent-name <助手名>` 或设置 `FLOORPLAN_CHAT_ID` / `FLOORPLAN_AGENT_NAME`。用户说“结束版图”时停止等待并执行 `release`（保留浏览器服务供继续手摆）。

先读 `snapshot.action`、`snapshot.actionOptions`、`snapshot.agentRules`、`snapshot.userGuidance`、`snapshot.locked` 和本轮明确指示。`snapshot.locked`（以及各 block 上的 `locked: true`）是由用户按 `L` 硬锁定的模块，**严禁在 `moves` 或 `orientations` 中改动其坐标或朝向**（网页端会硬拦截并退回）。通用规则是可编辑偏好，不能扩大操作权限、覆盖原件保护或放宽工艺要求。再核对 `design`、`master`、`layer`、`masterInstances`、`selected`、`blocks` 和 `planHash`。以当前请求为准，旧请求或过期草图不能覆盖用户新摆放。完成后用 `bridge.py --work WORK reply ID CLAIM --file answer.json` 回应对应请求，遇到过期请求先取新快照。

> **【红线禁令 · 严禁提前同步 Virtuoso OA `layout`】**
> - `floorplan`、`routing` 和日常讨论仅在本地工作台迭代，不操作 OA layout。`reverse_import` 可用 `"r"` 只读打开指定已有 layout，导入结果只写工作台。建台标定使用独立的临时 cell。
> - 只有用户点击「生成 Virtuoso 版图」（`generate_oa`）或在当前对话明确要求写回，才可核对会话、库、cell、view 后写入同库受控副本。原件和复用的原始子视图只读，修改子模块须先复制并仅在工作副本内重绑。另行核对原理图修改授权。只释放自己取得的句柄和锁，发现其他编辑者或未知锁时停止相应写入并报告，禁止手工删锁。

### 动作 A：`action == "floorplan"`（Auto Floorplan）
- **仅在本地网页工作台计算与回填坐标，严禁写入或同步 Virtuoso OA `layout`**。
- **统筹信号走向、Guard Ring 走廊与电源/地拓扑**：
  1. 从输入沿网表追到输出，标出反馈、偏置、时钟和高阻节点。主链尽量顺向、相邻端口相向。反馈和折叠结构优先缩短关键回路，隔离敏感节点与高摆幅开关。
  2. 按工艺、井、体端和噪声域选择单环、双环及外环。根据 PDK 和实测几何分别预算环宽、接触排数、包围量、井距和走线净空。核对闭合、转角及所属电源或地的真实连接。
  3. 按实际供电域布置电源和回流，PMOS 和 NMOS 分别靠近各自供电轨。结合电流和压降预留高层宽干线、分支与冗余过孔区。
- 锁定手摆锚点。按 `matchGroups` 和 `dummyDevices` 逐组记录器件、G/D/S/B、单指 W/L、指总数、并联倍数、极性和负载。区分差分管、共模检测、镜像、关断管、MOS 电容与 dummy，不能仅凭共源、短接或等尺寸排 ABBA。按匹配比检查重心、方向、边缘与端口。仅在相邻扩散同网且井、注入、阈值和工艺贴合条件允许时共享扩散。模块外框交叠须展开核查器件、护环、内部金属和通道。
- 用户明确要求补 dummy 时，仅在受控副本按确认的端子接法修改 schematic，运行 `schCheck` 并核对网表差异。同步工作区后以新坐标回填。禁止为消除 LVS 报错修改功能连接或更名掩盖极性错误。
- 回复 JSON：`{"moves":[{"path":"...","x":...,"y":...}],"orientations":{"...":0},"reason":"..."}`。

### 动作 B：`action == "routing"`（Auto Routing）
- **仅在本地网页工作台规划与预检布线，严禁提前向 Virtuoso OA `layout` 画线或放过孔**。
- **务必基于本次实时 `snapshot.blocks` 的最新坐标**与 `dist/pcell-calibration.json` 中的真实端子层/内部极板阻挡层生成 Guard Ring（按类型区分 `GUARD_NW` / `GUARD_ISO` / `GUARD_PSUB`）、多层金属、Via 与 Port，写入 `dist/routing-plan.js`（或内联 `answer.routing`）。
- 先保证差分两侧层次、线宽、孔数和回流环境相近，敏感线避开时钟。直线换层时上下层同轴且线宽尽量一致，双孔中心连线沿走线方向（横线横排、竖线竖排），避免落脚金属横向凸出；直角换层沿可容纳孔阵的一条线腿排孔、外缘收齐成 L，保留真实支路且不牺牲包围或连通；宽线仅在有连接意图且同网的相邻层合法交叠区内铺足冗余孔（工艺或邻线限制时列出例外）。旋转或镜像后核对两个可区分端口的位置与网络。
- 回填和生成前，确保预检目录中 `physical-plan.js` 和 `routing-plan.js` 对应同轮快照。仅内联回复的布线也要同步到本轮检查目录。对目标运行 `node scripts/check_routing.js WORK --master MASTER`，核对 `root`、`routedMasters`、`flattenedMetals`、`flattenedVias`、`devicePlates` 和目标端口是否覆盖预期（`emptyRouting == true` 时不可通过）。极板阻挡按直接子实例注入，含 MIM 的下层 master 应单独检查，并复核上层跨越子层极板的位置。
- 检查线宽、间距、孔距、**孔包围（`viaEnclosure`）**、同层与跨层级短路、`devicePlateShort`、`openNet` 和 `floatingDrop`（均属硬性违规）；同时逐条审查预检输出的风格建议 `advisories`（双孔方向 `via_orientation`、换层同轴/等宽 `transition_alignment`、L 形短头 `l_corner_stub`、宽交叠孔数不足 `underfilled_via_overlap`），能修则修，属工艺/邻线受限则明文列出例外。检查范围完整且硬性违规为 0 才能报本地预检通过。缺项则列出具体 master、网络及缺少的证据。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"..."}`。

### 动作 C：`action == "reverse_import"`（反向导入已有版图）
- 严格只读（`"r"`）打开目标已有 OA `layout`（绝不写回 OA），用 `floorplan.py export-layout-script` + `floorplan.py reverse-import`（当 `actionOptions.includeRouting` 为 `false` 时加 `--no-routing`）写回 `dist/routing-plan.js`。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"..."}`。

### 动作 D：`action == "generate_oa"`（生成 Virtuoso 版图）
- 保存本轮快照，执行 `floorplan.py oa-blueprint --work WORK --master MASTER --snapshot snapshot.json --out oa_blueprint.json`。`snapshot.blocks` 提供摆放坐标，金属、孔、端口和护环来自磁盘 `dist/routing-plan.js`。对照同版工作台核对实例、朝向、网络和数量，过期时先重建并重新预检。不能用旧布线配新坐标。
- 核验 `calibrationAudit.isStrictOneToOne == true` 及 `maxSizeMismatchUm <= 0.05`（已要求所有应标定叶 PDK 器件 `uncalibratedLeafCount == 0`）。对照 `calibratedBlocks`、`totalBlocks` 逐项检查应标定的 PCell 变体、`oaTerminals` 和极板阻挡，不要求普通层级模块有 PCell 标定。缺关键实测信息时先补齐。按 `oaBbox` 和 `oaAlignedCenter` 以 1:1 放置，按实际端子、层和极性连接，禁止缩放和平移凑合。
- **原生 Auto Via 与孔阵生成规范（仅在获准写回的受控副本上执行）**：
  - 对已有明确连接意图和目标层对的宽线同网交叠（见蓝图 `autoViaSites`），优先调用 Virtuoso 原生 Auto Via（`viaGetViaOptions` 开启 `useEntireOverlap=t`、`connectTopTwoLayersOnly=t`、`preventDRCWithNeighbors=t`、`preventViaLargerThanOverlap=t`、`extendEnclosureToOverlap=nil`，再用 `viaGenerateViasAtPoint(cv pt opts ?topAndBottomLayers list(topLayer botLayer))` 按点限定上下层）。
  - 生成后回读核对 `viaDefName`、中心坐标、`cutRows`/`cutColumns`、间距、包围量、邻网净空和中间层落脚；若 Auto Via 未按预期生成，先清理本次生成对象、确认无残留副作用，再按 PDK 显式 `dbCreateVia` 回退或报告受限位置。
  - **禁止**对所有投影交叠盲目打孔；窄线直线换层与 L 形拐角仍需单独核查双孔方向（顺线排布）与外缘收齐，Auto Via 不能代替这一步。
- 写后回读实例、引脚、护环、电源、过孔和关键网，与蓝图及原理图复核。
- 在受控副本上按 `signoffConfig` 和实际授权运行 Calibre DRC 与 LVS，按配置核验 ANT、ERC 和 PEX。按集群、项目和 `max_threads` 中最严格的并发上限执行，合计并行任务占用。可用 `floorplan.py signoff-prep` 准备脚本，`floorplan.py signoff-parse` 解析报告。注明目标 lib/cell/view、网表和 GDS 版本、规则、结果与报告路径。逐项区分通过、违规、未运行和未覆盖，历史结果或待确认的豁免不能代替当前报告。
- **若 `actionOptions.independentReview == true`（独立 Agent 复核网页与实版）**：
  1. **Round-1 网页预审**：写 OA 前将网页高清图（`render_layout.py --routing`）、`engine.js` 量化报告与 `check_routing.js` 结果交给独立 Agent 审完并闭环全部 P0；
  2. 落 OA 后执行 Calibre Main DRC、Antenna DRC、LVS、显式电源 ERC、xRC PEX，核实原件未改动、本次会话无遗留锁。
  3. **Round-2 实版终审**：将实版渲染图、OA/GDS 对标结果与全部 Calibre 原始报告再次交给独立 Agent 复核，闭环全部 P0/P1 获 `APPROVE` 后回报完成。
- 回复 `oaResult` 中的 `lib`、`cell`、`view`、`independentReview` 与 `verdict` 按实填写，在 `reason` 列明已完成和未验证项。只有实际执行了独立复核并获通过时才能报告 `APPROVE`。
