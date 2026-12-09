# -*- coding: utf-8 -*-
import json
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..tools.mcp_client import default_arguments_from_schema, format_tool_result

_logger = logging.getLogger(__name__)


class DingtalkMcpCallWizard(models.TransientModel):
    _name = 'dingtalk.mcp.call.wizard'
    _description = 'DingTalk MCP Tool Call'

    server_id = fields.Many2one(
        'dingtalk.mcp.server', string='MCP Server', required=True,
        default=lambda self: self.env.context.get('default_server_id'))
    tool_id = fields.Many2one(
        'dingtalk.mcp.tool', string='Tool',
        domain="[('server_id', '=', server_id), ('active', '=', True)]")
    tool_name = fields.Char(string='Tool Name', required=True,
                            help="Technical name used by tools/call, prefilled from the tool list.")
    arguments = fields.Text(string='Arguments (JSON)', default='{}')
    result = fields.Text(string='Result', readonly=True)
    error = fields.Text(string='Error', readonly=True)

    @api.onchange('server_id')
    def _onchange_server_id(self):
        self.tool_id = False
        self.tool_name = False
        self.arguments = '{}'
        self.result = False
        self.error = False

    @api.onchange('tool_id')
    def _onchange_tool_id(self):
        if not self.tool_id:
            return
        self.tool_name = self.tool_id.name
        try:
            schema = json.loads(self.tool_id.input_schema or '{}')
        except ValueError:
            schema = {}
        self.arguments = json.dumps(default_arguments_from_schema(schema),
                                    ensure_ascii=False, indent=2)

    def action_call(self):
        """Call the tool and stay on the form, so the result can be read and copied."""
        self.ensure_one()
        try:
            arguments = json.loads(self.arguments or '{}')
        except ValueError as exc:
            self.write({'error': _("The arguments are not valid JSON: %s") % exc, 'result': False})
            return self._reopen()
        if not isinstance(arguments, dict):
            self.write({'error': _("The arguments must be a JSON object, for instance {}."),
                        'result': False})
            return self._reopen()
        try:
            result = self.server_id.call_tool(self.tool_name, arguments)
        except UserError as exc:
            # the call log already holds the error, show it in the dialog instead of a popup
            self.write({'error': str(exc), 'result': False})
            return self._reopen()
        self.write({'result': format_tool_result(result) or _("(the tool returned no content)"),
                    'error': False})
        return self._reopen()

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Try a MCP Tool'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': self.env.context,
        }
