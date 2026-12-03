# 保险伤情调查服务平台

平台用于保险公司发起伤情调查，调查公司交付报告，保险公司审核后生成费用记录。

阿里云 MVP 已开放虚构数据体验，保险侧和调查侧各用一个账号，电脑可以跑完整流程。[开始测试](docs/testing/MVP-USER-TEST.md)

阶段状态、实施方案、验证证据及真实数据试点门禁见 [项目文档总览](docs/INDEX.md)。

## 本地启动

需要 Docker Compose、Python 3.11 和 OpenSSL。直接在本机检查前端时另需 Node.js 22.12 或更高版本。开发配置仅用于虚构数据。

```sh
python -m venv .venv
# 激活 .venv 后执行
python -m pip install -r backend/requirements-test.txt
python infra/dev-env.py
openssl req -x509 -newkey rsa:2048 -sha256 -noenc -days 7 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout .local/tls/localhost.key -out .local/tls/localhost.crt
docker compose up --build
```

本地 TLS 证书须由开发浏览器信任。浏览 `https://localhost:8443/pc/` 或 `https://localhost:8443/h5/`。数据库和 API 保持在容器网络内。保留 Compose 数据卷可复用本地数据。

需要验证附件时，在已配置隔离 KMS、私有 OSS 和 ClamAV 正式签名目录的测试环境中运行 `docker compose -f compose.yaml -f compose.files.yaml up --build`。文件配置变量及依赖见 [.env.example](.env.example) 和 [W3 验证](docs/testing/W3-acceptance.md)。

## 账号初始化

用组织认可的受控方式向当前终端注入 `AUTH_BOOTSTRAP_PASSWORD` 和 `AUTH_ENROLLMENT_SEED`。验证器用同一 32 字符 Base32 种子添加 TOTP，种子通过受控方式交接。通过项目根目录执行以下命令，替换虚构的本地账号标识。

```sh
docker compose run --rm -e AUTH_BOOTSTRAP_PASSWORD -e AUTH_ENROLLMENT_SEED -e AUTH_ENCRYPTION_KEY migrate python -m app.identity.bootstrap first-admin demo-admin
```

`AUTH_ENCRYPTION_KEY` 取本地 `.env` 的同一值。PC 的平台运营管理员可创建机构、账号和合作关系。新增特权账号须经受控终端登记验证器。执行同一命令，将 `first-admin` 换为 `enroll-mfa` 并指定目标账号，可登记或更换种子。此操作撤销旧会话并记审计。

## 验证

```sh
npm ci
npm run check
npm test
npm run build
cd backend
python -m compileall -q app migrations
python -m pytest -q
```

`npm test` 运行前端单元测试（Vitest），覆盖地址解析、步骤条、任务排序、费用快捷区间、分页响应头与会话失效事件。后端集成测试需要独立的新 PostgreSQL 数据库。设置 `DATABASE_URL`、`MIGRATION_DATABASE_URL`、`APP_ORIGIN` 和 `AUTH_ENCRYPTION_KEY`，数据库名须以 `_test` 结尾，先用独立迁移角色执行 `python -m alembic upgrade head`。当前测试证据与试点门禁见 [W5 集成验收](docs/testing/W5-acceptance.md)。
