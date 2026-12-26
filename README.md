# Dock Remote Parser

Dock Remote Parser 是 Dock 的可选、自托管文档解析节点。目标是让用户在需要时把任务交给自己配置的服务器，同时保留现有 Worker 作为默认处理路径。

> **当前阶段：安全安装骨架与本地 PDF smoke test。** 此仓库目前不包含 Dock 节点配对、控制面客户端、队列、R2 临时 URL 或生产回调。`docker compose run` 只解析主机明确放入 `data/inbox` 的本地 PDF；容器禁用网络，不向公网开放端口。它还不能连接现有 Dock 网站或 MCP。

## 设计不变量

- Worker 路径继续默认可用；远端节点必须由用户选择，并逐任务确认文件发送。
- 任务消息仅含不透明 Job ID；文件、签名 URL 和密钥不进入队列或日志。
- 节点只向固定 Dock API 出站领取任务，不向 Dock 注册任意 callback 或 URL。
- 每个节点凭据单独签发、轮换和撤销；每个任务只授予单对象、短时的读写权限。
- 运行时以非 root、只读根文件系统、网络隔离和容器资源配额运行。
- Dock 公开只读 MCP 不触发也不暴露用户个人节点。

详细的架构、威胁模型、API 草案、实验边界和阶段计划见 [Dock 文档站源码](https://github.com/BOOMDEE/Dock/tree/feat/remote-parser-docs/docs/remote-parser)；该分支尚待评审合并。

## 快速本地验证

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

解析摘要输出到终端；有界文本结果写入随机 ID 命名的 JSON 文件，位于 `data/outbox/`。smoke test 示例不会自动连接 Dock，也不应把输出文件长期留存。

## 容器边界

`compose.yaml` 禁用网络，不发布端口；Dockerfile 固定了官方 Python slim 多架构镜像摘要。运行时以指定的非 root UID/GID 启动，根文件系统只读、capabilities 全部移除，并限制内存、CPU、PID 和临时目录。生产级任务客户端、节点配对、正式镜像签名和端到端资源基准尚待后续阶段实现。

## 当前能力范围

本地 smoke test 仅支持 PDF。文件大小、页数、解析时长和输出文本均有配置上限；这些是该版本的安全护栏，不等同于经过验证的服务容量。尤其不承诺 500 MiB 或更大的真实 PDF 一定可完整解析；请先使用自己的非敏感测试文件和受控主机验证。

Dock MCP 当前文档标注的 Worker 源文件上限为 500 MiB、输出文本最多 128 KiB，但这是代码/接口边界，不是所有真实文件完整提取的保证。最新本地 Worker 实验仍有截断；结果和限制记录在 [实验说明](https://github.com/BOOMDEE/Dock/tree/feat/remote-parser-docs/docs/remote-parser/experiments.md)。

## 安全问题

发现漏洞请不要附上真实文档、配对码、凭据或预签名 URL。先阅读 [`SECURITY.md`](SECURITY.md)，按其中的私下报告方式提交安全问题。

## 许可

仓库当前尚未指定开源许可证。公开可见不代表已授予复制、修改或再分发代码的权限。
