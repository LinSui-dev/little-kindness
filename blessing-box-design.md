# H5 祝福交换抽奖系统需求与技术设计文档

版本：V1.0｜部署：个人电脑 + 内网穿透｜目标：累计 1000 次参与、200 人同时在线及 200 请求并发

## 1. 项目概述

参与者扫描二维码进入 H5，填写一条祝福，随后开启盲盒，随机获得其他人留下的祝福，并保存图片卡片。系统分为移动端用户页面和仅本机访问的管理后台。不需要购买远端业务服务器。

## 2. 已确认的 17 项需求

| 编号 | 需求 | 规格 |
|---|---|---|
| 1 | 入池 | 用户祝福直接作为普通款入池，无人工预审 |
| 2 | 消耗 | 每条祝福仅能被抽取一次，保留历史记录 |
| 3 | 概率 | 所有符合条件的祝福等概率抽取，无额外权重 |
| 4 | 参与 | 无登录、无限次参与，每次提交获得一次机会 |
| 5 | 导入 | 多行文本与 Excel 导入，后台支持单条管理 |
| 6 | 交互 | 点击开启盲盒，普通款与隐藏款具有不同动画 |
| 7 | 内容 | 默认 5–200 字，基础内容过滤，可匿名或署名 |
| 8 | 保存 | 生成可保存的祝福图片卡片，不提供用户历史页 |
| 9 | 后台 | 完整奖池、记录、统计、配置、二维码及活动管理 |
| 10 | 风格 | 温暖治愈风；隐藏款金色特效；后台浅色 |
| 11 | 公网 | 内网穿透，管理后台仅本机访问 |
| 12 | 恢复 | 刷新或断网后恢复当前抽奖机会或结果 |
| 13 | 技术栈 | Vue 3 + TypeScript + Vite + Element Plus；FastAPI + SQLite |
| 14 | 复用 | 导出、备份、重置，保留配置，重置前自动备份 |
| 15 | 规模 | 累计 1000 人参与、200 人在线及并发提交或抽奖 |
| 16 | 状态 | 暂停或结束禁止新提交，已有机会可继续兑现 |
| 17 | 库存 | 初始库存保障，库存不足暂停新提交，已有机会优先 |

不实现注册、微信授权、实名认证、用户历史页、多活动并行管理、实物核销、支付、自定义概率及远端业务服务器部署。

## 3. 业务规则

### 3.1 祝福与抽奖

- 内容为纯文本，去除首尾空白，前后端均校验长度和敏感词；昵称选填，匿名统一显示“匿名赠送者”。
- 类型：NORMAL（普通款）、HIDDEN（隐藏款）；状态：AVAILABLE、DRAWN、REMOVED；来源：MANUAL、IMPORT、USER。
- 用户提交固定为普通款；管理员可以修改未抽取祝福的类型。
- 一次提交与一次抽奖机会原子创建。抽奖结果由后端生成，排除本次提交的祝福，不保证排除同一用户此前提交的祝福。
- 每个机会最多兑现一次，每条祝福最多被抽取一次；已抽取或移除的祝福不再入池。
- 隐藏款概率 = 符合条件的隐藏款数量 / 全部符合条件的祝福数量。隐藏款耗尽后继续抽取普通款。

### 3.2 库存保障

设 S 为可用祝福数，P 为待兑现机会数，R = S - P 为安全余量。正常提交使 S、P 同增 1，抽奖使两者同减 1。至少保持 R ≥ 1，确保排除自身祝福后仍有可用库存。所有检查在写事务内执行。

建议初始 300 条（普通 270、隐藏 30），最低启动库存 200 条，预警余量 50 条，均为可配置建议值。删除操作不得使 R 低于 1；库存不足时禁止新提交，保留已有机会，管理员补充后重新判断。批量删除同样遵守该约束。

### 3.3 活动状态

| 状态 | 新提交 | 已有机会抽奖 | 已有结果查看 |
|---|---|---|---|
| NOT_STARTED | 否 | 不适用 | 不适用 |
| RUNNING | 是（需满足库存） | 是 | 是 |
| PAUSED | 否 | 是 | 是 |
| ENDED | 否 | 是 | 是 |

