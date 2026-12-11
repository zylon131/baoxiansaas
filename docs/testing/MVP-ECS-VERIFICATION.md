# MVP 体验环境验证记录

这里按版本记录实际执行的测试。当前操作见 [两侧体验指南](MVP-USER-TEST.md)，真实数据试点的待验项见 [W5 集成验收](W5-acceptance.md)。

## 当前版本 · 界面重塑第一批（信任蓝门面）· 2026-12-11 发布

- 版本 `a3fc6349e796`（`main`，已推送）。纯前端改动：`DESIGN.md` V3.0、`style.css` 令牌全换、登录页保障卡加插画、PC 侧栏与 KPI 卡彩色图标底、H5 任务卡状态色带。后端零改动、无迁移、无配置变更。本机 `vue-tsc`、Vitest 19 例、双端构建通过；新门面走查 PC 3 节、H5 2 节，五轮回归 PC 56 节、H5 16 节零失败。
- 发布包 `restyle-facade-a3fc6349e796.tar.gz`（425184 字节，SHA-256 `8ce0efd1ec79aa6e303a3866e703b6a3b06bfe0828590ef1d88898e6d6a68f08`）校验后上传。**只重建 `gateway`**：api/seed/migrate 在覆盖文件里仍钉 `0e6dcbf0f158` 镜像（compose 无配置变化即不重建），`api` 容器保持原样运行（Up 7 days，零重启）；离线构建前 `nginx -t` 通过。
- 发布后核验：gateway `BUILD_SHA` = `a3fc6349e796`、api `BUILD_SHA` 仍为 `0e6dcbf0f158`；网关容器内 PC 与 H5 资源均含新主色 `2563eb`；健康接口、PC、H5 与全部脚本样式资源返回 200；库仍 `0009`；宿主机基线（排除重建的 gateway）前后一致，database/parser 零重启。
- 本机经公网 HTTPS（测试 CA）核验：健康接口 200；PC 3 个资源、H5 2 个资源全部 200，主脚本与主样式都含信任蓝令牌。本轮为纯样式替换，行为由本机走查覆盖，未做写数据的全链路冒烟。
- 回退方式：把 `releases/a3fc6349e796/compose.demo.executive-ui.before.yaml` 恢复为第六份配置，`up -d --no-deps --no-build --pull never --wait gateway`。数据库与配置没有变化，无需数据回退。

### 服务器空间清理 · 2026-12-11（龙哥指示删除无用内容）

- 删除：`releases/archive-bundles-20261211/`（15 个旧发布包，384 MB，内容在 Git 历史均有）、陈旧上传残留、15 个历史版本的发布目录与 docker 构建缓存（2.6 GB）、11 个历史版本的项目镜像标签（保留当前对、上一版回滚对与构建基础镜像）。本机同日也做了归档式整理（见归档 README），仓库零改动。
- 效果：磁盘占用 40% → 31%（约释放 3 GB）；api/gateway 两容器发布后复核健康；ECS 上龙哥原有项目容器与镜像未触碰。

### 追加发布 · 保险侧搜索改为案件编号 / 伤员姓名 / 任务编号 · 2026-12-11 `621b424e1713`

- 保险侧搜索框一个词同时匹配案件编号（模糊）、伤员姓名（本机构候选行应用内解密比对，审计记 `insurer_search`，解密失败整页 503）与任务编号；主管与平台保持任务编号查询。本机 pytest 28 passed（新增搜索用例），走查 3 节全过。
- 后端有改动，首次用新版发布脚本重建 api 与 gateway 双镜像（容器内编译与导入自检通过），数据库未动、迁移仍 `0009`，宿主机基线一致。公网实测：搜 `123111` 得 1 行、搜 `2026121101` 得 1 行、搜 `张三` 得 2 行。

### 追加发布 · 调查要求快捷模板 · 2026-12-11 `aef78371bcd9`

- 发单表单"具体调查要求"上方新增五个一键模板（病历全套 / 影像资料 / 住院核实 / 费用清单 / 出院材料），点击即填、已有内容分号接续。本机走查 3 节全过。仍只重建 gateway（api 零重启），发布后复核覆盖文件钉签与两容器运行状态。

### 追加发布 · 发单 SLA 快捷键选中态 · 2026-12-11 `a6de8af3a700`

