# 本地安装与验证

此仓库当前是 local-only PDF smoke-test runtime，不是已连通 Dock 的节点代理。它不包含账户配对、Job queue、R2、HTTP API、回调或任何入站 listener。当前规范的自托管本地 HTTP MCP 服务在 [`BOOMDEE/dock-parser-server`](https://github.com/BOOMDEE/dock-parser-server)，两者网络与运行边界不同。请只使用你有权处理的非敏感测试文件。

## 环境准备

使用 Linux 主机、Docker Engine 与 Docker Compose v2。克隆公开仓库后创建输入/输出目录，并让容器 UID/GID 能访问它们：

```sh
git clone https://github.com/BOOMDEE/dock-remote-parser.git
cd dock-remote-parser
mkdir -p data/inbox data/outbox
export PARSER_UID="$(id -u)"
export PARSER_GID="$(id -g)"
```

若容器的 UID/GID 与目录所有者不一致，请在服务器上调整目录权限；不要将解析器以 root 运行来绕过权限错误。`data/inbox` 对容器只读，`data/outbox` 仅写入受限解析结果。`.gitignore` 与 `.dockerignore` 排除本地数据，不要提交测试文档。

## 构建与运行

```sh
docker compose build --pull
docker compose run --rm parser health
cp /path/to/sample.pdf data/inbox/sample.pdf
docker compose run --rm parser parse --input /data/inbox/sample.pdf
```

解析成功后，终端只显示随机 Job ID、输入字节数、SHA-256、页数和截断标志；输出文本写到 `data/outbox/<random-id>.json`。解析错误只输出通用类别码，不把原始文件名、PDF 正文或异常堆栈写入普通日志。

运行一个内置生成 PDF 的验证：

```sh
docker compose run --rm --no-deps parser test
```

## 容器安全配置

Dockerfile 使用 Docker Official Image `python:3.12-slim` 的固定多架构 index digest `sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76`，Compose 以当前主机 UID/GID、只读根文件系统、禁用网络、移除全部 capabilities、`no-new-privileges`、PID 64、CPU 2 核和内存 4 GiB 运行，并只挂载输入/输出两个目录。解析临时文件仅在容器临时目录内；容器停止后由 Docker 删除临时文件系统。

基础镜像摘要来自 [Docker Hub 官方 Python 镜像页面](https://hub.docker.com/layers/library/python/3.12-slim/images/sha256-f0c6bc1ab7b1ab270bbb612a31a67a7938d6171183ddce9121f04984ab3df44e)。更新基础镜像或解析依赖时，必须审阅发布版本并记录新的不可变摘要；后续正式发行应添加签名发布/镜像校验与依赖 hash lock。

## 资源上限

可通过环境变量缩小本地 smoke-test 的护栏：

| 变量 | 默认值 | 用途 |
| --- | ---: | --- |
| `DOCK_PARSER_MAX_INPUT_BYTES` | 1 GiB | 单个本地 PDF 的输入上限。 |
| `DOCK_PARSER_MAX_PAGES` | 10,000 | PDF 页数超过该值时拒绝任务。 |
| `DOCK_PARSER_MAX_TEXT_BYTES` | 1 MiB | 单任务抽取文本上限；达到上限会标记 `truncated=true`。 |
| `DOCK_PARSER_MAX_SECONDS` | 600 | 解析 CLI 墙钟时间上限。 |
| `PARSER_UID` / `PARSER_GID` | 10001 | 运行容器的非 root 用户 ID。 |

这些参数是原型代码中的限制值，不是经基准测试的吞吐/容量保证。当前没有 Dock 上传协议或生产 worker，所以不要据此声称已支持完整 1 GiB 文件；更大 PDF 需要在目标硬件、真实样本和容器限制下测量。

## 删除本地文件

测试结束后删除源 PDF 与结果 JSON。结果包含抽取文本，应按与原文相同的敏感级别处理。若进行后续集成，正式 worker 必须改为每任务临时目录、自动清理、失败清理重试和可见的保留期限，而不是复用长期 `data/outbox`。

## 生产连接仍待实现

生产节点协议计划为：管理员在 Dock 登录态生成一次性配对码；节点用单节点凭据向固定 Dock API 出站轮询；队列只存 Job ID；节点获取该 Job 的单对象短时 R2 GET/PUT 权限；通过固定 Dock API 回执。上线前必须实现账户 ACL、轮换/撤销、签名防重放、逐任务浏览器授权、超限/取消行为与真实文件基准。详见 Dock 文档站的[架构与安全页面](https://github.com/BOOMDEE/Dock/tree/feat/remote-parser-docs/docs/remote-parser)。


> 摘要核验说明：上方 Docker Hub 链接指向一个平台 manifest 页面；页面展示的 **Index digest** `sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76` 与 Dockerfile 固定的多架构摘要一致。页面 URL 中的 `sha256:f0c6…` 是平台 manifest digest，不是 Dockerfile 引用的 index digest。


运行时变量只能把代码内置上限调低；将输入、页数、文本或时长变量设到硬上限以上会被拒绝。部署配置不能用环境变量解除资源护栏。