未开始 → 进行中 ↔ 暂停；进行中或暂停 → 结束；结束 → 备份并重置 → 未开始。结束后不直接重新开启。默认存在待兑现机会时禁止普通重置；允许管理员在明确获知待兑现机会将失效、二次确认且备份成功后强制重置，不得静默取消机会。

## 4. 业务流程

```mermaid
flowchart TD
 A[扫码进入] --> B[填写祝福和昵称]
 B --> C[提交并创建抽奖机会]
 C --> D[点击开启盲盒]
 D --> E[后端事务抽奖]
 E --> F{祝福类型}
 F -->|普通| G[普通动画与卡片]
 F -->|隐藏| H[金色特效与卡片]
 G --> I[保存图片或再次参与]
 H --> I
```

提交：检查幂等记录 → 在写事务内检查活动与库存 → 校验内容 → 写入祝福 → 创建机会 → 提交事务 → 返回凭证对应记录。

抽奖：验证凭证 → 开启写事务 → 已完成则返回原结果 → 随机选取可用且非自身本次提交的祝福 → 更新祝福状态 → 写入结果快照 → 标记机会完成 → 提交事务。

用户状态：IDLE、SUBMITTING、READY、DRAWING、COMPLETED；后端仅保存 PENDING、COMPLETED。再次参与生成新的凭证及请求 ID。

## 5. 用户端设计

### 5.1 视觉规范

移动端优先，适配微信内置浏览器。奶油白 #FFF7E8、浅粉 #F4D6DC、暖黄 #F5DFAB、隐藏金 #D4A64E。圆角卡片、柔和阴影、信封和爱心等轻量手绘元素。资源本地化，避免外部 CDN、大体积视频。支持减少动态效果设置。

### 5.2 首页

活动名称、介绍、祝福输入框、实时字数、匿名开关、可选昵称、提交按钮及错误提示。提交期间禁用按钮；网络失败允许原请求重试。

### 5.3 盲盒页

提交成功后显示礼盒及开启按钮。建议待机浮动、点击反馈 0.2 秒、普通款揭晓约 1 秒、隐藏款约 2 秒并附金色光效和星光。优先 CSS/SVG；必须在后端确认结果后揭晓，不由动画决定抽奖结果。

### 5.4 结果页及卡片

展示内容、类型、赠送者、活动名称、保存卡片和再次参与按钮。普通款奶油粉色，隐藏款金色边框与专属标识。Canvas 生成 PNG，建议宽 1080px、基础高 1440px，长文本自动换行并调整高度。微信内提供图片预览及长按保存提示。不在服务器存储生成图片。

### 5.5 异常页面

未开始、暂停、结束、库存不足、内容不合规、网络异常、服务器繁忙及恢复中均有明确提示。已有机会或结果的用户不受暂停、结束页面阻断。

## 6. 管理后台

采用 Element Plus 浅色桌面界面，侧边栏包括活动概览、奖池管理、抽奖记录、内容管理、活动配置、二维码、数据管理。

### 6.1 概览

累计参与次数、完成抽奖次数、待抽奖次数、可用总库存、普通与隐藏剩余、隐藏款抽取次数、用户贡献数、安全余量及运行时长。建议每 3 秒轮询。匿名系统不能准确统计独立人数，使用“参与次数”。

### 6.2 奖池管理

列表展示 ID、内容、赠送者、类型、来源、状态、创建及抽取时间；支持分页、关键词、分类筛选、排序、新增、编辑、逻辑删除。用户提交的原始内容与署名不可修改；未抽取祝福可调整类型。已抽取祝福历史快照不可修改；删除需满足库存约束。

### 6.3 批量导入

文本：每个非空行一条，选择统一类型及可选署名。Excel：支持 .xlsx，提供模板，字段为祝福内容（必填）、祝福类型（默认普通）、赠送者（默认匿名）。预览有效/无效行、错误原因和重复文本提示；确认后事务写入，批次标识防重复导入。建议单批 5000 条、5MB。重复文本允许存在。