- 龙哥实测发现快捷键看不出选中：根因有二（快捷键未绑选中状态 + 激活样式被 `:hover` 覆盖），一并修复。本机走查 3 节全过（默认 48 亮、点击跟随、悬停下仍实心蓝白字、手动改日期取消高亮）。
- 仍只重建 gateway（api 零重启），发布后核验 BUILD_SHA 与静态资源。发布脚本误把覆盖文件的 api 镜像钉到不存在的 gateway 版本，当即在服务器改回 `0e6dcbf0f158` 并 `compose config` 校验通过，脚本规则同步修正。

## 补充记录 · 演示账号简化（取消验证器、统一密码）· 2026-12-11

- 龙哥指示后执行，仅改演示库，不改应用镜像、不改仓库迁移：重置 6 行凭据口令（统一新值，只记在私有目录 `验收账号.env`）、清空验证器种子、66 个旧会话过期；放宽 `auth.login_info`（不再按角色强制验证器）与 `auth.session_actor`（不再要求特权角色会话必须已验证）两个函数。改动前整库备份及凭据表、两函数旧定义存档在服务器 `releases/auth-simplify-20261211/`，恢复即回滚。
- 实测（公网 HTTPS）：四个启用账号密码直登 200、会话与角色正确、可读各自业务接口（审计 100 行、平台任务 1 行、保险任务 1 行、调查在途 1 行）并正常登出；两个停用账号保持 401。上线版安全基线不变，仍对特权角色强制验证器。

## 历史验证 · 审计修复第五轮（伤员列表全名、页面水印）· 2026-12-03 发布，2026-12-04 冒烟

- 版本 `0e6dcbf0f158`（`main`；`0e6dcbf` 一个提交；已推送）。本机独立 PostgreSQL `pytest` 27 passed（原 26 + 新增 1），前端 `npm test` 19 passed（原 16 + 新增 3），类型检查与构建通过；模拟接口走查（与网关相同的内容安全策略）：本轮 PC 4 节、H5 3 节，回归前四轮 PC 52 节、H5 13 节，全部通过，无脚本错误。背景与改动见 [修复实施方案第 11 节](../proposals/AUDIT-FIX-PLAN.md)。
- 发布前只读预检：ECS 运行 `7603705f736b`，库版本 `0009_company_rates`，可用内存 604 MiB、磁盘余 23 GB；库里 1 条案件（`123111`）。
- 发布包 `fullnames-watermark-0e6dcbf0f158.tar.gz`（635590 字节，SHA-256 `308ec83b87cb3148b40d32403c8789fb536bc0a8907636af6493cc4054c17ee8`）校验后上传。离线增量构建 `api` 与 `gateway`，镜像内 `compileall` 与导入检查、`nginx -t` 通过；原第六份覆盖文件归档为 `releases/0e6dcbf0f158/compose.demo.executive-ui.before.yaml` 后原地改写，只重建这两个容器（2026-12-03 17:54）。无数据库迁移，`compose.demo.yaml` 与 `.env` 未动。
- 发布后两个容器 `BUILD_SHA` 均为 `0e6dcbf0f158`、健康、零重启；ECS 侧健康接口、PC、H5 与 11 个脚本和样式资源返回 200；库仍为 `0009`；`host-before.tsv` 与 `releases/0e6dcbf0f158/host-after.tsv` 逐行一致，同机其他容器未受影响。2026-12-04 复核时两个容器已连续运行约 17 小时，接口日志零错误，可用内存 591 MiB。
- 本机经公网 HTTPS（测试 CA 校验证书链与主机名）冒烟（2026-12-04，保险、主管、管理员、审计各登录一次）：发布包的 PC 与 H5 主脚本都含水印代码；案件伤员列表返回伤员全名、不再有脱敏字段，读取留痕；保险侧任务列表每行带全名，主管与平台的列表不带；全链路（发单、主管派单前只读调查要求、自领、上传、驳回、读原因、沿用附件重提、预览、认可、计费 120 / 70 / 50 元）走通。
- 测试数据清理：冒烟留下的 1 条 `SYNTH-AUDIT-*` 虚构案件连同伤员、任务、流转记录、报告版本、附件、审核、费用在事务内删除，清理前备份为 `releases/0e6dcbf0f158/db-before-cleanup.sql`；附件目录移入对象卷内归档目录，机构目录保持原位。清理后库里只剩 `123111`（1 个任务，调查中），审计事件 195 条未动。
- 回退方式：把 `releases/0e6dcbf0f158/compose.demo.executive-ui.before.yaml` 恢复为第六份配置，`up -d --no-deps --no-build --pull never --wait api gateway`。数据库与配置没有变化，不需要回退。

