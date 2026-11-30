# 共享主机 Docker 测试与清理

版本 v1.0，2026-11-30 按龙哥指令执行。所有部署使用 Docker Compose。本次共享主机环境只跑虚构数据的 W1 测试，验收通过后撤除测试部署。

1. **部署前**。只读确认 SSH 账号可访问本机 Docker、Compose 版本、空闲回环端口和 CPU、内存、磁盘余量。记录现有容器 ID、运行状态和重启次数。以 `insurance-w1-test-<本次编号>` 为项目名，确认无同名容器、网络、卷和镜像后再上传经 Git 管理的源码。使用权限受限的独立临时目录。项目名通过 `docker compose -p` 显式传递。[Docker Compose 项目名](https://docs.docker.com/compose/how-tos/project-name/)
2. **部署与验证**。用 `GATEWAY_PORT` 选择空闲端口，网关仅绑定 `127.0.0.1`，PC/H5 通过 SSH 转发验证，`APP_ORIGIN` 对应浏览器访问地址。保持数据库和 API 在本项目网络。用独立测试凭据和 TLS 材料，迁移空库并验证 Nginx 路由、HTTPS、MFA、机构管理、权限隔离及 H5 入口。记录环境、提交、运行状态和验收结果。
3. **通过后清理**。核对项目标签与预检清单，只删除本次项目的容器、网络、测试卷及专属构建镜像。共享镜像、共享缓存和现有项目资源排除在清理范围之外。临时源码按全局归档规则移出运行目录。通过同一项目标签检查残留，再比对原有容器 ID、运行状态和重启次数。[Docker Compose 清理](https://docs.docker.com/reference/cli/docker/compose/down/)

当前状态为 **BLOCKED**。SSH 端口可达，默认登录被拒，待提供已授权的 SSH 用户名和连接方式。远端部署和清理尚未执行。
