# 钉钉 MCP 接入 · 技术指导文档

> 模块：`odoo_dingtalk` 版本 `20.0.3.1.0`（Odoo 20.0-20261205）
> 实测环境：Ubuntu 24.04.5 虚拟机（下文以 `<服务器IP>` 代指），独立 venv 实例（`mcp_test` 库 / 8071 端口）
> 文档用途：给实施与二次开发的同事看，讲清结构、协议、部署方式、测试结论与坑
> 配图说明：文中截图对应 `screenshots/` 下的 8 张 PNG；如在线预览未显示，把 `screenshots/` 目录放到本文件同级即可。

---

## 一、这个功能解决什么问题

钉钉在 MCP 广场（`aihub.dingtalk.com` → MCP 市场）用「远程 MCP 服务」的形式发布了机器人消息、工作通知、待办、日历、AI 表格、通讯录等能力。每项服务对应一个带密钥的 **Streamable HTTP 接入地址**，例如：

```
https://mcp-gw.dingtalk.com/server/xxxx?key=yyyy
```

本模块把这套地址接进 Odoo：一处配置、可测连接、可同步工具清单、可在后台直接试运行，其他模块也能用几行 Python 直接调用同一套能力。

设计上刻意做了两个取舍：

- **不引入 MCP SDK**，只用标准库 + `requests`，保证在裸 Odoo 环境也能跑；
- **接入层与原有钉钉通讯录同步模块解耦**，MCP 相关代码全部是新增文件，不动原有同步逻辑。

---

## 二、代码结构

```
odoo_dingtalk/
├── models/
│   ├── dingtalk_mcp_server.py      # 配置主表 + 测试连接 / 同步工具 / 调用 / 日志
│   ├── dingtalk_mcp_tool.py        # 同步下来的工具定义（名称、说明、入参 schema）
│   └── dingtalk_mcp_log.py         # 每次调用的审计日志
├── tools/
│   ├── mcp_client.py               # JSON-RPC 2.0 over Streamable HTTP 客户端
│   └── mcp_docs.py                 # 生成后台内嵌的用户引导 / 技术说明 HTML
├── wizard/
│   ├── dingtalk_mcp_call_wizard.py # 「试运行工具」弹窗，调用后停留展示结果
│   └── dingtalk_mcp_guide_wizard.py# 「使用引导」弹窗，带快捷按钮
├── views/                          # 列表 / 表单 / 向导视图、菜单
├── security/ir.access.csv          # 仅 base.group_system
└── i18n/zh_CN.po                   # 166 条中文词条
```

菜单挂在 **设置 → 钉钉 → MCP 服务 / MCP 工具 / MCP 调用日志 / 使用引导**。

---

## 三、数据模型

### 3.1 `dingtalk.mcp.server`（一行 = 一个市场服务地址）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | Char | 配置名称，建议写清业务用途（如「机器人消息」） |
| `sequence` / `active` / `company_id` | — | 排序、启用、多公司隔离 |
| `server_url` | Char | 市场复制来的完整地址，必须 `http(s)://` 开头（有 `@api.constrains` 校验） |
| `api_key` | Char | 仅当市场把密钥单独给出时填；会自动拼成 `?key=...` |
| `user_id_header` / `job_number_header` | Char | 可选请求头 `X-DingTalk-User-Id` / `X-DingTalk-User-Job-Number` |
| `timeout` | Integer | 请求超时，默认 30 秒 |
| `verify_ssl` | Boolean | 默认校验 HTTPS 证书 |
| `state` | Selection | `Not Connected` / `Connected` / `Error`，只读 |
| `last_check` / `last_error` | — | 最近一次检测时间与失败原因 |
| `protocol_version` / `server_name` / `server_version` / `instructions` | — | 握手协商结果，只读 |
| `masked_url` | Char（compute） | 打码后的地址，`key=***` |
| `tool_ids` / `tool_count` / `log_ids` / `log_count` | — | 工具、日志及其计数 |
| `guide_html` / `technical_html` | Html（compute） | 表单里「使用引导 / 技术说明」页签的内容 |

两个地址相关方法值得注意：

- `_get_endpoint_url()`：把 `api_key` 拼进 `key` 参数（地址里已带 `key` 则不重复拼）；
- `_get_masked_url()`：按**原始 query 逐段重建**，把 `key` 位置直接写成 `***`。这里不能用 `urlencode`，否则会变成 `%2A%2A%2A`。实测输出 `http://127.0.0.1:18082/mcp?key=***`，页面上不会出现明文密钥。