## 历史验证 · 审计修复第四轮（四项业务口径落地）· 2026-12-03

- 版本 `7603705f736b`（`main`；`7603705` 一个提交；发布当晚未推送，2026-12-04 已推送）。本机独立 PostgreSQL `pytest` 26 passed（原 24 + 新增 2），前端 `npm test` 16 passed（原 13 + 新增 3），类型检查与构建通过；模拟接口走查（与网关相同的内容安全策略）：本轮 PC 10 节、H5 4 节，回归前三轮 PC 42 节、H5 9 节，全部通过，无脚本错误。背景与改动见 [修复实施方案第 10 节](../proposals/AUDIT-FIX-PLAN.md)。
- 发布前只读预检：ECS 运行 `c437251fbbd5`，库版本 `0009_company_rates`，可用内存 603 MiB、磁盘余 23 GB；库里 1 条案件（`123111`），6 个演示账号启停与角色未变。
- 发布包 `business-rules-7603705f736b.tar.gz`（634145 字节，SHA-256 `6c60b5a62a19d3394d8141eff92865067c2d2cf86871d830566a92b1658d8cec`）校验后上传。离线增量构建 `api` 与 `gateway`，镜像内 `compileall` 与导入检查、`nginx -t` 通过；原第六份覆盖文件归档为 `releases/7603705f736b/compose.demo.executive-ui.before.yaml` 后原地改写，只重建这两个容器。无数据库迁移，`compose.demo.yaml` 与 `.env` 未动。
- 发布后两个容器 `BUILD_SHA` 均为 `7603705f736b`、健康、零重启；ECS 侧健康接口、PC、H5 与 11 个脚本和样式资源返回 200；库仍为 `0009`；`host-before.tsv` 与 `releases/7603705f736b/host-after.tsv` 逐行一致，同机其他容器未受影响；发布后可用内存 594 MiB，接口日志零错误。
- 本机经公网 HTTPS（测试 CA 校验证书链与主机名）冒烟，保险、主管、管理员、审计各登录一次：保险侧任务列表每行带伤员全名，主管与平台的列表不带；审计里列表类读取 2 条，对象显示“任务列表（N 条）”，动作名“查看任务列表（含伤员姓名）”；全链路里主管派单前只读到调查要求，自领后按调查员口径读到调查要求、科室、联系方式（仍读不到备注），本人任务列表与保险侧列表都带伤员全名；上传、驳回、读原因、沿用附件重提、水印预览、认可与计费（120 / 70 / 50 元）走通；主管读调查要求与本人任务列表读取都记了带来源的审计。
- 测试数据清理：冒烟留下的 1 条 `SYNTH-AUDIT-*` 虚构案件连同伤员、任务、流转记录、报告版本、附件、审核、费用在事务内删除，清理前备份为 `releases/7603705f736b/db-before-cleanup.sql`；附件目录按 `reports/保险公司机构/附件` 的实际路径移入对象卷内 `archive-2026-12-03-smoke-cleanup/`，机构目录保持原位。清理后库里只剩 `123111`（1 个任务，调查中），审计事件 175 条未动。
- 回退方式：把 `releases/7603705f736b/compose.demo.executive-ui.before.yaml` 恢复为第六份配置，`up -d --no-deps --no-build --pull never --wait api gateway`。数据库与配置没有变化，不需要回退。

## 历史验证 · 审计修复第三轮（价格维护权、审计演示账号）· 2026-12-03

