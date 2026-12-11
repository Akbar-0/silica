---
name: virtuoso-floorplan
description: 从用户指定的 Cadence Virtuoso 实例、库和 TOP 只读构建混合信号版图工作台，在浏览器中联动原理图、手摆单指和标单，并由当前聊天处理 Auto Floorplan。
---

# Virtuoso Floorplan

工具相对于本文件在 `../../scripts/`。将用户工作区建在其设计目录或指定的本地目录，插件安装目录只用于读取程序。详见插件根目录的 [连接与工艺配置](../../GUIDE.md)。

## 打开设计

1. 根据用户给出的连接、库名和 TOP 确认目标。相同机器可能有多个 Virtuoso，在指定实例确认 CIW PID。优先复用用户已经绑定的连接。能从该连接读取的库、cell 和 PID 直接核对；只在目标有歧义时询问。
2. 对已有工作区，读取其 `dist/design.js` 核对顶层和版本，直接续接。对新设计，用 `floorplan.py capture` 从指定实例采集。只有 CIW 或已有离线导出时，用 `export-script` 和 `import`。所有 OA cellview 以只读模式打开。对 `uncalibrated` 列出的 master，向用户说明几何占位，按实际 PDK 配置补足。
3. 首次摆放前用 `node seed.js WORK inspect` 枚举可编辑 master，加实例路径可看本层连接、尺寸和各指。先复核底层再处理上层。根据用户意图检查实际拓扑，借助 `apply` 落实需要的调整，之后才打开工作台。区分已完成的电路复核和仍是程序初排的层。复用已有工作区时保留其手摆。
4. 用 `bridge.py --work WORK serve --open` 启动本机网页；已启动则核对 `WORK/.local/port` 对应地址的 `/api/info` 再打开。服务与接单分别运行，用户拖动期间无需操作其鼠标。

## 开始或停止协作

用户说“开始版图”时，用 `bridge.py --work WORK bind` 将队列绑定到当前聊天，循环执行 `bridge.py --work WORK wait --seconds 45`。空结果表示继续等待。收到请求后先读 `userGuidance`、`selected`、`masterInstances` 及 `blocks`。比较当前与原始位置，辨别需要保留的手摆。布局块的 `owner` 指向原理图器件。用户结束时停止等待并执行 `release`，保留浏览器服务供手摆。

按源漏、栅、体及负载核实差分对、镜像支路、反馈与偏置。检查 `dummyDevices` 的端子证据，结合尺寸、阵列边缘和各自的独立端子决定位置。对于已手摆成组的器件优先整组平移。对称性检查两侧重心、指序、朝向及边缘环境，数字行按实际连接折返。父层允许空白区域互穿，使用 `collisionLeaves` 投影核对 MOS 和硬标单。金属电容跨层叠放依工艺与本轮意图复核。最终答复写明实现了哪些要求以及尚存的冲突。

将答案写为 UTF-8 JSON，包含 `moves` 和 `reason`。每项 move 给出原始路径及本层最终外框左上角 `x,y`（µm）。若有旋转或镜像，在 `orientations` 中把对应移动路径映射到 0–7。用 `bridge.py --work WORK reply ID CLAIM --file answer.json` 递交，并继续等下一次点击。保留全部位置时给出具体电路依据。网页会复查快照、朝向及物理碰撞；过期时使用下一次提交的几何。
