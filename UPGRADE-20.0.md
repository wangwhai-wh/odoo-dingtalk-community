# odooDingTalk 18.0 → 20.0 升级说明

## 一、原模块分析

**定位**：把钉钉（阿里）通讯录单向同步到 Odoo 的「部门 / 员工 / 用户」三张表，无反向回写、无 webhook。

**结构**（约 8 个 Python 文件 + 10 个 XML，代码量很小）：

| 层次 | 文件 | 职责 |
| --- | --- | --- |
| 接口层 | `tools/dingtalk_client.py` | 封装 access_token 缓存（线程锁 + 提前 60s 过期）与通用请求 |
| 接口层 | `tools/dingtalk_hr.py` | `/department/list`、`/topapi/v2/user/list`（带翻页） |
| 配置 | `models/dingtalk_setting.py` | 按公司维护 CorpId / AgentId / AppKey / AppSecret |
| 数据 | `models/hr_department.py` | 部门落库 + 二次遍历重建 `parent_id` |
| 数据 | `models/hr_employee.py` | 员工落库、建用户、拉头像、定时任务入口 |
| 交互 | `wizard/*` | 部门同步（同步）、员工同步（后台线程） |
| 视图 | `views/*.xml` | 员工/部门表单插入「钉钉」页签、配置菜单、同步菜单 |

**值得肯定的设计**：token 有缓存和过期余量、员工/部门用 `map` 做了幂等 upsert（按 `dingtalk_id` 匹配，不产生重复）、部门父子关系做了两遍遍历（先建全量再挂父节点），这些在 20 上都原样保留。

**原有缺陷**（升级时一并修掉）：

1. `create_res_users` 里 `'groups_id'` 字段在 Odoo 18 就已更名为 `group_ids`，原代码在 18 上是跑不通的；且函数末尾把「回写 `emp.user_id`」的代码注释掉了，实际结果是用户建出来了、员工没绑上，下次同步还会重复建。
2. `dingtalk_client._request` 同时传了 `timeout=kwargs.get('timeout', 15)` 和 `**kwargs`，调用方一旦显式传 `timeout` 就会 `TypeError: got multiple values for keyword argument`。
3. 业务方法里直接 `self.env.cr.commit()`（`update_dingtalk_department_data`、`update_department_emp_list`）——在 RPC 请求里手动提交会破坏事务原子性，出错时只提交了一半。
4. `create_employee_user` 用新游标新开事务，却依赖外层已提交的数据（这正是上面那些 `commit()` 存在的原因），线程与事务边界耦合得很深。
5. 定时任务里 `raise ValidationError` 会中断整个 cron（多公司场景下第一家公司失败，后面的公司全部不执行）。
6. 头像每次同步都全量重新下载，几千人规模相当于每天几千次 HTTP 请求。
7. `ir.model.access.csv` 中 `dingtalk.setting` 一行没有 `group_id`，等于对所有人开放（含门户用户）。

## 二、18 → 20 必须处理的破坏性变更

| # | Odoo 20 的变更 | 对本模块的影响 | 处理方式 |
| --- | --- | --- | --- |
| 1 | **`ir.model.access` 与 `ir.rule` 被 `ir.access` 合并取代**，模块改用 `security/ir.access.csv`，表头 `id,name,model_id,group_id/id,operation,domain`，模型写点名（`dingtalk.setting`）而不是 `model_xxx` | 原 `ir.model.access.csv` 在 20 上直接 `KeyError: 'ir.model.access'`，模块装不上 | 重写为 `security/ir.access.csv`，CRUD 布尔列合并为 `crud` 字符串 |
| 2 | **无 `group_id` 的 ir.access 行语义反转**：不再"对所有人授权"，而是"对所有用户的全局限制"（只过滤、不授权） | 原 `dingtalk.setting` 那行无 group，升级后会变成"谁都读不到"，菜单点开就报权限错 | 显式授予 `base.group_system`（与菜单 `groups` 保持一致）；两个向导保留 `hr.group_hr_manager` |
| 3 | **Binary 字段改为 `BinaryValue`，写入裸 bytes 报 `use BinaryValue instead of bytes`** | 头像 `image_1920` 原来写 `base64.b64encode(...)`，20 上必然报错 | 改为 `from odoo.tools import BinaryBytes` → `emp.image_1920 = BinaryBytes(raw, filename=...)` |
| 4 | **`res.users.groups_id` → `group_ids`**（19 起） | 建用户时写 `groups_id` 会 `Invalid field` | 改为 `group_ids` |
| 5 | 定时任务 `numbercall` / `doall` 已移除 | 本模块未使用，无需改 | — |
| 6 | `t-esc` / `t-raw` 移除、`attrs` / `states` 移除、`<tree>` 改 `<list>` | 本模块视图已是 18 写法（`<list>`、`invisible=`），无需改 | 保持 |
| 7 | `_check_access` 弃用（改 `_access_domain`）、`check_access_rights` / `user_has_groups` 移除、`ir.config_parameter.get_param` 移除 | 本模块均未使用 | — |
| 8 | 平台要求 Python 3.12+、PostgreSQL 16+ | 部署环境需同步升级 | 见部署章节 |
| 9 | 图标体系 Font Awesome → Material Symbols（`fa-` 类失效） | 本模块未用图标类 | — |