- 版本 `c437251fbbd5`（`main`；`c437251` 一个提交）。本机独立 PostgreSQL `pytest` 24 passed（原 22 + 新增 2），迁移 `0009` 做过降级再升级的往返验证；前端 `npm test` 13 passed，类型检查与构建通过；模拟接口走查（与网关相同的内容安全策略）：本轮 PC 6 节、第二轮回归 PC 19 节与 H5 3 节、第一轮回归 PC 17 节与 H5 6 节，全部通过，无脚本错误。背景与改动见 [修复实施方案第 9 节](../proposals/AUDIT-FIX-PLAN.md)。
- 发布前只读预检：ECS 运行 `1d0cf976e1d0`，库版本 `0008_current_reward`，可用内存 596 MiB、磁盘余 23 GB；`.env` 键名列表与仓库本机镜像一致，`compose.demo.yaml` 与仓库上一版一致；演示账号 5 个，没有审计账号。
- 发布包 `audit-fixes-c437251fbbd5.tar.gz`（632980 字节，SHA-256 `97cfb5df4df716242e84a7c3744e6fcca5a013987d0023321f4dfa7f0c0b1f06`）校验后上传。第一次执行在一个前置校验上中止，远端没有任何改动；修正后重跑。步骤：`pg_dump` 备份到 `releases/c437251fbbd5/db-before.sql`（3724 行、28 张表）→ 离线增量构建 `api` 与 `gateway`，镜像内 `compileall` 与导入检查、`nginx -t` 通过 → `.env` 追加 `DEMO_AUDITOR_LOGIN / PASSWORD / TOTP` 三个键（凭据片段留在 `releases/c437251fbbd5/demo-auditor.env`，仅宿主机可读）→ `compose.demo.yaml` 换成仓库版本（旧文件归档为 `releases/c437251fbbd5/compose.demo.yaml.before`）→ 原第六份覆盖文件归档为 `releases/c437251fbbd5/compose.demo.executive-ui.before.yaml` 后原地改写，`gateway`、`api`、`seed`、`migrate` 都指向新镜像 → 一次性 `migrate` 容器把库从 `0008` 升到 `0009_company_rates`（`work.investigator_rates` 的行级策略放开到本机构主管）→ 只重建 `api` 与 `gateway`。
- 发布后两个容器 `BUILD_SHA` 均为 `c437251fbbd5`、健康、零重启；ECS 侧健康接口、PC、H5 与 11 个脚本和样式资源返回 200；策略核对通过；`host-before.tsv` 与 `releases/c437251fbbd5/host-after.tsv` 逐行一致，同机其他容器未受影响；发布后可用内存 605 MiB，接口日志零错误。
- 演示账号：用一次性 `seed` 容器执行 `demo.two_sided` 补建 `demo-auditor`（平台机构、`security_auditor`、已登记验证器、启用）；其余账号角色与启停未变。
- 本机经公网 HTTPS（测试 CA 校验证书链与主机名）冒烟，审计、主管、管理员各登录一次：审计账号读到 138 条记录，按结果、动作、操作者三种筛选结果正确，导出 CSV 138 行（带 BOM、十列），导出本身记了一条带来源的审计；主管只看到本公司 6 条报酬，把本人的出院调查报酬从 2100 改到 2200 再改回，保险公司读价格接口 403、主管改机构价格 403，管理员仍看到全部 6 条机构价格；全链路走通发单、自领、上传、驳回、读原因、沿用附件重提、水印预览、认可与计费（120 / 70 / 50 元）；审计里主管的两笔调价带来源，新建事件按任务编号显示。冒烟前两次各在一处断言上中断，原因是断言比实际数据窄，不是产品问题。
- 测试数据清理：冒烟脚本留下的四种前缀案件共 9 条（`SYNTH-AUDIT-*` 5、`SYNTH-ECS-*` 1、`SYNTH-QA-*` 2、`TWO-SIDES-*` 1）在事务内连同 9 个伤员、9 个任务、55 条流转记录、12 个报告版本、8 个附件、12 条审核、8 条费用、1 条特殊调整一并删除；对应加密附件目录移入对象卷内 `archive-2026-12-03-smoke-cleanup/`。清理前备份为 `releases/c437251fbbd5/db-before-cleanup.sql`。库里只剩手工录入的 `123111`（1 个任务，调查中）；审计事件 155 条未动。清理中脚本曾把保险公司机构目录误当残留移入归档，已立即恢复，只保留 8 个附件目录在归档里。
- 回退方式：把 `releases/c437251fbbd5/compose.demo.executive-ui.before.yaml` 恢复为第六份配置、`releases/c437251fbbd5/compose.demo.yaml.before` 恢复为 `compose.demo.yaml`，以前六份配置 `up -d --no-deps --no-build --pull never --wait api gateway`；库保持 `0009`，`.env` 里多出的三个键无害。

## 历史验证 · 审计修复第二轮（首次带数据库迁移）· 2026-12-03

