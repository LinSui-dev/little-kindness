# Windows 部署与恢复

## 本机运行

从根目录执行 setup.ps1 → build.ps1 → start.ps1。所有脚本使用项目 .venv，不依赖全局 Python 包。setup/start 在两个服务创建前执行 Alembic 迁移；不要同时执行多个启动命令。

start 启动两个隐藏进程，均绑定 127.0.0.1，默认公共端口 8000、管理端口 8001；保存 PID、进程启动时间与可执行文件路径至 .runtime。stop 仅停止身份与记录一致的进程，避免 PID 复用误停其他程序。日志在 .runtime；关闭普通访问日志，业务异常仅记录异常类型，不输出输入和凭证。

脚本启动进程不代表验收通过，请在后续验证阶段检查日志及页面。不要以 Vite 开发服务器或 Uvicorn reload 对外提供正式服务。Python 与双前端依赖已安装并提供锁文件；后台 Element Plus 固定在兼容本机 Node 20 的 2.9 补丁系列，未修改全局 Node 版本。setup 优先安装 requirements-lock.txt；双前端 npm ci。源码构建已通过；当前运行入口和部署连通核实结果见 current-operation.md。

.env 支持 BLESSING_DATA_DIR、PUBLIC_PORT、ADMIN_PORT、AUTO_BACKUP_MINUTES 和 ADMIN_ORIGINS。文件使用 KEY=VALUE 格式，不执行 PowerShell 代码。相对数据目录以项目根目录启动时解析。后台仅允许本机 Host/Origin，禁止宽松 CORS。

本机开发：分别在 frontend/user 和 frontend/admin 执行 npm run dev。API 通过各自 Vite 代理转发；管理开发需在 ADMIN_ORIGINS 加入 `http://127.0.0.1:5174`（或实际 localhost 地址），保持后台仍只绑定回环。正式部署留空该字段。

## 免费临时公网入口

安装官方 cloudflared 后执行 start-tunnel.ps1，只映射公共端口。脚本不会购买域名、注册账号、修改防火墙或映射管理端口。复制 .runtime/tunnel.err.log 中生成的 HTTPS 地址到后台配置，再生成二维码。

Quick Tunnel 是免费临时测试入口；官方不保证在线可用性，最多 200 个同时在处理的请求，超出 429。域名随每次新建改变。不要预先长期印刷临时地址；正式活动前用现场网络和真实微信验证。电脑须保持联网、供电，不自动休眠。当前源码未验证大陆网络可达性和微信兼容性。

更换供应商通常保留同一公共端口及数据库，修改隧道配置、公网地址并重发二维码；不必重写前后端。域名变化会使原浏览器存储无法自动读取，尤其影响未兑现机会和原结果恢复。活动中需要保留旧入口或另行设计安全迁移；当前未实现跨域名迁移。

官方依据：https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/

### 当前网络的免费备用入口

cloudflared 已安装，但 Cloudflare 节点 TLS 连接在当前网络下失败。当前 `.env` 选择 localhostrun；start-online.ps1 使用已有本机 HTTP 代理、系统 OpenSSH 和 loopback relay 建立免费匿名 HTTPS 隧道，严格核对官方 SSH 指纹，不修改系统代理、关闭证书验证或上传用户 SSH 身份。配置、进程生命周期和二维码同步见 current-operation.md。免费层域名会周期轮换、带宽共享；该入口不提供 200 并发保证。

## 备份

后台运行时每 AUTO_BACKUP_MINUTES 分钟备份一次（默认 10），启动活动前、结束活动前和重置前强制备份。结束状态提交后另生成一份结束后备份；若此时备份失败，活动保持已结束，接口返回 backupWarning 并在后台提示手动备份，结束前备份仍保留。另支持后台手动备份或 scripts/backup.ps1。使用 SQLite Online Backup API 并执行 integrity_check，不在 WAL 运行时直接复制主文件。备份含参与凭证摘要和业务内容，妥善保管，不放公开目录。

备份位于数据目录 backups；尚未实现备份保留数量及自动清理。备份失败会阻止开始、结束或重置；自动备份失败在管理进程错误日志记录，需查看磁盘空间。数据和备份均不提交 Git。

## 恢复步骤（由管理员明确选择备份后执行）

1. 执行 stop.ps1，确认两个业务服务已停止。
2. 验证所选备份的 `PRAGMA integrity_check` 返回 ok，并检查备份时间。
3. 将当前数据库及仍存在的 -wal/-shm 文件保留到单独目录，避免旧 WAL 混入恢复文件；不要直接删除或覆盖唯一副本。
4. 将所选备份复制为数据目录 blessings.sqlite3，确认数据目录权限。
5. 执行 start.ps1，检查活动状态、祝福库存、待兑现机会及抽取记录。

旧备份之后的数据不包含在恢复结果中。恢复不是普通活动重置；没有用户确认，不自动回滚、覆盖或清理现有数据。

## 待执行的验证

用户后续已授权运行测试：44 项后端业务/API/监测回归、9 项手机端状态单元测试及本机隔离 HTTP 的 200 同步首访、提交、抽奖、混合场景和 1301 次累计参与已完成，详见 test-report-2026-12-02.md。管理 Host/Origin/CSRF、导出公式转义及强制重置备份已覆盖接口或业务回归。真实浏览器、手机微信、端到端数据库恢复和免费公网入口 200 并发仍待验证。
