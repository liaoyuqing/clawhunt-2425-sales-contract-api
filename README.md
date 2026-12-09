# 招商合同与附件 API（工单 2425）

会员空间平台招商合同的数据模型、迁移、由报价生成合同草稿的接口、附件版本管理、OpenAPI 描述与测试。

## 目录

- `app/` 应用代码。`main.py` 组装 FastAPI，`models.py` 两张主表，`services/` 承载业务规则，`routers/` 只做 HTTP 适配。
- `alembic/` 迁移脚本，`versions/0001_sales_contracts.py` 建全部表与约束。
- `tests/` 接口与数据库测试，`tests/helpers.py` 是纯虚构的测试数据。
- `docs/openapi.json` 导出的 OpenAPI 3.1 描述，`docs/checks/` 复跑证据。
- `scripts/export_openapi.py` 重新导出 OpenAPI，`scripts/selftest.py` 是无须数据库的离线自检脚本。

## 依赖

Python 3.11 与 `requirements.txt` 中的固定版本，核心为 FastAPI 0.115.6、SQLAlchemy 2.0.36、
Pydantic 2.10.4、Alembic 1.14.0、psycopg 3.2.3、cryptography 44.0.0，测试用 pytest 8.3.4 与 httpx 0.28.1。

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

## 环境变量

- `DATABASE_URL` SQLAlchemy 连接串，缺省时回落到进程内 SQLite（仅用于演示与单元测试）。
  PostgreSQL 驱动为 `psycopg`，口令里的 `#` 在连接串中写成 `%23`。
- `PG16_URL` 集成测试与迁移用的 PostgreSQL 16 连接串，未设置时相关测试自动跳过。
- `CONTRACT_ENC_KEY` 签署人手机号的当前 Fernet 密钥（urlsafe base64）。缺失时写签署人手机号会返回 500，
  进程启动与只读接口不受影响。生产由密钥管理注入，仓库与文档不保存任何真实值。
- `CONTRACT_ENC_KEYS` 可选，JSON 对象形式的密钥环，如 `{"v1":"<key>","v2":"<key>"}`，用于轮换时同时保留新旧密钥。
- `CONTRACT_ENC_KEY_VERSION` 可选，新密文使用的密钥版本，缺省 `v1`。密文形如 `v1:<token>`，解密按前缀选密钥；
  轮换后再写用新版本，旧数据仍可用旧密钥读取。
- `PORT` 监听端口，缺省 8000；`UVICORN_HOST` 覆盖绑定地址。

## 运行

```bash
python -m app
```

默认使用进程内 SQLite 并自动建表，便于零依赖启动。对 PostgreSQL 16 运行时先执行迁移，再启动。

## 迁移

```bash
export PG16_URL=...
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe -m alembic downgrade base
```

`alembic/env.py` 只从环境变量读取连接串，仓库不含任何地址与口令。

建表内容

- `sales_contracts` 合同主表，`contract_no` 形如 `HT-{会所编码}-{yyyymm}-{四位序号}`，按会所按月递增；
  金额与租赁十字段从报价 `calc_snapshot` 复制；状态七值；`void_reason` 受检查约束保护。
- `sales_contract_attachments` 附件表，类型五值、可见性两值、`version` 单调、`superseded_at` 标记被替代版本，
  `(contract_id,type,version)` 唯一。
- `site_month_counters` 按月计数行，主键 `(site_id,yyyymm)`，与合同插入同事务。
- `funnel_outbox` 销售漏斗事件发件箱，提交后投递，`contract_id` 幂等。
- `org_sites`、`sales_leads`、`sales_quotes` 是依赖工单的桩表，见下方对接点。

## 无库自检

```bash
.venv/Scripts/python.exe scripts/selftest.py
```

只用进程内 SQLite，不读 `DATABASE_URL`，不需要 PostgreSQL。脚本通过真实 FastAPI 接口依次验证四条验收：
生成时复制十字段、PATCH 金额字段返回 422、同报价重复生成返回 409、过期报价返回 422。
预期输出 4 行 PASS、`selftest: 4/4 checks passed` 与 `SELFTEST PASS (4/4)`，退出码 0；任一失败打印 FAIL 并以 1 退出。

## 测试

```bash
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m pytest -q -m pg
```

不带数据库时预期输出为 `76 passed, 4 skipped`，跳过的是四个 `pg` 标记用例；
设置 `PG16_URL` 后预期输出为 `80 passed`，并发编号与迁移往返同时被覆盖。

逐文件覆盖

- `tests/test_generation.py` 生成、快照复制、重复 409、过期 422、三边界、月序号重置、改版后合同不变。
- `tests/test_patch.py` 十个冻结字段逐个 422、签署人可改、非草稿 409、未知字段 422。
- `tests/test_void.py` 角色并集、原因 2 至 200、签署与二次作废 409、跨会所 404 同体。
- `tests/test_attachments.py` 版本替代、签署包过滤、重复版本被数据库拒绝、同摘要跨合同允许；
  其中 `test_pick_signing_package_excludes_superseded_and_internal` 直接对纯函数断言旧版与内部附件不会进入签署包。
