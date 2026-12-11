; Inno Setup 安装脚本 —— 上下班打卡计时器
; 用法：用 Inno Setup 7 打开此文件，Compile 生成安装包
; 或用命令行：ISCC.exe installer.iss
; 注意：需先用 build_exe.py 生成 dist/WorkTimer 产物。

#define MyAppName "WorkTimer"
#define MyAppVersion "1.5.3"
#define MyAppPublisher "WorkTimer"
#define MyAppExeName "WorkTimer.exe"
#define MySourceDir "dist\WorkTimer"

[Setup]
AppId={{8F3A2D1C-6B4E-4A7D-9C21-5E0B7A4D3F62}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=installer_output
OutputBaseFilename=WorkTimer_Setup_{#MyAppVersion}
SetupIconFile=img\托盘图标.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; 用户目录安装，无需管理员权限
PrivilegesRequired=lowest
DirExistsWarning=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "其他:"; Flags: unchecked

[Files]
; 打包 PyInstaller onedir 全部产物（含 _internal/ 下的依赖与 img 图标）。
; 不含 config.json：程序首次运行自动在 %APPDATA%/WorkTimer/ 下生成。
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "config.json,*.pyc,__pycache__"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 WorkTimer"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; 卸载前先结束正在运行的程序
Filename: "taskkill"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden; RunOnceId: "StopWorkTimer"

[UninstallDelete]
; 配置文件保留在 %APPDATA%，卸载不删除，重装后设置仍在
Type: filesandordirs; Name: "{app}"
