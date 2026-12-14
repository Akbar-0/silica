---
name: virtuoso-floorplan
description: 从用户指定的 Cadence Virtuoso 实例只读构建混合信号版图工作台，支持原理图双向联动、多层布线与 Guard Ring 叠加、已有 OA 版图反向导入、递归 DRC 预检，以及带可选独立 Agent 双审闭环的 Virtuoso 版图生成。
---

# Virtuoso Floorplan `v1.0.0`

工具脚本位于本文件相对路径 `../../scripts/`。用户工作区建在项目设计目录或用户指定的本地路径，插件安装目录仅作只读代码来源。完整 CLI 参见 [连接、工艺与全流程手册](../../GUIDE.md)。

## 1. 打开或初始化工作区

1. 核对目标 Virtuoso 连接、CIW PID、工作库和 TOP；优先复用用户已绑定的专用实例，绝不连接未授权个人窗口。
2. 已有工作区时读取 `dist/design.js` 核对顶层与版本后直接续接；新设计使用 `floorplan.py capture`（或 `export-script` + `import`）只读采集。所有原件 OA cellview 仅以 `"r"` 只读打开。
3. 首次排布前可用 `node scripts/seed.js WORK inspect` 或 `node scripts/engine.js WORK report - --all` 核查各可编辑 master 的连接、HPWL、重心、dummy 与碰撞，自底向上复核后再打开浏览器。
4. 用 `bridge.py --work WORK serve --open` 启动本地服务；已启动时核对 `WORK/.local/port` 对应的 `/api/info`。

## 2. 绑定队列与监听四类协作请求

用户说“开始版图”时，绑定队列并循环等待：

```sh
python scripts/bridge.py --work WORK bind
python scripts/bridge.py --work WORK wait --seconds 45
```

- 在非 Codex 宿主（如 Antigravity / Claude Code / 通用终端）中，传入 `--chat-id <会话ID> --agent-name <助手名>` 或设置 `FLOORPLAN_CHAT_ID` / `FLOORPLAN_AGENT_NAME`。
- 收到请求后，读取 `snapshot.action`、`snapshot.actionOptions`、`snapshot.userGuidance`、`snapshot.selected`、`snapshot.blocks` 及 `snapshot.master`，按动作类型执行并在完成后调用 `bridge.py --work WORK reply ID CLAIM --file answer.json`。用户结束协作时执行 `release`（保留浏览器服务供继续手摆）。

### 动作 A：`action == "floorplan"`（Auto Floorplan）
- 先识别用户已手摆的合理成组器件并优先整组平移；按源漏、栅、体及负载核实差分对、镜像支路、dummy 角色（`dummyDevices`）与标准单元行折返。
- 使用 `collisionLeaves` 核对跨层投影零重叠；需要程序化排布时可使用 `scripts/fp_lib.py`（`place_abba_rows`、`pose_for_topleft`）与 `scripts/render_layout.py` 输出 PNG 自检。
- 回复 JSON：`{"moves":[{"path":"...","x":...,"y":...}],"orientations":{"...":0},"reason":"..."}`。

### 动作 B：`action == "routing"`（Auto Routing）
- 依据当前层 `blocks` 坐标、端口连接及 `userGuidance`，规划 Guard Ring（N+/P+/Iso 及体端直连）、多层金属走线（满足工艺最小线宽/间距与顶层厚金属规则）、Via 与 Port。
- 将规划写入 `dist/routing-plan.js`（或直接通过 `answer.routing` 返回），并运行 `node scripts/check_routing.js WORK` 确保递归跨层次 0 违例。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"已完成 M1-M6 与 Guard Ring 规划，递归预检 0 违例"}`（或直接附 `"routing": {guardRings, wires, vias, ports, summary}`）。

### 动作 C：`action == "reverse_import"`（反向导入已有版图）
- 结合 `userGuidance` 与 `snapshot.master` 确认要反向导入的已有 OA `lib/cell/layout`（严格只读打开）。
- 使用 `floorplan.py export-layout-script` + 专用只读连接导出布局几何，再用 `floorplan.py reverse-import --work WORK --dump ... --master ...`（当 `actionOptions.includeRouting` 为 `false` 时加 `--no-routing`）写回 `dist/routing-plan.js`。
- 回复 JSON：`{"moves":[],"reloadRouting":true,"reason":"已只读反向导入 lib/cell/layout（X 线 / Y 过孔 / Z 端口）"}`。

### 动作 D：`action == "generate_oa"`（生成 Virtuoso 版图）
- **原件只读保护**：绝不直接编辑用户原件 cell/view；使用 `scripts/oa_workflow.py` 导出蓝图并强制采用 `<原名>_<agent>`（多版本 `_v2`、`_v3`）受控副本命名。
- **若 `actionOptions.independentReview == true`（独立 Agent 复核网页与实版）**：
  1. **Round-1 网页预审**：在向 Virtuoso 写入任何 OA 图形前，将当前网页版图 PNG（`render_layout.py --routing`）、`engine.js` 量化报告与 `check_routing.js` 预检结果交给独立 Agent（Subagent 或另一评审模型）审查，必须闭环全部 P0 获得 `APPROVE` / `CONDITIONAL_APPROVE` 后才落片；
  2. **OA 实片生成与签核**：在受控副本上按蓝图构建真实 OA `layout`，执行 Calibre 5/6 步签核（Main DRC、Antenna DRC、LVS、显式电源 ERC、xRC PEX）并确认 `0 .cdslck` 与原件零改动；
  3. **Round-2 实版终审**：将实版渲染图、GDS/OA 坐标对标与全部 Calibre 原始报告再次交给独立 Agent 复核，闭环全部 P0/P1 并获 `APPROVE` 后再向网页回报完成。
- 回复 JSON：`{"moves":[],"oaResult":{"lib":"...","cell":"...","view":"layout","independentReview":true,"verdict":"APPROVE"},"reason":"已生成受控副本并通过 Calibre 签核与独立 Agent 双审"}`。
