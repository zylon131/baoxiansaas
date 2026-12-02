# W5 集成验收记录

2026-12-01 验证提交 `d64b0eb`。使用 192.168.29.29 的隔离 Docker 项目，网关仅绑定 `127.0.0.1:18443`，所有测试数据均为虚构。

本页保留候选版回归和真实数据试点门禁。后来开放的阿里云两侧体验有单独验证记录，内网验证环境已经撤除。[ECS 体验版本实测](MVP-ECS-VERIFICATION.md)

| 检查项 | 状态 | 证据 |
| --- | --- | --- |
| Docker 整栈与迁移 | PASS | PostgreSQL 16.13、CPython 3.11.18、Nginx 1.29.8。候选版本迁移至 `0006_report_grants`，应用和数据库健康，`nginx -t` 和 HTTPS 路由通过。 |
| 业务与权限回归 | PASS | Docker 内 `python -m pytest -q -x -p no:cacheprovider` 得到 `13 passed, 1 warning in 57.52s`。覆盖报告、附件、主管授权和撤销、原件授权、并发计费和 CSV 一致性。警告为 Starlette TestClient 的 httpx 弃用提示。 |
| 浏览器冒烟 | PASS | Chromium 桌面通过管理员 MFA、建机构、建合作、建调查员、保存标准价格及运营费用范围。模拟移动视口通过 H5 登录、本人费用、任务页及退出。 |
| 隔离解析失败关闭 | PASS | 文件 Compose 配置解析通过。无网络、只读容器经 Unix socket 对格式外内容返回 422；扫描程序缺失时，合法 PNG 返回 503。 |
| 本地逻辑恢复 | PASS | 在 Docker PostgreSQL 中用 `pg_dump -Fc` 恢复到另一个空测试库。10 条费用、17 条版本密文、9 个附件封装密钥信封的行数与排序摘要一致。受限角色无身份上下文读取三类表各 0 行。备份和恢复实测 830 毫秒，仅代表本次样本。 |
| 前端生产依赖审计 | PASS | `npm audit --package-lock-only --omit=dev` 查询 npm 官方审计，返回 0 个已知漏洞。 |
| Python 依赖审计 | PASS | PyPI 接口连接被重置，改用 `pip-audit --vulnerability-service osv`，57 个锁定项已查询，0 个已知漏洞。 |
| Git 跟踪文件及历史泄露扫描 | PASS | `detect-secrets scan` 扫描当前跟踪文件，`scan_diff` 检查验收候选提交在内的 15 个历史提交，均为 0 项命中。 |
| 真实 KMS 和私有 OSS | BLOCKED | 环境尚未提供隔离的 KMS 密钥、OSS 桶与两套短期权限。真实云调用、跨密钥拒绝、轮换和密文对象验收待完成。 |
| 正式 ClamAV 签名扫描 | NOT_TESTED | 真实签名路径和运行权限待配置。接口回归的扫描结果由测试进程控制。 |
| iOS、Android 和云恢复 | NOT_TESTED | 两类真机的上传、断网恢复与本地存储需实测。RDS、OSS 恢复和历史 KMS 密钥证据待对应资源。 |
| 试点准入 | NOT_TESTED | 独立安全复核及合法处理依据、线下授权和客户准入仍需确认。 |

Docker 中的报告附件验证使用 PostgreSQL 实库、真实 PDF 渲染及 AES-GCM，加密对象和云密钥由测试进程提供。浏览器验证使用候选版本的基础栈。真实医疗数据试点应以基线门禁为准。[SAD](../baseline/SAD-MVP-V1.2.md)

本轮验证后移除了共享主机的项目容器、网络、数据卷及专用镜像，临时源码已移入归档。回环端口已释放，40 个原有容器的 ID、运行状态、启动时间和重启次数均保持一致。[清理记录](shared-docker.md)
