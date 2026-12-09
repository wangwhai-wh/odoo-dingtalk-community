# -*- coding: utf-8 -*-
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..tools.dingtalk_hr import DingTalkHr

_logger = logging.getLogger(__name__)


class HrDepartment(models.Model):
    _inherit = 'hr.department'

    dingtalk_id = fields.Integer(string='DingTalk Department ID', index=True)
    dingtalk_parent_id = fields.Integer(string='DingTalk Parent Department ID', index=True)

    @api.model
    def request_dingtalk_department_data(self, company_id):
        """Fetch all the departments from DingTalk (flat list, parents included)"""
        conf = self.env['dingtalk.setting'].sudo().get_setting_param(company_id)
        if not conf:
            raise UserError(_("Please configure the DingTalk application parameters first."))
        client = DingTalkHr(app_key=conf.app_key, app_secret=conf.app_secret)
        return client.get_department_list()

    @api.model
    def update_dingtalk_department_data(self, department_data, company_id):
        """Write the DingTalk departments into hr.department (create / update, then relink parents)"""
        department_list = department_data or []
        if not department_list:
            _logger.warning("No department received from DingTalk, skipping the update...")
            return
        department_model = self.env['hr.department'].sudo()
        existing = department_model.search([('company_id', '=', company_id)])
        # {dingtalk department id: odoo department id}
        dept_map = {dept.dingtalk_id: dept.id for dept in existing if dept.dingtalk_id}

        to_create = []
        for data in department_list:
            dingtalk_id, name = data.get('id'), data.get('name')
            if not dingtalk_id or not name:
                continue
            values = {
                'company_id': company_id,
                'name': name,
                'dingtalk_id': dingtalk_id,
                'dingtalk_parent_id': (data.get('parent_id') or data.get('parentid')) or False,
            }
            if dingtalk_id in dept_map:
                department_model.browse(dept_map[dingtalk_id]).write(values)
            else:
                to_create.append(values)
        if to_create:
            created = department_model.create(to_create)
            dept_map.update({dept.dingtalk_id: dept.id for dept in created})

        # Link parents once every department exists, otherwise a child may precede its parent
        for data in department_list:
            dingtalk_id = data.get('id')
            parent_id = data.get('parent_id') or data.get('parentid')
            if not dingtalk_id or not parent_id:
                continue
            local_id, local_parent_id = dept_map.get(dingtalk_id), dept_map.get(parent_id)
            if local_id and local_parent_id and local_id != local_parent_id:
                department_model.browse(local_id).write({'parent_id': local_parent_id})
        _logger.info("DingTalk departments synchronized: %s processed.", len(department_list))
