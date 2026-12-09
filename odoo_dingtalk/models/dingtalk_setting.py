# -*- coding: utf-8 -*-
from odoo import fields, models


class DingtalkSetting(models.Model):
    _name = 'dingtalk.setting'
    _description = 'DingTalk Application Configuration'

    active = fields.Boolean('Active', default=True)
    company_id = fields.Many2one('res.company', string="Company", required=True,
                                 default=lambda self: self.env.company)
    name = fields.Char(string="Enterprise Name", required=True)
    corp_id = fields.Char(string="Enterprise Corp ID", required=True)
    agent_id = fields.Char(string="Agent ID", required=True)
    app_key = fields.Char(string="App Key", required=True)
    app_secret = fields.Char(string="App Secret", required=True)

    is_create_dingtalk_user = fields.Boolean(string="Create Users")
    dingtalk_default_passwd = fields.Char(string="Default Password")
    is_get_emp_avatar = fields.Boolean(string="Use DingTalk Avatar")
    description = fields.Text(string="Notes")

    # MCP services are configured apart: they are cloud hosted endpoints with their own key
    mcp_server_count = fields.Integer(string="MCP Services", compute='_compute_mcp_server_count')

    def _compute_mcp_server_count(self):
        for record in self:
            record.mcp_server_count = self.env['dingtalk.mcp.server'].search_count([
                ('company_id', '=', record.company_id.id),
            ]) if record.company_id else 0

    def action_open_mcp_servers(self):
        """Jump from the application configuration to the MCP services of the same company."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'MCP Services',
            'res_model': 'dingtalk.mcp.server',
            'view_mode': 'list,form',
            'domain': [('company_id', '=', self.company_id.id)],
            'context': {'default_company_id': self.company_id.id},
        }

    def get_setting_param(self, company_id):
        """Return the DingTalk configuration of the given company"""
        return self.search([('company_id', '=', company_id), ('active', '=', True)], limit=1)