- `tests/test_crypto_keys.py` 密文带 `v1:` 前缀、轮换后旧密文可读、旧的无前缀密文可读、未知版本与缺密钥报错。
- `tests/test_scope.py` 业务员、会所负责人、管理员三档数据范围与组织墙。
- `tests/test_funnel.py` 线索从 quoting 推进到 contracting、非 quoting 跳过、失败时不产生事件。
- `tests/test_secure_fields.py` 手机号库内密文、详情仅掩码、列表不含签署人字段。
- `tests/test_openapi.py` 五个业务路径、PATCH 仅五个可改字段、错误响应已登记。
- `tests/test_numbering_pg.py` 十二线程并发编号连续、事务回滚不消耗序号。
- `tests/test_migration_pg.py` Alembic 升级建表与部分唯一索引、降级清空。

类型检查

```bash
.venv/Scripts/python.exe -m mypy app scripts
```

预期输出 `Success: no issues found in 23 source files`。

## 接口

- `POST /api/sales/quotes/{quote_id}/contract` 生成草稿。报价状态须为 approved、sent 或 accepted，
  且未过有效期；同一报价只允许一份未作废合同，重复请求返回 409；过期或状态不符返回 422。
- `GET /api/sales/contracts` 列表，按调用者数据范围过滤，支持 `status`、`limit`、`offset`。
- `GET /api/sales/contracts/{contract_id}` 详情，签署人手机号仅返回掩码。
- `PATCH /api/sales/contracts/{contract_id}` 仅草稿，只能改签署人三项与模板两项；
  金额与租赁十字段返回 422，状态迁移不在本接口。
- `POST /api/sales/contracts/{contract_id}/void` 仅主管与本会所负责人，原因去空白后 2 至 200 字符；
  已签署或已作废返回 409。
- `GET` 与 `POST /api/sales/contracts/{contract_id}/attachments` 附件版本与签署包视图。

错误体统一为 `{"detail":..., "code":..., "details":[...]}`，`code` 是稳定机器码。

## 对接点与假定

身份由平台网关认证后以请求头传入，本服务只消费 `X-Actor-Id`、`X-Actor-Role`、`X-Actor-Org`、`X-Actor-Site`，
`app/security.py` 是唯一入口，接入真实网关时替换这一处即可。

报价、线索、会所目录由本工单之外的模块维护，仓库用 `org_sites`、`sales_leads`、`sales_quotes` 三张桩表模拟，
字段与依赖工单的返回值对齐。生成合同时只读取 `sales_quotes.calc_snapshot` 与报价状态、有效期、修订号，
不回写报价；线索阶段推进通过 `funnel_outbox` 事件完成，事件消费方按 `contract_id` 幂等处理。

`calc_snapshot` 必须包含五个金额键与五个租赁键，缺键时接口返回 500 `snapshot_incomplete` 而不是写入半份合同；
应用启动时还会校验这些键在合同表上都有对应列。

电子签署、合同状态机后续流转、附件上传存储均不在本工单内，`esign_flow_id`、`signed_at` 仅保留字段。

## PostgreSQL 与 SQLite 的差异

- 计数行锁 `SELECT ... FOR UPDATE` 只在 PostgreSQL 生效，`app/services/numbering.py` 用 `is_postgres` 隔离；
  SQLite 下的并发编号由单写入者串行化，生产与并发测试只跑 PostgreSQL。
- 部分唯一索引在两种方言都用 `WHERE status <>'void' AND deleted_at IS NULL` 声明，SQLite 同样执行该约束。
- SQLite 丢弃时区，`app/services/contracts.py` 的 `_aware` 统一按 UTC 解释；PostgreSQL 存储为 timestamptz。
- 冲突检测同时识别 PostgreSQL 的索引名与 SQLite 的表列名，见 `_is_quote_conflict` 与 `_is_number_conflict`。
- JSON 列在 SQLite 存文本、在 PostgreSQL 存 jsonb 语义，代码只通过 Python 对象读写，不写方言函数。

## 安全

签署人手机号用 Fernet 加密后写入 `signer_mobile_enc`，数据库无明文；详情接口只返回掩码，
列表接口不返回任何签署人字段。日志与错误体不打印手机号或密文。

密文带密钥版本前缀（如 `v1:<token>`），解密时按前缀从密钥环选密钥；密钥环通过 `CONTRACT_ENC_KEYS` 注入，
新写入使用 `CONTRACT_ENC_KEY_VERSION` 指向的当前密钥，因此可以在不重写旧数据的前提下轮换密钥。
测试使用进程内生成的临时密钥，真实密钥只从环境变量读取，仓库与日志不含密钥材料。

附件签署包只由纯函数 `pick_signing_package` 选出：仅保留 `visibility=signing_package` 且 `superseded_at` 为空的记录，
按类型与版本倒序排列；接口在 `view=signing_package` 时只调用该函数，旧版本与内部归档不会进入签署包。


## OpenAPI

```bash
.venv/Scripts/python.exe scripts/export_openapi.py
```

输出 `docs/openapi.json`，运行中的服务也提供 `/openapi.json` 与 `/docs`。
