# 钉钉 MCP 接入模块 · 使用文档

**模块**：`odoo_dingtalk`（Odoo - 钉钉）
**版本**：20.0.3.1.0
**部署实例**：`192.168.10.128`（Ubuntu 24.04，Odoo 20，数据库 `test11`）
**后端入口**：http://192.168.10.128:8069

---

## 一、这次做了什么

原模块只负责钉钉通讯录同步（部门 / 员工 / 用户）。本次在同一个模块里增加了「钉钉 MCP 服务」接入层，把钉钉 MCP 广场（[aihub.dingtalk.com](https://aihub.dingtalk.com/#/mcp-market/detail?mcpId=9595&detailType=marketMcpDetail)）发布的云端托管服务接进 Odoo：

| 能力 | 说明 |
| --- | --- |
| 一处配置 | 每个钉钉 MCP 服务（机器人消息 / 工作通知 / 待办 / 日历 / AI 表格…）一条记录，填 Streamable HTTP 地址即可 |
| 连接测试 | 一键握手，回显服务端名称、版本、协商出的协议版本，失败写「最近错误」 |
| 工具同步 | 拉取 `tools/list`，把工具名、标题、说明、参数 JSON Schema 落到「工具」页签；下线的工具自动归档而非删除 |
| 后台试运行 | 选工具 → 自动生成参数骨架 → 填写 JSON → 调用 → 回显结果与耗时 |
| 调用日志 | 每次调用的入参、返回、耗时、成功/失败全部留痕，出参超长自动截断 |
| 内置文档 | 配置页自带「使用引导」与「技术说明」两页中文文档（含五分钟接入、curl 示例、错误码表） |
| 代码接口 | 其他模块用 `call_tool_for_company()` 三行代码即可发钉钉消息 / 建待办 |
| 中文化 | 菜单、字段、视图、按钮、提示消息全部 zh_CN 落地 |

---

## 二、后台在哪里操作

菜单路径：**设置 → 钉钉 → MCP 服务**（同级还有 MCP 工具 / MCP 调用日志 / MCP 使用引导）。

也可以从「设置 → 钉钉 → 应用配置」表单左上角的 `MCP` 智能按钮直接跳过来。

进入后按五步走：

1. **取地址**：企业管理员登录钉钉 MCP 广场 → 搜服务（如「机器人消息」）→ 详情页「使用 MCP」→「获取 MCP Server 配置」→ 复制 **StreamableHttp URL**。地址里带 `?key=`，key 就是凭证，必须整段复制。
2. **填配置**：MCP 服务 → 新建 → 填名称、公司，把地址粘到「MCP 接入地址」。若广场把地址和 key 分开给，地址填纯地址、key 填「访问密钥」，系统会自动拼成 `地址?key=***`。
3. **测连通**：点「测试连接」。成功 → 状态变「已连接」，显示服务端名称 + 协议版本；失败 → 状态「错误」，看「最近错误」里的 HTTP 码。
4. **同步工具**：点「同步工具」，提示「新增 x 个工具，更新 y 个」。
5. **试运行**：点「试运行」，选工具、改参数、点「调用工具」。

> 表单里另有两个可选字段：**钉钉用户 ID / 钉钉工号**（对应 `X-DingTalk-User-Id`、`X-DingTalk-User-Job-Number` 请求头，用于「以某人身份发消息」这类场景）、**超时**（默认 30 秒）、**校验 SSL 证书**（内网自签证书才关）。

「使用引导」弹窗里还有两个快捷按钮：**打开 MCP 广场**、**新建配置**，可以直接从引导跳到操作。

---

## 三、参数怎么写

试运行弹窗里的参数是 **JSON 对象**，键名就是「工具」页签里 `input_schema.properties` 的键。切换工具时模块会自动生成带默认值的骨架，改值即可。例如群机器人发文本：

```json
{
  "text": "今日 14:00 需求评审会议改到 3 号会议室"
}
```

不同服务的工具名与参数各不相同（机器人消息、工作通知、待办、日历各有一套），**一律以同步后的「工具」页签为准**，不要凭记忆填。

---

## 四、在代码里调用

其他模块复用同一份配置，不必关心 MCP 协议细节：

```python
# 发一条钉钉消息（工具名取自「工具」页签）
result = self.env['dingtalk.mcp.server'].sudo().call_tool_for_company(
    company_id=self.env.company.id,
    tool_name='send_text_message',
    arguments={'text': '来自 Odoo 的消息'},
)
```

```python
# 记录级调用：可指定某个具体配置，可关闭日志
server = self.env['dingtalk.mcp.server'].search([
    ('company_id', '=', self.env.company.id), ('active', '=', True)], limit=1)
server.call_tool('send_text_message', {'text': 'hi'}, log=True)

# 取工具的参数结构，用来动态生成表单
schema = self.env['dingtalk.mcp.server'].get_tool_schema(
    self.env.company.id, 'send_text_message')
```

约定：

- 调用是**同步**的，失败抛 `UserError`（消息里带钉钉返回的原因），调用方可以直接 `try/except` 展示给用户。
- 批量或定时场景请放进 `ir.cron`，不要挂在 `write()`、`create()` 这类 ORM 钩子里，否则会拖慢界面。
- 每次调用都会写一条 `dingtalk.mcp.log`，排查「是参数错、权限错还是钉钉限流」时先看日志。

---

## 五、排障速查

| 现象 | 原因与处理 |
| --- | --- |
| 测试连接 401 / 403 | 地址里的 key 失效，或该钉钉账号没被授权用这个服务。回广场重新复制；详情页「重置服务」后取新地址 |
| 404 | 地址不完整（漏了 `?key=`）、服务被删，或地址被重置 |
| 405 | 复制成 SSE / 网页地址了，重新复制 StreamableHttp URL |
| 连接成功但工具为 0 | 该服务没给当前组织开放能力，或权限范围不含目标资源 |
| 调用提示无权限 | 钉钉侧应用可见范围 / 文档权限没覆盖目标群、文档、日程 |
| 昨天能用今天失效 | 广场侧「重置服务」使旧地址作废，换新地址即可 |
| 429 | 钉钉限流，稍后重试 |

完整错误码（400 / -32602、401、403、404、405、429、-2）在配置页的「技术说明」页签里有一张表，与本文一致。

---

## 六、部署与升级

### 目录与账号

| 项 | 值 |
| --- | --- |
| 服务器 | `192.168.10.128`（用户 `wangwhai`，sudo 需密码） |
| 插件目录 | `/opt/odoo-addons/odoo_dingtalk` |
| Odoo 配置 | `/etc/odoo/odoo.conf`，服务名 `odoo`，运行用户 `odoo` |
| 数据库 | `test11`（配置里 `dbfilter = ^test11$`，只能用这个库访问） |
| 日志 | `/var/log/odoo/odoo-server.log` |
| 备份 | `/var/backups/odoo-dingtalk/`（升级前的旧模块已打包在此） |

### 首次安装

```bash
# 1. 上传并解压模块
sudo rm -rf /opt/odoo-addons/odoo_dingtalk
sudo mkdir -p /tmp/deploy && python3 -m zipfile -e odoo_dingtalk-20.0.3.1.0.zip /tmp/deploy
sudo cp -a /tmp/deploy/odoo_dingtalk /opt/odoo-addons/odoo_dingtalk
sudo chown -R odoo:odoo /opt/odoo-addons/odoo_dingtalk

# 2. 重启服务，在「应用」里搜索 Odoo - DingTalk 安装（或命令行安装）
sudo systemctl restart odoo
```

### 升级（含翻译刷新）

```bash
sudo systemctl stop odoo
sudo -u odoo /usr/bin/odoo -c /etc/odoo/odoo.conf -d test11 \
  -u odoo_dingtalk --load-language=zh_CN \
  --stop-after-init --no-http --logfile=/tmp/odoo_upgrade.log
sudo systemctl start odoo
```

升级只更新模块，**不动业务数据**；MCP 配置与调用日志都保留。

### 回滚

```bash
sudo systemctl stop odoo
sudo rm -rf /opt/odoo-addons/odoo_dingtalk
sudo tar -xzf /var/backups/odoo-dingtalk/odoo_dingtalk_20261209065811.tar.gz -C /tmp
sudo cp -a /tmp/odoo_dingtalk /opt/odoo-addons/odoo_dingtalk
sudo chown -R odoo:odoo /opt/odoo-addons/odoo_dingtalk
sudo systemctl start odoo
```

回滚后模块回到 20.0.2.0.0，MCP 三张表仍在库里但不再加载，不影响原有通讯录同步。

---

## 七、权限

- 三个新模型（MCP 服务 / 工具 / 调用日志）与两个向导，权限**只给系统管理员组**（`base.group_system`），普通用户看不到菜单。
- 接入地址里的 key 等同于密码：字段以密码形式保存，界面打码显示为 `?key=***`，导出记录时注意脱敏。
- 建议用**专门的服务账号**在广场生成地址，人员变动或地址泄露时先「重置服务」，再在模块里更新。

---

## 八、本次部署验证记录

环境：`192.168.10.128`，Odoo 20.0-20261205，库 `test11`。

| 检查项 | 结果 |
| --- | --- |
| 模块版本 | `odoo_dingtalk` → `20.0.3.1.0`，状态 `installed` |
| 升级日志 | 无 ERROR / CRITICAL，服务 `active` |
| 静态检查 | py_compile + XML 解析 + po 结构 + manifest 引用 + 视图字段/按钮方法比对，全部通过 |
| 连接测试（本地假网关） | 状态 `connected`，协议 `2025-06-18`，服务端 `fake-dingtalk-mcp 1.0.0` |
| 工具同步 | 新增 2 个工具（`send_text_message`、`list_conversations`），参数 Schema 正确入库 |
| 工具调用 | 返回 `sent: hello from Odoo`，日志 1 条 success，耗时 0.05 s |
| 失败路径 | 调用不存在的工具 → `UserError: The MCP tool no_such_tool failed: MCP error [-2] unknown tool`，日志记 error |
| 打码地址 | `http://127.0.0.1:18080/mcp?key=***`，key 明文不出现在 `masked_url` |
| 中文翻译 | 字段标签、菜单、视图按钮、通知消息均为 zh_CN（如「MCP 接入地址」「测试连接」「设置/钉钉/MCP 服务」） |
| 后台文档 | 使用引导 3277 字符、技术说明 3684 字符，含「五分钟接入步骤」 |
| Web | `/web/login` 返回 200 |
| 数据清理 | 验证用临时配置已删除，残留记录 0 |

> 验证用的是本机搭的假 MCP 网关（模拟 `initialize` / `tools/list` / `tools/call` / `isError`），真实的钉钉地址需要企业管理员账号在广场生成 key 后，在后台按第二节五步走一遍。

---

## 九、文件清单

新增：

- `models/dingtalk_mcp_server.py`（配置模型与业务动作）
- `models/dingtalk_mcp_tool.py`、`models/dingtalk_mcp_log.py`
- `tools/mcp_client.py`（MCP 协议客户端）、`tools/mcp_docs.py`（后台中文文档）
- `views/dingtalk_mcp_server.xml`、`dingtalk_mcp_tool.xml`、`dingtalk_mcp_log.xml`、`dingtalk_mcp_menu.xml`
- `wizard/dingtalk_mcp_call_wizard.py/.xml`（试运行）、`wizard/dingtalk_mcp_guide_wizard.py/.xml`（使用引导）
- `MCP-GUIDE.md`（仓库根目录的离线版接入说明）

改动：

- `__manifest__.py`（20.0.2.0.0 → 20.0.3.1.0，注册新文件）
- `models/dingtalk_setting.py` + `views/dingtalk_setting.xml`（MCP 智能按钮与提示块）
- `security/ir.access.csv`（新模型权限，仅系统管理员）
- `i18n/zh_CN.po`（164 条，覆盖率 100%）
- `README.md`（增加 MCP 章节）

交付包：`odoo_dingtalk-20.0.3.1.0.zip`（46 个文件，顶层目录 `odoo_dingtalk/`）。
