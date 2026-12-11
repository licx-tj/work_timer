# 上下班打卡计时器

## 安装

```bash
pip install -r requirements.txt
```

## 运行

```bash
# 守护进程（推荐，默认带托盘图标）
python work_timer.py

# 不启用托盘（纯命令行）
python work_timer.py --no-tray

# 手动补录上班
python work_timer.py --checkin

# 强制补录（窗口外 / 节假日）
python work_timer.py --checkin --force

# 指定时刻补卡（当天没运行程序时用）
python work_timer.py --checkin --at 09:15

# 测试弹窗
python work_timer.py --checkout --force
```

## 托盘图标

默认启用。鼠标悬浮显示当日记录摘要（`上班 09:15／下班 18:15`），左键单击打开配置窗口，右键菜单包含「打开配置」「手动补卡…」「退出」。

配置窗口基于 PySide6，采用左侧导航 + 右侧内容卡片布局，时间字段使用滚轮式时间选择器，窗口标题为 `Work Timer`。修改参数并保存后，守护进程会在 5 秒内自动热更新，无需重启。

## 手动补卡

上班窗口期间**没有运行程序**时不会自动记录上班时间，可事后补记：

| 入口 | 操作 |
|---|---|
| 托盘右键 →「手动补卡…」 | 弹出补卡窗口，滚轮选择实际到岗时间 → 确认补卡 |
| 设置窗口 →「工作时间」→「手动补卡…」 | 同上 |
| 命令行 | `python work_timer.py --checkin --at 09:15` |

规则：

- 当天无上班记录 → 写 `上班 09:15:00 (手动补卡)`
- 当天已有记录 → 追加 `补卡修正 09:15:00 (手动补卡, 原记录 09:40:00)`，**不改写原日志**；生效时间取当天最后一条「上班 / 补卡修正」
- 补卡后自动重算下班时间
- 只能补记**今天**，不支持历史日期

## 开机自启（Windows）

两种方式选其一：

1. **推荐**：在托盘配置窗口勾选「开机自启动」并保存，程序会写入注册表 `HKCU\...\Run`。
2. **手动**：`Win+R` → `shell:startup` 打开启动目录，放入 `work_timer.bat`：

```bat
@echo off
pythonw "D:\path\to\work_timer\work_timer.py"
```

## 看门狗（可选，建议加）

任务计划程序 → 创建任务：
- **触发器**：每天，重复间隔 30 分钟，持续时间无限期
- **操作**：启动程序 `pythonw.exe`，参数 `D:\path\to\work_timer\work_timer.py`
- **条件**：仅在用户登录时运行

单实例锁保证只有一个进程真正运行，重复触发无副作用。

## 配置文件位置

统一使用用户目录，**不需要也不能放在程序安装目录**：

```
%APPDATA%\WorkTimer\config.json
```

- 首次运行自动创建目录和默认配置，无需手动复制
- 日志文件 `worklog.log` 默认也在该目录
- 卸载程序不会删除配置，重装后设置仍在
- 源码模式下若项目根目录存在旧 `config.json`，首次运行会自动迁移一次

## 打包与安装包

```bash
# 1. 生成 onedir 产物 dist/WorkTimer/
python build_exe.py

# 2. 用 Inno Setup 7 编译安装包
ISCC.exe installer.iss
```

产物：

| 文件 | 说明 |
|------|------|
| `installer_output/WorkTimer_Setup_1.5.3.exe` | 安装包（约 35 MB） |
| `dist/WorkTimer/WorkTimer.exe` | 免安装绿色版 |

安装包行为：

- 默认安装到 `%LOCALAPPDATA%\WorkTimer`，**无需管理员权限**
- 可创建桌面/开始菜单快捷方式，支持正常卸载
- 不分发 `config.json`，由程序首次运行生成
- 卸载时保留用户配置，卸载前会结束正在运行的程序
- exe 以 **GUI 子系统**打包（`--windowed`），双击/快捷方式启动不会弹出黑色控制台窗口

## 日志

均位于 `%APPDATA%\WorkTimer\`：

| 文件 | 内容 |
|------|------|
| `worklog.log` | 上下班打卡记录、弹窗事件 |
| `app.log` | 打包版程序的运行输出（无控制台，故由程序写文件；超过 1 MB 自动轮转为 `app.log.old`） |

`worklog.log` 格式：

```text
[2026-12-11 08:57:32] 上班 09:00:00 (预启动期 08:57:32 操作, 记为整点)
[2026-12-11 18:00:00] 下班 18:00:00 (计划 18:00)
[2026-12-11 18:00:02] 弹窗 18:00:02 提示: 今天也辛苦啦，18 点咯，撤！
```

## 平台注意事项

| 平台 | 说明 |
|------|------|
| Windows | 开箱即用，无需管理员权限 |
| macOS | 需在「系统设置 → 隐私与安全性 → 辅助功能」中授权终端/IDE |
| Linux | 仅支持 X11；Wayland 下 pynput 无法全局监听 |