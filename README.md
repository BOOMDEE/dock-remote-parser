# Dock Remote Parser — 离线 PDF CLI 原型

本仓库当前只包含一个**本地离线 PDF 命令行原型**：管理员手动将 PDF 放入本机输入目录，容器抽取有界文本并写入本机输出目录。它不是 HTTP 服务、Dock 网站的远端节点，也不能接收 Dock 任务或连接现有 MCP。

当前规范的自托管 Dock 文件 MCP 服务在 [`BOOMDEE/dock-parser-server`](https://github.com/BOOMDEE/dock-parser-server)：Node.js + Poppler、本机 HTTP MCP endpoint、只读取 Dock 上的公开 PDF。它与本仓库不是同一个运行时或部署包，网络策略、代码和许可边界均保持分开。

> **当前阶段：仅供受控主机上的本地 smoke test。** 根目录 `docker compose run` 只解析主机明确放入 `data/inbox` 的 PDF；Compose 禁用网络、不开放端口。没有 Dock 节点配对、控制面、队列、R2 临时 URL 或生产回调。

## 未来远端节点目标（尚未实现）

以下是 Dock 远端任务节点的安全设计目标，不代表本仓库当前具备这些能力：

- Worker 路径继续作为默认路径；远端节点必须由用户选择，并逐任务授权文件发送。
- 任务消息仅包含不透明 Job ID；文件、签名 URL 和密钥不进入队列或日志。
- 节点只向固定 Dock API 出站领取任务，不向 Dock 注册任意 callback 或 URL。
- 每个节点凭据单独签发、轮换和撤销；每个任务只授予单对象、短时的读写权限。
- 运行时以非 root、只读根文件系统、网络隔离和容器资源配额运行。
- Dock 公开只读 MCP 不触发也不暴露用户个人节点。

设计、威胁模型、API 草案和阶段计划见 [Dock 文档站专题](https://github.com/BOOMDEE/Dock/tree/feat/remote-parser-docs/docs/remote-parser) 与 [Dock PR #1](https://github.com/BOOMDEE/Dock/pull/1)。

## 本地 CLI 快速验证

需要 Linux 主机、Docker Engine 和 Compose v2。完整说明见 [`docs/INSTALL.md`](docs/INSTALL.md)。

```sh
git clone https://github.com/BOOMDEE/dock-remote-parser.git
cd dock-remote-parser
mkdir -p data/inbox data/outbox
export PARSER_UID="$(id -u)" PARSER_GID="$(id -g)"
docker compose build --pull
cp /path/to/sample.pdf data/inbox/sample.pdf
docker compose run --rm parser parse --input /data/inbox/sample.pdf
```

解析摘要输出到终端；有界文本结果写入随机 ID 命名的 JSON 文件，位于 `data/outbox/`。示例不会自动连接 Dock，也不应把输出文件长期留存。

## 容器边界

根目录 `compose.yaml` 禁用网络、不发布端口；Dockerfile 固定官方 Python slim 多架构镜像摘要。运行时以指定的非 root UID/GID 启动，根文件系统只读、移除 capabilities，并限制内存、CPU、PID 和临时目录。生产级远端任务客户端、节点配对、正式镜像签名和端到端资源基准尚未实现。

## 当前能力范围

根目录本地 smoke test 仅支持 PDF。文件大小、页数、解析时长和输出文本均有配置上限；这些是安全护栏，不等同于经过验证的服务容量。尤其不承诺 500 MiB 或更大的真实 PDF 一定可完整解析；请先用非敏感测试文件和受控主机验证。

Dock MCP 当前文档标注的 Worker 源文件上限为 500 MiB、输出文本最多 128 KiB，但这是代码/接口边界，不是所有真实文件完整提取的保证。最新本地 Worker 实验仍有截断；结果和限制见[实验说明](https://github.com/BOOMDEE/Dock/tree/feat/remote-parser-docs/docs/remote-parser/experiments.md)。

## 安全问题

发现漏洞请不要附上真实文档、配对码、凭据或预签名 URL。先阅读 [`SECURITY.md`](SECURITY.md)，按其中的私下报告方式提交安全问题。

## 许可

本仓库根目录尚未指定开源许可证。PyMuPDF 固定依赖可按 AGPLv3 或商业许可提供，参见 [PyMuPDF 官方许可说明](https://pymupdf.io/licensing)。本次定位澄清不为仓库增加根许可证；公开可见不代表已授予复制、修改或再分发本仓库代码的权限。
