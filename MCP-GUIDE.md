# 钉钉 MCP 接入说明（Odoo 20 / odoo_dingtalk 3.0.0）

本文说明 `odoo_dingtalk` 如何接入钉钉 MCP 服务：能做什么、后台怎么配、协议怎么走、出错怎么查。
后台同一份内容也在「钉钉 → MCP 服务 → 使用引导 / 技术说明」页签里，现场可查。

---

## 1. 钉钉 MCP 是什么，和通讯录同步有什么区别

| | 通讯录同步（原有功能） | MCP 服务（本次新增） |
| --- | --- | --- |
| 用途 | 把钉钉组织、员工拉到 Odoo | 让 Odoo（或 AI）调用钉钉的**能力**：发消息、发工作通知、建待办、查日历、读写 AI 表格 |
| 凭证 | 企业 CorpId / AgentId / AppKey / AppSecret | 每个 MCP 服务一个**带 key 的接入地址** |
| 通信 | 钉钉服务端 API（`api.dingtalk.com` / `oapi.dingtalk.com`） | MCP 协议（JSON-RPC 2.0 over Streamable HTTP） |
| 配置位置 | 钉钉 → 应用配置 | 钉钉 → MCP 服务 |
| 依赖 | `hr` | `hr` + `requests` |

两者互不影响：不用 MCP 也能正常同步通讯录；MCP 不需要 CorpId / AppKey。

## 2. 获取 MCP 接入地址

以「机器人消息」为例：

1. 企业管理员登录 <https://mcp.dingtalk.com>（或 AI 应用服务市场 `aihub.dingtalk.com` 的 MCP 页签）；
2. 搜索「机器人消息」，进入详情页（`mcpId=9595`）；
3. 右侧「使用MCP」→「获取MCP Server 配置」；
4. 复制 **StreamableHttp URL**，形如：

```
https://mcp-gw.dingtalk.com/server/xxxxxxxx?key=yyyyyyyy
```

注意事项：

- 必须复制**完整地址**，`?key=` 是访问凭证，缺了连不上；
- 每个服务（机器人消息 / 工作通知 / 待办 / 日历 / AI 表格 / 文档）都是**各自的地址**，不能混用；
- 页面明确提示：调用时使用当前用户与组织身份，地址等同密码，不要贴到群聊、工单、代码仓库；
- 地址可在广场「重置服务」后失效，届时重新取地址更新到 Odoo 即可。

## 3. 后台配置

路径：**钉钉 → MCP 服务 → 新建**（也可从「应用配置」表单右上角的 `MCP` 智能按钮进入）。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| 名称 | 是 | 给人看的名字，如「机器人消息」「工作通知」 |
| 公司 | 是 | 多公司隔离，默认当前公司 |
| MCP 接入地址 | 是 | 第 2 步复制的完整 StreamableHttp URL |
| 访问密钥 | 否 | 只拿到「地址 + 独立 key」时填这里，保存后自动拼成 `地址?key=***` |
| 钉钉用户 ID | 否 | 可选请求头 `X-DingTalk-User-Id`，部分服务用它标识调用者身份 |
| 工号 | 否 | 可选请求头 `X-DingTalk-User-Job-Number` |
| 超时（秒） | 否 | 默认 30，读写类工具建议不低于 20 |
| 校验 SSL 证书 | 否 | 仅内网代理 / 自签证书场景关闭，生产环境保持开启 |

保存后依次点三个按钮：

1. **测试连接**：握手成功 → 状态变「已连接」，显示服务端名称、版本、协商出的协议版本；失败 → 状态「错误」，`最近错误` 给出 HTTP 状态码与处置建议。
2. **同步工具**：调 `tools/list`，把工具名、标题、说明、参数 JSON Schema 落到「工具」页签；服务端下线的工具会置为无效（不删除，历史日志仍可读）。
3. **试运行**：选工具 → 自动生成参数骨架 → 改值 → 调用，结果与错误直接显示在弹窗，同时写入「调用日志」。

菜单里另有「MCP 工具」「MCP 调用日志」「MCP 使用引导」三个入口。

## 4. 协议细节

- 传输：Streamable HTTP（MCP 2025-06-18），一次 POST 完成一对 JSON-RPC 消息；响应可能是 `application/json`，也可能是 `text/event-stream`，客户端两种都解析。
- 调用顺序：`initialize` → `notifications/initialized` → `tools/list` → `tools/call`。
- 会话：服务端在响应头返回 `Mcp-Session-Id`，后续请求带上；会话过期（HTTP 404）时客户端自动重建会话并重放一次。
- 版本协商：客户端按 `2025-06-18 → 2025-03-26 → 2024-11-05` 依次降级。
- 请求头：