- 版本 `1d0cf976e1d0`（`main`，由 `audit-fixes-20261203` 快进合并；`af8b840` 后端、`1d0cf97` 前端；当时未推送）。本机便携 PostgreSQL 独立测试库 `pytest` 22 passed，迁移 `0007`、`0008` 做过降级再升级的往返验证；前端 `npm test` 13 passed，PC/H5 类型检查、构建通过。模拟接口加上与网关相同的内容安全策略后走查：第二轮 PC 19 节、H5 3 节，第一轮回归 PC 17 节、H5 6 节，全部通过，无脚本错误、无安全策略违规；截图与日志在本机 `.local/fix-20261203/`。逐项状态见 [交付审计报告](../audit/2026-12-03-交付审计.md)“处理结果”，方案与遗留事项见 [修复实施方案第 8 节](../proposals/AUDIT-FIX-PLAN.md)。
- 发布前只读预检：ECS 运行 `f9a492a9d4ce`，库版本 `0006_report_grants`，可用内存 608 MiB、磁盘余 23 GB；`migrate`、`seed`、`parser` 仍用基础镜像；网关配置打在镜像内（容器监听 8443），只挂载证书与演示样本目录。
- 备份：迁移前用 `pg_dump` 把测试库导出到 `releases/1d0cf976e1d0/db-before.sql`（3546 行、28 张表，仅宿主机可读，未下载）。
- 发布包 `audit-fixes-1d0cf976e1d0.tar.gz`（630830 字节，SHA-256 `1637af55f50013e3b49df7a58cde84668f583dc8935cc1e4c4f41a2f9db76303`）校验后上传。`api` 镜像在原有两层之上补入 `backend/migrations`；镜像内 `compileall` 与导入检查、`nginx -t` 通过。原第六份覆盖文件归档为 `releases/1d0cf976e1d0/compose.demo.executive-ui.before.yaml` 后原地改写，新文件把 `gateway`、`api`、`seed`、`migrate` 都指向新镜像。
- 迁移：一次性 `migrate` 容器执行 `alembic upgrade head`，库版本 `0006_report_grants` → `0008_current_reward`（经 `0007_audit_source`）；新增 `identity.audit_events.source_ip`、`user_agent` 两列和函数 `identity.audit_overview`、`identity.audit_facets`、`auth.clear_attempts`、`billing.current_reward`。随后只重建 `api` 与 `gateway`，`database`、`parser`、数据卷与既有账号未动。
- 发布后两个容器 `BUILD_SHA` 均为 `1d0cf976e1d0` 且健康；ECS 侧健康接口、PC、H5 与 11 个脚本和样式资源（含按需分包 `FeeWorkspace-*`、`PriceWorkspace-*`、`date-picker-*`）返回 200；库版本为 `0008_current_reward`；`host-before.tsv` 与 `releases/1d0cf976e1d0/host-after.tsv` 逐行一致，`wenxue` 与 `shiguang-archived-20261127` 未受影响；发布后可用内存 606 MiB。
- 本机经公网 HTTPS（测试 CA 校验证书链与主机名）只读冒烟：PC/H5 首页引用的产物与本地构建一致，5 个按需分包返回 200；匿名访问统计接口返回 401；保险公司账号统计 total 7、in_progress 1、completed 6，各 `view` 的 `X-Total-Count` 与统计一致，机构与合作关系接口可读，连续 3 次登录成功；`demo-admin` 访问审计分面与导出均返回 403。测试环境没有安全审计角色的演示账号，审计总览与导出未能在 ECS 复核（本机 pytest 与走查已覆盖）。
- 全链路冒烟：保险公司建案发单 → 主管自领 → 管理员读取当前报酬 2100 并调整为 2600（保险公司读取 403，无执行人任务 409）→ 上传两页样本 → 提交 → 驳回并填写原因 → 调查侧读到原因 → 继续调查后草稿带入上一版说明 → 沿用附件提交第 2 版 → 水印预览 → 认可完成 → 平台财务口径 120 / 70 / 50 元。第一次运行在派单后中断：管理员的验证器口令与只读冒烟落在同一个 30 秒窗口内，被一次性口令保护拒绝；等待后重跑通过。本轮在测试环境留下两条 `SYNTH-AUDIT-*` 虚构案件，其中一条停留在“调查中”。
- 回退方式：把 `releases/1d0cf976e1d0/compose.demo.executive-ui.before.yaml` 恢复为 `compose.demo.executive-ui.yaml`，以前六份配置 `up -d --no-deps --no-build --pull never --wait api gateway`。数据库保持 `0008`——迁移只新增可空列与函数，旧代码不读取它们，不需要回退库。

