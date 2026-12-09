# -*- coding: utf-8 -*-
"""In-backend documentation for the DingTalk MCP integration.

The strings below are rendered inside Odoo (form tabs and the usage guide
wizard) and are kept in Chinese on purpose: they are end user documentation,
not translatable user interface labels.
"""

MARKET_URL = "https://mcp.dingtalk.com"
ROBOT_MCP_URL = ("https://aihub.dingtalk.com/#/mcp-market/detail"
                 "?mcpId=9595&detailType=marketMcpDetail")

_GUIDE_HTML = """
<div class="o_dingtalk_mcp_guide" style="line-height:1.7">
  <h4>钉钉 MCP 是什么</h4>
  <p>MCP（Model Context Protocol）是让 AI 直接调用业务系统能力的开放协议。钉钉在
     <a href="https://mcp.dingtalk.com" target="_blank" rel="noopener">MCP 广场</a>
     上以「远程 MCP 服务」的形式发布了 100+ 项官方能力：机器人消息、工作通知、待办、日历、AI 表格、通讯录等。
     这些服务由钉钉云端托管，每个服务对应一个带密钥的
     <code>Streamable HTTP</code> 接入地址，不需要自己部署服务端。</p>
  <p>本模块把这类地址接进 Odoo：<b>一处配置、可测试、可同步工具清单、可在后台直接试调用</b>，
     其他模块也可以通过 Python 直接调用同一套能力。</p>

  <h4>五分钟接入步骤</h4>
  <ol>
    <li><b>取地址</b>：用企业管理员账号登录
        <a href="https://mcp.dingtalk.com" target="_blank" rel="noopener">钉钉 MCP 广场</a>，
        搜索要用的服务（例如「机器人消息」），进入详情页，在右侧「使用MCP」区域点击
        「获取MCP Server 配置」，复制 <b>StreamableHttp URL</b>。<br/>
        <span class="text-danger">务必复制完整地址，包含 <code>?key=</code> 参数，key 就是访问凭证。</span>
    </li>
    <li><b>填配置</b>：在「钉钉 → MCP 服务 → 新建」中，填写名称、公司，把上一步的地址粘贴到
        <b>MCP 接入地址</b>。如果只拿到服务地址和单独的 key，可以分开填「访问密钥」，
        系统会自动拼成 <code>地址?key=***</code>。</li>
    <li><b>测连通</b>：点击表单上方的「测试连接」。成功时状态变为<b>已连接</b>，
        并显示服务端名称与协商出的协议版本；失败时状态变为<b>错误</b>，
        「最近错误」会给出 HTTP 状态码与处理建议。</li>
    <li><b>同步工具</b>：点击「同步工具」，模块会调用 <code>tools/list</code>，
        把该服务暴露的工具（名称、说明、参数结构）落到「工具」页签。工具清单由钉钉侧决定，
        服务升级后重新点一次即可。</li>
    <li><b>试运行</b>：点击「试运行」，选一个工具，按参数结构填 JSON，点「调用工具」，
        返回结果与耗时都会显示在下方，并写入「调用日志」。</li>
  </ol>

  <h4>试运行参数怎么写</h4>
  <p>参数是一个 JSON 对象，键名与「工具」页签里参数结构的 <code>properties</code> 一致。
     切换工具时模块会自动生成一份带默认值的骨架，改掉占位内容即可。例如给群机器人发一条文本消息：</p>
  <pre>{
  "text": "今日需求评审会议已取消，请知悉"
}</pre>
  <p>不同服务的工具名与参数不同（机器人消息、工作通知、待办、日历各有一套），
     一律以同步后的「工具」页签为准，不要凭记忆硬填。</p>

  <h4>在代码里调用</h4>
  <p>其他模块可以直接复用同一份配置，无需关心 MCP 协议细节：</p>
  <pre>result = self.env['dingtalk.mcp.server'].sudo().call_tool_for_company(
    company_id=self.env.company.id,
    tool_name='send_message',          # 取自「工具」页签
    arguments={'text': '来自 Odoo 的消息'},
)</pre>
  <p>调用会自动记录到「调用日志」，便于排查是参数问题、权限问题还是钉钉侧限流。</p>

  <h4>常见问题</h4>
  <table class="table table-sm">
    <thead><tr><th style="width:38%">现象</th><th>原因与处理</th></tr></thead>
    <tbody>
      <tr><td>测试连接提示 401</td><td>地址里的 key 无效或已被重置。回广场重新复制，或在详情页「重置服务」后取新地址。</td></tr>
      <tr><td>测试连接提示 404</td><td>地址不完整（漏了 <code>?key=</code>）或服务已被删除、地址被重置。</td></tr>
      <tr><td>测试连接提示 405</td><td>复制的是别的形态的地址（例如 SSE / 网页地址），请重新复制 StreamableHttp URL。</td></tr>
      <tr><td>连接成功但工具列表为空</td><td>该服务在钉钉侧没有给当前组织开放能力，或权限范围不含目标资源。</td></tr>
      <tr><td>调用工具提示无权限</td><td>钉钉侧的应用可见范围 / 文档权限没有覆盖目标群、文档或日程。</td></tr>
      <tr><td>昨天还能用今天失效</td><td>广场侧执行了「重置服务」，旧地址作废；取新地址更新到本模块即可。</td></tr>
    </tbody>
  </table>

  <h4>安全提醒</h4>
  <ul>
    <li>接入地址里的 key 等同于密码，不要贴到群聊、工单或 Git 仓库；模块内以密码字段保存，界面默认打码。</li>
    <li>MCP 调用使用地址所属钉钉账号的身份与组织权限，能做什么取决于该账号的可见范围，建议用专门的服务账号生成地址。</li>
    <li>人员变动或地址泄露后，先在广场「重置服务」，再在本模块更新地址。</li>
  </ul>
</div>
"""

