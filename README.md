# Odoo 20 系统集成钉钉

## 项目介绍

本项目基于 Odoo 平台集成阿里钉钉：一方面把钉钉通讯录（部门 / 员工）同步到 Odoo 的员工与用户体系，
另一方面把钉钉的 **MCP 服务**（机器人消息、工作通知、待办、日历、AI 表格等）接进 Odoo，
让后台可以直接配置、测试和调用这些云端 AI 能力。

当前分支：**Odoo 20.0**（由 18.0 版本升级而来，升级要点见 `UPGRADE-20.0.md`）。

> 本项目是社区维护分支，起源于 [cd-feng/odoo-dingtalk](https://github.com/cd-feng)（作者 XueFeng.Su），
> 在 20.0 分支上补充了钉钉 MCP 服务的接入层与中文化，遵循与上游一致的 AGPL-3 许可。

## 功能

通讯录同步：

- 按公司维护钉钉应用参数：CorpId、AgentId、AppKey、AppSecret
- 同步钉钉部门树到 Odoo 部门（保留钉钉部门 ID 与父子关系）
- 同步钉钉员工到员工档案：工号、职位、手机、邮箱、所属部门、任职状态等
- 可选：按手机号为员工创建 Odoo 登录用户，并回写用户与员工的绑定关系
- 可选：把钉钉头像同步为员工照片
- 定时任务（默认每天一次）全量同步，也支持菜单里的即时同步向导

钉钉 MCP 服务（3.0.0 新增）：

- 按公司维护若干条 MCP 配置：接入地址、访问密钥、可选身份请求头、超时
- 一键**测试连接**，显示服务端名称、版本与协商出的协议版本
- 一键**同步工具**，把服务端 `tools/list` 的名称、说明、参数 Schema 落到本地
- 后台**试运行**任意工具，结果与错误就地显示
- **调用日志**记录入参、返回、耗时、结果，便于排错
- 内置**使用引导**与**技术说明**（后台页签 + 使用引导弹窗），另有离线文档 `MCP-GUIDE.md`
- 其他模块可通过 `call_tool_for_company()` 复用同一套配置

## 文档

| 文档 | 适合谁 | 内容 |
| --- | --- | --- |
| [钉钉MCP接入-用户指南](docs/钉钉MCP接入-用户指南.md) | 业务 / 实施 | 五分钟在后台接一个 MCP 服务，参数怎么写、日志怎么看、常见问题 |
| [钉钉MCP接入-技术指导文档](docs/钉钉MCP接入-技术指导文档.md) | 开发 / 运维 | 代码结构、数据模型、协议客户端要点、独立 venv 部署、中文化坑、实测结论 |
| [钉钉MCP接入-使用文档](docs/钉钉MCP接入-使用文档.md) | 交付存档 | 3.0.0 升级做了什么、部署与回滚、验证记录 |
| [MCP-GUIDE.md](MCP-GUIDE.md) | 所有人 | 离线版接入说明（协议、curl 示例、错误码表） |
| [UPGRADE-20.0.md](UPGRADE-20.0.md) | 迁移者 | 从 18.0 升到 20.0 的改动清单 |

文档里的截图位于 `screenshots/`（8 张后台实拍）；仓库主目录下也提供了一份可直接安装的
`odoo_dingtalk-20.0.3.1.0.zip`。

## 钉钉 MCP 服务（3.0.0 起）

钉钉在 [MCP 广场](https://mcp.dingtalk.com) 以「远程 MCP 服务」的形式发布官方能力，
每个服务对应一个带密钥的 Streamable HTTP 地址：

```
https://mcp-gw.dingtalk.com/server/xxxxxxxx?key=yyyyyyyy
```

模块内部实现了一个轻量 MCP 客户端（JSON-RPC 2.0 over Streamable HTTP，只依赖 `requests`），
流程为 `initialize` → `notifications/initialized` → `tools/list` → `tools/call`，
会话过期自动重建、协议版本自动降级、SSE 与 JSON 两种响应都能解析。

配置入口：**钉钉 → MCP 服务**（或「应用配置」表单右上角的 `MCP` 智能按钮）。

完整步骤、字段说明、协议细节、curl 验证与排错表见 **[MCP-GUIDE.md](MCP-GUIDE.md)**，
后台同一份内容在「MCP 服务 → 使用引导 / 技术说明」页签内可直接查看。

示例调用：

```python
result = self.env['dingtalk.mcp.server'].sudo().call_tool_for_company(
    company_id=self.env.company.id,
    tool_name='send_message',                 # 以同步后的「工具」页签为准
    arguments={'text': '来自 Odoo 的消息'},
)
```

## 钉钉接口与权限（2.0.0 起）

接口已按 [钉钉开放平台](https://open.dingtalk.com/document/development/server-api-calling-guide) 现行规范整理：

| 用途 | 接口 | 说明 |
| --- | --- | --- |
| 获取应用凭证 | `POST https://api.dingtalk.com/v1.0/oauth2/accessToken` | 新版网关，JSON body（appKey / appSecret），返回 `accessToken` + `expireIn` |
| 获取下一级部门 | `POST https://oapi.dingtalk.com/topapi/v2/department/listsub` | 推荐接口；原 `/department/list` 已被官方冻结（文档标注「不支持新增」），新应用申请不到权限 |
| 获取部门成员 | `POST https://oapi.dingtalk.com/topapi/v2/user/list` | 游标翻页，`size` 上限 100 |

应用在开发者后台需要申请的权限点：

- `qyapi_get_department_list` —— 通讯录部门信息读权限
- `qyapi_get_department_member` —— 通讯录部门成员读权限
- 若要同步手机号，还需「通讯录手机号」等**敏感字段**权限（属特殊权限，需提交审批）

客户端行为：

- token 内存缓存，提前 60 秒过期重取；遇到 token 失效错误码（40014 / 42001 / 33012 / 33013 / 88）自动换新 token 重试一次
- 系统繁忙 / 限流（-1 / 90002 / 90006 / 90018）指数退避重试，最多 3 次
- 调用间隔默认 50 ms，避免触发通讯录接口频控
- 错误信息带错误码、接口路径与处理建议，便于定位是权限问题还是参数问题

部门同步采用**广度优先逐层遍历**（根部门 1 开始），家/校通讯录部门（dept_id `-7`）自动跳过；员工在多个部门时按 userid 合并，避免后读到的部门覆盖前面的部门列表。

## 安装

1. 将 `odoo_dingtalk` 目录放入 Odoo 的 addons 路径
2. 依赖：`requests`（`pip install -r requirements.txt`）
3. 在「应用」中搜索「Odoo - DingTalk」并安装
4. 中文界面需先激活简体中文语言（见下节「语言包」）
5. 进入「设置 → 技术 → 钉钉 → 应用配置」填写钉钉应用参数
6. 进入「员工 → 数据同步」执行部门同步、员工同步
7. 如需调用钉钉 AI 能力，进入「钉钉 → MCP 服务」新增配置，粘贴 MCP 广场的接入地址后
   依次「测试连接」「同步工具」（详见 `MCP-GUIDE.md`）

## 语言包

模块源码串为**英文**（符合 Odoo 官方规范），随模块提供 `i18n/` 语言包：

- `i18n/odoo_dingtalk.pot`：翻译模板（msgstr 全空），供新增语言时使用
- `i18n/zh_CN.po`：简体中文翻译，覆盖通讯录同步与 MCP 服务的主要界面词条

启用中文的三种方式：

1. 后台「设置 → 常规设置 → 语言 → 添加语言」勾选「简体中文」并保存 —— 随模块安装的 `zh_CN.po` 会在语言被激活时自动加载
2. 安装模块时命令行带上 `-u odoo_dingtalk --load-language=zh_CN`
3. 已装好模块再补语言：`odoo-bin -d <db> --load-language=zh_CN`（后台「应用 → 更新应用列表」亦可触发重载）

若账号语言未设为中文（右上角头像 →「首选项 → 语言」），界面仍显示英文——这是 Odoo 多语言的标准行为，不是模块缺失翻译。

## 环境要求

- Odoo 20.0
- Python 3.12+
- PostgreSQL 16+
- 出网要求：能访问 `api.dingtalk.com` / `oapi.dingtalk.com` / `mcp-gw.dingtalk.com`

## 权限说明

- 应用配置、MCP 服务 / 工具 / 调用日志：仅管理员（`base.group_system`）
- 数据同步菜单/向导：人事管理员（`hr.group_hr_manager`）

## 参与贡献

欢迎 Issue / PR：

1. Fork 仓库并在自己的分支上改（分支名建议 `feat/xxx`、`fix/xxx`）
2. 模块目录只放代码与最小演示数据，不要把真实企业信息（CorpId、AppSecret、MCP key、内网 IP、账号密码）提交上去
3. 提交前自检：`python -m py_compile` 能过、XML 能解析、界面新增文案同步更新 `i18n/zh_CN.po`
4. 提 PR 时写明复现步骤与测试环境（Odoo 版本、是否实测过页面）

## 协议

本项目遵循 **GNU Affero General Public License v3.0（AGPL-3.0-or-later）**，与 `__manifest__.py` 中的
`"license": "AGPL-3"` 一致，也与上游 odoo_dingtalk 保持一致。

- 许可声明见仓库根目录的 [LICENSE](LICENSE)
- 许可证全文：https://www.gnu.org/licenses/agpl-3.0.txt
- 要点：可以自由使用、修改、分发；修改后的版本通过网络提供服务时，需向使用者提供完整源码

Copyright (C) XueFeng.Su and contributors（上游 odoo_dingtalk）
Copyright (C) 2026 wangwhai-wh（Odoo 20 分支与钉钉 MCP 接入）
