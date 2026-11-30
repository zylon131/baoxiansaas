# 共享主机 Docker 测试与清理

版本 v1.0，2026-11-30 按龙哥指令执行。所有部署使用 Docker Compose。本次共享主机环境只跑虚构数据的 W1 测试，验收通过后撤除测试部署。

1. **部署前**。只读确认 SSH 账号可访问本机 Docker、Compose 版本、空闲回环端口和 CPU、内存、磁盘余量。记录现有容器 ID、运行状态和重启次数。以 `insurance-w1-test-<本次编号>` 为项目名，确认无同名容器、网络、卷和镜像后再上传经 Git 管理的源码。使用权限受限的独立临时目录。项目名通过 `docker compose -p` 显式传递。[Docker Compose 项目名](https://docs.docker.com/compose/how-tos/project-name/)
2. **部署与验证**。用 `GATEWAY_PORT` 选择空闲端口，网关仅绑定 `127.0.0.1`，PC/H5 通过 SSH 转发验证，`APP_ORIGIN` 对应浏览器访问地址。保持数据库和 API 在本项目网络。用独立测试凭据和 TLS 材料，迁移空库并验证 Nginx 路由、HTTPS、MFA、机构管理、权限隔离及 H5 入口。记录环境、提交、运行状态和验收结果。
3. **通过后清理**。核对项目标签与预检清单，只删除本次项目的容器、网络、测试卷及专属构建镜像。共享镜像、共享缓存和现有项目资源排除在清理范围之外。临时源码按全局归档规则移出运行目录。通过同一项目标签检查残留，再比对原有容器 ID、运行状态和重启次数。[Docker Compose 清理](https://docs.docker.com/reference/cli/docker/compose/down/)

## 2026-11-30 实测

- 使用现有授权连接完成预检。服务器 Docker 28.3.0、Compose 2.36.2，记录了 40 个现有容器。选择空闲回环端口 18443。
- 将提交 `c421492` 暂存到独立项目 `insurance-w1-test-06690806a9`。`docker compose config --quiet` 通过，配置解析得到的 3 个镜像标签均使用项目专属前缀。
- **BLOCKED**。独立构建器拉取 `moby/buildkit:buildx-stable-1` 70 秒仍未完成，终止构建。只读检查确认服务器有 PostgreSQL、Nginx 缓存，所需 Python 3.11 与 Node 22 基础镜像未缓存，替代镜像源的清单探测超时。应用容器未启动，Nginx 整栈未验证。恢复需有正常的镜像源或可导入的基础镜像。
- 清理完成。删除了独立构建器并归档临时源码，复查项目容器、网络、数据卷、构建缓存和专属镜像标签均无残留，18443 仍空闲。40 个原有容器的 ID、运行状态、启动时间和重启次数前后完全一致。

## 2026-11-30 整栈复验通过

- 项目 `insurance-w1-test-d0a015e3a8` 验收提交 `95ecda3`。默认镜像源与容器在线依赖下载仍不稳定。本轮使用经 SHA-256 核验的 CPython 3.11.18 源码、Python 锁定依赖的 Linux wheel，以及校验了锁文件摘要的 npm 缓存，构建项目专属测试镜像。PC/H5 类型检查和构建均在 Docker 内通过。应用服务全部由 Compose 启动。项目默认基础镜像配置保留。[CPython 3.11.18 发布页](https://www.python.org/downloads/release/python-31118/)
- 部署发现暂存目录为私有权限时，容器的非 root 用户无法读取迁移配置。提交 `95ecda3` 为镜像中的应用和迁移文件指定了运行用户所有权。复验时 PostgreSQL 16.13 和 API 均健康，Alembic 空库迁移及测试 TLS 准备任务退出码均为 0。网关为 Nginx 1.29.8，`nginx -t` 通过。
- 网关只发布 `127.0.0.1:18443`。通过 SSH 转发验证信任测试证书的 HTTPS 请求，`/`、`/pc`、`/h5` 跳转保留访问端口，API 代理正常。Chrome 实测 PC 管理员 MFA、Secure/HttpOnly/SameSite Cookie、建机构、建合作关系、建调查员账号，以及 H5 登录和退出。查库确认两条机构创建、一条合作关系创建和一条账号创建成功审计。
- 在独立数据库 `investigation_test` 内运行 Docker 集成测试，输出 `6 passed, 1 warning in 18.60s`。运行角色无超级用户和 BYPASSRLS 权限，无身份上下文的用户表与机构表查询均返回 0 行。警告为 Starlette TestClient 对 httpx 的弃用提示。
- 测试通过后删除 5 个项目容器、2 个网络、2 个数据卷和项目专属镜像，移除已识别的项目构建中间镜像，并归档临时源码。按项目标签和镜像名复查均无残留，18443 重新空闲。40 个原有容器的 ID、状态、启动时间和重启次数前后完全一致，项目外未新增容器。
