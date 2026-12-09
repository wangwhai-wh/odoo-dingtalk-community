# -*- coding: utf-8 -*-
import logging

from odoo import _, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class DingtalkDepartmentWizard(models.TransientModel):
    _name = 'dingtalk.department.synchronous.wizard'
    _description = "DingTalk Department Synchronization Wizard"

    company_id = fields.Many2one('res.company', string="Company to Synchronize", required=True,
                                 default=lambda self: self.env.company)

    def on_synchronous(self):
        """Synchronize all the departments immediately"""
        try:
            department_data = self.env['hr.department'].request_dingtalk_department_data(self.company_id.id)
            self.env['hr.department'].update_dingtalk_department_data(department_data, self.company_id.id)
        except Exception as exc:
            _logger.exception("Unable to synchronize the DingTalk departments")
            raise ValidationError(
                (_("Unable to synchronize the DingTalk departments: %s") % exc)
            ) from exc
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'title': _("Synchronization Result"),
                'message': _("The DingTalk departments have been synchronized."),
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
