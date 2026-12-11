# 连接、工艺与初排

以下命令在插件目录执行。Python 3.10 及以上可运行导入、服务和队列。Node.js 18 及以上用于首次摆放复核。浏览器使用支持 SVG 与 Pointer Events 的现代浏览器。每位使用者有自己的工作区、浏览器草图和接单队列。

## 从指定的 Virtuoso 读取

已有 [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) 连接时，使用安装了该库的 Python。选择自己的连接 profile，在指定 CIW 用 `ipcGetPid()` 读取 PID。下面的名称、PID、路径均为示例。先在服务器准备一个用户可写的导出目录。

```sh
python scripts/floorplan.py capture --connection lab --pid 12345 --lib mylib --top my_top --remote-dir /project/me/exports --mount /mnt/project/me/exports --work workspaces/my_top
```

`--mount` 是同一服务器目录在本地的挂载路径。没有挂载时，用 `--ssh my-eda-host` 代替；可选 `--ssh-config FILE`。连接节点和文件传输主机需能访问同一导出目录。插件先核对所选桥接的 PID，再从给定 lib/cell 的 schematic 开始读取。每次生成带唯一标识的两份 TSV。传输凭据由本机现有 bridge 和 SSH 配置管理。

有自有集群接入层时，用 `--adapter module:factory` 代替 `--connection`，并将这个本地模块放在该 Python 的搜索路径内。工厂返回上下文管理器，提供 `handshake_virtuoso_pid()` 和 `execute_skill(code, timeout=180)`，后者返回含 `ok`、`errors` 属性的对象。

只有 CIW 时也可以采集：

```sh
python scripts/floorplan.py export-script --lib mylib --top my_top --remote-dir /project/me/exports --out export.il
```

将生成的文件放到该 CIW 可读的位置，在指定实例执行 `load("/project/me/export.il")`。将命令列出的 hierarchy 与 schematic TSV 取回本地，然后运行：

```sh
python scripts/floorplan.py import --lib mylib --top my_top --hierarchy hierarchy.tsv --graphics schematic.tsv --work workspaces/my_top
```

如使用工艺配置，将同一个 `--profile my-pdk.json` 传给导出和导入两个阶段。导入会交叉核对 TOP、master 集合、实例绑定和有导线的原理图网络。新快照使用新的工作区路径。

## 工艺适配

参考 [示例配置](examples/demo/profile.json)。`standard_libraries` 指定硬标单库，外框取 layout 的 prBoundary 或 bBox。只有 layout 的标单也可以作为硬块。原理图存在的普通子模块递归展开。把工艺原语库列入 `primitive_libraries`，或在 `devices` 按 lib/cell 配置具体原语。未识别或参数无法求值的原语用 2 × 2 µm 待标定块标出，导入结束时列出名称。

- `kind` 支持 nmos、pmos、res、cap、idealR、idealC、probe、unknown。`pins` 从 PDK 原端子名映射到 D/G/S/B 或 PLUS/MINUS，原图保留原名。`parameters` 从规范参数名映射到实际 CDF 名，例如 `{"wf":"widthFinger"}`。
- MOS 优先读单指 `wf`，否则按总宽 `w/nf`。默认几何参数以米计，可用 `length_scale_um` 设置换算到 µm 的比例。可按 master 指定 `unit_size_um: [宽,高]`，或给无源器件及黑盒指定实例 `size_um`。
- 对形如 `20p*scale` 的参数，可在该器件规则下用 `"variables":{"scale":1}` 明确给出本次取值。表达式的数值和命名乘数分别解析。
- `match_pairs` 是由用户或电路复核确认的同型、等尺寸实例名对。共源异栅等条件推断的组另外显示为候选。对于不同 Vt、不同指尺寸、奇数单元等情况应核对可行的匹配方式。
- 当前估算主要面向平面 MOS。变量表达式、FinFET、不同总宽语义或特殊 PCell 的几何需按实际工艺校准。绘图支持常见线、面、弧与标签，嵌套符号的子图形仅保留顶层图形和命中框。详细布线、寄生、DRC/LVS 在原 EDA 流程中完成。

## 首次排布与协作

```sh
node scripts/seed.js workspaces/my_top inspect
node scripts/seed.js workspaces/my_top inspect my_top
node scripts/seed.js workspaces/my_top apply initial-edits.json
python scripts/bridge.py --work workspaces/my_top serve --open
```

初排输入是按 master 编组的数组，例如 `[{"master":"demo/receiver","moves":[{"id":"EN","x":24,"y":4}]}]`。从子层到父层列出各组。坐标是该层最终外框左上角。首次打开将采用已复核的起始位置，浏览器中的已有手摆优先。同一 master 在两处被调用时共享内部位置。服务默认绑定环回接口，记住工作区端口。支持撤销、框块拖动、Ctrl 多选、R 旋转以及 Shift+R、Ctrl+R 镜像。

Auto Floorplan 在点击时提交当前层的请求。网页与接单聊天通过工作区的本地 SQLite 队列交换信息，用户的本轮文字和选区随请求提交给处理它的 Codex 聊天。没有接单聊天时请求排队。监听与停止命令见 [协作技能](skills/virtuoso-floorplan/SKILL.md)。
