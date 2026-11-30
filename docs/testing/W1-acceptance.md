# W1 验收记录

验证日期 2026-11-30，实施提交 `05c1cae`。全部为虚构数据。环境为 Windows、Python 3.11.9、PostgreSQL 16.16、Node.js 22.23.5、Vite 8.4.0、Chrome 158.0.8127.88。

| 检查及预期 | 状态 | 实际证据 |
| --- | --- | --- |
| 空库 Alembic 迁移及受限运行账号 | PASS | 新数据库迁移后为 `0001_identity (head)`。业务表 5 张启用 RLS，所有者均为 `investigation_migrate`。运行账号为 `investigation_runtime`，超级用户、绕过 RLS、创建角色及继承迁移角色四项均为 false。 |
| 后端语法、导入、依赖和数据库初始化脚本 | PASS | `python -m compileall -q app migrations tests`、导入入口、`python -m pip check`、Git Bash `-n` 均退出码 0。 |
| 跨机构数据库与 API 权限 | PASS | 两险两调，3 条有效、1 条停用合作。两保险机构分别只取得 2 条、1 条有效关系。跨机构详情及跨机构账号变更返回 404，伪造所属机构的建号请求返回 403。直接用受限角色跨机构更新影响 0 行，跨机构插入及修改账号归属返回 SQLSTATE 42501。查库确认目标账号仍启用，机构未变。 |
| 连接复用和审计回滚 | PASS | 单连接池通过同一 PostgreSQL 后端 PID 验证提交和回滚后的无上下文查询均返回 0 行。直接删除审计及读取凭据表均返回 SQLSTATE 42501。暂停测试库审计写入权限后，建号返回 503，账号表相应行数为 0，测试恢复了写入权限。 |
| MFA、CSRF、登录限流、角色变更和停用 | PASS | 特权账号在完成 MFA 前无会话，验证码重放被拒，错误来源或缺失 CSRF 头返回 403。连续 8 次无效登录返回 401，第 9 次返回 429。角色调整使旧会话失效，重新登录获得新角色。停用后的新请求返回 401，查库确认停用账号遗留会话数为 0。自行调整角色被拒并记审计。 |
| PC/H5 类型检查及构建 | PASS | `npm run check`、`npm run build` 两工作区均退出码 0。 |
| 本机 HTTPS 浏览器链路 | PASS | 同源 Uvicorn HTTPS 加载 PC/H5 构建产物和真实 API。Chrome 验证首个管理员 MFA、Secure/HttpOnly/SameSite=Lax Cookie、创建两类机构及合作关系、创建调查员。调查员在 390 × 844 移动视口登录与退出，退出后会话 Cookie 清除，全程无页面脚本异常。 |
| Docker Compose 和 Nginx 整栈启动 | PASS | 提交 `95ecda3` 使用离线依赖构建测试镜像，Compose 启动 PostgreSQL 16.13、API 和 Nginx 1.29.8。空库迁移、HTTPS、PC/H5 浏览器链路通过，容器内集成测试 6 项通过。测试资源已撤除，原有 40 个容器的状态和重启记录一致。[共享主机实测与清理](shared-docker.md) |

后端在独立 `investigation_test` 数据库执行 `python -m pytest -q -x`，输出 `6 passed, 1 warning in 11.04s`。警告来自 Starlette TestClient 使用 httpx 的弃用提示。浏览器单独使用空数据库并走受控初始化命令。W3 真机、KMS 和 OSS 验证按 SAD 对应工作包执行。