## 历史验证 · 审计修复第一轮 · 2026-12-03

- 版本 `f9a492a9d4ce`（分支 `audit-fixes-20261203`，当时未合并 `main`、未推送，第二轮已合并；`60ab5f6` 后端、`f9a492a` 前端）。本机便携 PostgreSQL 独立测试库 `pytest` 17 passed，PC/H5 类型检查、构建及 Python 编译通过；按模拟接口走查 PC 15 节、H5 6 节全部通过（1440×900、1366×768、390×844），截图与日志在本机 `.local/fix-20261203/`。逐项修复状态见 [交付审计报告](../audit/2026-12-03-交付审计.md)“处理结果”。
- 发布前只读预检：ECS 实际运行 `24054ba79371`，可用内存 587 MiB、磁盘余 23 GB；上一节漏记了这次发布，下方已补记。
- 发布包 `audit-fixes-f9a492a9d4ce.tar.gz`（606901 字节，SHA-256 `0eaafc724d03d56c5b3c8a0d99b3c501805971fbee068cbbb3da617018895f48`）校验后上传至 ECS `/opt/insurance-mvp-acceptance`。按既有做法离线增量构建 `api` 与 `gateway`（`nginx -t` 通过），原第六份覆盖文件归档为 `releases/f9a492a9d4ce/compose.demo.executive-ui.before.yaml` 后原地改写，仅重建这两个容器；无数据库迁移，`database`、`parser`、数据卷与既有账号未动。
- 发布后两个容器 `BUILD_SHA` 均为 `f9a492a9d4ce` 且健康；ECS 侧健康接口、PC、H5 及静态资源 `index-D1WynJLk.js` / `index-CHCGLPqS.css` / `index-L7VBlea1.js` / `index-DJGPqUT3.css` 返回 200；`host-before.tsv` 与 `releases/f9a492a9d4ce/host-after.tsv` 逐行一致，`wenxue` 与 `shiguang-archived-20261127` 未受影响；发布后可用内存 614 MiB。
- 本机经公网 HTTPS（测试 CA 校验证书链与主机名）只读冒烟：匿名访问统计接口返回 401；保险公司账号统计 total 5、in_progress 1、completed 4，`view=focus / done / active` 的 `X-Total-Count` 与统计一致，任务与案件列表带总数响应头；调查主管账号的调查员名录带 `rated_types`；`demo-admin` 的在途与超期口径与列表一致，且任务列表不含医院字段。`demo-admin` 没有安全审计角色，审计列表接口未能在 ECS 复核（本机 pytest 已覆盖）。
- 全链路冒烟走通：保险公司建案发单 → 主管按已配报酬自领 → 上传两页样本 → 提交 → 保险侧驳回并填写原因 → 调查侧读到原因 → 继续调查后草稿带入上一版说明 → 沿用附件提交第 2 版 → 水印预览 → 认可完成 → 平台财务口径 120 / 70 / 50 元。本轮在测试环境留下两条 `SYNTH-AUDIT-*` 虚构案件（第一次运行在财务账号停用处中断后改用 `demo-admin` 重跑）。
- 回退方式：把 `releases/f9a492a9d4ce/compose.demo.executive-ui.before.yaml` 恢复为 `compose.demo.executive-ui.yaml`，以前六份配置 `up -d --no-deps --no-build --pull never --wait api gateway`。

## 历史验证 · 演示图标与提交提示（补记）· 2026-12-02

- 版本 `24054ba79371`。2026-12-03 发布前预检时从 ECS 观察到：`releases/24054ba79371/` 与同名发布包的修改时间为 12-02 18:11–18:12，`api`、`gateway` 以该镜像运行 19 小时且健康，`host-after.tsv` 存在。当时的本地检查未留记录，此处只记观察到的事实。

## 历史验证 · 平台权限收口与机构改名复测 · 2026-12-02