## 三、本次改动清单

- `__manifest__.py`：`version` → `20.0.1.1.0`，`data` 指向 `security/ir.access.csv`，删掉空的 `security/res_groups.xml`，补英文 description。
- `security/ir.access.csv`（新增，替代 `ir.model.access.csv`）：3 行，`dingtalk.setting` 给 `base.group_system`，两个向导给 `hr.group_hr_manager`。
- `models/hr_employee.py`：
  - 头像改用 `BinaryBytes` 写入；新增 `dingtalk_avatar_synced_url` 字段，头像 URL 未变则跳过下载（定时任务不再全量重拉）。
  - `create_res_users` 用 `group_ids`，建完用户立即 `emp.user_id = user` 回写绑定（修掉原注释掉的逻辑）；查重从「全表拉 login」改成按手机号批量 `search`。
  - 去掉业务方法里的 `cr.commit()`；后台任务统一走 `_run_in_background()`：独立游标 + `api.Environment(cr, SUPERUSER_ID, ctx)` + 成功 commit / 异常 rollback + `finally` 关游标，不再用已废弃的 `self.pool.cursor()` 与 `env(su=True)`。
  - cron 改为逐公司 `try/except` 记日志后继续，不再因一家公司失败中断全部；头像在 cron 内联执行（cron 本身在后台跑，无需再套线程，也避免"线程新游标看不到未提交数据"的时序坑）。
- `models/hr_department.py`：去掉 `cr.commit()`；父子关系二次遍历加 `local_id != local_parent_id` 防自引用；补空值保护与日志。
- `models/dingtalk_setting.py`：`get_setting_param` 增加 `active = True` 过滤（归档的配置不再被就地使用）。
- `models/res_users.py`：仅清理。
- `tools/dingtalk_client.py`：修掉 `timeout` 重复传参；token 请求异常与业务异常分开包装；`get_user_list` 增加 `next_cursor` 为空的兜底，避免死循环。
- `wizard/hr_employee_wizard.py`：同步状态由裸全局变量改为「全局变量 + `threading.Lock`」，异常启动时回滚标记，不会永久卡在"正在同步"。
- 视图：员工/用户表单的插入点从 `//notebook/page[1]` 改为 `//notebook` 末尾追加（20 的 HR 表单页签顺序已变，按序号定位很容易插错位置）；`btn-default` → `btn-secondary`、`bg-danger` → `text-bg-danger`（Bootstrap 5）；钉钉 ID 字段设为只读，防止手改导致同步错乱。
- `README.md` / `requirements.txt`（`requests>=2.31.0`）重写。
- **源码串全部改为英文**（manifest、字段 `string=`、`_description`、`UserError` 文案、视图 `string=` / 文本节点 / `web_ribbon` 的 `title=`、菜单 `name=`、日志），中文交给语言包——详见下一节。

## 四、语言包方案（英文源语言 + 中文翻译）

**为什么这么做**：Odoo 官方规范是源码英文 + `i18n/*.po` 承载翻译。原 18 版是「中文硬编码」，坏处是英文用户拿到一堆中文、也无法用翻译系统覆盖个别词。现在按官方规范改造，中文体验不变。

**新增文件**（`odoo_dingtalk/i18n/`，`__manifest__.py` 无需登记，Odoo 自动扫描）：

| 文件 | 作用 |
| --- | --- |
| `odoo_dingtalk.pot` | 翻译模板，51 条 msgid，msgstr 全空。新增语言时以它为基底 |
| `zh_CN.po` | 简体中文全量翻译，51 条全部有译文（覆盖率 100%） |

**改造要点**：