### 3.2 `dingtalk.mcp.tool`

`name`（技术名，`tools/call` 用）、`title`（展示名）、`description`、`input_schema`（JSON Schema 文本）、`server_id`、`active`。

同步逻辑有两个细节：**已存在则更新**（不重建，避免工具 id 变化影响引用）；**服务端下线的工具只归档不删除**（`active = False`），历史日志仍然读得懂。

### 3.3 `dingtalk.mcp.log`

`server_id`、`tool_name`、`arguments`、`response`、`duration`（秒，3 位小数）、`state`（`Success` / `Failed`）、`error`、`user_id`、`create_date`。写日志失败有兜底：`_log_call()` 用 try/except 吞掉异常，绝不因为日志写不进去而掩盖真实调用结果。所有文本字段都经 `_shorten()` 截断到 20,000 字符，避免话痨工具撑爆数据库。

---

## 四、协议客户端（`tools/mcp_client.py`）

钉钉 MCP 广场统一用 **Streamable HTTP** 传输，一次 HTTP 往返完成一对 JSON-RPC 2.0 消息。

```text
POST <endpoint>
Content-Type: application/json
Accept: application/json, text/event-stream

→ {"jsonrpc":"2.0","id":1,"method":"initialize","params":{...}}
← 200 application/json  或  text/event-stream（SSE）
```

客户端要点：

| 项 | 实现 |
| --- | --- |
| 握手 | `initialize` → `notifications/initialized`（无 id，服务端回 202 属正常） |
| 版本协商 | 依次尝试 `2025-06-18` → `2025-03-26` → `2024-11-05`；遇 `400` / `-32602` 自动降级重试 |
| 会话 | 从响应头取 `Mcp-Session-Id`，后续请求自动带上 |
| 会话过期 | 收到 `404` 时丢弃会话、重新 `initialize` 并重放一次（`MAX_ATTEMPTS = 2`，间隔 1 秒） |
| 响应解析 | `application/json` 直接取；`text/event-stream` 逐行解析 `data:` 帧 |
| 工具清单 | `tools/list`，最多翻 50 页（`MAX_TOOL_PAGES`） |
| 错误提示 | 按 HTTP 状态给中文可执行建议：400 地址不对、401 key 失效、403 未在广场开通、404 会话过期、405 不是 Streamable HTTP、429 限流 |

HTTP 提示文案集中在 `HTTP_HINTS` 常量里，二次开发改文案只改这一处。

---

## 五、权限与安全

- 三个模型全部只给 **`base.group_system`（系统管理员）** 读写，普通用户即使拿到菜单地址也会被拦。
- 界面上始终显示 `masked_url`（`key=***`），明文密钥只存在于 `server_url` / `api_key` 字段，需要列表不显示、报表不导出时把它们从视图里摘掉即可。
- `verify_ssl` 默认开启，仅在对接自签名测试网关时才建议关闭。
- 调用日志记录调用人（`user_id`），可用于审计「谁在什么时候调了钉钉的哪个能力」。

---

## 六、部署（本次实测的隔离环境）

为了不干扰生产库，本次在虚拟机上另建了一个 **独立 venv + 独立数据库 + 独立端口** 的测试实例。

| 项 | 值 |
| --- | --- |
| 虚拟环境 | `/opt/odoo-venv`（`python3 -m venv --system-site-packages`，Python 3.12.3） |
| 数据库 | `mcp_test`（owner `odoo`） |
| 端口 | `8071` |
| 配置 | `/etc/odoo/odoo-mcp-test.conf` |
| 数据目录 | `/var/lib/odoo-mcp-test` |
| 日志 | `/var/log/odoo/odoo-mcp-test.log` |
| 服务 | `odoo-mcp-test.service`（`ExecStart=/opt/odoo-venv/bin/python /usr/bin/odoo --config ...`） |

关键命令：

