# -*- coding: utf-8 -*-
{
    'name': "Odoo - DingTalk",
    'summary': """Synchronize DingTalk organization, employees and users, and call DingTalk MCP services""",
    'description': """
Odoo integration with DingTalk (Alibaba).

* Keep the DingTalk application credentials per company
* Synchronize DingTalk departments into Odoo departments
* Synchronize DingTalk employees into employee records
* Optionally create Odoo users for the employees and reuse their DingTalk avatar
* Daily scheduled synchronization, plus on-demand synchronization wizards
* Connect the DingTalk MCP services (bot messages, work notifications, todo, calendar,
  AI sheets...) through their Streamable HTTP endpoint: connection test, tool
  synchronization, a call playground, call logs and in-backend documentation
    """,
    'author': "XueFeng.Su",
    'website': "https://github.com/cd-feng",
    'category': 'Dingtalk/HR',
    'version': '20.0.3.1.0',
    'depends': ['hr'],
    "license": "AGPL-3",
    'installable': True,
    'application': True,
    'auto_install': False,
    'data': [
        'security/ir.access.csv',
        'data/default_ir_cron.xml',

        'views/menu.xml',
        'views/dingtalk_setting.xml',
        'views/dingtalk_mcp_server.xml',
        'views/dingtalk_mcp_tool.xml',
        'views/dingtalk_mcp_log.xml',
        'views/hr_department.xml',
        'views/hr_employee.xml',
        'views/res_users.xml',

        'wizard/hr_department_wizard.xml',
        'wizard/hr_employee_wizard.xml',
        'wizard/dingtalk_mcp_call_wizard.xml',
        'wizard/dingtalk_mcp_guide_wizard.xml',

        'views/dingtalk_mcp_menu.xml',
    ],
    'images': [
        'static/description/image_1.png',
    ],
}
