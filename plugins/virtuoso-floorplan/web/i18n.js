"use strict";
/* Bilingual (zh / en) UI strings, default Agent General Rules, and cross-browser
 * compatibility helpers (Firefox ESR 68+ / Linux / Chrome / Edge, zero dependencies). */
globalThis.FloorplanI18n = (() => {
  const LANG_KEY = "virtuoso-floorplan:lang";
  const RULES_KEY = "virtuoso-floorplan:agent-rules";
  const listeners = [];

  function detectLang() {
    try {
      const q = new URLSearchParams(location.search).get("lang");
      if (q === "en" || q === "zh") return q;
    } catch {}
    try {
      const saved = localStorage.getItem(LANG_KEY);
      if (saved === "en" || saved === "zh") return saved;
    } catch {}
    return "zh";
  }

  let current = detectLang();

  const STRINGS = {
    zh: {
      brand: "版图绘制",
      toggleTree: "层次树",
      agentRulesBtn: "Agent 规则",
      agentRulesTitle: "查看 / 编辑 Agent 一般性工作规则",
      langBtn: "EN",
      langTitle: "Switch UI to English",
      savedDraft: "本机草图",
      savedRestored: "已恢复本机草图",
      savedSession: "当前会话草图",
      savedOk: "已保存到本机",
      savedNoStorage: "当前会话草图 · 存储不可用",
      sideTitle: "实例层次",
      mastersCount: "{n} 种 master",
      searchPlaceholder: "搜索实例或模块",
      searchAria: "搜索实例或模块",
      treeAria: "设计层次",
      sourceDate: "导入日期 · {date}",
      guidanceLabel: "本轮建议 / 要求",
      guidanceSub: "选填 · 复用于右侧全部协作按钮",
      guidancePlaceholder: "例如：保留差分对交叉排列并把 dummy 放两端；或：M2/M3 对称布线并加双重护环；或：反向导入已有版图",
      autoFloorplan: "Auto Floorplan",
      autoRouting: "Auto Routing",
      reverseImport: "反向导入版图",
      reverseOpt: "含护环与金属连线",
      reverseOptTitle: "反向导入已有 OA 版图时同时提取 Guard Ring、金属连线与过孔",
      generateOa: "生成 Virtuoso 版图",
      reviewOpt: "独立 Agent 复核网页与实版",
      reviewOptTitle: "勾选后，生成前后触发独立 Agent 复核网页版图与实际 OA/GDS 版图",
      cancelReq: "取消请求",
      metricLayer: "当前层次",
      metricBoxPlan: "规划外框",
      metricBoxStd: "标准单元实测外框",
      metricArea: "面积",
      metricCount: "当前层布局块",
      drawingTitleDefault: "布局画布",
      drawingTitleHard: "标准单元内部 · 原理图位置示意",
      drawingTitleShared: "共享模块布局 · {n} 处调用",
      showRouting: "显示连线",
      hideRouting: "隐藏连线",
      toggleRoutingTitle: "显示或隐藏当前层金属连线、过孔与 Guard Ring",
      rulerBtn: "标尺",
      rulerBtnActive: "退出标尺",
      rulerTitle: "K · 标尺测距（默认横平竖直，自动吸附模块与走线边缘，Shift 斜线，Alt 取消吸附，Shift+K 清除）",
      clearRulers: "清标尺",
      clearRulersTitle: "Shift+K · 清除当前层全部标尺",
      lockBtn: "锁定",
      unlockBtn: "解锁",
      lockTitle: "L · 锁定或解锁所选模块（锁定时禁止手动拖动、旋转与 AI 重排）",
      rotate: "旋转",
      rotateTitle: "R · 顺时针 90°",
      flipX: "左右镜像",
      flipXTitle: "Shift+R · 左右镜像",
      flipY: "上下镜像",
      flipYTitle: "Ctrl+R · 上下镜像",
      undo: "撤销",
      undoTitle: "U · 撤销上次排布",
      locate: "定位选区",
      locateTitle: "放大所选布局块",
      zoomOut: "缩小",
      fit: "适配",
      zoomIn: "放大",
      canvasAria: "交互式布局画布",
      overlapWarning: "当前层有晶体管或标单重叠！",
      schTitle: "电路原理图",
      schZoomOut: "缩小原理图",
      schFitTitle: "适配原理图",
      schZoomIn: "放大原理图",
      schAria: "当前层原理图",
      schLoadFail: "原理图底图载入失败",
      schMissing: "当前层缺少对应版本的原理图",
      schNetStatus: "网络 {name} · 相连 {n} 个实例",
      schSelected: "已选 {n} 个 · {names}",
      schDefaultHint: "单击导线查看相连器件 · 滚轮缩放 · 拖动平移",
      schWireAria: "导线 {name}",
      schSymAria: "原理图 {name}",
      inspectInstance: "实例检查",
      inspectNet: "网络检查",
      enterLayer: "进入层次",
      methodSummary: "尺寸估算与数据来源",
      methodLines: [
        "数据来自 {top}/schematic 与下层原理图。进入模块后，画布使用该 master 的局部坐标。编辑内部布局会同步到它的全部调用；在父层移动、旋转或镜像某个实例时，调整的是它在该父 master 内的放置。阵列逐位展开。",
        "各层取实际摆放的外接矩形。模拟 MOS 按并联倍数和栅指数展开，配置为多单元的无源阵列同样可按单元独立移动。相同型号和单元尺寸可贴边吸附，Alt 拖动可暂时关闭吸附。",
        "标准单元使用实测 prBoundary。已有定制 layout 的 bBox 列在实例检查中作参考，也可通过「反向导入版图」将已有 OA 版图的金属、过孔与护环还原到本工作台。",
        "右侧四个协作按钮复用同一「本轮建议 / 要求」输入框：Auto Floorplan 负责布局排布，Auto Routing 负责护环与多层布线规划，反向导入负责从已有 OA layout 提取，生成 Virtuoso 版图支持勾选「独立 Agent 复核网页与实版」执行双审闭环；顶部「Agent 规则」可随时查看与自定义全局通用约束。"
      ],
      layerShowTitle: "点击显示 {lbl}",
      layerHideTitle: "点击隐藏 {lbl}",
      grCount: "{n} 圈 GuardRing",
      tieLabelDefault: "体端直连",
      wiresVias: "{w} 线 / {v} 过孔",
      shortsCount: "{n} 短路",
      wireTooltip: "{net} · {lyr} ({role}) · 宽 {w} µm",
      grTooltip: "{id} · {label} · 网络={net}",
      grTooltipTies: " · {n} 体端直连",
      portTooltip: "Port {name} ({layer}) · net={net}",
      tracingNet: "正在高亮网络 {name}（再次点击或点空白处取消）",
      treeExpandAria: "展开或折叠 {path}",
      treeTooMany: "显示前 120 个匹配实例，请细化搜索",
      treeNoMatch: "没有匹配实例",
      treeFingers: " 个单指",
      treeUnits: " 个单元",
      poseFlip: "左右镜像 · ",
      poseRot: "顺转 {deg}°",
      connectedCount: "{n} 个相连实例",
      multiSelected: "已选择 {n} 个实例",
      mixedAxes: "选区内同时含有横栅与竖栅单指",
      groupTransformNote: "以选区外框中心作整体变换",
      srcHard: "实测标准单元外框",
      srcSub: "子块规划包络",
      srcProbe: "零面积",
      srcEst: "器件估算",
      currentPose: "当前朝向 · {pose}",
      existingLayout: "已有 layout · {source} · {dims}{ref}",
      sizeRefSuffix: "（尺寸参考）",
      directInstPins: "{insts} 个直接实例 · {pins} 个原理图端口",
      axisInfo: "当前层 · W {wDir}（沿栅指） · L {lDir}（沿源漏）",
      dirX: "横向",
      dirY: "纵向",
      overlapPairsText: "{n} 对重叠 · {examples}{more}",
      overlapMore: " 等",
      ancestorOverlap: "上层 {path} 有重叠",
      hintNoRouting: "已开启连线显示 · 当前模块暂无布线数据（当前工作区含 {n} 个已布线模块，可点击 Auto Routing 或反向导入）",
      hintRoutingOn: "连线与 Guard Ring 已显示 · 点击金属线/护环/端口可双向高亮原理图 · 点击右下角图例可按层过滤",
      hintHard: "标准单元外框取自 layout，内部 MOS 按逻辑展示",
      hintDefault: "同类贴边吸附 · Alt 自由拖动 · Ctrl+单击/框选 · R 顺转 · L 锁定 · K 标尺 · U 撤销 · Ctrl+E 返回上一层",
      marqueeCount: "{n} 个",
      marqueeCountAdd: "+{n} 个",
      marqueeSelected: "已框选 {n} 个器件（拖动可整体移动，L 锁定，R 旋转，Ctrl+Shift+框选追加）",
      marqueeEmpty: "框选区域内无器件",
      hintRulerMode: "标尺模式（K）· 默认横平竖直 · 自动吸附模块/走线边缘 · Shift 自由斜线 · Alt 取消吸附 · Esc 退出 · Shift+K 清除",
      rulerMeasured: "标尺测距：{text}（继续单击可再画，Shift+K 清除全部）",
      rulerCleared: "已清除当前层全部标尺",
      lockedBadge: "已锁定 · 按 L 解锁（禁止手动移动与 AI 重排）",
      lockedMsgLocked: "已锁定 {n} 个模块（按 L 解锁）",
      lockedMsgUnlocked: "已解锁 {n} 个模块",
      lockedNoDrag: "已锁定模块不可拖动或变换，请先按 L 解锁",
      ansLockedKeep: "协作结果试图移动已锁定模块（{names}），已拦截并保留原位。",
      stackedCycleMsg: "已切换重叠元件（{idx}/{total}）：{name} · 继续点击循环切换",
      arrayModalTitle: "选择阵列成员进入 · {name}",
      arrayModalMeta: "{master} · 共 {n} 个成员 · 共享 {uses} 次调用",
      arrayModalDesc: "进入任意成员后编辑内部版图将同步到全部 {uses} 处调用；仅在父层移动某个成员时只影响该位。",
      arrayEnterHint: "双击原理图阵列符号可弹出成员列表选择进入",
      arrayBusWarnTag: "⚠ 总线待确认",
      stopReasonPrefix: "未下钻诊断 · ",
      stopMissingLib: "缺少引用库（{lib} 未映射或不可访问）",
      stopMissingCell: "库 {lib} 中未找到单元 {cell}",
      stopMissingSch: "缺少 schematic 视图（已有视图：{views}）",
      stopOpenFailed: "无法打开 schematic 视图",
      busWarnSummary: "⚠ 未完全展开的总线端口：{items}",
      undoneMsg: "已撤销上一次排布",
      // Chat statuses
      actFloorplan: "Floorplan 布局",
      actRouting: "Auto Routing 布线",
      actReverse: "反向导入已有版图",
      actGenerateOa: "生成 Virtuoso 版图",
      actDefault: "协作请求",
      actWithReview: "（含独立 Agent 复核）",
      chatReqFail: "请求失败 · {status}",
      chatCancelled: "请求已取消",
      chatThinking: "{agent} 正在处理 {label}…",
      chatQueued: "已排队（{label}）· 等待当前聊天接收",
      chatNotFound: "服务中已找不到此请求，可重新提交",
      chatReconnecting: "协作服务连接中 · 正在重试",
      chatResuming: "正在恢复协作请求…",
      chatNeedServer: "协作版需要本机服务，请使用 serve 输出的本机地址。",
      chatSubmitting: "正在提交 {label}…",
      chatCancelling: "正在取消请求…",
      // Answer apply feedback
      ansExpiredDesign: "设计版本已变化，本次结果已过期。",
      ansExpiredLayout: "布局已更新，本次结果已过期。可用当前草图重新提交。",
      ansBadFormat: "协作结果格式无效",
      ansBadOrient: "结果含无效朝向，已保留手摆。",
      ansBadPos: "结果含无效位置，已保留手摆。",
      ansOverlapKeep: "建议位置仍有晶体管或标单交叠，已保留手摆。",
      ansRoutingDone: "{agent} 已更新 {cell} 布线 · {reason}",
      ansReverseDone: "{agent} 已完成反向导入 · {reason}",
      ansOaDone: "{agent} 已完成 Virtuoso 版图任务{revTag} · {reason}",
      ansRevTag: "（已启用独立复核）",
      ansStillOverlap: "本层仍有 {n} 对重叠，保留手摆。",
      ansKeepAll: "{agent} 已复核 · 保留所有位置。",
      ansMoved: "{agent} 已调整 {n} 个实例 · {reason}",
      // Rules modal
      rulesModalTitle: "Agent 一般性工作规则",
      rulesModalDesc: "规则随每次请求发送。中/英文规则分别保存在工作区 agent-rules.zh.md 与 agent-rules.en.md 中，切换界面语言会自动展示对应语言版本；「恢复默认」只更新编辑框，点击「保存规则」后生效。",
      rulesSave: "保存规则",
      rulesReset: "恢复默认",
      rulesClose: "关闭",
      rulesSavedWorkspace: "已保存到工作区 {file}",
      rulesSavedLocal: "已保存到本机浏览器（离线模式）",
      rulesSaveFail: "保存失败：{msg}",
      rulesResetDone: "已恢复为当前语言默认规则（点击「保存规则」写入工作区）",
      rulesSourceWorkspace: "来源：工作区 {file}",
      rulesSourceDefault: "来源：内置中文默认规则（未自定义）",
      // Kinds
      kinds: {
        analog: "模拟核心", digital: "数字控制", bias: "共模偏置", buffer: "输出缓冲",
        register: "串行配置", standard: "数字标准单元", nmos: "NMOS", pmos: "PMOS",
        cap: "工艺电容", res: "工艺电阻", idealC: "理想电容占位", idealR: "理想电阻占位",
        unknown: "待标定占位", probe: "仿真探针", module: "模拟模块"
      },
      // Default Agent General Rules
      defaultRules: [
        "# 版图协作通则",
        "",
        "1. 先核对本轮动作、目标层级、选区、已锁定模块（snapshot.locked）和用户意见，以最新快照为准。严禁移动或旋转 snapshot.locked 中的硬锁定模块（网页端会硬拦截）；同时保留人工锚点和范围外器件。改复用单元前查清受影响的全部实例。遇到冲突指出具体器件和原因。",
        "",
        "2. 严禁提前写入或同步 Virtuoso OA layout。试排、布线和讨论只在本地工作台迭代。反向导入只读。仅在用户点击「生成 Virtuoso 版图」或明确要求写回时，核对会话和目标后写同库受控副本。原件及其子视图只读。改原理图或新增 dummy 需明确授权。通用规则本身不授予写权限。",
        "",
        "3. 先沿网表追踪输入、输出、反馈、偏置和时钟。共源、同尺寸或 matchGroups 只能提示候选。核对 G/D/S/B、极性、负载、单指 W/L、指总数和并联倍数，区分差分对、电流镜、共模检测管、关断管、MOS 电容与 dummy。证据不足时保留原位并标明疑点。",
        "",
        "4. 顺着主信号流分区，优先让相接端口相向。按差分核心和成对信号端口定轴，避免单侧偏置拉偏。按匹配比选择交叉排列或共质心，核对重心、朝向、边缘和 dummy。共享扩散须满足相邻端同网及工艺贴合条件。",
        "",
        "5. 按井、体端和实际电源域安排护环及供电回路。依据 PDK 和实测 PCell 预留环宽、间距、接触排数、电源干线与孔阵空间。确认护环闭合并接通所属电源或地。时钟与开关远离高阻节点，按真实层和端子避开电容极板。",
        "",
        "6. 差分线尽量同层、同宽、同过孔数，兼顾回流和两侧耦合。直线换层时，上下层同轴且线宽尽量一致，双孔中心连线沿走线方向（横线横排、竖线竖排），避免落脚金属横向凸出。直角换层沿可容纳孔阵的一条线腿排孔，两边外缘收齐成 L；保留真实支路，不能为收边牺牲包围或连通。宽线只在同网、明确需要连接的相邻层合法交叠区内铺足冗余孔；工艺或邻线限制时列出例外。旋转或镜像后复核端口，移动器件后重查连线。",
        "",
        "7. 回填布线及写回前，对同版坐标和布线做递归预检。先核对标定、层级、金属、过孔和端口覆盖，再查短路、间距、极板、断网和悬空。空检查或漏检不能报通过。写回后回读对照，遵守集群限额，按配置签核。报告改动、检查范围、原始结果和未验证项。本地预检不能替代签核。"
      ].join("\n")
    },
    en: {
      brand: "Floorplan",
      toggleTree: "Hierarchy",
      agentRulesBtn: "Agent Rules",
      agentRulesTitle: "View or edit general rules sent to the AI Agent",
      langBtn: "中文",
      langTitle: "切换界面为简体中文",
      savedDraft: "Local Draft",
      savedRestored: "Restored Local Draft",
      savedSession: "Session Draft",
      savedOk: "Saved Locally",
      savedNoStorage: "Session Draft · Storage Unavailable",
      sideTitle: "Hierarchy",
      mastersCount: "{n} masters",
      searchPlaceholder: "Search instances or modules",
      searchAria: "Search instances or modules",
      treeAria: "Design Hierarchy",
      sourceDate: "Captured · {date}",
      guidanceLabel: "Guidance / Requirements",
      guidanceSub: "Optional · Shared across all action buttons",
      guidancePlaceholder: "e.g., Keep differential pair interdigitated with flanking dummies; or M2/M3 symmetric routing with dual guard rings; or reverse-import existing layout",
      autoFloorplan: "Auto Floorplan",
      autoRouting: "Auto Routing",
      reverseImport: "Reverse Import",
      reverseOpt: "Include guard rings & routing",
      reverseOptTitle: "Also extract Guard Rings, metal wires, and vias when reverse-importing an existing OA layout",
      generateOa: "Generate Virtuoso Layout",
      reviewOpt: "Independent dual-agent review",
      reviewOptTitle: "Invoke a separate reviewer agent before OA generation (web audit) and after OA/Calibre signoff",
      cancelReq: "Cancel Request",
      metricLayer: "Current Layer",
      metricBoxPlan: "Floorplan Box",
      metricBoxStd: "Measured Std-Cell Box",
      metricArea: "Area",
      metricCount: "Blocks",
      drawingTitleDefault: "Layout Canvas",
      drawingTitleHard: "Std-Cell Interior · Logical View",
      drawingTitleShared: "Shared Module · {n} uses",
      showRouting: "Show Routing",
      hideRouting: "Hide Routing",
      toggleRoutingTitle: "Show or hide metal routing, vias, and Guard Rings",
      rulerBtn: "Ruler",
      rulerBtnActive: "Exit Ruler",
      rulerTitle: "K · Interactive ruler (orthogonal by default; auto-snaps to block & wire edges; hold Shift for diagonal, Alt to disable snap, Shift+K to clear)",
      clearRulers: "Clear",
      clearRulersTitle: "Shift+K · Clear all rulers in current layer",
      lockBtn: "Lock",
      unlockBtn: "Unlock",
      lockTitle: "L · Lock or unlock selected blocks (blocks manual edits & AI floorplan moves)",
      rotate: "Rotate",
      rotateTitle: "R · Rotate 90° CW",
      flipX: "Flip H",
      flipXTitle: "Shift+R · Mirror Horizontal",
      flipY: "Flip V",
      flipYTitle: "Ctrl+R · Mirror Vertical",
      undo: "Undo",
      undoTitle: "U · Undo last placement edit",
      locate: "Locate",
      locateTitle: "Zoom to selected blocks",
      zoomOut: "Zoom out",
      fit: "Fit",
      zoomIn: "Zoom in",
      canvasAria: "Interactive Layout Canvas",
      overlapWarning: "Physical overlap detected in current layer!",
      schTitle: "Schematic",
      schZoomOut: "Zoom out schematic",
      schFitTitle: "Fit schematic",
      schZoomIn: "Zoom in schematic",
      schAria: "Current Layer Schematic",
      schLoadFail: "Failed to load schematic image",
      schMissing: "No matching schematic available for this layer",
      schNetStatus: "Net {name} · {n} connected instances",
      schSelected: "Selected {n} · {names}",
      schDefaultHint: "Click a wire to trace connected devices · Scroll to zoom · Drag to pan",
      schWireAria: "Wire {name}",
      schSymAria: "Symbol {name}",
      inspectInstance: "Instance Inspector",
      inspectNet: "Net Inspector",
      enterLayer: "Enter Cell",
      methodSummary: "Sizing & Data Sources",
      methodLines: [
        "Data is captured read-only from {top}/schematic and its subcells. Inside a subcell, the canvas uses that master's local coordinates; editing inside syncs across all instantiations, while moving or mirroring an instance in its parent affects only that placement.",
        "Bounding boxes reflect actual placement. Analog MOS devices expand by multiplier and fingers; configured multi-unit passive arrays also move per unit. Identical devices snap edge-to-edge (hold Alt while dragging to disable snapping).",
        "Standard cells use measured prBoundary. Existing custom layout bBoxes appear as references in the inspector, or use Reverse Import to overlay real OA metals, vias, ports, and guard rings.",
        "All four top-right actions share the Guidance box: Auto Floorplan refines placement, Auto Routing plans guard rings and multi-layer metals, Reverse Import extracts existing OA layouts, and Generate Virtuoso Layout writes back to the controlled replica with optional dual-agent review. Use 'Agent Rules' in the header to view or customize global agent instructions."
      ],
      layerShowTitle: "Click to show {lbl}",
      layerHideTitle: "Click to hide {lbl}",
      grCount: "{n} GuardRing",
      tieLabelDefault: "body ties",
      wiresVias: "{w} wires / {v} vias",
      shortsCount: "{n} shorts",
      wireTooltip: "{net} · {lyr} ({role}) · W={w} µm",
      grTooltip: "{id} · {label} · net={net}",
      grTooltipTies: " · {n} body ties",
      portTooltip: "Port {name} ({layer}) · net={net}",
      tracingNet: "Highlighting net {name} (click again or blank space to clear)",
      treeExpandAria: "Expand or collapse {path}",
      treeTooMany: "Showing first 120 matches; refine search",
      treeNoMatch: "No matching instances",
      treeFingers: " fingers",
      treeUnits: " units",
      poseFlip: "Mirror H · ",
      poseRot: "Rot {deg}°",
      connectedCount: "{n} connected instances",
      multiSelected: "{n} instances selected",
      mixedAxes: "Selection mixes horizontal and vertical gate fingers",
      groupTransformNote: "Transforms apply around selection bounding-box center",
      srcHard: "Measured Std-Cell Box",
      srcSub: "Subcell Envelope",
      srcProbe: "Zero Area",
      srcEst: "Device Estimate",
      currentPose: "Orientation · {pose}",
      existingLayout: "Existing layout · {source} · {dims}{ref}",
      sizeRefSuffix: " (size reference)",
      directInstPins: "{insts} direct instances · {pins} schematic pins",
      axisInfo: "Layer · W {wDir} (gate) · L {lDir} (S/D)",
      dirX: "horizontal",
      dirY: "vertical",
      overlapPairsText: "{n} overlaps · {examples}{more}",
      overlapMore: " ...",
      ancestorOverlap: "Overlap in parent {path}",
      hintNoRouting: "Routing display on · No routing data for this cell ({n} routed cells in workspace; click Auto Routing or Reverse Import)",
      hintRoutingOn: "Routing & Guard Rings shown · Click wire/ring/port to cross-probe schematic · Click legend pills to toggle layers",
      hintHard: "Std-cell box from measured layout; internal MOS shown logically",
      hintDefault: "Edge snap · Hold Alt free drag · Ctrl+click/box select · R rotate · L lock · K ruler · U undo · Ctrl+E up",
      marqueeCount: "{n} selected",
      marqueeCountAdd: "+{n}",
      marqueeSelected: "Selected {n} block(s) (drag to move group, L lock, R rotate, Ctrl+Shift+drag to append)",
      marqueeEmpty: "No blocks inside selection box",
      hintRulerMode: "Ruler mode (K) · Orthogonal by default · Auto-snaps to block/wire edges · Shift diagonal · Alt disable snap · Esc exit · Shift+K clear",
      rulerMeasured: "Ruler: {text} (click to measure again, Shift+K to clear all)",
      rulerCleared: "Cleared all rulers in current layer",
      lockedBadge: "Locked · Press L to unlock (protected from manual & AI moves)",
      lockedMsgLocked: "Locked {n} block(s) (press L to unlock)",
      lockedMsgUnlocked: "Unlocked {n} block(s)",
      lockedNoDrag: "Locked block(s) cannot be moved or transformed; press L to unlock first",
      ansLockedKeep: "Blocked: response attempted to move locked block(s) ({names}); manual layout kept.",
      stackedCycleMsg: "Cycled overlapping blocks ({idx}/{total}): {name} · Click again to cycle",
      arrayModalTitle: "Choose Array Member · {name}",
      arrayModalMeta: "{master} · {n} members · shared across {uses} uses",
      arrayModalDesc: "Editing inside any member updates all {uses} instantiations of this master; moving a single member in the parent affects only that bit.",
      arrayEnterHint: "Double-click the arrayed symbol in Schematic to pick a member to enter",
      arrayBusWarnTag: "⚠ Bus check needed",
      stopReasonPrefix: "Expansion diagnostic · ",
      stopMissingLib: "Referenced library missing or inaccessible ({lib})",
      stopMissingCell: "Cell {cell} not found in library {lib}",
      stopMissingSch: "Missing schematic view (available: {views})",
      stopOpenFailed: "Failed to open schematic view",
      busWarnSummary: "⚠ Unresolved bus port expression(s): {items}",
      undoneMsg: "Undid last placement edit",
      actFloorplan: "Auto Floorplan",
      actRouting: "Auto Routing",
      actReverse: "Reverse Import",
      actGenerateOa: "Generate Virtuoso Layout",
      actDefault: "Collaboration Request",
      actWithReview: " (with Independent Review)",
      chatReqFail: "Request failed · {status}",
      chatCancelled: "Request cancelled",
      chatThinking: "{agent} is working on {label}…",
      chatQueued: "Queued ({label}) · Waiting for active chat",
      chatNotFound: "Request not found on server; please resubmit",
      chatReconnecting: "Connecting to workbench server · retrying",
      chatResuming: "Resuming pending request…",
      chatNeedServer: "Collaboration requires the local server; open the URL printed by `bridge.py serve`.",
      chatSubmitting: "Submitting {label}…",
      chatCancelling: "Cancelling request…",
      ansExpiredDesign: "Design revision changed; this response is stale.",
      ansExpiredLayout: "Layout changed while waiting; resubmit from the current draft.",
      ansBadFormat: "Invalid response payload",
      ansBadOrient: "Invalid orientation in response; manual draft kept.",
      ansBadPos: "Invalid coordinates in response; manual draft kept.",
      ansOverlapKeep: "Proposed placement still has overlaps; manual draft kept. ",
      ansRoutingDone: "{agent} updated {cell} routing · {reason}",
      ansReverseDone: "{agent} completed reverse import · {reason}",
      ansOaDone: "{agent} finished Virtuoso layout{revTag} · {reason}",
      ansRevTag: " (Independent Review)",
      ansStillOverlap: "{n} overlaps remain; manual draft kept. ",
      ansKeepAll: "{agent} reviewed · all placements kept. ",
      ansMoved: "{agent} adjusted {n} instances · {reason}",
      rulesModalTitle: "Agent General Working Rules",
      rulesModalDesc: "Rules accompany every request. Chinese and English rules are stored separately in workspace agent-rules.zh.md and agent-rules.en.md and switch automatically with the UI language. Reset loads defaults into the editor; click Save Rules to apply.",
      rulesSave: "Save Rules",
      rulesReset: "Reset Default",
      rulesClose: "Close",
      rulesSavedWorkspace: "Saved to workspace {file}",
      rulesSavedLocal: "Saved to browser storage (offline mode)",
      rulesSaveFail: "Save failed: {msg}",
      rulesResetDone: "Loaded default rules for current language (click Save Rules to write to workspace)",
      rulesSourceWorkspace: "Source: workspace {file}",
      rulesSourceDefault: "Source: built-in English defaults (unmodified)",
      kinds: {
        analog: "Analog Core", digital: "Digital Control", bias: "Bias / CMFB", buffer: "Buffer",
        register: "Register", standard: "Std Cell", nmos: "NMOS", pmos: "PMOS",
        cap: "PDK Cap", res: "PDK Res", idealC: "Ideal Cap", idealR: "Ideal Res",
        unknown: "Uncalibrated", probe: "Probe", module: "Analog Block"
      },
      defaultRules: [
        "# Layout collaboration rules",
        "",
        "1. Check the requested action, hierarchy, selection, hard-locked blocks (snapshot.locked), and current instructions against the latest snapshot. Never move or rotate any block in snapshot.locked (enforced by hard rejection in the workbench). Preserve manual anchors and out-of-scope devices. Identify all instances affected by a shared master edit. Name the devices and explain any conflict.",
        "",
        "2. Never write or sync Virtuoso OA layout early. Iterate placement, routing and design discussions locally. Reverse import is read-only. Only a user click on “Generate Virtuoso Layout” or an explicit write-back request authorizes a layout write. Verify the session and edit only a controlled same-library copy. Keep originals and their child views read-only. Schematic changes and new dummies require explicit permission. These rules grant no write access.",
        "",
        "3. Trace the signal path, feedback, bias and clocks in the netlist first. Shared sources, equal sizes and matchGroups suggest candidates only. Check G/D/S/B, polarity, loads, per-finger W/L, finger count and multiplicity. Distinguish differential pairs, mirrors, common-mode sensors, disabled switches, MOS capacitors and dummies. Preserve placement and flag uncertain roles.",
        "",
        "4. Follow signal flow and face connected pins toward each other. Align differential cores and paired pins without letting one-sided bias circuitry shift the axis. Choose interdigitation or common centroid to suit the matching ratio. Check centroids, orientations, edges and dummies. Share diffusion only when adjacent terminals share a net and process rules allow abutment.",
        "",
        "5. Plan guard rings and supply returns by well, bulk and supply domain. Budget widths, clearances, contact rows, trunks and via arrays using the PDK and measured PCells. Verify closed rings and physical ties to the correct rail. Keep clocks and switches away from high-impedance nodes. Respect actual capacitor terminals and plate layers.",
        "",
        "6. Balance differential layers, widths, via counts, returns and coupling. For straight layer transitions, keep both layers coaxial with matched widths and align dual-via centers along the routing direction (horizontal on horizontal wires, vertical on vertical wires) to avoid lateral metal protrusion. At L-bends, place vias along a leg wide enough for the array and flush outer edges into a clean L without sacrificing enclosure, connectivity or real branches. On wide wires, fill only intended same-net adjacent-layer legal overlaps with redundant vias and note any PDK or neighbor exceptions. Recheck pins after rotations or reflections and rerun connectivity checks after moves.",
        "",
        "7. Before returning routing or writing layout, recursively precheck placement and routing from the same revision. Verify calibration, hierarchy, metal, via and port coverage before checking shorts, spacing, plates, opens and floating ends. Empty or incomplete coverage cannot pass. Read back after writing, respect cluster limits and run configured signoff. Report changes, scope, evidence and unverified items. Local prechecks cannot replace signoff."
      ].join("\n")
    }
  };

  function t(key, vars) {
    const dict = STRINGS[current] || STRINGS.zh;
    let val = dict[key];
    if (val === undefined) val = STRINGS.zh[key];
    if (typeof val !== "string") return val;
    if (!vars) return val;
    return val.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : "{" + k + "}"));
  }

  function kindLabel(kind) {
    const dict = (STRINGS[current] && STRINGS[current].kinds) || STRINGS.zh.kinds;
    return dict[kind] || STRINGS.zh.kinds[kind] || kind;
  }

  function defaultRules(code) {
    const langCode = code || current;
    return (STRINGS[langCode] || STRINGS.zh).defaultRules;
  }

  function setLang(code) {
    if (code !== "zh" && code !== "en") return;
    current = code;
    try { localStorage.setItem(LANG_KEY, code); } catch {}
    if (typeof document !== "undefined" && document.documentElement) {
      document.documentElement.lang = code === "en" ? "en" : "zh-CN";
    }
    for (let i = 0; i < listeners.length; i++) {
      try { listeners[i](code); } catch {}
    }
  }

  function onChange(fn) {
    if (typeof fn === "function") listeners.push(fn);
  }

  // ---- Cross-browser (Firefox ESR 68+) compatibility helpers ----
  function hasOwn(obj, key) {
    return obj != null && Object.prototype.hasOwnProperty.call(obj, key);
  }

  function last(arr) {
    return arr && arr.length ? arr[arr.length - 1] : undefined;
  }

  function clearNode(el) {
    if (!el) return;
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  function uuid() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      try { return crypto.randomUUID(); } catch {}
    }
    const bytes = new Uint8Array(16);
    if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
      crypto.getRandomValues(bytes);
    } else {
      for (let i = 0; i < 16; i++) bytes[i] = Math.floor(Math.random() * 256);
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = [];
    for (let i = 0; i < 16; i++) hex.push((bytes[i] + 0x100).toString(16).slice(1));
    return hex.slice(0, 4).join("") + "-" + hex.slice(4, 6).join("") + "-" +
      hex.slice(6, 8).join("") + "-" + hex.slice(8, 10).join("") + "-" + hex.slice(10, 16).join("");
  }

  function fetchWithTimeout(url, options, timeoutMs) {
    const opts = Object.assign({}, options || {});
    const ms = timeoutMs || 6000;
    if (typeof AbortController === "undefined") {
      return fetch(url, opts);
    }
    const ctrl = new AbortController();
    opts.signal = ctrl.signal;
    const tid = setTimeout(() => { try { ctrl.abort(); } catch {} }, ms);
    return fetch(url, opts).finally(() => clearTimeout(tid));
  }

  function isLocalHost() {
    if (typeof location === "undefined") return false;
    if (location.protocol !== "http:" && location.protocol !== "https:") return false;
    const h = (location.hostname || "").toLowerCase();
    return h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]";
  }

  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.lang = current === "en" ? "en" : "zh-CN";
  }

  return {
    lang: () => current,
    setLang,
    onChange,
    t,
    kindLabel,
    defaultRules,
    RULES_KEY,
    hasOwn,
    last,
    clearNode,
    uuid,
    fetchWithTimeout,
    isLocalHost
  };
})();