1. **字符串必须逐字对上**。`.po` 的 msgid 要和源码完全一致，差一个空格、一个标点 Odoo 就静默不生效（不报错，界面还是英文）。所以同步向导里 `<p>` 内的 `<strong>` 标签被刻意去掉，避免一个段落被拆成多个文本节点、拼出来的 msgid 对不上。
2. **什么该包 `_()`**：`UserError` / 通知文案用 `_()` 并配 `#, python-format`；字段 `string=` 和 `_description` **不包** `_()`——它们由 Odoo 通过 `ir.model.fields` 词条翻译，包了反而可能重复翻译。
3. **带参数的句子**统一写成 `(_("...: %s") % exc)`，不用 `_("...%s", exc)` 形式，避免依赖不同版本的 args 支持。
4. **`%s` 数量必须一致**：msgid 有几个占位符，msgstr 就得有几个（本次 2 条带参词条已核验）。
5. **description 不翻译**：manifest 的多行 description 在导出时容易和 msgid 的空行/缩进处理不一致，索性保持英文原文，不再纳入语言包。

**怎么让中文生效**（装完模块如果界面还是英文，看这里）：

1. 后台「设置 → 常规设置 → 语言 → 添加语言 → 简体中文」并保存（模块随带的 `zh_CN.po` 在语言被激活时加载）
2. 或安装时命令行加 `--load-language=zh_CN`
3. 最后确认操作员账号的语言：右上角头像 →「首选项 → 语言」选「简体中文」。账号语言是 en_US 的话，界面就是英文，这属正常行为

**校验结果**（本机 Python 脚本跑的静态检查）：po/pot 结构合法、msgid 集合与顺序完全一致、zh_CN 无空译文、pot 无残留译文、`%s` 数量 0 处不匹配、语言包覆盖源码全部 51 条候选串（另核对 5 条来自 `menuitem name=` / `title=` / 字段位置参数、2 条来自跨行字符串拼接的易漏项，均已确认命中）。

## 五、部署与升级步骤

1. **环境**：Python 3.12+、PostgreSQL 16+、Odoo 20.0；`pip install -r requirements.txt`。
2. **先空库验证**：把 `odoo_dingtalk` 放进 addons 路径，在**空的 20.0 库**上安装一次，确认无 traceback。这一步能排除 90% 的语法/字段/视图问题。
3. **再升生产库**：备份 → 用 Odoo 官方升级服务（或 OpenUpgrade）把 18 库升到 20 → 再 `-u odoo_dingtalk` 升级本模块。
   - 数据库里已有的 `ir_model_access` / `ir_rule` 行由升级工具转换，这一步不归模块管；若你的库里对这两个模型有手工建的记录，用 `odoo-bin upgrade_code --from 19.0 --to 20.0 --addons-path=...` 先跑一遍，再逐行复核（官方脚本自述是 best-effort）。
4. **数据兼容**：模块没有删改任何字段，`dingtalk_id`、`hr_employee_and_wechat_department_rel` 关联表名都保持原样，历史同步数据可直接沿用；新增的 `dingtalk_avatar_synced_url` 由 ORM 自动加列。
5. **装完检查**：应用配置能打开并保存 → 部门同步 → 员工同步 → 抽查员工的部门/职位/手机/头像 → 抽查一个自动建的用户能否登录且已绑定员工。

## 六、仍需你确认的风险点

1. **菜单父级**：`base.menu_administration`（设置）与 `hr.menu_hr_root`（员工应用）我按 19/20 仍存在处理，但 `hr.menu_hr_root` 所在文件我没能在线取到，装的时候如果报 `External ID not found`，改 `views/menu.xml` 里的 `parent` 即可（这两个菜单在 20 上极大概率没动）。
2. **`job_number` 字段**：`hr.employee` 目前没有同名字段，可以共存；如果 20 后续版本加了同名字段，装的时候会冲突，届时改名为 `x_job_number` 之类的自定义名。
3. **钉钉接口版本**：仍用老的 `/department/list`、`/topapi/v2/user/list`（当前仍可用，但不是最新版 `contact` 系列）。要迁到新版接口是独立工作量，不影响本次升级。
4. **后台线程模型**：多 worker 部署时，`_sync_running` 标记只在单进程内有效，两个用户同时点仍可能触发两次同步（幂等 upsert 保证不会产生重复数据，只是多跑一次接口）。要严格串行建议后续改成 `queue_job` 或加数据库级锁。
5. **未在真实 Odoo 20 实例上跑过**：本次是静态迁移 + 官方源码核对（已核对 `hr.view_employee_form`、`hr.view_department_form`、`hr.group_hr_manager`、`ir.access.csv` 表头、`BinaryBytes` 签名）。第 2 步的空库安装是必须的验收动作。
6. **语言包同理**：`zh_CN.po` 是手工维护的，未经 Odoo 自身导出比对。装好后建议跑一次 `odoo-bin -d <db> --i18n-export=zh_CN.po --modules=odoo_dingtalk` 把官方导出的文件与随模块的文件 diff 一下——若某条 msgid 官方导出多了/少了字符，说明该处源码串被改动过（这也是排查"某句话没翻译"的最快手段）。