### 6.4 抽奖记录与内容管理

记录展示提交祝福、抽取结果、类型、状态、时间，支持筛选和导出，不允许直接删除或修改。管理员可移除未抽取的不当内容；不实现已抽取不当内容标记，无法撤回已保存图片。敏感词过滤并非全面审核，现场需适当巡查。

### 6.5 活动配置与二维码

活动名称、介绍、主办方、最少/最多字数、昵称长度、敏感词、最低启动库存、预警值、公网地址、卡片底部文案。配置立即生效，不改变历史结果。二维码仅包含公网用户端 HTTPS 地址，支持预览和 PNG 下载。

### 6.6 数据管理

导出全部祝福、剩余奖池、用户贡献、抽奖记录、统计为 Excel；完整数据库备份为 SQLite 文件。普通重置要求结束后、无待兑现机会、二次确认且备份成功；强制重置同样要求已结束、明确告知现有机会失效、二次确认且备份成功。清空业务数据、保留配置和敏感词，生成新活动 ID。

## 7. 技术架构

| 层级 | 技术 |
|---|---|
| 用户端 | Vue 3、TypeScript、Vite、Vue Router、Pinia |
| 管理端 | Vue 3、Element Plus、TypeScript、Vite |
| 后端 | Python 3.12、FastAPI、Uvicorn、Pydantic |
| 数据 | SQLite WAL、SQLAlchemy 2.x、Alembic |
| 工具 | openpyxl、qrcode、Canvas、Locust |

核心栈已确认，其余为建议依赖。

```mermaid
flowchart TD
 U[手机 H5] --> T[公网 HTTPS 内网穿透]
 T --> P[用户 FastAPI 127.0.0.1:8000]
 A[本机管理员浏览器] --> M[管理 FastAPI 127.0.0.1:8001]
 P --> S[共享业务逻辑]
 M --> S
 S --> D[(SQLite WAL)]
```

双 FastAPI 应用入口共享数据库及服务层，各自提供构建后的静态前端和对应 API。内网穿透仅映射 8000，8001 不对外开放。

### 7.1 项目目录

```text
blessing-box/
├── README.md
├── .gitignore
├── .env.example
├── requirements.txt
├── frontend/
│   ├── user/src/{api,assets,components,views,router,stores,utils,styles}/
│   └── admin/src/{api,components,views,router,stores,utils}/
├── backend/
│   ├── app/
│   │   ├── public_main.py
│   │   ├── admin_main.py
│   │   ├── api/{public,admin}/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── repositories/
│   │   └── database/
│   ├── migrations/
│   └── tests/
├── data/{backups,exports}/
├── scripts/{setup,build,start,stop,backup}.ps1
├── tests/load/locustfile.py
└── docs/{requirements,api,deployment}.md
```

数据库、备份、日志、实际环境配置不得提交 Git。

## 8. 数据库设计

所有时间统一存储 UTC，展示时转换本地时区。枚举字段设置 CHECK 约束，外键启用。

| 表 | 字段与约束 |
|---|---|
| blessings | id INTEGER PK；content TEXT NOT NULL；author TEXT；rarity、source、status TEXT；import_batch_id FK nullable；created_at、updated_at、drawn_at、removed_at DATETIME |
| participations | id TEXT UUID PK；submitted_blessing_id UNIQUE FK；token_hash UNIQUE；request_id UNIQUE；request_hash；status；created_at、completed_at |
| draw_records | id INTEGER PK；participation_id UNIQUE FK；blessing_id UNIQUE FK；content_snapshot、author_snapshot、rarity_snapshot、activity_name_snapshot、card_footer_snapshot；created_at |
| activity_config | id INTEGER PK 固定1；activity_id UUID；activity_name、description、organizer、status；min_length、max_length、max_author_length、min_start_stock、warning_stock；public_url、card_footer；started_at、ended_at、updated_at |
| sensitive_words | id INTEGER PK；word UNIQUE；enabled BOOLEAN；created_at |
| import_batches | id UUID PK；import_type、filename；total_count、success_count、failed_count；created_at |
| operation_logs | id INTEGER PK；action、target_type、target_id、detail；created_at |

