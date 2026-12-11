# Virtuoso Floorplan

一个供模拟与混合信号设计使用的 Codex 插件。从指定 Virtuoso 实例的 `lib/cell/schematic` 只读生成分层浏览器工作台。左侧选择层次，中央手摆器件，右侧点选原理图器件或导线。需要协作时写下本轮要求，点击 **Auto Floorplan**，当前聊天根据实际连线和手摆位置返回修改。

![选中 QB 的原理图符号后，版图同步高亮四个单指](docs/demo.png)

## 在 Codex 安装

下载仓库或解压源码包，从包含本 README 的目录运行：

```sh
codex plugin marketplace add .
codex plugin add virtuoso-floorplan@analog-layout-tools
```

也可以在支持本地插件的 Codex 客户端从 **Analog Layout Tools** 安装 **Virtuoso Floorplan**。安装后开启新的项目聊天，说明希望使用的 Virtuoso 连接、工作库和 TOP。发布到 GitHub 后，第一条命令的目录参数也可以换为实际的 `组织名/仓库名`。[Codex 插件与仓库 marketplace](https://developers.openai.com/plugins/build/plugins)

## 两分钟体验

无需 Cadence、PDK 或额外 Python 包。进入插件目录，用 Python 3.10+ 运行：

```sh
cd plugins/virtuoso-floorplan
python scripts/floorplan.py demo --work workspaces/demo
python scripts/bridge.py --work workspaces/demo serve --open
```

依次进入 `receiver → A`，点原理图中的 `QA`，版图上会同时选中它的四个单指。`B` 是同一模块的第二处调用。要试协作，可告诉装好插件的 Codex：“开始版图，使用刚生成的 demo 工作区。”在网页写下“保留差分对交叉排列，把两端 dummy 对称摆放”，再点击 Auto Floorplan。

## 连接自己的设计

有已配置的 Virtuoso Bridge 时，插件可以核对目标 CIW 的 PID 并直接导出；自有集群可接入 Python 适配器。只有 CIW 的用户也可运行插件生成的只读 SKILL。工艺库、标准单元库、端子别名和匹配组按设计配置。未标定器件会在结果中列出。[连接与工艺配置手册](plugins/virtuoso-floorplan/GUIDE.md)

## 开发

- `plugins/virtuoso-floorplan/web/` 包含层次布局、匹配单指、碰撞、吸附、原理图联动和浏览器状态。
- `plugins/virtuoso-floorplan/scripts/` 包含 OA 采集、快照转换、初排检查和本机请求队列。
- `plugins/virtuoso-floorplan/skills/` 定义聊天处理本轮要求的方式。
- `plugins/virtuoso-floorplan/examples/demo/` 是独立构造的差分对、共享模块和硬标单示例。运行态文件放在各自的工作区，发布源码时仅包含通用程序及该示例。

在仓库根目录运行 `python -B -m unittest discover -s tests -v`。可选浏览器回归使用 Node.js、Playwright 和本机 Chrome，运行 `node tests/browser.cjs`。测试使用独立工作区和端口。
