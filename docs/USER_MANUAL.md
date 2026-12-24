<p align="right"><a href="USER_MANUAL.en.md">English</a> | <strong>简体中文</strong></p>

# Virtuoso Floorplan `v1.4.1` 完整操作手册

本手册面向**实际画版图的工程师 / 课题组成员**，按真实使用顺序讲清每一步应该在**聊天对话框**和**浏览器工作台**里做什么。

---

## 全流程总览（一眼看懂怎么配合）

```text
[准备阶段] 启动独立 Virtuoso 实例，在 CIW 加载一行内置 load(".../.fp_link/fp_link.il")（记下 PID，准备好 DRC/LVS rulefile）
    ↓
[第 1 步 · 对话框] 告诉 AI 连接配置 / PID / 库名 / TOP / DRC & LVS rulefile
                   → AI 明确告知原件只读，先在同库创建受控工作副本 <TOP>_<agent>，只读采集并打开网页工作台
    ↓
[第 2 步 · 对话框] 启动监听（Antigravity 等异步宿主可开局自动后台监听；Codex 中说“开始版图”启动接单）
    ↓
[第 3 步 · 浏览器] 手摆器件 + 查看原理图 + 在统一输入框写建议，按需触发四大按钮（全程不切副本不换端口）：
    ├─ Auto Floorplan      → AI 复核对称/重心/碰撞并回填坐标；需补 dummy 时直接写入当前工作副本原理图
    ├─ Auto Routing        → AI 规划护环与多层金属 + 本地递归 DRC 预检 → 网页热刷新连线
    ├─ 反向导入版图         → AI 经 Virtuoso Bridge 只读读取已有 OA layout → 回填网页显示
    └─ 生成 Virtuoso 版图   → AI 以浏览器实时快照为坐标真值 + 自动原生节距(segSp/共扩散)校准写入副本 layout，并按预填 rulefile 跑 Calibre 签核
         └─ 若勾选「独立 Agent 复核网页与实版」：生成前审网页(R1) + 生成后审实版与签核报告(R2)
    ↓
[第 4 步 · 对话框] 说“结束版图” → AI 释放队列监听（网页仍可继续离线浏览和手摆）
```

> **核心原则**：
> 1. **未点落片绝不提前写 Virtuoso OA**：在 `Auto Floorplan`、`Auto Routing`、`反向导入版图` 及日常布局讨论期间，所有迭代全部在本地网页工作台完成，**严禁 Agent 提前去 Virtuoso OA `layout` 里大致同步摆放或画线**，直到你明确点击「生成 Virtuoso 版图」；
> 2. **选定 TOP 后开局即建受控副本（原件永远只读）**：避免画到一半加 dummy 或落版图时还要临时换 cell、换网页端口；
> 3. **提前指定 DRC / LVS / Antenna / PEX rulefile**：一次写进 `profile.json` 随工作区保存，后续布线预检和实片签核自动复用；
> 4. **可编辑双语「Agent 规则」+ 中/英双语界面**：点击顶部 **「Agent 规则」** 按钮可随时查看、修改并保存随每次请求下发给 Agent 的一般性工作规则（按中/英文分别持久化于工作区 `agent-rules.zh.md` 与 `agent-rules.en.md`）；点击 **`EN / 中文`** 可实时切换界面与一般规则语言且不丢草图。

---

## 0. 使用前准备

### 0.1 安装环境
- **本机**：Python 3.10+、Node.js 18+、Chrome / Edge 现代浏览器；若需要无头输出高清 PNG 评审图，可选安装 `matplotlib`。
- **AI 宿主**（任选其一）：
  - **Codex**：在仓库根目录运行：
    ```sh
    codex plugin marketplace add .
    codex plugin add virtuoso-floorplan@analog-layout-tools
    ```
  - **Antigravity (Gemini) / Claude Code / 其他 Agent**：在项目中加载本插件的 [SKILL.md](../plugins/virtuoso-floorplan/skills/virtuoso-floorplan/SKILL.md) 即可使用全部脚本与协作队列。

