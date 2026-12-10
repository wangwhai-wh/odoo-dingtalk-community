# -*- coding: utf-8 -*-
"""DingTalk MCP server configuration and business actions.

A record of this model is one MCP endpoint copied from the DingTalk MCP market
(``https://mcp-gw.dingtalk.com/server/xxx?key=yyy``). It knows how to test the
connection, synchronize the tool list and call a tool, and every call is logged.
"""
import json
import logging
import time
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..tools import mcp_docs
from ..tools.mcp_client import DingTalkMCPClient, MCPError, format_tool_result

_logger = logging.getLogger(__name__)

#: Keys stored in the call log are truncated, a chatty tool must not fill the database
MAX_LOG_TEXT = 20000


def _shorten(text, limit=MAX_LOG_TEXT):
    text = text or ''
    return text if len(text) <= limit else text[:limit] + '\n... (truncated)'


class DingtalkMcpServer(models.Model):
    _name = 'dingtalk.mcp.server'
    _description = 'DingTalk MCP Server'
    _order = 'sequence, name'
    _rec_name = 'name'

    name = fields.Char(string='Name', required=True)
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(string='Active', default=True)
    company_id = fields.Many2one('res.company', string='Company', required=True,
                                 default=lambda self: self.env.company)

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    server_url = fields.Char(
        string='MCP Endpoint', required=True,
        help="Streamable HTTP endpoint copied from the DingTalk MCP market, "
             "for instance https://mcp-gw.dingtalk.com/server/xxxx?key=yyyy. "
             "The key is the access credential: keep the full address.")
    api_key = fields.Char(
        string='Access Key',
        help="Only when the market gives the key apart from the address. "
             "It is appended as the key query parameter and never displayed in clear.")
    user_id_header = fields.Char(
        string='DingTalk User ID',
        help="Optional X-DingTalk-User-Id header, some services use it to identify the caller.")
    job_number_header = fields.Char(
        string='DingTalk Job Number',
        help="Optional X-DingTalk-User-Job-Number header.")
    timeout = fields.Integer(string='Timeout (s)', default=30)
    verify_ssl = fields.Boolean(string='Verify SSL Certificate', default=True)

    state = fields.Selection([
        ('draft', 'Not Connected'),
        ('connected', 'Connected'),
        ('error', 'Error'),
    ], string='Status', default='draft', readonly=True, copy=False)
    last_check = fields.Datetime(string='Last Check', readonly=True, copy=False)
    last_error = fields.Text(string='Last Error', readonly=True, copy=False)
    protocol_version = fields.Char(string='Protocol Version', readonly=True, copy=False)
    server_name = fields.Char(string='Server Name', readonly=True, copy=False)
    server_version = fields.Char(string='Server Version', readonly=True, copy=False)
    instructions = fields.Text(string='Server Instructions', readonly=True, copy=False)

    masked_url = fields.Char(string='Endpoint (masked)', compute='_compute_masked_url')
    tool_ids = fields.One2many('dingtalk.mcp.tool', 'server_id', string='Tools')
    tool_count = fields.Integer(string='Number of Tools', compute='_compute_counts')
    log_ids = fields.One2many('dingtalk.mcp.log', 'server_id', string='Call Logs')
    log_count = fields.Integer(string='Calls', compute='_compute_counts')

    guide_html = fields.Html(string='Usage Guide', compute='_compute_guide_html',
                             sanitize=False)
    technical_html = fields.Html(string='Technical Notes', compute='_compute_technical_html',
                                 sanitize=False)

    # ------------------------------------------------------------------
    # Constraints / computes
    # ------------------------------------------------------------------
    @api.constrains('server_url')
    def _check_server_url(self):
        for record in self:
            url = (record.server_url or '').strip()
            if url and not url.startswith(('http://', 'https://')):
                raise ValidationError(_("The MCP endpoint must start with http:// or https://."))

    @api.depends('tool_ids', 'log_ids')
    def _compute_counts(self):
        for record in self:
            record.tool_count = len(record.tool_ids)
            record.log_count = len(record.log_ids)

    @api.depends('server_url', 'api_key')
    def _compute_masked_url(self):
        for record in self:
            record.masked_url = record._get_masked_url()

    def _compute_guide_html(self):
        for record in self:
            record.guide_html = mcp_docs.guide_html(record if record.id else None)

    def _compute_technical_html(self):
        for record in self:
            record.technical_html = mcp_docs.technical_html()

    # ------------------------------------------------------------------
    # Endpoint helpers
    # ------------------------------------------------------------------
    def _get_endpoint_url(self):
        """Return the endpoint, appending the access key when it is stored apart."""
        self.ensure_one()
        url = (self.server_url or '').strip()
        if not url:
            raise UserError(_("Please fill the MCP endpoint first."))
        key = (self.api_key or '').strip()
        if not key:
            return url
        parsed = urlparse(url)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        if query.get('key'):
            return url
        query['key'] = key
        return urlunparse(parsed._replace(query=urlencode(query)))

    def _get_masked_url(self):
        """Return the endpoint with the access key replaced by asterisks.

        The mask is inserted literally, so it must not go through
        ``urlencode`` which would render it as ``%2A%2A%2A``.
        """
        self.ensure_one()
        try:
            url = self._get_endpoint_url()
        except UserError:
            return ''
        parsed = urlparse(url)
        pairs = parse_qsl(parsed.query, keep_blank_values=True)
        if not any(name == 'key' for name, _value in pairs):
            return url
        query = '&'.join(
            '%s=***' % name if name == 'key' else '%s=%s' % (name, quote(value, safe=''))
            for name, value in pairs
        )
        return urlunparse(parsed._replace(query=query))

    def _get_client(self):
        self.ensure_one()
        headers = {}
        if self.user_id_header:
            headers['X-DingTalk-User-Id'] = self.user_id_header.strip()
        if self.job_number_header:
            headers['X-DingTalk-User-Job-Number'] = self.job_number_header.strip()
        return DingTalkMCPClient(
            self._get_endpoint_url(),
            timeout=self.timeout or 30,
            verify=self.verify_ssl,
            headers=headers,
        )

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_test_connection(self):
        """Handshake with the endpoint, remember the negotiated protocol and server info."""
        self.ensure_one()
        client = None
        try:
            client = self._get_client()
            result = client.initialize()
        except MCPError as exc:
            self.write({'state': 'error', 'last_error': _shorten(str(exc), 4000),
                        'last_check': fields.Datetime.now()})
            _logger.warning("DingTalk MCP connection test failed for %s: %s", self.display_name, exc)
            return self._notify(_("Connection Failed"), str(exc), 'danger')
        except Exception as exc:  # noqa: BLE001 - surface anything to the user
            self.write({'state': 'error', 'last_error': _shorten(str(exc), 4000),
                        'last_check': fields.Datetime.now()})
            _logger.exception("Unexpected error while testing the MCP endpoint %s", self.display_name)
            return self._notify(_("Connection Failed"), str(exc), 'danger')
        finally:
            if client is not None:
                client.close()

        server_info = result.get('serverInfo') or {}
        self.write({
            'state': 'connected',
            'last_error': False,
            'last_check': fields.Datetime.now(),
            'protocol_version': result.get('protocolVersion') or '',
            'server_name': server_info.get('name') or '',
            'server_version': server_info.get('version') or '',
            'instructions': result.get('instructions') or False,
        })
        message = _("Connected to %(name)s %(version)s (protocol %(protocol)s).",
                    name=server_info.get('name') or _("the MCP server"),
                    version=server_info.get('version') or '',
                    protocol=result.get('protocolVersion') or '')
        if not self.tool_count:
            message += ' ' + _("Synchronize the tools to see what this server exposes.")
        return self._notify(_("Connection Successful"), message, 'success')

    def action_sync_tools(self):
        """Read ``tools/list`` and store the tool definitions."""
        self.ensure_one()
        client = None
        try:
            client = self._get_client()
            result = client.initialize()
            tools = client.list_tools()
        except MCPError as exc:
            self.write({'state': 'error', 'last_error': _shorten(str(exc), 4000),
                        'last_check': fields.Datetime.now()})
            _logger.warning("DingTalk MCP tool synchronization failed for %s: %s",
                            self.display_name, exc)
            return self._notify(_("Synchronization Failed"), str(exc), 'danger')
        except Exception as exc:  # noqa: BLE001
            self.write({'state': 'error', 'last_error': _shorten(str(exc), 4000),
                        'last_check': fields.Datetime.now()})
            _logger.exception("Unexpected error while synchronizing the MCP tools of %s",
                              self.display_name)
            return self._notify(_("Synchronization Failed"), str(exc), 'danger')
        finally:
            if client is not None:
                client.close()

        tool_model = self.env['dingtalk.mcp.tool'].sudo()
        existing = {tool.name: tool for tool in self.tool_ids}
        seen = set()
        created, updated = 0, 0
        for item in tools:
            name = (item.get('name') or '').strip()
            if not name:
                continue
            seen.add(name)
            annotations = item.get('annotations') or {}
            schema = item.get('inputSchema') or {}
            values = {
                'title': annotations.get('title') or item.get('title') or name,
                'description': item.get('description') or False,
                'input_schema': json.dumps(schema, ensure_ascii=False, indent=2),
            }
            if name in existing:
                existing[name].write(values)
                updated += 1
            else:
                tool_model.create(dict(values, server_id=self.id, name=name))
                created += 1
        # tools removed from the server are archived, not deleted: logs stay readable
        obsolete = [tool for name, tool in existing.items() if name not in seen and tool.active]
        if obsolete:
            tool_model.browse([tool.id for tool in obsolete]).write({'active': False})

        server_info = result.get('serverInfo') or {}
        self.write({
            'state': 'connected',
            'last_error': False,
            'last_check': fields.Datetime.now(),
            'protocol_version': result.get('protocolVersion') or '',
            'server_name': server_info.get('name') or '',
            'server_version': server_info.get('version') or '',
        })
        message = _("%(created)s tool(s) added, %(updated)s updated.", created=created, updated=updated)
        if obsolete:
            message += ' ' + _("%(count)s no longer exposed and archived.", count=len(obsolete))
        if not seen:
            message += ' ' + _("The server exposed no tool at all, check the permissions on DingTalk side.")
        return self._notify(_("Tools Synchronized"), message,
                            'success' if seen else 'warning')

    def action_call_tool(self):
        """Open the playground wizard to call one of the synchronized tools."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Try a MCP Tool'),
            'res_model': 'dingtalk.mcp.call.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_server_id': self.id},
        }

    def action_open_guide(self):
        """Open the usage guide, prefilled with this configuration."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('MCP Usage Guide'),
            'res_model': 'dingtalk.mcp.guide.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_server_id': self.id},
        }

    # ------------------------------------------------------------------
    # Tool calls
    # ------------------------------------------------------------------
    def call_tool(self, tool_name, arguments=None, log=True):
        """Call one tool and return the raw ``tools/call`` result.

        :param str tool_name: technical tool name, as stored on ``dingtalk.mcp.tool``
        :param dict arguments: JSON serializable arguments of the tool
        :param bool log: write a ``dingtalk.mcp.log`` row (default True)
        :raises UserError: when the transport fails or the tool reports an error
        """
        self.ensure_one()
        if not tool_name:
            raise UserError(_("A tool name is required."))
        arguments = arguments or {}
        started = time.time()
        payload = json.dumps(arguments, ensure_ascii=False)
        try:
            client = self._get_client()
            try:
                client.initialize()
                result = client.call_tool(tool_name, arguments)
            finally:
                client.close()
        except MCPError as exc:
            if log:
                self._log_call(tool_name, payload, False, str(exc), time.time() - started)
            raise UserError(_("The MCP tool %(tool)s failed: %(error)s",
                              tool=tool_name, error=exc)) from exc
        except Exception as exc:  # noqa: BLE001
            if log:
                self._log_call(tool_name, payload, False, str(exc), time.time() - started)
            raise UserError(_("The MCP tool %(tool)s failed: %(error)s",
                              tool=tool_name, error=exc)) from exc
        if log:
            self._log_call(tool_name, payload, True, format_tool_result(result),
                           time.time() - started)
        return result

    @api.model
    def call_tool_for_company(self, company_id, tool_name, arguments=None, server_id=None):
        """Convenience entry point for other modules: use the default server of a company."""
        domain = [('company_id', '=', company_id), ('active', '=', True)]
        if server_id:
            domain.append(('id', '=', server_id))
        server = self.sudo().search(domain, limit=1)
        if not server:
            raise UserError(_("No active DingTalk MCP server is configured for this company."))
        return server.call_tool(tool_name, arguments)

    @api.model
    def get_tool_schema(self, company_id, tool_name):
        """Return the JSON schema of a tool, useful to build a form on top of it."""
        server = self.sudo().search([('company_id', '=', company_id), ('active', '=', True)], limit=1)
        if not server:
            raise UserError(_("No active DingTalk MCP server is configured for this company."))
        tool = server.tool_ids.filtered(lambda t: t.name == tool_name and t.active)[:1]
        if not tool:
            raise UserError(_("The tool %s is not synchronized on this configuration.") % tool_name)
        try:
            return json.loads(tool.input_schema or '{}')
        except ValueError:
            return {}

    def _log_call(self, tool_name, arguments, success, response, duration, error=None):
        """Store one call, never let a logging failure hide the real result."""
        self.ensure_one()
        try:
            self.env['dingtalk.mcp.log'].sudo().create({
                'server_id': self.id,
                'tool_name': tool_name,
                'arguments': _shorten(arguments),
                'response': _shorten(response),
                'duration': round(duration, 3),
                'state': 'success' if success else 'error',
                'error': _shorten(error or (None if success else response)),
            })
        except Exception:  # noqa: BLE001
            _logger.exception("Unable to store the MCP call log of %s", self.display_name)

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------
    def _notify(self, title, message, level='success'):
        """Notification action that also reopens the form, so the new status shows at once."""
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title,
                'message': message,
                'type': level,
                'sticky': level == 'danger',
                'next': {
                    'type': 'ir.actions.act_window',
                    'name': self.display_name,
                    'res_model': self._name,
                    'res_id': self.id,
                    'view_mode': 'form',
                    'target': 'current',
                },
            },
        }