索引：blessings(status, rarity)、source、created_at；participations(status, created_at)；draw_records(created_at)。唯一约束确保每个参与及每条被抽取祝福最多对应一个结果。结果保存快照，不受后续编辑影响。

## 9. API 设计

REST JSON，统一响应 `{ "code": "OK", "message": "success", "data": {} }`；错误使用相应 HTTP 状态码。公开接口不得返回完整奖池或隐藏库存。

### 9.1 用户接口（前缀 /api/v1/public）

| 方法 | 路径 | 功能 |
|---|---|---|
| GET | /activity | 公开配置、活动 ID、状态、是否接受提交、长度限制 |
| POST | /participations | 提交祝福，创建机会 |
| GET | /participations/current | 恢复当前参与状态 |
| POST | /participations/draw | 抽奖，重复调用返回原结果 |
| GET | /participations/result | 获取已完成结果 |

提交请求：

```json
{"activityId":"activity-uuid","requestId":"request-uuid","content":"愿你每天都有小美好。","anonymous":false,"author":"小太阳"}
```

提交及参与接口通过 `Authorization: Bearer <participation-token>` 携带前端预先生成的安全随机凭证。提交成功返回 participationId、status=PENDING；抽奖成功返回 COMPLETED 及 result（content、author、rarity、activityName、cardFooter、drawnAt）。前端发送前持久化请求 ID、凭证和待重试的原始提交参数，确认成功后删除草稿。

### 9.2 管理接口（前缀 /api/v1/admin）

| 方法 | 路径 |
|---|---|
| GET | /dashboard |
| GET / POST | /blessings |
| PATCH / DELETE | /blessings/{id} |
| POST | /blessings/batch-delete |
| POST | /imports/text/preview |
| POST | /imports/excel/preview |
| POST | /imports/commit |
| GET | /imports/template |
| GET | /participations |
| GET | /draw-records |
| GET / PATCH | /config |
| POST | /activity/start、/activity/pause、/activity/resume、/activity/end |
| GET / POST | /sensitive-words |
| DELETE | /sensitive-words/{id} |
| GET | /qrcode |
| GET | /exports/{type} |
| POST | /backups |
| POST | /activity/reset |
| GET | /operation-logs |

分页接口采用 page、pageSize、keyword 等参数，返回 items、total。导入预览生成有时效的批次标识，确认时重新校验并幂等写入。

### 9.3 错误码

| HTTP | 业务码 |
|---|---|
| 422 | INVALID_CONTENT、SENSITIVE_CONTENT、INVALID_AUTHOR |
| 409 | ACTIVITY_NOT_STARTED、ACTIVITY_PAUSED、ACTIVITY_ENDED、ACTIVITY_CHANGED、STOCK_INSUFFICIENT、REQUEST_CONFLICT |
| 401 | INVALID_TOKEN |
| 404 | NOT_FOUND |
| 429 | RATE_LIMITED |
| 503 | SERVER_BUSY |
| 500 | INTERNAL_ERROR |

## 10. 并发控制与一致性