### 0.2 一行连通专用 Virtuoso 实例（内置 `fp_link`，无需第三方桥接）
要让 AI 在线读取你的原理图、反向导入已有 layout 或回写受控 OA 版图，只需使用插件自带的零端口、零调度槽位邮箱通道：

1. **启动一个给 AI 专用的 Virtuoso 实例**（强烈建议与你个人手动改图的 Virtuoso 窗口分开，防止误操作或文件锁冲突）。
2. **生成并部署内置 `fp_link.il`**（在本地终端或直接让 AI 执行）：
   ```sh
   python scripts/floorplan.py link-init --remote-dir /home/<user>/.fp_link --ssh <your-eda-host>
   ```
   *(若服务器目录已挂载到本机，用 `--mount <本地路径>` 代替 `--ssh`；也可以只加 `--out fp_link.il` 手动传到服务器。)*
3. **在专用 Virtuoso 的 CIW 执行一行加载**：
   ```lisp
   load("/home/<user>/.fp_link/fp_link.il")
   ```
   CIW 会立即打印：
   ```text
   [fp-link] Ready: PID=12345 host=nodeX dir=/home/<user>/.fp_link/fp_ciw_12345
   ```
   把里面的 `PID`（例如 `12345`）记下来。插件每次操作前都会实时握手核对 `ipcGetPid()`，绝不连错窗口；且全程不开 TCP 端口、不占任何 LSF/Slurm 额外槽位。需要关闭监听时在 CIW 输入 `fpLinkStop()` 即可。
4. **准备一个服务器可写导出目录**（用于暂存只读导出的原理图/版图 TSV，例如 `/project/me/fp_exports`，也可直接复用 `/home/<user>/.fp_link`）。

> **备选方式**：
> - **已有 `virtuoso-bridge-lite` 或自建集群适配器？** 本插件继续兼容 `--connection <profile>` 与 `--adapter <module:factory>`（见 [GUIDE.md](../plugins/virtuoso-floorplan/GUIDE.md)）。
> - **纯离线模式**：不连服务器也能让 AI 用 `floorplan.py export-script` 生成只读 SKILL，在 CIW 手动 `load(...)` 后把两份 TSV 导入本地工作台；或直接跑内置 `demo`。

---

## 1. 第 1 步：在对话框里连接 Virtuoso 并创建工作台

新建一个项目聊天，直接把**连接方式、CIW PID、工作库、TOP 单元名、导出目录**告诉 AI。可以直接复制下面模板修改：

### 模板 A：通过内置 `fp_link` 在线连接（推荐，零端口零槽位）
> 请使用 `virtuoso-floorplan` 插件：
> - 连接方式：内置邮箱 `--mailbox /home/me/.fp_link`，SSH 主机 `eda-login`（或本地挂载 `Z:\me\.fp_link`）
> - 目标专用 CIW PID：`12345`（已在 CIW 执行 `load("/home/me/.fp_link/fp_link.il")`）
> - 目标原理图：`my_work_lib / my_top_cell / schematic`（请保留原件只读，在同库建受控副本 `my_top_cell_fp` 开展后续修改）
> - 签核规则文件（可选，强烈建议提前给齐）：
>   - DRC rulefile：`/pdk/calibre/drc.rules`
>   - Antenna rulefile：`/pdk/calibre/ant.rules`
>   - LVS rulefile：`/pdk/calibre/lvs.rules`
>   - PEX rulefile：`/pdk/calibre/xrc.rules`
> - 服务器导出目录：`/project/me/fp_exports`（本地挂载路径 `Z:\me\fp_exports`，或复用同一 SSH 主机 `eda-login` 拉取）
> - 工作区保存路径：`./workspaces/my_top`
>
> 请先核对 PID，创建受控工作副本并采集原理图，把签核规则写入 `profile.json` 后启动网页工作台。

