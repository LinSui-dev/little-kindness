# API

JSON 成功结构：`{"code":"OK","message":"success","data":{}}`。失败使用相应 HTTP 状态和 `code/message/data`，不回显敏感输入。文件下载直接返回文件流。API 响应禁止缓存；生产不开放自动 API 文档。

## 用户端 `/api/v1/public`

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /activity | 公开活动、长度限制、基础过滤词、是否接受提交，不暴露奖池库存 |
| POST | /participations | 提交祝福，创建机会 |
| GET | /participations/current | 恢复凭证对应当前记录 |
| POST | /participations/draw | 抽取；重复调用返回同一结果 |
| GET | /participations/result | 只获取已完成结果 |

除 activity 外，请求带 `Authorization: Bearer <token>`。使用 crypto.getRandomValues 产生 32 字节随机值并转 base64url；凭证不可放 URL 或二维码。首次发请求前存入 LocalStorage。

提交体：

```json
{"activityId":"UUID","requestId":"UUID","content":"愿你每天都有一点小美好。","anonymous":true,"author":""}
```

提交成功：`data={participationId,status:"PENDING"}`。已完成时：`data={participationId,status:"COMPLETED",result:{content,author,rarity,activityName,cardFooter,drawnAt}}`。时间 ISO 8601 UTC，rarity 为 NORMAL/HIDDEN。不存在凭证返回 404；只有携带未确认原请求的本地状态才可据此重试提交。

## 管理端 `/api/v1/admin`

先 GET `/session`，响应设置 HttpOnly、SameSite=Strict CSRF cookie，并返回 `data.csrfToken`；所有写操作带 `X-CSRF-Token`。Host 必须为本机管理地址，Origin 必须匹配允许列表。session 仅管理进程注册，不能通过公网用户进程访问。

| 方法 | 路径 | 参数/说明 |
|---|---|---|
| GET | /dashboard | 当前活动统计与 runtimeSeconds |
| GET | /blessings | page/pageSize/keyword/rarity/source/status/sort/order |
| POST | /blessings | content/author/rarity |
| PATCH | /blessings/{id} | content/author/rarity 的子集；USER 来源只允许 rarity |
| DELETE | /blessings/{id} | AVAILABLE 状态逻辑移除，库存约束 |
| POST | /blessings/batch-delete | `{ids:[1,2]}`，整批原子移除 |
| POST | /imports/text/preview | text/author/rarity；返回 batchId/items/valid/invalid |
| POST | /imports/excel/preview | multipart 文件字段 file，.xlsx ≤5MB |
| POST | /imports/commit | `{batchId}`；仅导入再次校验有效行，批次幂等 |
| GET | /imports/template | XLSX 模板 |
| GET | /participations、/draw-records | page/pageSize/keyword/status/rarity/start/end；时间用 UTC ISO 8601 |
| GET/PATCH | /config | snake_case 字段；不能直接修改 status 或 activity_id |
| POST | /activity/start、/activity/pause、/activity/resume、/activity/end | 状态转换 |
| GET/POST | /sensitive-words | 列表；新增 `{word}` |
| DELETE | /sensitive-words/{id} | 删除敏感词 |
| GET | /qrcode | 当前 HTTPS 公网根地址的 PNG |
| GET | /exports/{type} | all/remaining/contributions/records/statistics，导出当前活动全部对应数据 |
| POST | /backups | 完整 SQLite 下载，同时存入本地备份目录 |
| POST | /activity/reset | activityId/confirmName/force/acknowledgeLostOpportunities |
| GET | /operation-logs | page/pageSize，返回 items/total |

分页默认每页 20、最多 200；列表返回 `{items,total}`。配置字段：activity_name、description、organizer、card_footer、public_url、min_length、max_length、max_author_length、min_start_stock、warning_stock。public_url 必须为 HTTPS 根地址，不带参数、片段或账号密码。

## 错误

422 INVALID_CONTENT/SENSITIVE_CONTENT/INVALID_AUTHOR；409 ACTIVITY_NOT_STARTED/ACTIVITY_PAUSED/ACTIVITY_ENDED/ACTIVITY_CHANGED/STOCK_INSUFFICIENT/REQUEST_CONFLICT；401 INVALID_TOKEN；403 FORBIDDEN；404 NOT_FOUND；413 INVALID_CONTENT（请求过大）；429 RATE_LIMITED；503 SERVER_BUSY/NOT_BUILT；500 INTERNAL_ERROR。

对未知结果的网络错误、429、503，保留原凭证和原 requestId，不创建新的提交。提交成功但响应丢失先查询 current；抽奖重复请求始终返回原结果。活动 ID 变化后旧凭证失效。