_TECHNICAL_HTML = """
<div class="o_dingtalk_mcp_tech" style="line-height:1.7">
  <h4>协议与传输</h4>
  <ul>
    <li>传输：<code>Streamable HTTP</code>（MCP 2025-06-18 规范），一次 HTTP 往返完成一对 JSON-RPC 2.0 消息。</li>
    <li>鉴权：凭证写在接入地址的 <code>key</code> 查询参数里，由钉钉网关校验；本模块不保存 corpId / appKey。</li>
    <li>调用顺序：<code>initialize</code> → <code>notifications/initialized</code> → <code>tools/list</code> → <code>tools/call</code>。</li>
    <li>会话：服务端在响应头返回 <code>Mcp-Session-Id</code>，后续请求必须带上；会话过期（HTTP 404）时模块会自动重建会话并重放一次。</li>
    <li>响应：可能是 <code>application/json</code>，也可能是 <code>text/event-stream</code>，两种都由客户端统一解析。</li>
  </ul>

  <h4>请求示例（可用来在有 curl 的机器上先验地址）</h4>
  <pre>curl -sS -X POST "https://mcp-gw.dingtalk.com/server/xxxx?key=yyyy" \\
  -H "Content-Type: application/json" \\
  -H "Accept: application/json, text/event-stream" \\
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize",
       "params":{"protocolVersion":"2025-06-18","capabilities":{},
                 "clientInfo":{"name":"curl","version":"1.0"}}}'</pre>
  <p>把返回的 <code>Mcp-Session-Id</code> 放到后续请求头里，再依次发
     <code>notifications/initialized</code>（无 id，期望 202）、<code>tools/list</code>、<code>tools/call</code> 即可。</p>

  <h4>字段说明</h4>
  <table class="table table-sm">
    <thead><tr><th style="width:32%">字段</th><th>含义</th></tr></thead>
    <tbody>
      <tr><td>MCP 接入地址</td><td>广场里复制的 StreamableHttp URL，形如 <code>https://mcp-gw.dingtalk.com/server/xxx?key=yyy</code>。地址里已带 key 时，「访问密钥」留空。</td></tr>
      <tr><td>访问密钥</td><td>只拿到地址与 key 分离时使用，保存后自动拼接，界面上打码显示。以密码字段落库，随记录导出时注意脱敏。</td></tr>
      <tr><td>钉钉用户 ID / 工号</td><td>可选请求头 <code>X-DingTalk-User-Id</code> / <code>X-DingTalk-User-Job-Number</code>，部分服务用它标识调用者身份，用于「以某人身份发消息」这类场景。</td></tr>
      <tr><td>超时（秒）</td><td>读取超时，默认 30。机器人消息、待办等写入类工具建议不低于 20 秒。</td></tr>
      <tr><td>校验 SSL 证书</td><td>仅内网代理或自签证书场景需要关闭，生产环境保持开启。</td></tr>
      <tr><td>协议版本</td><td>握手时协商出的版本，只读。客户端会按 2025-06-18 → 2025-03-26 → 2024-11-05 依次降级尝试。</td></tr>
      <tr><td>状态</td><td>未连接 / 已连接 / 错误。由「测试连接」「同步工具」的结果驱动，失败原因写在「最近错误」。</td></tr>
      <tr><td>工具</td><td>同步得到的工具清单：技术名（调用时用）、标题、说明、输入参数 JSON Schema。服务端下线某工具后会置为无效而不删除。</td></tr>
      <tr><td>调用日志</td><td>每次调用的入参、返回、耗时与结果，出参截断保存，用于定位问题。</td></tr>
    </tbody>
  </table>

  <h4>错误码</h4>
  <table class="table table-sm">
    <thead><tr><th style="width:22%">错误码</th><th>含义</th></tr></thead>
    <tbody>
      <tr><td>400 / -32602</td><td>请求不符合协议，或协议版本不被接受（客户端会自动降级重试）。</td></tr>
      <tr><td>401 / 403</td><td>key 无效，或当前账号/应用未被授权使用该 MCP 服务。</td></tr>
      <tr><td>404</td><td>地址不存在、地址被重置，或会话过期（会自动重建会话重试一次）。</td></tr>
      <tr><td>405</td><td>该地址不是 Streamable HTTP 端点。</td></tr>
      <tr><td>429</td><td>触发钉钉侧限流，稍后重试。</td></tr>
      <tr><td>-2</td><td>工具返回 <code>isError: true</code>，业务失败，看返回内容里的说明。</td></tr>
    </tbody>
  </table>

  <h4>实现位置</h4>
  <ul>
    <li><code>tools/mcp_client.py</code>：协议客户端（握手、会话、SSE 解析、分页、错误提示），只依赖 <code>requests</code>。</li>
    <li><code>models/dingtalk_mcp_server.py</code>：配置模型与业务动作（测试连接、同步工具、调用工具、写日志）。</li>
    <li><code>models/dingtalk_mcp_tool.py</code>：工具缓存；<code>models/dingtalk_mcp_log.py</code>：调用日志。</li>
    <li><code>wizard/dingtalk_mcp_call_wizard.py</code>：后台试运行；<code>wizard/dingtalk_mcp_guide_wizard.py</code>：使用引导。</li>
    <li><code>MCP-GUIDE.md</code>（仓库根目录）：同内容的可离线版本，含接入检查清单。</li>
  </ul>

  <h4>接口约定</h4>
  <ul>
    <li><code>call_tool(tool_name, arguments=None, log=True)</code>：记录级调用，失败抛 <code>UserError</code>。</li>
    <li><code>call_tool_for_company(company_id, tool_name, arguments=None, server_id=None)</code>：模型级调用，按公司取默认服务，供其他模块复用。</li>
    <li>调用是同步的，超时由配置决定；批量场景请放进 <code>ir.cron</code> 或独立的 <code>threading</code> 任务，不要放在 <code>write()</code> 之类的钩子里。</li>
  </ul>
</div>
"""


