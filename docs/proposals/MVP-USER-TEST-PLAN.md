# MVP 体验环境部署与收尾

2026-12-02。整体验收部署在龙哥指定的阿里云 ECS，使用独立 Docker 项目和 HTTPS 端口。测试环境保留至整体体验结束。[用户测试指南](../testing/MVP-USER-TEST.md) · [版本和运行证据](../testing/MVP-ECS-VERIFICATION.md)

1. 测试镜像单独增加本地密钥和密文存储，复用现有业务 API、权限、AES-GCM、文件解析、水印及计费。测试身份、数据库和 Docker 卷全部独立。附件入口只接收随环境发布的虚构样本，文件内容核对后交给无网络的解析进程。正式文件镜像继续使用 ClamAV。
2. 初始化虚构保险方、调查方、医院、账号和价格。当前两侧版本可在电脑完成发布、自领、上传、预览、认可及双方对账，手机端可另测调查流程。[两侧体验方案](MVP-TWO-SIDES-PLAN.md)
3. 部署前后检查已有容器，限制本项目内存和日志。临时证书仅供该入口。在实际设备完成用户试用后关闭环境和专属资源。云服务、真实数据及真机证据沿用 W5 门禁。

首次浏览器走查发现审核成功后列表仍显示旧状态。本轮修复审核回调并检查列表与详情同步。手机端在附件输入旁提供验收样本入口。

## 当前部署

指定实例 `i-0jlexqnwipw5e4vl4lhi`，公网地址 `8.130.50.140`，独立目录 `/opt/insurance-mvp-acceptance`，Compose 项目 `insurance-mvp-ecs-test`。公网 `8843/TCP` 仅放行已批准的测试出口 IPv4 `/32`。数据库、密钥、账号、网络和数据卷在项目内单独管理。公司内网误部署已清理，端口已释放。[内网核对记录](../testing/shared-docker.md)

在 ECS 独立部署目录按以下顺序加载 Compose 配置，项目名用 `-p insurance-mvp-ecs-test` 显式指定。

1. `compose.yaml`
2. `compose.demo.yaml`
3. `compose.demo.ecs.yaml`
4. `compose.demo.ui.yaml`
5. `compose.demo.two-sides.yaml`
6. `compose.demo.executive-ui.yaml`

最后三份是对应发布生成的 ECS 镜像覆盖文件，当前构建由第六份指定演示级 UI/UX 新版的 `api` 与 `gateway`（`60de5387a551`），`seed` 维持前版未重建以保留既有虚构数据与账号状态。回退到上一版 `4d7e9c77e0da` 时，移除第六份覆盖文件并以前五份重建 `api` 与 `gateway` 即可。

## 回退与收尾

- 回退到两侧体验前的版本时，先使用当前五份配置，在项目的独立 `seed` 容器运行 `python -m demo.two_sided --restore`，恢复原样例账号的分权。再归档第五份配置，以前四份更新 `api` 与 `gateway`。检查 API 健康、PC/H5 HTTPS 和账号权限。
- 验收结束后按授权撤下该 Compose 项目及其测试数据卷、专属镜像和临时安全组规则。归档项目部署文件，核对原有容器及安全组规则，并检查 `8843` 测试监听已释放。清理状态记入体验环境验证记录。
