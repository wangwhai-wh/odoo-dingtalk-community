# -*- coding: utf-8 -*-
from odoo import _, fields, models

from ..tools import mcp_docs


class DingtalkMcpGuideWizard(models.TransientModel):
    _name = 'dingtalk.mcp.guide.wizard'
    _description = 'DingTalk MCP Usage Guide'

    server_id = fields.Many2one(
        'dingtalk.mcp.server', string='MCP Server',
        default=lambda self: self.env.context.get('default_server_id'))
    content = fields.Html(string='Guide', compute='_compute_content', sanitize=False)

    def _compute_content(self):
        for record in self:
            record.content = mcp_docs.guide_html(record.server_id or None)

    def action_open_market(self):
        """Open the DingTalk MCP market in a new browser tab."""
        return {
            'type': 'ir.actions.act_url',
            'url': mcp_docs.MARKET_URL,
            'target': 'new',
        }

    def action_create_server(self):
        """Create an empty configuration and open it, the fastest path from the guide."""
        server = self.env['dingtalk.mcp.server'].create({
            'name': _('DingTalk MCP'),
            'company_id': self.env.company.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('MCP Server'),
            'res_model': 'dingtalk.mcp.server',
            'res_id': server.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_open_servers(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('MCP Services'),
            'res_model': 'dingtalk.mcp.server',
            'view_mode': 'list,form',
            'target': 'current',
        }