目标：200 同时在线、200 同步提交、200 同步抽奖、200 混合并发、累计 1000 次以上；建议 P95 ≤ 2 秒、正常请求成功率 ≥ 99%，重复抽取与机会丢失为 0。性能需真实测试，不作未经验证的承诺。

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
```

foreign_keys 和 busy_timeout 在每个连接配置；锁等待和重试总时长需受请求预算限制，测试后调整。SQLite 同时仅有一个写事务，WAL 改善读写并发而非多写并行。

抽奖使用 BEGIN IMMEDIATE，事务内重新读取参与状态；若已完成返回原结果。否则：

```sql
SELECT * FROM blessings
WHERE status = 'AVAILABLE' AND id != :submitted_blessing_id
ORDER BY RANDOM() LIMIT 1;
```

随后条件更新 AVAILABLE → DRAWN，检查影响行数为 1，写入结果快照，更新参与状态，统一提交。任一失败回滚。数据库唯一约束作为最终防线。数千条规模可先使用 RANDOM()，性能待测。

提交使用 requestId + 凭证 + 参数摘要幂等；相同请求返回原记录，冲突返回 409。必须先识别已成功的重试，再判断活动是否暂停。新提交在写事务内检查活动 ID、状态和库存，祝福与机会一起提交。

管理员删除、修改类型、切换状态也使用事务。Excel 解析、网络请求、动画、图片生成不得放入写事务。锁冲突有限重试（建议最多 2 次，随机退避），超限返回 503，客户端复用原凭证及请求 ID。

## 11. 状态恢复

LocalStorage 保存 activityId、requestId、token、participationId（可选）、status、createdAt 以及未确认提交的原始参数。后端为权威状态。使用 crypto.getRandomValues 生成凭证。

进入页面：获取活动 ID → 检查本地记录 → 活动不同则清理旧状态 → 相同则查询后端 → PENDING 恢复盲盒，COMPLETED 恢复结果，明确不存在时重试原提交。网络异常不清除凭证。

| 异常 | 处理 |
|---|---|
| 提交未到达服务器 | 原请求重试 |
| 提交成功但响应丢失 | 查询并恢复机会 |
| 抽奖中断或响应丢失 | 查询或重试，返回原结果 |
| 动画中刷新 | 直接恢复结果 |
| 库存不足 | 保留机会 |
| 暂停/结束 | 已有机会继续 |
| 服务器重启 | 从数据库恢复 |
| 活动重置 | 旧活动状态失效 |
| 清缓存/换手机 | 无账户，无法保证恢复 |

## 12. 安全设计

- 管理服务只绑定回环地址，校验 Host、Origin，写接口采用 CSRF 防护；公开服务不注册管理路由，禁止宽松 CORS。
- 参与凭证至少 128 位随机熵，建议 256 位；数据库只存 SHA-256 摘要，HTTPS 请求头传输，不放 URL、日志或二维码。
- Unicode 规范化、敏感词检测、非法控制字符检查；纯文本渲染，禁止 v-html；参数化 SQL；Excel 导出防公式注入。
- 建议凭证限速每秒 5 次、新轮次冷却 2 秒、普通请求体上限 16KB；IP 仅辅助限速，避免校园共享出口误伤。匿名无限参与不能彻底防刷。
- 生产关闭公开调试文档及详细异常堆栈；资源本地化，备份和导出目录不公开。敏感内容及凭证不得写入普通访问日志。

## 13. 部署

Windows 10/11，Python 3.12，Node.js 22 LTS 或兼容受支持版本。开发使用 VS Code；生产不使用 Vite 开发服务器或 Uvicorn reload。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Push-Location frontend/user
npm ci
npm run build
Pop-Location
Push-Location frontend/admin
npm ci
npm run build
Pop-Location
```

完成数据库迁移后，在两个终端从根目录启动：

```powershell
python -m uvicorn backend.app.public_main:app --host 127.0.0.1 --port 8000
python -m uvicorn backend.app.admin_main:app --host 127.0.0.1 --port 8001
```

本机用户地址 http://127.0.0.1:8000，管理地址 http://127.0.0.1:8001。内网穿透仅转发 8000，提供公网 HTTPS。可评估 cpolar、Cloudflare Tunnel 等，具体服务商需根据大陆网络、微信兼容性、带宽、费用与条款及实测选择。

提供 setup.ps1（安装及迁移）、build.ps1、start.ps1、stop.ps1、backup.ps1。启动时检查端口、数据库、构建产物及配置。活动现场保持电源和稳定网络，关闭自动休眠，准备备用热点；正式二维码印刷前确认公网地址稳定。

## 14. 备份与恢复

使用 SQLite Online Backup API，不在 WAL 运行时直接复制主数据库文件。活动前、结束后、重置前必须备份；支持手动备份，建议每 10 分钟自动备份。备份文件放 data/backups，验证完整性。重置与备份须协调，避免两者间产生未备份业务变更。