- 版本 `89b41cfddff8`。PC/H5 类型检查、构建及 Python 编译通过。发布包 `executive-ui-89b41cfddff8.tar.gz`（SHA-256 `142efff89d3d3f75b7a2c39be1803c6cec39c14a4295e2a059ee9635b6e547a4`）经校验后更新至 ECS `insurance-mvp-ecs-test`。
- 执行 `demo.two_sided` 后查库核实：`demo-admin` 已启用且角色为 `{finance, platform_admin}`，`demo-insurer`（`{insurer_staff}`）与 `demo-supervisor`（`{investigator, supervisor}`）保持启用，`demo-finance` 与 `demo-investigator` 保持暂停。
- ECS `nginx -t`、HTTPS `/api/health` 返回 200，`host-before.tsv` 与 `releases/89b41cfddff8/host-after.tsv` 逐行一致，原有容器未受任何影响。

## 历史验证 · 甲方演示级 UI/UX 升级复测 · 2026-12-02

- 版本 `60de5387a551`。本地 PC、H5 的 `npm run check`（`vue-tsc --noEmit`）与 `npm run build` 零报错通过，后端 `python -m compileall` 通过；本地预演环境完成 6 个核心视图（PC `1440×900` 登录、任务中心、任务抽屉、左右分栏水印审核台、费用看板及 H5 `390×844` 外勤任务）浏览器视觉验收，零控制台报错、零文档及表格横向溢出。
- 发布包 `executive-ui-60de5387a551.tar.gz`（SHA-256 `d3de3bb80f33df921cf9877fc09b350ccbcee835cc76951a3cea5db280d02ef4`）上传至指定 ECS `/opt/insurance-mvp-acceptance`，以第六层覆盖文件 `compose.demo.executive-ui.yaml` 仅重建 `api` 与 `gateway` 容器至 `60de5387a551`，保留原 `database`、`parser` 数据卷与既有两侧测试账号。
- ECS `nginx -t` 通过，容器稳态总内存约 176 MiB（可用内存 595 MiB，Swap 0 MiB）。ECS 侧与本机测试出口使用测试 CA 复查 HTTPS：`https://8.130.50.140:8843/api/health`、`/pc/`、`/h5/`、新版哈希静态资源（`index-BouE4YkT.js` / `index-lK54sgfq.css` / `index-BiczFQid.js` / `index-L_qcg2y6.css`）及 `/demo/sample.pdf` 均返回 200。
- `host-before.tsv` 与 `releases/60de5387a551/host-after.tsv` `diff` 完全一致，阿里云原有两个容器（`wenxue` 与 `shiguang-archived-20261127`）的 ID、状态、启动时间和重启次数未受任何影响。完整独立 PostgreSQL `pytest` 回归记为待在具备独立 `_test` 库环境时复跑。

## 历史验证 · 两侧体验复测 · 2026-12-02

- 版本 `4d7e9c77e0da`。PC、H5 类型检查和构建通过。后端 Python 编译及 Docker 镜像导入通过。阿里云受限公网 HTTPS 的 PC、H5、静态资源、样本 PDF 和健康接口返回 200。
- Chromium 用两套会话完成虚构任务 `T-3c9ac2e95a714c2bb9f1fcd004446438`。保险侧建案发单、预览两页、审核，调查侧通过验证器登录后自领、在同一电脑任务详情上传和提交。用同一调查侧会话在移动视口打开 H5 也能找到该任务。手机真机体验待执行。
- 调查侧在派给自己前只能读任务摘要，伤员与调查要求字段未返回，报告草稿返回 404，且任务未列入 H5 本人任务。派单后资料和本人任务可见。保险侧请求 H5 本人任务接口返回 403。管理员、原调查员和平台财务原密码的登录尝试均被拒绝。
- 已完成任务的保险侧委托费为 120 元，调查侧服务费与调查员报酬分别为 70 元和 21 元。两侧各自的 CSV 明细与页面一致。阿里云原有两个容器的 ID、状态、启动时间和重启次数核对一致。
- 文档整理时从已授权的测试出口复查。测试 CA 校验通过，健康接口、PC、H5、两个入口引用的 JS/CSS 及样本 PDF 返回 200。此轮执行入口检查，业务闭环沿用上方的浏览器实测。[部署、回退与收尾](../proposals/MVP-USER-TEST-PLAN.md)

## 历史验证

下列历史记录对应较早的版本和账号配置。现行账号以两侧测试指南为准。

### 公司内网开发验证 · `31e18ec`