```bash
# 1) 建虚拟环境（复用系统已装的 Odoo 依赖）
sudo /usr/bin/python3 -m venv --system-site-packages /opt/odoo-venv
sudo chown -R odoo:odoo /opt/odoo-venv

# 2) 建库
sudo -u postgres createdb -O odoo mcp_test

# 3) 装模块（--stop-after-init 装完即退出）
sudo -u odoo /opt/odoo-venv/bin/python /usr/bin/odoo \
  -c /etc/odoo/odoo-mcp-test.conf -d mcp_test \
  -i odoo_dingtalk --without-demo=all --stop-after-init

# 4) 起服务
sudo systemctl enable --now odoo-mcp-test

# 5) 升级模块（改了代码之后）
sudo systemctl stop odoo-mcp-test
sudo -u odoo /opt/odoo-venv/bin/python /usr/bin/odoo \
  -c /etc/odoo/odoo-mcp-test.conf -d mcp_test -u odoo_dingtalk --stop-after-init
sudo systemctl start odoo-mcp-test
```

配置里额外加了 `load_language = zh_CN`，`data_dir` 与日志独立，`list_db = False` 关掉数据库选择页。

> 注意：`sudo -S` 从标准输入读密码时，不能再把 heredoc 喂给同一个命令（会被当成密码吞掉，配置文件里只剩一行密码明文）。正确做法是先写到 `/tmp`，再 `sudo cp` 到目标位置。

---

## 七、中文词条怎么落地（踩过的坑）

模块的 `i18n/zh_CN.po` 有 166 条词条。新库安装后中文没生效，排查过程记录如下，供以后照做：

1. `--load-language=zh_CN -u odoo_dingtalk`、`--i18n-overwrite` 都跑通了，但字段标签仍是英文；
2. `odoo i18n import -c ... -d ... -l zh_CN file.po` 返回 0，同样没写库；
3. 真正可用的是 **`TranslationImporter.load_file()` + `save(force_overwrite=True)`**：

```python
from odoo.tools.translate import TranslationImporter

ti = TranslationImporter(env.cr, verbose=False)
ti.load_file('/opt/odoo-addons/odoo_dingtalk/i18n/zh_CN.po', 'zh_CN')
ti.save(force_overwrite=True)     # 只 load 不 save 等于什么都没做
env.cr.commit()
```

4. 即便如此，被多个 `#:` 引用共用的 msgid（如 `Error`、`MCP Services`）只会命中第一条引用，其余记录仍是英文。最终采用**按 po 的 `#:` 引用逐条回写**的方式：`model:` 类词条用 `record.with_context(lang='zh_CN').write({field: value})`，`model_terms:` 类（视图 arch）用「英文 arch 里做字符串替换后再按 zh_CN 写回」。166 条词条、273 个引用全部命中。

结论：**以后给这个模块补中文，直接跑这套逐条回写的逻辑最稳**，不要指望 CLI 一条命令搞定。

顺带修了一处语义问题：调用日志的失败状态原来是 `Failed` 的旧译「错误信息」，读起来像「错误详情」字段；已把 `dingtalk.mcp.log.state` 的 selection 标签改为 `Failed`，中文「失败」，服务器状态的 `Error` 仍译「错误」。

---

## 八、测试结论（真实跑通记录）

### 8.1 后端（`odoo shell` + 本地假网关）

用标准库写的 MCP 假网关（监听 `127.0.0.1:18082`）模拟钉钉侧，逐项验证：

| 场景 | 结果 |
| --- | --- |
| 建配置、地址打码 | `masked = http://127.0.0.1:18082/mcp?key=***`，密钥不出现在打码串里 |
| 密钥分离填写 | 真实地址自动拼 `?key=***`，展示仍是 `***` |
| 测试连接 | `success`，`state=connected`，协议 `2025-06-18`，服务名 `fake-dingtalk-mcp 1.0.0` |
| 同步工具 | 新增 2 个：`send_text_message`、`list_conversations`，标题取 `annotations.title` |
| 调用工具 | 返回 `sent: hello from Odoo`，日志 `success`，耗时 0.053 s |
| 调用不存在的工具 | 抛 `UserError`，日志落 `error` 记录，不影响已有日志 |
| 跨模块入口 | `call_tool_for_company()` 正常；`get_tool_schema()` 返回入参 schema |
| 后台内嵌文档 | `guide_html` 3,277 字符、`technical_html` 3,684 字符，含「五分钟接入步骤」 |

### 8.2 前端（浏览器真机点击）

通过 SSH 隧道把 8071 映射到本机 `127.0.0.1:18071`，用 Edge 无头浏览器登录后台逐页验证：