恢复时停止两个服务，验证备份，保留当前数据库及相关 WAL 文件，安全替换数据库并重新启动，检查活动状态、库存、记录和机会。旧备份可能丢失之后的参与数据，不随意回滚。

## 15. 测试与验收

### 15.1 功能测试

| 类别 | 必测场景 |
|---|---|
| 提交 | 合法、空白、超长、敏感词、匿名、署名、重复请求 |
| 抽奖 | 普通、隐藏、排除本次提交、重复点击、无重复中奖 |
| 恢复 | 提交/抽奖响应丢失、断网、刷新、重启、旧活动凭证 |
| 卡片 | 长文本、两类样式、微信图片保存 |
| 导入 | 文本、Excel、非法行、重复确认 |
| 管理 | 筛选、编辑、删除、库存保护、状态切换 |
| 数据 | 导出、备份完整性、重置保留配置 |
| 安全 | 公网不能访问管理端、凭证隔离、XSS、CSRF、公式注入 |

### 15.2 压力测试

Locust 分别在本地和真实公网环境执行：200 人首次访问、200 同步提交、200 同步抽奖、200 混合请求、同一凭证 200 重复请求、200 用户同时管理员操作、累计 1000 次以上参与及断网重试。必须有同步突发测试，不能只用缓慢虚拟用户替代。记录 P50/P95/P99、成功率、锁等待、带宽及资源占用。

### 15.3 一致性检查

以下查询结果应为空：

```sql
SELECT blessing_id, COUNT(*) FROM draw_records GROUP BY blessing_id HAVING COUNT(*) > 1;
SELECT participation_id, COUNT(*) FROM draw_records GROUP BY participation_id HAVING COUNT(*) > 1;
SELECT d.id FROM draw_records d JOIN participations p ON d.participation_id=p.id WHERE d.blessing_id=p.submitted_blessing_id;
SELECT p.id FROM participations p LEFT JOIN draw_records d ON p.id=d.participation_id WHERE p.status='COMPLETED' AND d.id IS NULL;
PRAGMA foreign_key_check;
```

另执行 `PRAGMA integrity_check;`，预期返回 ok；检查库存安全余量及每次成功提交对应机会。

### 15.4 兼容性

Android/iOS 微信、Android Chrome、iOS Safari 必测；Windows Chrome/Edge 管理端必测。重点输入法、长文本、动画、状态恢复、Canvas 与保存图片。

## 16. 性能优化

用户端和管理端分别构建，避免用户加载 Element Plus。建议首次资源不超过 500KB，使用压缩静态资源及缓存；业务接口禁止错误缓存。用户端不持续轮询。后端短事务、索引、分页、有限连接池，耗时导入导出不长期占用写锁。

带宽示例：200 人同时首次加载 300KB，合计约 60MB；有效上行 20Mbps 时理想传输约 24 秒，未计协议和延迟。接口并发与页面首次加载须分别测试。

若不达标，依次排查网络、隧道限制、资源大小、SQLite 锁等待及事务；不立即引入 Redis 或消息队列，仅确认 SQLite 成为无法解决的瓶颈后考虑更换数据库。

## 17. 分阶段开发

### 阶段一：初始化
- [ ] Git、双前端、双 FastAPI 入口、数据库模型和迁移、统一异常响应。
- 验收：两个服务可启动，数据库自动初始化。

### 阶段二：核心后端
- [ ] 活动状态、奖池 CRUD、内容过滤、提交入池、机会、抽奖、库存、事务、幂等、恢复接口。
- 验收：通过接口测试完成完整业务闭环且数据一致。

### 阶段三：用户端
- [ ] 首页、匿名署名、盲盒动画、两类结果、Canvas 保存、状态恢复、异常提示及移动适配。
- 验收：手机端完整参与并保存卡片。

### 阶段四：管理后台
- [ ] 概览、奖池、两类导入、预览模板、记录、内容、配置、敏感词、状态控制、二维码、导出备份重置。
- 验收：管理员无需直接操作数据库。

### 阶段五：安全与性能
- [ ] 公网隔离、凭证安全、注入防护、异常恢复、200 并发、1000 次累计、数据检查、性能优化。
- 验收：无重复抽取或机会丢失，达到实际性能目标。