- 2026-12-02，`31e18ec`，PostgreSQL 15.17，数据库迁移 `0006_report_grants`。PC、H5、样本 PDF 和健康接口均通过带测试证书的 HTTPS 请求。
- 独立数据库 `investigation_mvp_regression_test` 的 Docker 回归为 `13 passed, 1 warning in 37.83s`。警告来自测试客户端对 httpx 的弃用提示。
- Chromium 从 PC 发布、主管派单、移动视口上传、预览两页、认可到平台财务导出通过。列出的任务状态随审核结果刷新。核对委托费 120 元、服务费 70 元、差额 50 元。本轮的演练任务使用「跟进」类型。
- 输入另一份虚构 PDF 时收到明确拒绝，配套文件可上传并提交。两份已完成演练的原件及预览文件在卷上为密文，调查员报酬为 21 元。解析容器只读且无网络。本次附件采用样本内容校验，正式扫描服务接入另行验证。
- 公司内网测试部署已清理。上述记录保留为开发验证，ECS 入口实测单独记录。[内网清理证据](shared-docker.md)

### 阿里云 ECS 初次部署与放行 · `31e18ec`

- 实例 `i-0jlexqnwipw5e4vl4lhi`，独立目录 `/opt/insurance-mvp-acceptance`，Compose 项目 `insurance-mvp-ecs-test`。应用镜像为 `31e18ec`，数据库、密钥、账号和数据卷在 ECS 上独立初始化。网关绑定 ECS 侧网卡的 `8843`，保护现有监听端口。
- ECS 上使用测试证书访问健康接口成功。通过实际 HTTPS 网关完成虚构案件发布、主管派单、调查员上传两页 PDF、预览、认可及 CSV 导出。平台金额与预期一致。部署前两个 ECS 容器的 ID、状态、启动时间和重启次数完全一致。稳态测得测试项目四个运行容器合计约 187 MiB。
- 放行前，公网访问 `8.130.50.140:8843` 多次超时。同时间在 ECS 网卡检查该端口，未见来自外部探测的 TCP 建连包。主机的 UFW 显示未启用。对目标实例的安全组查询确认原有五条入站规则均未覆盖该端口。
- 经龙哥授权，核对安全组实例和网卡归属，使用 ECS 上观察到的测试来源，新增一条 `TCP 8843`、单一测试 IPv4 `/32` 的入站规则。API 回读确认原有五条规则逐条一致。公网 HTTPS 健康、PC、H5 和样本文件均返回 200。临时规则记录在本机私有交接目录，测试完成时与环境一并清理。
- 放行后，从实际公网地址用 Chromium 复测电脑端与移动视口。通过创建案件、发布、派单、上传两页样本、预览、认可及导出。任务 `T-6074cb1d5f30542a9970f1ef5f439a4ee` 的委托费、服务费和服务差额分别为 120、70、50 元。产品体验可在同一测试出口开始。

### ECS 演示界面复测 · `4e28b6d7c3a7`

- 前端版本 `4e28b6d7c3a7`。PC、H5 的 `npm run check` 和 `npm run build` 通过。以 `compose.demo.ui.yaml` 覆盖指定 ECS 测试项目的 `gateway` 镜像。构建包 SHA-256、Compose 配置和 `nginx -t` 核验通过。与部署前比对，ECS 原有两个容器的 ID、运行状态、启动时间和重启次数一致。
- 从受限公网入口使用测试 CA 校验 HTTPS，PC、H5 及其 JS/CSS、登录主图、健康接口和样本 PDF 均返回 200。Chromium 复测 1278×893 电脑视口和 iPhone 13 移动模拟视口，截图核对登录页和工作台，登录页、移动端任务列表均无整页横向溢出。
- 管理员和主管通过实际验证码校验。验证码出现后自动聚焦，绑定引导可见。保险人员和调查员也完成登录。用虚构任务 `T-c6051584f27c447886463bf39f358a67` 验证发布、派单、样本上传、两页预览、审核与费用 CSV。配套附件可用，另一份临时虚构文件被拒绝。CSV 金额分别为 120、70、50 元。
- 证据截图保存在本机私有测试交接目录。手机真机体验待执行。该次发布使用 `compose.demo.ui.yaml` 作为网关覆盖层，回退方式为归档此覆盖层，以原三份配置仅重建测试 `gateway`，再验收 HTTPS 与静态入口。
