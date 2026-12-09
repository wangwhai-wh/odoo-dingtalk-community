# -*- coding: utf-8 -*-
import logging
import threading

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Process level flag, to avoid triggering several synchronizations at once
_sync_running = False
_sync_lock = threading.Lock()


class DingtalkEmployeeWizard(models.TransientModel):
    _name = 'dingtalk.employee.synchronous.wizard'
    _description = "DingTalk Employee Synchronization Wizard"

    company_id = fields.Many2one('res.company', string="Company", required=True,
                                 default=lambda self: self.env.company)

    def on_synchronous(self):
        """Synchronize now: the employee data is fetched in a background thread, the form returns at once"""
        global _sync_running
        with _sync_lock:
            if _sync_running:
                raise UserError(_("A synchronization is already running in the background, "
                                  "please check the employees afterwards."))
            _sync_running = True

        def _reset_flag():
            global _sync_running
            with _sync_lock:
                _sync_running = False

        try:
            self.env['hr.employee']._run_in_background(
                '_sync_dingtalk_employee_data', self.company_id.id, on_done=_reset_flag)
        except Exception as exc:
            _reset_flag()
            raise UserError(
                (_("Unable to start the DingTalk employee synchronization: %s") % exc)
            ) from exc

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'title': _("DingTalk Synchronization"),
                'message': _("The employee data is being synchronized in the background, "
                             "please check the employees afterwards."),
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
