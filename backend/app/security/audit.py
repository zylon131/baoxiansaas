import ipaddress
import json
from uuid import UUID

from fastapi import Request
from sqlalchemy import Connection

from app.db import execute

# 审计动作的业务名称：安全审计页与导出共用这一份。
ACTION_LABELS = {
    "organization.create": "创建机构",
    "organization.update": "更新机构信息",
    "organization.status": "变更机构状态",
    "user.create": "创建账号",
    "user.status": "变更账号状态",
    "user.roles": "变更账号角色",
    "user.bootstrap": "初始化管理员",
    "user.mfa.enroll": "登记验证器",
    "partnership.create": "建立合作关系",
    "partnership.status": "变更合作状态",
    "hospital.create": "新增医院",
    "hospital.update": "更新医院信息",
    "investigator.coverage": "维护调查员医院覆盖",
    "case.create": "新建案件",
    "case.update": "编辑案件",
    "injury.create": "录入伤员信息",
    "injury.update": "更新伤员信息",
    "injury.read": "查看伤员敏感详情",
    "injury.list": "查看案件伤员列表",
    "task.create": "新建任务草稿",
    "task.edit": "编辑任务草稿",
    "task.publish": "发布调查任务",
    "task.assign": "派发调查员",
    "task.reassign": "转派调查员",
    "task.cancel": "取消调查任务",
    "task.read_sensitive": "读取任务敏感字段",
    "task.list_names": "查看任务列表（含伤员姓名）",
    "task.submit": "提交调查报告",
    "task.resume": "驳回后继续调查",
    "task.approve": "审核认可并计费",
    "task.reject": "审核驳回重查",
    "task.close_unavailable": "确认无法取得并结束",
    "report.read": "读取调查报告详情",
    "report.draft_read": "读取报告草稿",
    "report.draft_save": "保存报告草稿",
    "billing.organization_price": "设置机构标准价格",
    "billing.investigator_rate": "设置调查员标准报酬",
    "billing.adjust_reward": "特殊调整派单报酬",
    "billing.export": "导出费用对账报表",
    "file.upload": "上传报告附件",
    "file.stage": "暂存上传附件",
    "file.discard": "移除报告附件",
    "file.preview": "在线预览附件",
    "file.download": "下载报告原件",
    "file.change_download_grant": "变更原件下载授权",
    "file.change_preview_grant": "变更主管查看报告授权",
    "audit.export": "导出安全审计记录",
}

# 列表类审计不对应单个对象：资源位记全零，对象名称按条数拼出。
LIST_RESOURCE = UUID(int=0)
LIST_ACTIONS = {"task.list_names": "任务列表"}


def audit_target(row: dict) -> str:
    """审计对象的显示名称：列表类审计显示“任务列表（N 条）”，其余用总览函数拼出的名称。"""
    if row["action"] in LIST_ACTIONS and row["resource_id"] == LIST_RESOURCE:
        return f"{LIST_ACTIONS[row['action']]}（{row['details'].get('count', 0)} 条）"
    return row["resource_label"] or ""


def client_ip(request: Request) -> str | None:
    """网关位于 API 之前并以 X-Forwarded-For 传入真实来源；API 端口不对外暴露。"""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    try:
        return str(ipaddress.ip_address(forwarded))
    except ValueError:
        return request.client.host if request.client else None


def audit(
    db: Connection, actor: dict, request: Request, action: str,
    resource: UUID, *, organization: UUID | None = None,
    result: str = "success", details: dict | None = None,
):
    execute(
        db,
        """INSERT INTO identity.audit_events
           (actor_id, organization_id, resource_id, action, result, request_id, details, source_ip, user_agent)
           VALUES (:actor, :org, :resource, :action, :result, :request, CAST(:details AS jsonb), :ip, :agent)""",
        actor=actor["id"], org=organization or actor["organization_id"],
        resource=resource, action=action, result=result, request=request.state.request_id,
        details=json.dumps(details or {}), ip=client_ip(request),
        agent=request.headers.get("user-agent", "")[:200] or None,
    )
