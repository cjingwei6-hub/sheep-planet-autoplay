# 羊了个羊：星球 · 每日一关

Windows 微信小游戏后台识牌与选牌工具。实战用 Windows Graphics Capture 读取游戏客户区，用 PostMessageW 发后台点击。离线部分只需要 Python，可以复盘、改策略和比较速度。

**交给其他 AI 时，先让它读 [AGENTS.md](AGENTS.md)。** [排障手册](skills/sheep-planet-autoplay/references/playbook.md) 记录了底槽偏移、金色小羊遮挡、暗堆、重复模板、广告和过场误判。

## 直接复制给下一位 AI

> 请先读仓库根目录的 AGENTS.md 和技能里的 references/playbook.md。先跑离线回放和测试，解释金色最后四张怎么解、六格时为什么能点或必须停。优化时保留旧版基线，分别报告部分可见和完全暗堆两组结果，用新种子复核。只有我要求实战时才操作游戏。先查有无正在运行的实例和当天奖励页，再 dry 看一帧。全程后台，不抢鼠标和焦点，不付费、不分享、不代选奖励。默认只打当前局，只有明确授权才允许广告复活和重开。报告改动、实测耗时、失败样本和未验证的部分。

## 三分钟离线复现

在仓库根目录运行，Python 3.10 以上即可，无需微信、Node.js、模板或第三方包。

```powershell
python replay.py
python replay.py --case gold-moving-sheep
python -m unittest test_solver -v
python benchmark.py
python benchmark.py --offset 1000
```

第二条应显示底槽 `(3, 5)`、`exact-observed` 和长度为 4 的路线。回放会逐步检查是否提前点了被盖住的牌、是否违反槽位限制，以及精确解是否清空底槽。编号均为当次识别产生的局部编号。回放坐标不能用于另一局。

### 对照结果

| 场景 | 12 月 24 日基线 | 12 月 25 日策略 |
|---|---:|---:|
| 部分可见，默认种子 | 192 / 320 | 217 / 320 |
| 部分可见，种子加 1000 | 178 / 320 | 213 / 320 |
| 完全暗堆，默认种子 | 39 / 120 | 39 / 120 |
| 完全暗堆，种子加 1000 | 31 / 120 | 31 / 120 |

两版都在同一批已知有解的合成牌局中运行。部分可见组只透露部分下层信息，并加入少量错认。完全暗堆组只给顶牌。程序报告解出数、平均剩余、平均峰值槽位和每组累计用时。时间含模拟器工作，不含抓屏、动画和广告。默认部分可见组本机一次合计约 7.1 秒降到 3.6 秒。更换机器会影响时间。两组暗堆解出数都没有改善。

2026 年 12 月 25 日的本机实战记录为当日首局通关，约 8 分钟，无道具、广告或复活。期间小羊挡住金色底槽，最后四张曾暂停修正识别后在同一局继续。一次实战无法估计长期首通率。发布副本新增的单局保护已做离线测试，尚未单独跑过完整实战。

## Windows 实战环境

使用 Python 3.12 和可从命令行调用的 Node.js。以下命令只向项目虚拟环境安装依赖。已有可用环境可以跳过创建步骤。

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
node --version
```

**先准备本机模板**。个人截图、模板和日志均未随代码分发。以下两种方法任选其一。

- 已有旧工程时，用下列第一条命令导入分主题图标库和指定界面参考图。把示例路径换为本机旧工程的数据目录。加 `--fixtures` 还会导入已有回归样本，不覆盖同名文件，不导入旧混库或日志。
- 空库时，打开游戏停在底槽为空、无动画的普通奶油牌面，运行第二条命令。它只读取游戏、验证连续帧并保存本机模板。新牌面可以重复校准，金色和饼干需分别校准，冰蓝和气泡依赖奶油库。空库一次只能学到当前露出的图案。缺少弹窗参考图时部分导航不可用，先用单局模式。

```powershell
& $py -B -X utf8 prepare_local.py --source "D:\旧工程\autoplay_data" --fixtures
& $py -B -X utf8 prepare_local.py --calibrate
```

**核对后再启动**。保持一个标题为「羊了个羊：星球」的窗口，避免最小化。运行测试和单帧试算。没有本机原始素材时，部分截图测试会跳过。回归样本中的编号依赖当时的模板顺序。

```powershell
& $py -B -X utf8 -m unittest test_controls test_autoplay_offline -v
& $py -B -X utf8 autoplay.py dry
```

确认没有旧实例，核对主题、底槽和下一张牌。若 STOP 是已结束任务留下的旧文件，且本次已获准开跑，才执行以下命令。

```powershell
if (Test-Path -LiteralPath .\STOP) { Remove-Item -LiteralPath .\STOP }
& $py -B -X utf8 autoplay.py live --single-attempt
```

单局模式只在棋盘操作，遇到无安全选项或只能猜牌时等待并在持续无进展时退出。它不点导航、道具或广告。**完整循环**用 `autoplay.py live`，可消耗道具、在无安全第七张且道具耗尽时主动触发失败、进入复活广告、结算和重试。只有接受这些操作并核实本机按钮参考图后才用。双击 `run.bat` 默认仅试算，`run.bat live` 启动完整循环。

**停止**时按 F12 或在工程根目录另开 PowerShell 执行 `New-Item -ItemType File -Path .\STOP -Force`。等进程退出。日志在 `autoplay_data/autoplay.log`，无需再次重定向。遇到异常查看 `autoplay-stalled.png`。结束后核对 `autoplay-result.png` 和真实奖励页，保留奖励选择。

## 目录与来源

- [判断入口](autoplay.py) 负责抓图、坐标转换、状态核验、停止与后台点击。[模板学习](autoplay_symbols.py) 负责图标和第七格复核。[界面判断](autoplay_ui.py) 管理本地按钮参考图。
- [搜索器](board_search.py) 和 [旧版基线](baseline_dec24.py) 可直接比较。[8 个局面](examples/boards.json) 只有牌面编号、位置、底槽和遮挡信息等结构化数据。
- [可安装技能](skills/sheep-planet-autoplay/SKILL.md) 可将整个 `skills/sheep-planet-autoplay` 目录复制到个人 Codex 技能目录。其他 AI 直接读 Markdown 即可。可在本机技能文件夹新建 `local-project.txt`，写入实战工程绝对路径，勿提交。
- `tile-snapshot-src` 节选自 [huanGrass/tile-snapshot](https://github.com/huanGrass/tile-snapshot/tree/0e9e184a2fb134539750d956c50fdb7eca943720)，保留其 [MIT 许可与版权声明](tile-snapshot-src/LICENSE)。本地调整涉及 `tray_check.py`、`blind_rims.py`、`screen_vision.py`、`snapshot_layout.py`、`snapshot_symbols.py`。直接用上游最新版覆盖可能丢失底槽和主题修复。
