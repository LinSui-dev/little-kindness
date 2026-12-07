# 小小善意 · H5 祝福交换

Windows 本机部署的祝福交换系统：手机扫码、填写祝福、开启盲盒、保存图片卡片。用户端为手机竖屏设计，后台仅本机访问。

技术栈：Vue 3、TypeScript、Vite、Element Plus（仅后台）、FastAPI 双入口、SQLite WAL。前后端资源本地化，不使用外部 CDN。

## 当前可用入口与启动

**当前主方案已切换为 ngrok 免费固定开发域名。正常重启后网址和二维码不变。** 旧 localhost.run 轮换入口已停用。

- 固定 H5：https://public-entry.example.invalid
- 本机管理后台：http://127.0.0.1:8001
- 本机手机界面：http://127.0.0.1:8000
- 二维码：`.runtime/activity-qr.png`，或后台“活动二维码”。
- 集中入口页：`.runtime/entry.html`。

保留现有 `.env` 和 `data`，不重复覆盖配置或生成占位奖池。保持电脑供电、联网、不休眠，保留当前已验证的网络环境。从项目根目录执行：

```powershell
.\scripts\start-online.ps1
```

当前配置为 `FREE_TUNNEL_PROVIDER=ngrok` 和账号分配的 NGROK_DOMAIN。脚本等待本机服务就绪、复用或启动 ngrok、核实公网健康接口、同步配置与二维码，再启动进程守护。

免费版首次浏览器访问有 Visit Site 提示，点击继续即可。普通 Wi-Fi、手机未开代理的进入和抽奖流程已由用户确认。

## 故障恢复与状态

```powershell
.\scripts\status.ps1
Get-Content .runtime\tunnel-health.json

# 核实并恢复当前固定入口
.\scripts\start-online.ps1

# 停止全部项目进程
.\scripts\stop.ps1

# 仅停止守护和隧道，保留业务服务
.\scripts\stop.ps1 -TunnelOnly
```

ngrok 模式每轮间隔 10 秒检查本机进程和本地服务，默认关闭定时公网探测，不消耗公网 HTTP 请求额度。只恢复意外退出的项目 public、admin 和 ngrok 进程。需要公网探测时，在 .env 设置 `NGROK_PUBLIC_PROBES=1` 并重启守护：正常每 30 分钟一次，失败每 5 分钟重查。

`checkedAt` 为守护轮次时间，`publicCheckedAt` 为上次公网探测时间，均为 UTC。关闭公网探测时 `publicReachable=null`，`healthy` 仅表示本机进程与服务正常。进程停止后健康文件仍是旧快照，需结合进程状态与时间判断。

一次实际代理进程退出后，固定域名在 26.53 秒内恢复，二维码 SHA-256 未变。55 项后端和监测回归通过。完整能力、故障边界与费用预算见 [稳定性评估](docs/stability-assessment-2026-12-02.md)。

电脑断电、休眠、Windows 重启和守护自身退出后的系统级自启动，目前尚未配置独立任务；重新执行 start-online.ps1 可恢复。日志位于 `.runtime` 的 public.err.log、admin.err.log、ngrok.out.log、ngrok.err.log、watcher.err.log。不要发送含凭证的日志或配置文件。

## 免费额度与实际负载

没有购买服务器、域名或付费订阅。官方免费计划包含固定开发域名，端点没有强制运行时长上限；额度为出站流量 1GB/月、HTTP 请求 20000 次/月、持续请求速率 4000 次/分钟。

