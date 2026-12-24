# 员工接入 · 约 2 分钟

准备好管理员私发的两行命令、子域名和 Token，以及电脑上的 Git 和 Python 3.11+。不用注册 Cloudflare。首次下载耗时取决于网络。

## 1. 复制两行命令

在放置工具的目录打开 PowerShell（Windows）或终端（macOS）。请选在业务项目目录外。依次粘贴管理员发的第一行和第二行，每行按一次回车。域名和自启选项已填好。

## 2. 选项目，粘贴 Token

工作区别名按回车使用 `main`。把允许 Gemini 读取的项目文件夹拖进终端或粘贴完整路径。其余权限问题先全部按回车，默认只读。看到 `Tunnel Token` 时粘贴管理员给的那一串字符，按回车。输入不回显，属于正常现象。

## 3. 复制体检通过后的 HTTPS 地址

打开 Gemini → Connectors → Custom App，粘贴终端最后显示的完整 HTTPS 地址。确认工具和权限，取一个好记的名字并连接。试着问「请列出工作区的顶层目录，不要修改文件」。

**不要把完整地址或 Token 发给其他人，包括管理员。** 换电脑时请重新领号。

## 遇到问题

| 现象 | 处理 |
| --- | --- |
| 找不到 git 或 Python | 安装 [Git](https://git-scm.com/downloads) 和 [Python 3.11+](https://www.python.org/downloads/) 后重开终端 |
| 命令提示项目目录不存在 | 粘贴一个已存在的项目目录，不能选安装目录或整个个人目录 |
| 隧道连接失败或 DNS 暂未生效 | 保持电脑联网，稍等后运行下方体检。仍失败时只把状态码和子域名告诉管理员 |
| 找不到完整地址 | 从最初的父目录运行下方命令，无需重新克隆 |
| 旧版配置、脚本策略或端口冲突 | 保留原配置，联系管理员，不要自行删除或改系统策略 |

Windows 运行 `.\Gemini-Connectors\scripts\setup.ps1 doctor`，macOS 运行 `sh ./Gemini-Connectors/scripts/setup.sh doctor`。
