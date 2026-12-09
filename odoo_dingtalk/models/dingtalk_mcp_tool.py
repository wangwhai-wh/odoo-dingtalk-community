# -*- coding: utf-8 -*-
from odoo import fields, models


class DingtalkMcpTool(models.Model):
    _name = 'dingtalk.mcp.tool'
    _description = 'DingTalk MCP Tool'
    _order = 'server_id, name'

    server_id = fields.Many2one('dingtalk.mcp.server', string='MCP Server', required=True,
                                ondelete='cascade', index=True)
    name = fields.Char(string='Tool Name', required=True,
                       help="Technical name sent to the MCP server, it is what tools/call expects.")
    title = fields.Char(string='Title')
    description = fields.Text(string='Description')
    input_schema = fields.Text(string='Input Schema',
                               help="JSON schema of the tool arguments, as published by the MCP server.")
    active = fields.Boolean(string='Active', default=True,
                            help="Unchecked when the tool disappears from the server tool list.")
    company_id = fields.Many2one(related='server_id.company_id', store=True, index=True)