### 模板 B：已有工作区，换天/换对话续接
> 请续接已有工作区 `./workspaces/my_top`，核对一下当前顶层版本，如果本机服务没开就帮我启动并给出网页地址。

### 这一步 AI 会帮你完成什么？
1. 通过 Virtuoso Bridge 握手并核验 `ipcGetPid() == 12345`；
2. 明确告知你原件只读不动，在同库克隆受控工作副本 `<TOP>_<agent>`（`0 .cdslck`），再以只读模式遍历该副本原理图与子模块；
3. 把你提供的 DRC/LVS/Antenna/PEX rulefile 与工艺金属/器件节距参数写入 `profile.json` 并持久化到工作区 `dist/signoff-config.json`；
4. 启动本机 HTTP 服务并在浏览器中打开工作台。

---

## 2. 第 2 步：在对话框说“开始版图”，启动接单监听

浏览器打开后，先看看层次树、原理图联动，也可以直接用手拖一拖器件。**当你准备点击网页右上角的四个 AI 协作按钮时，先在聊天对话框里说一句：**

> **“开始版图”**（如果用的是 Antigravity / Claude Code，也可顺便说“用 Antigravity 绑定 `./workspaces/my_top` 队列并开始监听”）

AI 收到后会执行 `bridge.py bind` 并进入 `bridge.py wait` 循环等待。此时你在网页上的每次点击都会自动送到当前聊天里处理。

> **小提示**：
> - 等待期间你完全可以自由拖动器件、缩放、切换层次，不需要 AI 动你的鼠标；
> - 如果点击按钮后网页一直显示 **“已排队 · 等待当前聊天接收”**，说明当前没有聊天在监听（或者上一轮对话断开了）——只需回到对话框说一声“继续监听版图队列”，已排队的请求会自动被接走，**不会丢失**。

---

## 3. 第 3 步：网页工作台日常操作与四大协作按钮

### 3.1 常规手摆与查看操作

| 操作 | 效果 |
|---|---|
| 左侧树单击 / 画布双击子模块 / 原理图双击阵列符号 | 切换层次、下钻进入模块内部；原理图双击阵列子模块（如 `A<8:0>`）会弹出成员列表展示各位路径与父层网名供选择进入 |
| `Ctrl+E` / 顶部面包屑 | 快速返回上一层（Virtuoso 习惯快捷键） |
| 鼠标拖动块 / `Ctrl`+单击或框选 / 重叠块反复单击 | 单块或整组平移（按住 `Alt` 拖动临时关闭吸附）；按住 `Ctrl`+左键拖拽拉出复选框批量框选器件（`Ctrl+Shift`+拖拽追加框选，框选过程中 `Esc` 取消）；重叠元件在同一位置反复单击可循环切换选中 |
| `R` / `Shift+R` / `Ctrl+R` / `U` | 以选区中心顺时针转 90° / 左右镜像 / 上下镜像 / 撤销上一次排布（输入文本框与弹窗打开时不误触） |
| `L` / 工具栏 **锁定** | 硬锁定/解锁所选模块（右上角显示金色锁徽标，禁止手动拖动/旋转，随 `snapshot.locked` 传给 AI 并在网页回填层硬拦截任何移动尝试） |
| `K` / `Shift+K` / 工具栏 **标尺** | 进入/退出 Virtuoso 风格交互标尺（默认横平竖直，自动磁吸模块与金属走线外缘，`Shift` 切换自由斜线，`Alt` 取消吸附自由选点，`Shift+K` 清除当前层全部标尺） |
| 原理图点符号 / 点导线 | 与版图双向高亮对应全部单指、多单元阵列或同网相连器件 |
| 工具栏 **显示连线** | 叠加显示 Guard Ring（含体端直连虚线）、多层金属、Via 与 Port |
| 点击右下角图例（`M1`、`M2`、`Via`…） | 按层独立显隐，排查叠层走线和跨层冲突非常方便 |
| 点击画布上的金属线 / 护环 / 端口 | 双向高亮整条网络并在右侧原理图同步点亮（支持总线展开） |