```
Content-Type: application/json
Accept: application/json, text/event-stream
Mcp-Session-Id: <握手时返回>
MCP-Protocol-Version: 2025-06-18
X-DingTalk-User-Id: <可选>
```

用 curl 先验地址是否可用：

```bash
curl -sS -X POST "https://mcp-gw.dingtalk.com/server/xxxx?key=yyyy" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize",
       "params":{"protocolVersion":"2025-06-18","capabilities":{},
                 "clientInfo":{"name":"curl","version":"1.0"}}}'
```

可用即返回 `result.serverInfo` 与 `result.protocolVersion`，同时响应头带 `Mcp-Session-Id`。

## 5. 代码里怎么调

```python
# 按公司取默认 MCP 服务并调用（其他模块复用）
result = self.env['dingtalk.mcp.server'].sudo().call_tool_for_company(
    company_id=self.env.company.id,
    tool_name='send_message',            # 取自「工具」页签
    arguments={'text': '来自 Odoo 的消息'},
)

# 指定某一条配置
server = self.env['dingtalk.mcp.server'].search([
    ('company_id', '=', self.env.company.id),
    ('name', '=', '机器人消息'),
], limit=1)
server.call_tool('send_message', {'text': 'Hello'})

# 只要参数结构，用来动态建表单
schema = self.env['dingtalk.mcp.server'].get_tool_schema(
    self.env.company.id, 'send_message')
```

行为约定：

- 调用是**同步**的，超时由配置决定；批量场景请放进 `ir.cron` 或独立线程，不要写进 `write()` 钩子；
- 成功与失败都会写 `dingtalk.mcp.log`（入参、返回、耗时、错误，超长截断），失败同时抛 `UserError`；
- 工具名、参数以同步后的「工具」页签为准，不同服务的工具集不同，不要硬编码记忆中的名字。

## 6. 排错

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 测试连接 401 | key 无效 / 已重置 | 回广场重新复制；或「重置服务」后取新地址 |
| 测试连接 404 | 地址不完整（漏 `?key=`）、服务被删除、地址被重置 | 核对完整地址 |
| 测试连接 405 | 复制的不是 Streamable HTTP 地址 | 重新复制 StreamableHttp URL |
| 400 / -32602 | 协议版本或报文不符 | 客户端会自动降级重试；仍失败则确认网关形态 |
| 连接成功但工具为空 | 该服务未对当前组织开放能力 / 权限范围不含目标资源 | 在钉钉侧开通并授权 |
| 调用工具报无权限 | 应用可见范围、群、文档、日程权限不足 | 补齐钉钉侧权限 |
| 昨天可用今天失效 | 广场执行了「重置服务」 | 取新地址更新配置 |
| 429 | 钉钉侧限流 | 稍后重试，降低调用频率 |

日志定位顺序：`调用日志（状态=错误）` → `最近错误` → `协议版本 / 服务端名称` 是否为空（空说明握手都没过）。

## 7. 安全检查清单

- [ ] 接入地址只保存在 Odoo，未进入 Git、工单、群聊；
- [ ] `访问密钥` 字段界面打码，导库 / 截图前脱敏；
- [ ] 建议用专门的服务账号生成地址，避免绑在个人账号上；
- [ ] 生产环境保持「校验 SSL 证书」开启；
- [ ] 人员变动或地址泄露后先「重置服务」再更新配置；
- [ ] 定期清理 `MCP 调用日志`（默认保留全部，可按需加定时清理）。

## 8. 代码结构

```
odoo_dingtalk/
├── tools/
│   ├── mcp_client.py          # MCP 协议客户端：握手、会话、SSE 解析、分页、错误提示
│   └── mcp_docs.py            # 后台「使用引导 / 技术说明」的 HTML 文档
├── models/
│   ├── dingtalk_mcp_server.py # 配置 + 测试连接 / 同步工具 / 调用工具 / 写日志
│   ├── dingtalk_mcp_tool.py   # 工具缓存（名称、说明、参数 Schema）
│   └── dingtalk_mcp_log.py    # 调用日志
├── wizard/
│   ├── dingtalk_mcp_call_wizard.py  # 试运行弹窗
│   └── dingtalk_mcp_guide_wizard.py # 使用引导弹窗
└── views/
    ├── dingtalk_mcp_server.xml / dingtalk_mcp_tool.xml / dingtalk_mcp_log.xml
    └── dingtalk_mcp_menu.xml
```

权限：MCP 配置、工具、日志、两个向导均限 `base.group_system`（管理员），与「应用配置」一致。

## 9. 升级 / 卸载

- 升级：`-u odoo_dingtalk`，配置与日志保留（无数据迁移）；
- 卸载：MCP 工具与日志随配置级联删除，不影响通讯录同步数据。