def _status_block(server):
    """Small summary shown on top of the guide when a server is known."""
    if not server:
        return ""
    state_label = {
        "draft": ("未连接", "secondary"),
        "connected": ("已连接", "success"),
        "error": ("错误", "danger"),
    }.get(server.state, (server.state, "secondary"))
    tool_count = len(server.tool_ids)
    last_check = server.last_check.strftime('%Y-%m-%d %H:%M') if server.last_check else '-'
    rows = [
        ("当前配置", server.display_name or "-"),
        ("状态", '<span class="badge text-bg-%s">%s</span>' % (state_label[1], state_label[0])),
        ("已同步工具", str(tool_count)),
        ("最近检查", last_check),
    ]
    cells = "".join(
        '<div class="col-6"><span class="text-muted">%s</span><br/><b>%s</b></div>' % (label, value)
        for label, value in rows
    )
    hint = ""
    if server.state == "error" and server.last_error:
        hint = ('<div class="alert alert-danger mt-2 mb-0">%s</div>'
                % (server.last_error or "").replace("<", "&lt;"))
    elif not tool_count:
        hint = ('<div class="alert alert-warning mt-2 mb-0">还没有同步工具：先点「测试连接」，'
                '连通后点「同步工具」。</div>')
    return """
    <div class="border rounded p-3 mb-3 bg-light">
      <div class="row g-2">%s</div>
      %s
    </div>""" % (cells, hint)


def guide_html(server=None):
    """Usage guide, optionally prefixed with the state of one configuration."""
    return _status_block(server) + _GUIDE_HTML


def technical_html(server=None):
    """Technical reference (protocol, fields, errors)."""
    return _TECHNICAL_HTML