### 阶段六：部署交付
- [ ] 一键脚本、隧道、HTTPS、微信扫码、真实公网测试、正式奖池、初始备份、二维码、管理员说明。
- 验收：个人电脑可一键运行，手机扫码正常参与。

## 18. 开发约束与最终验收

严格遵守 17 项需求，先完成真实业务闭环再优化视觉，不以静态模拟代替业务。所有抽奖后端生成，事务原子性和唯一约束必须落实。无需登录，不收集不必要身份信息，后台不暴露公网。每阶段进行验证，核心逻辑具备自动化测试和必要注释。交付完整可运行项目、启动脚本、API 文档、部署及管理员说明。未通过实测不得宣称达到 200 并发。

## 19. 建议默认值与待确认事项

| 项目 | 建议或待确认 |
|---|---|
| 初始奖池 | 300 条，隐藏 30 条，可调整 |
| 最低启动库存 | 200 条，可配置 |
| 安全预警 | 50 条，可配置 |
| 昵称 | 最多 20 字 |
| 响应目标 | P95 ≤ 2 秒，实际测试 |
| 内网穿透 | 首选零付费 Cloudflare Quick Tunnel，需实测 |
| 自动备份 | 每 10 分钟，建议 |
| 统计刷新 | 3 秒 |
| 冷却 | 2 秒，建议 |
| 卡片 | 1080×1440 起，动态高度 |
| 未兑现机会长期遗留 | 允许明确告知机会失效、二次确认并成功备份后强制重置 |

以上为技术设计建议而非新增已确认硬性需求。视觉示意由具体开发阶段实现；本文档为可读的 Markdown 技术规格，不包含此前聊天中的交互式预览组件。实际性能、公网稳定性及微信兼容性尚未验证。

## 20. 用户确认与零付费部署方案（2026-12-02）

- 第 19 节建议默认值已获确认。正式祝福及活动资料由用户之后提供，开发期间使用明确标注的占位内容，不作为正式奖池。
- 导入允许仅提交预览中的有效行，无效行展示原因；确认时重新校验，返回实际导入结果。
- 启动检查可用库存至少 200 条；运行中安全余量 R 低于 50 仅预警，R 低于 1 禁止新提交；删除后必须维持 R ≥ 1。提交和抽奖本身不会减少 R。
- 首选在用户的 Windows 电脑运行全部业务服务，使用 Cloudflare Quick Tunnel 提供临时公网 HTTPS 地址，不购买服务器、域名或付费隧道。仅映射用户端 8000，管理端 8001 保持仅本机访问。
- Quick Tunnel 属于测试、开发用途，无在线可用性保证；每条隧道最多同时处理 200 个未完成请求，超出返回 429；每次新建隧道域名变化。该上限不是在线人数，也不是每秒请求数。一个浏览器首次加载可同时请求多个静态资源及接口。
- 200 在线用户、200 业务请求并发及首次页面加载分别测试；隧道对静态资源与接口的限制共同计算，不得将免费隧道上限视为项目性能达标证据。大陆网络与微信兼容性需真实手机验证。
- 前端 API 使用同源相对路径，业务代码不硬编码 trycloudflare.com 地址；公网入口地址集中配置，后台二维码由该配置生成。隧道启动与业务服务启动分离，便于替换供应商。
- 更换为其他内网穿透时，优先仅替换隧道配置、更新公网地址和二维码，保留本机数据库及业务服务。供应商账号、域名和网络验证耗时另计，不能承诺固定切换时长。
- LocalStorage 按来源隔离：切换域名后旧凭证不会自动出现在新域名，因此已有机会和结果不会自动恢复。无迁移功能时应保留旧入口直至机会兑现，或在活动开始前完成切换；单纯更换入口不等于无缝迁移。
- 如未来迁移至远端服务器，应停写、完整备份、迁移并校验数据库及重新验证安全和性能，工作量高于替换隧道。
- 官方限制依据：https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/ 。零付费方案不代表稳定公网访问或 200 并发已通过验收。