| 页面 | 结果 |
| --- | --- |
| 登录 | 200，会话语言 `zh_CN` |
| MCP 服务列表 | 正常渲染，状态徽标「已连接」、工具数 2、最近检测时间 |
| 服务表单 | 状态栏四段（未连接/已连接/错误）、按钮组、只读连接信息、工具/日志/引导/技术说明四个页签 |
| MCP 工具 / 调用日志 | 列表正常，日志含成功与失败两种徽标、耗时、调用人 |
| 使用引导弹窗 | 完整中文 HTML，底部四个快捷按钮 |
| 试运行弹窗 | 选工具 → 自动生成入参骨架 → 改 JSON → 「调用工具」→ 结果显示 `sent: 这是一条来自 Odoo 后台的测试消息`，服务表单「调用次数」同步 +1 |

### 8.3 一个必须知道的环境坑

用 `http://<服务器IP>:8071` 直接访问时，后台会弹「哎呀！出错了」，技术细节是：

```
Error while loading "@web_tour/tour_helpers/tour_helpers_clipboard":
TypeError: Cannot read properties of undefined (reading 'writeText')
```

原因不在模块，而是**非安全上下文**：Chrome/Edge 只在 HTTPS 或 localhost 下提供 `navigator.clipboard`，Odoo 的 tour 帮助模块取不到就直接抛错，web client 捕获后弹通用错误框。三种解法任选：

1. 正式环境上 HTTPS（推荐，也是生产该有的样子）；
2. 通过 SSH 隧道用 `http://127.0.0.1:8071` 访问（本次截图就是这么做的）；
3. 临时加浏览器参数 `--unsafely-treat-insecure-origin-as-secure=http://<host>:<port>`。

---

## 九、给二次开发者的接口

在其他模块里调用钉钉能力，不需要碰 HTTP：

```python
# 用公司下第一个启用中的 MCP 配置调用某个工具
result = self.env['dingtalk.mcp.server'].call_tool_for_company(
    self.env.company.id,
    'send_text_message',
    {'text': '生产日报已生成'},
)

# 想按工具 schema 动态建表单，先拿 schema
schema = self.env['dingtalk.mcp.server'].get_tool_schema(
    self.env.company.id, 'send_text_message')
# => {'type': 'object', 'properties': {'text': {'type': 'string'}, ...}, 'required': ['text']}
```

需要指定某一条配置时传 `server_id`；需要串多个工具时先 `search()` 拿记录再 `record.call_tool(...)`，日志、耗时、错误处理都自动带上。

---

## 十、运维清单

| 动作 | 命令 / 位置 |
| --- | --- |
| 看服务状态 | `sudo systemctl status odoo-mcp-test` |
| 看业务日志 | `sudo tail -f /var/log/odoo/odoo-mcp-test.log` |
| 看调用记录 | 后台：设置 → 钉钉 → MCP 调用日志 |
| 重启 | `sudo systemctl restart odoo-mcp-test` |
| 备份数据库 | `sudo -u postgres pg_dump -Fc mcp_test > mcp_test_$(date +%F).dump` |
| 备份模块目录 | `sudo tar czf odoo_dingtalk_$(date +%F).tar.gz -C /opt/odoo-addons odoo_dingtalk` |
| 生产部署路径 | `/opt/odoo-addons/odoo_dingtalk`，配置 `/etc/odoo/odoo.conf`，端口 8069 |

已知限制与后续可做项：

- 代码级词条（弹窗标题、通知文案）在纯 CLI 导入场景下不一定即时生效，重启进程后再观察；界面字段与视图文案已全部中文；
- `mcp_client.CLIENT_INFO` 里的版本号仍是 `20.0.3.0.0`，下次发版一并同步；
- 工具调用目前是同步阻塞（受 `timeout` 限制），大批量调用建议走队列。

---

## 附：截图索引

| 文件 | 内容 |
| --- | --- |
| `screenshots/02-MCP服务列表.png` | 配置列表与连接状态 |
| `screenshots/03-MCP服务表单.png` | 表单全貌：按钮、连接信息、工具页签 |
| `screenshots/04-MCP工具列表.png` | 同步下来的工具 |
| `screenshots/05-调用日志列表.png` | 成功 / 失败日志 |
| `screenshots/06-使用引导向导.png` | 后台内嵌使用引导 |
| `screenshots/07-试运行调用向导.png` | 试运行弹窗填写入参 |
| `screenshots/11-试运行结果.png` | 调用成功返回结果 |
| `screenshots/10-技术说明页签.png` | 表单内技术说明（协议与示例） |