> **共享模块机制**：同一个子模块在顶层被调用多次（例如双通道 `I0`、`I1`）时，进入任意一处修改内部布局都会**实时同步到所有调用处**；在父层拖动或镜像 `I0`，只改变 `I0` 自身在父层的放置。

---

### 3.2 四大协作开关（复用顶部同一「本轮建议 / 要求」输入框）

网页顶部右侧有一个统一的 **「本轮建议 / 要求」** 文本框，旁边排列着四个动作按钮。**先选好你要操作的层次，在文本框写下你的具体意图，再点对应的按钮即可：**

#### ① `Auto Floorplan`（布局规划与复核）
- **什么时候用**：模块刚打开还是程序初排，或者你手摆了一部分关键对管，想让 AI 帮你整理其余器件、消除重叠、优化共质心与线长。
- **输入框怎么写**（示例）：
  - `保留我刚摆好的 M1/M2 交叉排列，把尺寸兼容的 dummy 对称放到阵列左右两端，消除所有重叠。`
  - `数字标准单元按数据流排成 4 行，隔行镜像共享电源轨，时钟驱动放中间。`
- **按下后会发生什么**：AI 读取当前层每个单指坐标、你的手摆痕迹、差分匹配候选、dummy 端子证据与跨层碰撞叶器件，返回精确坐标；网页校验零重叠后自动落位（不满意随时点工具栏「撤销」）。

#### ② `Auto Routing`（护环与多层布线规划）
- **什么时候用**：当前层布局已经定型，想先在网页上规划 Guard Ring、关键模拟屏蔽、差分等长、时钟扩距与多层金属走线，提前把大部分布线问题消灭在进 Virtuoso 之前。
- **输入框怎么写**（示例）：
  - `给 PMOS/NMOS 分别加 N+/P+ Guard Ring 并接体端；差分输入 VIP/VIN 走 M3 严格等长，下方铺 M2 GND 屏蔽板；数字时钟线距拉宽到 2 µm 以上。`
- **按下后会发生什么**：AI 生成 Guard Ring、金属线、过孔与端口，在本地自动运行递归跨层次预检脚本 `check_routing.js`（查最小线宽、异网短路/间距、过孔间距与跨层子块冲突），确认 0 违例后热刷新网页并自动打开 **显示连线**。

#### ③ `反向导入版图`（附开关：`☑ 含护环与金属连线`）
- **什么时候用**：你的芯片里有一批**已经画好并验证过的成熟模块（IP / 复用版图）**，想把它们真实的金属、过孔、端口直接搬到网页工作台里显示，方便在父层看清真实出线位置和防跨层短路。
- **下方开关含义**：
  - **勾选 `含护环与金属连线`（默认）**：提取真实矩形、路径、正交多边形（精确扫描线拆矩形）、过孔与端口，全部叠加显示；
  - **取消勾选**：仅导入端口位置，不叠加内部密密麻麻的金属线。
- **输入框怎么写**（示例）：
  - `从只读库 old_ip_lib / Vout_Buffer_v1 / layout 反向导入到当前模块。`
  - `直接反向导入当前模块在工作库里已有的 layout 视图。`
- **按下后会发生什么**：AI 经 Virtuoso Bridge 以只读方式导出该 layout 几何，转换成工作台坐标写入 `routing-plan.js` 并自动热刷新网页。

