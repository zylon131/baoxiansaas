# 项目文档总览

**2026-12-11 · MVP 当前以演示为先（应用版本仍为审计修复第五轮）。** 当前应用版本 `0e6dcbf0f158`（`main`，已推送 GitHub）。指定阿里云 ECS 从已授权的测试网络访问，平台侧 `demo-admin`（兼任运营管理员与财务）、`demo-auditor`（安全审计）、保险侧 `demo-insurer` 与调查侧 `demo-supervisor` 各使用一个账号。2026-12-03 完成[交付审计](audit/2026-12-03-交付审计.md)并分五轮修复发布：演示前必修 10 项中 9 项已修、1 项部分修复；审计总览、任务链接、报酬当前值等遗留项已清零；按龙哥拍板，调查公司主管可维护本公司调查员报酬，新增安全审计演示账号，冒烟测试数据已清理；四项业务口径已落地——任务列表与案件抽屉显示伤员全名（不脱敏）、主管派单前可读委托调查要求、页面每分钟自动检查并提醒、报酬结算状态演示阶段不做；登录后电脑与手机页面带账号水印。2026-12-04 写出[二期实施方案（上线准备）](proposals/PHASE2-PLAN.md)，共 10 项，未动代码；2026-12-11 龙哥定当前演示优先，账号体系、域名、云资源、短信四项暂缓。同日的[只读体检](dev-logs/2026-12.md)发现：入口测试证书 **2026-12-16 到期**、演示数据只有 1 条案件、页面不压缩不缓存、1280×720 下两处列表横向溢出且审核台右栏未撑满；处理方案待龙哥批。龙哥的整体体验及手机真机验证待完成。[测试指南](testing/MVP-USER-TEST.md) · [实测证据](testing/MVP-ECS-VERIFICATION.md)

## 当前状态

| 事项 | 进度 | 文档 |
| --- | --- | --- |
| 电脑验收一整单 | 保险侧建案、发单和审核。调查侧自领、上传与提交。两侧核对费用和导出。 | [测试入口、账号及步骤](testing/MVP-USER-TEST.md) |
| 手机调查流程 | 阿里云 H5 已可访问，已验证移动视口。iOS 与 Android 真机的上传、断网重试和存储检查待做。 | [体验环境验证](testing/MVP-ECS-VERIFICATION.md) · [W5 真机门禁](testing/W5-acceptance.md) |
| 测试部署及回退 | 使用指定 ECS 上的独立 Docker 项目。公司内网误部署已清理，原有服务已比对。 | [ECS 部署与收尾](proposals/MVP-USER-TEST-PLAN.md) · [内网清理证据](testing/shared-docker.md) |
| 真实数据试点 | 隔离 KMS、私有 OSS 和短期权限待落实。正式签名扫描、云恢复、独立安全复核与试点准入待验。 | [架构和安全基线](baseline/SAD-MVP-V1.2.md) · [门禁证据](testing/W5-acceptance.md) · [二期实施方案](proposals/PHASE2-PLAN.md) |

调查侧兼任仅在虚构数据体验环境启用。正式权限以业务和安全基线为准。试点门禁通过后才使用真实医疗数据。[两侧体验实施方案](proposals/MVP-TWO-SIDES-PLAN.md)

## 项目基线

| 主题 | 文档 |
| --- | --- |
| 业务范围、角色、状态、费用与验收 | [PRD MVP V1.2](baseline/PRD-MVP-V1.2.md) |
| 架构、数据隔离、加密、文件和恢复 | [SAD MVP V1.2](baseline/SAD-MVP-V1.2.md) |
| 启动要求和工作包 | [Codex 开工交接单](baseline/CODEX-MVP-KICKOFF.md) |
| 现行协作约定与界面规范 | [AGENTS.md](../AGENTS.md) · [DESIGN.md](../DESIGN.md) |

启动指令已指定 PRD 与 SAD V1.2 为执行基线。原文件保留立项时的版本状态和候选条款。日常工作包按现行协作约定自行形成方案、实施和验证，业务或架构变更提交负责人决定。

## 开发方案和验证

| 工作包 | 实施方案 | 实际验证 |
| --- | --- | --- |
| W1 工程、机构、账号和权限 | [W1 方案及原估算](proposals/W1-IMPLEMENTATION-PLAN.md) | [Docker、PostgreSQL RLS、MFA](testing/W1-acceptance.md) |
| W2 案件、任务和派单 | [W2 方案](proposals/W2-IMPLEMENTATION-PLAN.md) | [流程、快照和转派](testing/W2-acceptance.md)，真实 KMS 待验 |
| W3 报告、附件和审核 | [W3 方案](proposals/W3-IMPLEMENTATION-PLAN.md) | [样例附件、报告版本、并发与权限](testing/W3-acceptance.md)，云文件和真机门禁见 W5 |
| W4 价格、费用和导出 | [W4 方案](proposals/W4-IMPLEMENTATION-PLAN.md) | [价格快照、费用范围和 CSV](testing/W4-acceptance.md) |
| W5 集成与试点准备 | [W5 方案](proposals/W5-IMPLEMENTATION-PLAN.md) | [候选版整栈回归、本地恢复与待验门禁](testing/W5-acceptance.md) |
| 演示界面与两侧测试 | [登录页和工作台](proposals/MVP-EXECUTIVE-UI-PLAN.md) · [保险侧与调查侧](proposals/MVP-TWO-SIDES-PLAN.md) | [当前两侧闭环与历史发布证据](testing/MVP-ECS-VERIFICATION.md) |
| 交付审计与修复 | [交付审计报告](audit/2026-12-03-交付审计.md) · [审计修复实施方案](proposals/AUDIT-FIX-PLAN.md) | [本机回归、走查与 ECS 发布证据](testing/MVP-ECS-VERIFICATION.md) |
| 二期（上线准备） | [二期实施方案](proposals/PHASE2-PLAN.md) | 暂缓：2026-12-11 龙哥定当前演示优先，账号体系、域名、云资源、短信四项先不做；开工后证据记入上两行的文档 |

开发启动与回归命令见 [README](../README.md)。实施、部署和变更经过见 [2026-12 开发日志](dev-logs/2026-12.md) · [2026-11 开发日志](dev-logs/2026-11.md)。