默认不定时探测公网。手动开启后，正常常开 30 天约消耗 1440 次请求。活动参与、刷新和多轮操作需要另外计入。应在账号 Usage 页面查看实际余额。参见 [官方额度](https://ngrok.com/docs/pricing-limits/free-plan-limits)。

手机端已精简路由和状态管理依赖，CSS 内联到首页，活动配置随 HTML 返回。新访客首次进入只需 HTML 和 JS 两次请求，压缩响应体合计约 38KB（不含提示页和响应头）。每轮提交和抽取两次请求，“再参与”不再额外查询配置；后台仍在提交时实时验证活动与库存。200 人每人一轮约 800 次请求，每人五轮约 2400 次，另计刷新、恢复及重试。抽取确认后的动画缩短至普通款 300ms、隐藏款 600ms。只读公网两次请求均返回 200，结果见 `docs/test-results/entry-optimization-20261202.json`。

固定公网入口实测 200 会话同时加载 HTML/JS/CSS，共 600 个请求全部 HTTP 200，但会话首屏 P95 约 15.06 秒，说明集中首访仍慢。模拟使用官方 provider header，不等于 200 部手机渲染。历史本机隔离业务接口 P95 约 0.85～1.05 秒不能当作公网指标。

按用户要求，已取消一小时挂测；短时采样不描述为一小时持续在线。当前依据是固定入口、故障恢复、额度和并发证据，不用运行时长代替分析。

## 首次部署到其他电脑

需要 Python 3.12、Node.js 与 npm。本机用 Node 20.20.2 构建通过，设计环境为 Node 22 或兼容版本。

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
.\scripts\setup.ps1
.\scripts\build.ps1
.\scripts\install-ngrok.ps1
.\scripts\configure-ngrok.ps1
```

configure-ngrok 在本机提示输入免费开发域名和 Authtoken，密钥不回显、不进入聊天。配置保存在限制读取权限、Git 忽略的 `.tools/ngrok/agent.yml`。不要复制或发送个人凭证。当前免费账号使用普通连接，未设置需要额外权限的客户端 SOCKS5 代理选项。

在 `.env` 修改已有对应项，不重复追加：

```dotenv
FREE_TUNNEL_PROVIDER=ngrok
NGROK_DOMAIN=自己的免费开发域名.ngrok-free.dev
```

再执行 start-online.ps1。仅需本机访问则执行 start.ps1。setup 优先使用 requirements-lock.txt 安装 Python 依赖并迁移数据库；build 按前端锁文件执行 npm ci、类型检查和生产构建。迁移不会重置活动。

新数据库默认未开始、奖池为空。可在后台添加、粘贴文本或导入 XLSX，默认启动至少 200 条。仅开发占位且奖池为空、活动未开始时，才执行：

```powershell
.\scripts\seed-demo.ps1 -ConfirmDemoOnly
```

该命令生成 300 条带占位标记的祝福，其中 30 条隐藏款。正式使用前先备份、结束并重置占位活动，再导入正式内容，不直接覆盖数据库。

## 业务、备份和恢复

后台提供奖池管理、导入预览与有效行导入、记录、敏感词、配置、二维码、Excel 导出、数据库备份、活动重置和操作日志。

- 用户原始祝福和署名不可修改；未抽取祝福可调整类型，或在库存允许时移除。
- 等概率抽取、排除本次提交；机会最多兑现一次，结果保存快照。
- 暂停或结束只阻止新提交，已有机会仍可兑现。
- 重置要求活动结束、确认并备份成功；待兑现机会失效须显式强制确认。

后台运行时默认每 10 分钟备份一次，保存在数据目录 backups。暂不自动清理旧备份，需关注磁盘空间。手动备份：

```powershell
.\scripts\backup.ps1
```

数据库默认为 `data/blessings.sqlite3`，可由 BLESSING_DATA_DIR 修改。恢复前停止两个业务服务，保留当前数据库及 WAL/SHM，验证后替换备份。详见 [部署与恢复](docs/deployment.md)。

## 测试和文档

后端/监测回归 55 项通过；手机端凭证状态既有 9 项单元测试通过。用户端已为 ngrok API 请求适配官方 provider header，并通过类型检查和生产构建。后台构建历史通过且有包体积提示；后端测试有一条 TestClient/httpx 弃用提示，均未隐藏。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
Push-Location frontend/user
node --test tests/participation.test.mjs
Pop-Location

# 可选：独立端口和数据库的本机并发测试，不向当前活动灌入数据
.\.venv\Scripts\python.exe tests\load\run_load.py
```

仍需完善或验证：高峰首屏速度、手机 PNG 长按保存、活动场地不同网络、电脑重启后的无人值守启动。当前不包含用户账号、用户历史页、多活动并行或跨域名凭证迁移。

- [需求与设计](blessing-box-design.md)
- [需求与实现说明](docs/requirements.md)
- [API](docs/api.md)
- [部署与恢复](docs/deployment.md)
- [管理员操作](docs/admin.md)
- [稳定性评估及当前证据](docs/stability-assessment-2026-12-02.md)
- [历史本机测试报告](docs/test-report-2026-12-02.md)
- [旧隧道部署历史](docs/current-operation.md)，其中动态地址已停用

cloudflared 及 localhost.run 的脚本作为历史备用保留，不再作为当前主入口。`.env`、数据库、备份、日志、`.runtime`、`.tools`、虚拟环境和 node_modules 不提交 Git。公网不开放管理端口及数据目录。