#### ④ `生成 Virtuoso 版图`（附开关：`☑ 独立 Agent 复核网页与实版`）
- **什么时候用**：网页上的 Floorplan 和 Routing 已经让你满意，准备真正落成 Cadence Virtuoso OA `layout` 并跑 Calibre 签核。
- **安全机制**：AI 会先导出 Web→OA 坐标蓝图（自动处理 Y 轴翻转），并强制使用受控副本名（如 `my_block_ai` / `my_block_codex` / `my_block_gemini`），**绝对不会修改你的原件**。
- **下方开关含义（重点）**：
  - **勾选 `独立 Agent 复核网页与实版`（默认推荐）**：开启严格的**双轮独立评审闭环**：
    1. **Round-1（写 Virtuoso 之前）**：先导出当前网页的高清 PNG、量化报告与递归 DRC 预检结果，交给独立评审 Agent 审查对称性、匹配重心、护环、金属规则与跨层冲突；全部 P0 闭环通过后，才允许往 Virtuoso 写 OA 图形；
    2. **生成实版 + Calibre 签核**：在受控副本生成真实 OA `layout`，依次跑 Main DRC、Antenna DRC、LVS、显式电源 ERC、xRC PEX，并检查 `0 .cdslck` 与原件零改动；
    3. **Round-2（写 Virtuoso 之后）**：把真实 OA/GDS 截图、坐标对标与全部 Calibre 原始报告再次交给独立 Agent 复核，闭环全部 P0/P1 并获 `APPROVE` 后，才在网页状态栏回报交付完成（给出 `lib/cell/view` 与签核摘要）。
  - **取消勾选**：跳过独立 Agent 双审，直接由当前 AI 生成受控 OA 副本并跑基础签核（适合早期快速原型试验）。
- **输入框怎么写**（示例）：
  - `生成到工作库 my_work_lib，副本名后缀 _v2，按我们的 6M 规则跑完 DRC/Antenna/LVS/ERC 与 xRC 提取，保持并行线程 <= 5。`

---

## 4. 第 4 步：结束协作

本轮版图工作告一段落时，在聊天对话框里说：

> **“结束版图协作”**

AI 会执行 `bridge.py release` 释放队列绑定并停止等待循环。**浏览器服务可以继续保持开启**，你随时还能在网页里查看层次、开关金属层、手摆草图（自动保存在浏览器 `localStorage`）。

---

## 5. 常见问题排查（FAQ）

1. **点击网页按钮后，状态栏一直停在「已排队 · 等待当前聊天接收」？**
   - 原因：当前没有聊天处于 `bridge.py wait` 监听状态，或者聊天超时退出了等待循环。
   - 解决：回到对话框说“继续监听版图队列”，AI 会自动领走队列中积压的请求，无需取消重填。
2. **提示 `This project is bound to another chat`（工作区已绑定到另一聊天）？**
   - 原因：之前另一个聊天窗口绑定了该工作区且未 `release`。
   - 解决：在原聊天执行“结束版图协作”，或确认原聊天已结束后让新聊天说明接管该工作区。
3. **连接 Virtuoso 时报错 `Selected bridge PID differs from requested PID`？**
   - 原因：专用 Virtuoso 重启了，或者 Bridge 指向了另一个 CIW。
   - 解决：在目标 CIW 重新运行 `ipcGetPid()`，把最新 PID 告诉 AI 重新核对。
4. **多人 / 多项目在同一台电脑上同时使用会冲突吗？**
   - 不会。每个设计建在独立的 `--work` 目录，拥有各自独立的 `.local/floorplan.sqlite3` 队列与自动分配的本机端口（记录在 `.local/port`）。
5. **网页修改之后，刷新页面草图会丢吗？**
   - 不会。每次拖动、旋转、镜像或应用 AI 返回的坐标，都会按设计版本键保存在浏览器本机 `localStorage`；文本框里还没提交的建议也会按层次路径暂存在 `sessionStorage`。
6. **LSF 集群下在线采集一直超时或中转作业挂在 `PEND`？**
   - 原因：很可能是当前账号在 LSF 的每用户槽位配额已满（`busers <你的账号>` 显示 `RUN == MAX`，并非节点没资源或 license 不足），导致单槽中转无法调度。
   - 解决：既可释放 1 个闲置作业后重试在线 `capture`，也可立刻切换 **0 槽位降级路径**：运行 `floorplan.py export-script` 生成只读 `export.il`，在已打开的 CIW 执行 `load("export.il")` 导出 TSV，再用 `floorplan.py import` 建台（不占任何额外 LSF 槽位）。
