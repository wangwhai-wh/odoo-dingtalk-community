# -*- coding: utf-8 -*-
import logging
import threading

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import BinaryBytes

from ..tools.dingtalk_hr import DingTalkHr, as_bool, as_int_list

_logger = logging.getLogger(__name__)


def fetch_url_content(url, timeout=10):
    """Download the content of an URL, return False on failure"""
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.content or False
    except requests.exceptions.RequestException as exc:
        _logger.warning("Unable to download DingTalk resource %s: %s", url, exc)
        return False


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    job_number = fields.Char(string="Employee Number", index=True)
    dingtalk_id = fields.Char(string='DingTalk User ID', index=True)
    dingtalk_avatar_url = fields.Char(string='DingTalk Avatar URL')
    dingtalk_avatar_synced_url = fields.Char(string='Synchronized Avatar URL', readonly=True)
    dingtalk_department_ids = fields.Many2many(
        'hr.department', 'hr_employee_and_wechat_department_rel', string='DingTalk Departments')
    dingtalk_active = fields.Boolean(string='Active Status')
    dingtalk_admin = fields.Boolean(string='Enterprise Administrator')
    dingtalk_boss = fields.Boolean(string='Enterprise Owner')
    dingtalk_leader = fields.Boolean(string='Department Leader')
    dingtalk_exclusive_account = fields.Boolean(string='Exclusive Account')

    # ------------------------------------------------------------------
    # Data fetching / writing
    # ------------------------------------------------------------------
    @api.model
    def request_dingtalk_employee_data(self, company_id):
        """Walk through the departments and fetch their employees from DingTalk

        An employee belonging to several departments is returned by every one of
        them, so the pages are merged by userid before being written: otherwise the
        last department read would overwrite the department list of the previous one.
        """
        conf = self.env['dingtalk.setting'].sudo().get_setting_param(company_id)
        if not conf:
            raise UserError(_("Please configure the DingTalk application parameters first."))
        client = DingTalkHr(app_key=conf.app_key, app_secret=conf.app_secret)
        departments = self.env['hr.department'].search([
            ('company_id', '=', company_id),
            ('dingtalk_id', '!=', False),
        ])
        merged = {}
        for department in departments:
            _logger.info("Fetching the employees of department [%s] from DingTalk...", department.name)
            for data in client.get_user_list(dept_id=department.dingtalk_id):
                userid = data.get('userid')
                if not userid:
                    continue
                dept_ids = as_int_list(data.get('dept_id_list')) or [department.dingtalk_id]
                if userid in merged:
                    known = merged[userid].setdefault('dept_id_list', [])
                    known.extend([x for x in dept_ids if x not in known])
                else:
                    data['dept_id_list'] = list(dept_ids)
                    merged[userid] = data
        if merged:
            self.update_department_emp_list(list(merged.values()), company_id)

    def update_department_emp_list(self, employee_list, company_id):
        """Write the DingTalk employees into hr.employee (create / update)"""
        if not employee_list:
            _logger.warning("No employee received from DingTalk, skipping the synchronization...")
            return
        employee_model = self.env['hr.employee'].sudo()
        department_model = self.env['hr.department'].sudo()

        employee_map = {
            emp.dingtalk_id: emp.id
            for emp in employee_model.search([('company_id', '=', company_id)])
            if emp.dingtalk_id
        }
        dept_map = {
            dept.dingtalk_id: dept.id
            for dept in department_model.search([('company_id', '=', company_id)])
            if dept.dingtalk_id
        }

        to_create, to_update = [], []
        for data in employee_list:
            dingtalk_id, name = data.get('userid'), data.get('name')
            if not dingtalk_id or not name:
                _logger.warning("DingTalk employee without userid or name, skipped: %s", data)
                continue
            dept_ids = [dept_map[x] for x in as_int_list(data.get('dept_id_list')) if x in dept_map]
            values = {
                'company_id': company_id,
                'name': name,
                'dingtalk_id': dingtalk_id,
                'job_title': data.get('title') or False,
                'job_number': data.get('job_number') or False,
                'department_id': dept_ids[0] if dept_ids else False,
                'work_email': data.get('email') or data.get('org_email') or False,
                'work_phone': data.get('telephone') or False,
                'mobile_phone': data.get('mobile') or False,
                'dingtalk_avatar_url': data.get('avatar') or False,
                'dingtalk_active': as_bool(data.get('active')),
                'dingtalk_admin': as_bool(data.get('admin')),
                'dingtalk_boss': as_bool(data.get('boss')),
                'dingtalk_leader': as_bool(data.get('leader')),
                'dingtalk_exclusive_account': as_bool(data.get('exclusive_account')),
                'dingtalk_department_ids': [(6, 0, dept_ids)],
            }
            if dingtalk_id in employee_map:
                to_update.append((employee_map[dingtalk_id], values))
            else:
                to_create.append(values)

        for emp_id, values in to_update:
            employee_model.browse(emp_id).write(values)
        if to_create:
            employee_model.create(to_create)
        _logger.info("DingTalk employees synchronized: %s updated, %s created.",
                     len(to_update), len(to_create))

    # ------------------------------------------------------------------
    # Users and avatars
    # ------------------------------------------------------------------
    @api.model
    def create_employee_user(self, company_id, get_emp_avatar=True):
        """Create the Odoo users of the employees and synchronize their avatar, as configured"""
        conf = self.env['dingtalk.setting'].sudo().get_setting_param(company_id)
        if not conf:
            raise UserError(_("Please configure the DingTalk application parameters first."))
        if conf.is_create_dingtalk_user and conf.dingtalk_default_passwd:
            self.create_res_users(company_id, conf.dingtalk_default_passwd)
        if conf.is_get_emp_avatar and get_emp_avatar:
            self.get_emp_dingtalk_avatar(company_id)

    def get_emp_dingtalk_avatar(self, company_id, force=False):
        """Use the DingTalk avatar as employee picture; unchanged avatars are skipped"""
        employees = self.search([
            ('company_id', '=', company_id),
            ('dingtalk_avatar_url', '!=', False),
        ], order='id')
        count = 0
        for emp in employees:
            if not force and emp.dingtalk_avatar_synced_url == emp.dingtalk_avatar_url:
                continue
            raw = fetch_url_content(emp.dingtalk_avatar_url)
            if not raw:
                continue
            # Odoo 20 binary fields expect a BinaryValue, a base64 string is not accepted anymore
            emp.image_1920 = BinaryBytes(raw, filename=f"dingtalk-{emp.dingtalk_id or emp.id}.png")
            emp.dingtalk_avatar_synced_url = emp.dingtalk_avatar_url
            count += 1
        _logger.info("DingTalk avatars synchronized: %s updated.", count)

    @api.model
    def create_res_users(self, company_id, default_password):
        """
        Create an Odoo user for every employee of the company that has no user yet:
        1. only employees without user_id but with a mobile phone
        2. the mobile phone is used as login
        3. the configured default password is used
        4. the employee is bound to the created user
        """
        user_model = self.env['res.users'].sudo()
        employees = self.search([
            ('company_id', '=', company_id),
            ('user_id', '=', False),
            ('mobile_phone', '!=', False),
        ])
        if not employees:
            _logger.info("No employee requires a user.")
            return user_model.browse()

        mobiles = [m.strip() for m in employees.mapped('mobile_phone') if m and m.strip()]
        existing_logins = set(user_model.search([('login', 'in', mobiles)]).mapped('login'))
        user_group = self.env.ref('base.group_user')
        created_users = user_model.browse()
        for emp in employees:
            login = (emp.mobile_phone or '').strip()
            if not login or login in existing_logins:
                _logger.warning("Login %s already exists or is empty, employee %s skipped", login, emp.name)
                continue
            user = user_model.create({
                'name': emp.name,
                'login': login,
                'password': default_password,
                'company_id': company_id,
                'company_ids': [(6, 0, [company_id])],
                # since Odoo 19, res.users.groups_id is named group_ids
                'group_ids': [(6, 0, [user_group.id])],
                'dingtalk_user_id': emp.dingtalk_id,
            })
            emp.user_id = user
            existing_logins.add(login)
            created_users |= user
        _logger.info("%s users created for the employees.", len(created_users))
        return created_users

    # ------------------------------------------------------------------
    # Scheduler / background thread
    # ------------------------------------------------------------------
    @api.model
    def _run_in_background(self, method_name, *args, on_done=None):
        """Run a method of this model in a thread with its own transaction, to avoid blocking the request"""
        env = self.env
        registry = env.registry

        def _worker():
            cr = registry.cursor()
            try:
                # same user context, new cursor, executed as superuser
                worker_model = env(cr=cr)['hr.employee'].sudo()
                getattr(worker_model, method_name)(*args)
                cr.commit()
            except Exception:
                cr.rollback()
                _logger.exception("DingTalk background task %s failed", method_name)
            finally:
                cr.close()
                if on_done:
                    on_done()

        thread = threading.Thread(target=_worker, name=f"dingtalk-{method_name}", daemon=True)
        thread.start()
        return thread

    @api.model
    def _sync_dingtalk_employee_data(self, company_id):
        """Full employee synchronization (fetch + users + avatars), called from the background thread"""
        self.request_dingtalk_employee_data(company_id)
        self.create_employee_user(company_id)

    def _auto_sync_dingtalk_hr_cron(self):
        """Daily scheduler: synchronize departments and employees of every company"""
        company_model = self.env['res.company'].sudo()
        department_model = self.env['hr.department'].sudo()
        employee_model = self.env['hr.employee'].sudo()
        setting_model = self.env['dingtalk.setting'].sudo()

        for company in company_model.search([]):
            if not setting_model.get_setting_param(company.id):
                continue
            try:
                department_data = department_model.request_dingtalk_department_data(company.id)
                department_model.update_dingtalk_department_data(department_data, company.id)
            except Exception:
                _logger.exception("Unable to synchronize the DingTalk departments of %s", company.display_name)
            try:
                employee_model.request_dingtalk_employee_data(company.id)
                employee_model.create_employee_user(company.id)
            except Exception:
                _logger.exception("Unable to synchronize the DingTalk employees of %s", company.display_name)
