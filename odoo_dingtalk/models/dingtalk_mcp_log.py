# -*- coding: utf-8 -*-
from odoo import fields, models


class DingtalkMcpLog(models.Model):
    _name = 'dingtalk.mcp.log'
    _description = 'DingTalk MCP Call Log'
    _order = 'create_date desc, id desc'

    server_id = fields.Many2one('dingtalk.mcp.server', string='MCP Server', required=True,
                                ondelete='cascade', index=True)
    company_id = fields.Many2one(related='server_id.company_id', store=True, index=True)
    tool_name = fields.Char(string='Tool')
    arguments = fields.Text(string='Arguments')
    response = fields.Text(string='Response')
    duration = fields.Float(string='Duration (s)', digits=(6, 3))
    state = fields.Selection([('success', 'Success'), ('error', 'Failed')],
                             string='Status', default='success')
    error = fields.Text(string='Error')
    user_id = fields.Many2one('res.users', string='Called By', readonly=True,
                              default=lambda self: self.env.user)
