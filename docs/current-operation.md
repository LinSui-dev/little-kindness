# 当前操作说明（2026-12-02）

## 直接操作

- 管理后台：http://127.0.0.1:8001（仅本机）。
- 本机手机界面：http://127.0.0.1:8000。
- 当前公网 H5：https://public-entry.example.invalid （域名会轮换，以 runtime 文件及后台配置为准）。
- 二维码：项目 `.runtime/activity-qr.png`。
- 集中入口页：项目 `.runtime/entry.html`，包含二维码、手机链接和后台按钮。

活动已经处于 RUNNING，奖池由 300 条明确标注的占位祝福初始化（普通 270、隐藏 30）。已通过公网执行一次部署连通操作，留下 1 条部署核实提交及 1 条完成记录，未删除该历史。正式祝福仍待用户提供；正式活动前先导出备份，再结束并重置活动，导入正式内容，重新开始。

## 安装与网络结果

官方 cloudflared 2026.11.2 位于 `.tools/cloudflared/cloudflared.exe`，下载来源及 SHA-256 保存在同目录 installation.json。最新版本和另一官方兼容版本均无法在当前网络完成 Cloudflare 节点连接；HTTP/2、IPv4 及既有本机代理路径核实后仍出现 TLS EOF，未关闭 TLS 证书检查，也未修改系统网络、安全或代理设置。

为提供可用的零付费入口，当前采用 localhost.run 的无账号免费隧道，使用系统自带 OpenSSH 与 `nokey` 匿名方式，不上传个人 SSH 公钥或新建账号。SSH 服务端 ED25519 指纹已与官方 HTTPS 安全文档核对：`SHA256:pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM`。保持严格主机密钥验证。

当前网络依赖电脑已有的 `http://127.0.0.1:7890` HTTP 代理。项目的 loopback relay 仅把加密 SSH 流量经此代理转发，不解密、记录业务内容或更改代理规则。保持原代理程序运行；公共服务、后台、SSH 隧道及 relay 的进程记录均在 `.runtime`。

## 下次启动

```powershell
.\scripts\start-online.ps1
```

当前 `.env`：`FREE_TUNNEL_PROVIDER=localhostrun`、`FREE_TUNNEL_PROXY=http://127.0.0.1:7890`。免费域名可能周期轮换或在重新连接时改变；以上公网地址只是本次快照，以 `.runtime/public-url.txt` 和后台配置为准。地址失效但隧道仍运行时，再运行 start-online.ps1 可从日志读取最新地址、核实健康接口并更新二维码。

已修复地址解析错误：仅解析带 `tunneled` 的地址分配行，不再把日志中的 `admin.localhost.run` 服务商管理链接当作活动入口。已添加后台监测进程，启动在线入口时自动启用，每 20 秒核实最新分配域名；验证连通后同步后台配置、入口文件和二维码。监测状态保存在 `.runtime/tunnel-health.json`。停止隧道时也停止监测；监测不会重建仍在运行的隧道或清除业务数据。

域名轮换后，已发出的旧链接和旧二维码仍会失效，监测无法让旧域名自动重定向；请从后台二维码页或 `.runtime/entry.html` 获取最新地址。此前域名浏览器中的参与凭证也不会自动迁移到新域名。

查看进程：`.\scripts\status.ps1`。停止全部项目服务：`.\scripts\stop.ps1`。只停止隧道和 relay：`.\scripts\stop.ps1 -TunnelOnly`。重建隧道前注意域名变化会影响浏览器中已有凭证的恢复，不在存在待兑现机会时随意切换。

若未来网络能连通 Cloudflare，可停止当前隧道后将 provider 改为 cloudflare，运行 start-online.ps1，等待 Cloudflare 连接后运行 configure-public.ps1 更新地址。正式活动中切换入口需先处理既有机会。

## 已核实和未核实

已核实公网首页 HTTP 200、public 健康接口、带浏览器 Origin 的祝福提交、盲盒抽奖及结果恢复，公网管理 API 为 404。一次操作记录保存在 `.runtime/operation-check.json`，不包含凭证。

当前浏览器控制接口不可用，因此未核实浏览器渲染、真实手机微信或长按保存。后续已通过 44 项后端/监测回归、9 项手机端状态单元测试及隔离本机 HTTP 服务的 200 并发、1301 次累计参与检查，见 [测试报告](test-report-2026-12-02.md)。尚未验证真实公网入口的 200 人容量。localhost.run 免费层共享带宽、域名轮换，当前可访问不等于长期可用性保证。

官方文档：[Cloudflare 下载](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/)、[localhost.run 免费层](https://localhost.run/docs/free-tier)、[SSH 指纹](https://localhost.run/docs/security)。
