# ProjectX Gateway — 实盘对接可行性调研

**Issue**: INN-139
**Activity Actor**: ict-broker-research
**Approved By**: User (创建调研 issue 2026-05-06 17:35 CST)
**Dispatched by**: Main Session Claude
**Project**: M2 / external integration research
**Status**: Research Findings (READ-ONLY DOC) — 不替 Patrick 拍板;不写 src/ 代码

---

## 0. 前言 / 阅读路径

本文是 `INN-139` 的产出 findings doc,目的是**为 Patrick 在 ProjectX vs Tradovate vs 现有 ADR-001 路线之间做选型提供决策输入**。

所有结论必须**有 URL anchor 引用**;凭印象一律不写。任何文档未明示的字段或行为一律标记为 **DOC-GAP**,并在 §11 风险点和 §10 契约对照表末尾的 CCR draft 区列出。

本调研严格只读:

- ❌ 不接 live API(未申请 key、未发请求测试)
- ❌ 不写 src/ 代码
- ❌ 不动 `contracts.md` / `ADR-001` / `SOUL`
- ✅ 只产出本 findings doc + handoff doc + (条件性) ADR draft

读者顺序建议:

1. §1 元数据(确认调研时点和文档版本)
2. §2 平台概览(**最关键的发现:ProjectX 不是直接 broker,是 prop firm / 评估商共用的 API gateway**)
3. §12 可行性结论 + §13 vs Tradovate 对照(决策核心)
4. §14 后续建议(如选定 ProjectX,主会话需要派的工作)
5. §10 字段级契约对照表(impl 阶段需要)
6. 其余 §3-§9, §11 按需深读

---

## 1. 元数据

| 项 | 值 | 备注 |
| --- | --- | --- |
| 调研开始时间 (本机 UTC) | 2026-05-06T09:35:31Z | `date -Is` |
| 调研开始时间 (Asia/Shanghai) | 2026-05-06 17:35:31 CST | |
| 调研结束时间 (本机 UTC) | 2026-05-06T09:48Z | 提交 PR 时刻附近 |
| 文档站点 | https://gateway.docs.projectx.com/docs/intro/ | 实际访问时 301 → http (HTTP) |
| 文档标题 | "ProjectX Gateway API" | |
| 文档版本号 | OpenAPI `info.version = "1.0.0"` | 来自 https://api.topstepx.com/swagger/v1/swagger.json (调研时点已下载到本地 /tmp,46 KB) |
| 文档"最后更新" | 不公开。文档站点 footer: "Copyright © 2026 ProjectX Trading, LLC" | 无 changelog / release notes 入口 — **DOC-GAP-1** |
| 文档底层框架 | Docusaurus 静态站点;具体内容由 API gateway provider (TopstepX) 后端生成的 OpenAPI 驱动 swagger UI | |
| 状态页 / status page | 未在文档站点找到入口 — **DOC-GAP-2** | |
| Swagger UI | https://api.topstepx.com/swagger/index.html (人类视图);https://api.topstepx.com/swagger/v1/swagger.json (机器视图,本调研以此为 ground truth) | |

**注释**: 本调研把 OpenAPI swagger.json 作为 **source of truth**。Docusaurus 文档站点 (gateway.docs.projectx.com) 在多处与 swagger.json 不一致(例如 Docusaurus 的 place-order 页只列出 6 个 OrderType 值,而 swagger 给出 8 个;Docusaurus 的 retrieve-bars 页声称 `contractId` 是 integer,而 swagger 是 string)。每发现一处不一致都会显式标注。

---

## 2. 平台概览

### 2.1 ProjectX 是什么 — **核心定位发现**

> **ProjectX 不是一个独立 broker**。它是一个 **多租户 / 白标 (white-label) Trading Gateway API**,由 ProjectX Trading, LLC 提供给 prop firm / evaluation provider 使用。**调研访问时,文档站点的 host (`api.topstepx.com`) 直接绑定到 TopstepX 这个 prop firm 实例**。

引用来源(原文摘录):

> "ProjectX is a complete end-to-end solution for prop firms and evaluation providers" — https://gateway.docs.projectx.com/docs/intro/

Connection URLs 页面的 base URL 不是 `*.projectx.com`,而是:

| 类型 | URL | 来源 anchor |
| --- | --- | --- |
| REST API | `https://api.topstepx.com` | https://gateway.docs.projectx.com/docs/getting-started/connection-urls/ |
| SignalR User Hub | `https://rtc.topstepx.com/hubs/user` | 同上 |
| SignalR Market Hub | `https://rtc.topstepx.com/hubs/market` | 同上 |

也即:**当前文档站描述的是 TopstepX 那一份部署**。其他 prop firm(理论上)可能用不同的 host,但本 API 的 wire-format / schema / enum 一致。这点对我们意义重大:

- **如果 Patrick 要在 TopstepX 拿 funded account,本文档就是直接的对接说明**。
- **如果 Patrick 要在另一家用 ProjectX 后端的 prop firm(例如其他评估商)拿 funded account,需要先确认那家有没有公开同样的 gateway URL**。文档没列出"还有谁用 ProjectX",这是 **BLOCKER-1** — 选型上 ProjectX 没"广义对接整个 prop firm 行业"的承诺;它给的是 TopstepX 通道。
- **ProjectX 不会让我们以 retail 身份直接开户用** — 必须先成为 TopstepX 客户(参与 funded account 评估或拿到 funded account),再向"firm"申请 API 凭证。

### 2.2 受众

文档 banner 与 `intro` 措辞:"prop firms and evaluation providers",B2B 定位。但 API 的实际**最终用户是 TopstepX 的 funded trader / evaluation taker** — 调用 API 时是**以 trader(账户持有人)身份**调用,不是以 firm admin 身份。

| 受众 | 是否文档承诺支持 |
| --- | --- |
| Retail 自由开户使用 | ❌ 不支持 (要先过 TopstepX 评估或买 funded account) |
| Prop firm trader (TopstepX) | ✅ 文档主要场景 |
| Prop firm operator (其他基于 ProjectX 后端的 firm) | 模糊 — 文档内只显示 TopstepX 实例,其他 firm 的 instance URL 未在公开文档中列出 |
| Hedge fund / FCM | 文档无任何说法 — DOC-GAP-3 |

**对 ICT 项目意义**: 我们不会以 "retail 用户" 身份直接接入 ProjectX。**先决条件是 Patrick 在 TopstepX 拿到 (a) funded account 或 (b) evaluation account**,然后向 TopstepX 申请 API key。这意味着:

- Stage C 启动前,**Patrick 要先做评估/付费拿账户** — ICT-broker-research 不替这一步决策。
- Demo / sandbox 测试也需要这步先做(因为没有独立 sandbox URL — 见 §2.6)。

### 2.3 注册 + KYC

文档**完全没有注册流程描述**。引用:

> "An API key obtained from your firm. If you do not have these credentials, please contact your firm." — https://gateway.docs.projectx.com/docs/getting-started/authenticate/authenticate-api-key/

也即文档把 onboarding 完全扔给 firm。在 TopstepX 的场景下,这意味着:

- KYC 走 TopstepX 的开户流程(本调研不深入;TopstepX 网站有自己的注册和 KYC 表单,但**不在 gateway docs 范围内**)。
- API key 自助签发还是手工 onboarding,不公开 — **DOC-GAP-4**。

### 2.4 计价模型 / 最低入金 / fee schedule

文档 / swagger 完全没有 fee schedule / commission rate / 最低入金 / API subscription 价格 — **DOC-GAP-5**。**但是**我们能从其他渠道看到一些 hints:

- `LoginErrorCode.ApiSubscriptionNotFound (9)` — 来自 swagger `LoginErrorCode` 枚举。**这意味着 API access 是 paid subscription**。
- `LoginErrorCode.ApiKeyAuthenticationDisabled (10)` — 即使有 subscription,API key 路径可被 firm 关闭。

**对项目意义**: API 接入有可能是**额外付费项**,需要 Patrick 在 TopstepX 那里查清楚:

1. evaluation account / funded account 是否默认带 API access?
2. 如不带,API subscription 单独多少钱?月费?per-connection?
3. 拿了 API access 之后,fee/commission 是按 TopstepX 标准 funded-account 费率?(commission 字段在 Trade 模型里有 — §9 有详述,但具体费率文档不给)

→ **BLOCKER-2:fee/commission 实际数字不在 gateway 文档范围**,要 Patrick 在 TopstepX 客户端 / 客服 / 产品页确认。这是**选型前 Patrick 必须自查的项**,本调研不替他查 — TopstepX 可能随时改价格,gateway 文档不背书。

### 2.5 支持的 firm / clearing 关系

文档不直接说 "TopstepX 后端是哪家 FCM / clearing broker"。这是常识问题:TopstepX 公开使用 Trading Technologies (TT) / 其他 FCM 作为后端清算路径,但**我们不能在本调研里凭印象写**。- DOC-GAP-6。**对项目意义**:Stage C/D 之前不需要知道清算细节,Stage C broker projection 只关心 ProjectX gateway 的语义,清算商对我们透明。

### 2.6 sandbox vs production

**关键发现:文档站点没有明示 sandbox URL**。Connection URLs 页只列出一份 prod URL (`api.topstepx.com`)。但是有两个相关机制:

#### (a) `simulated` 字段 on `TradingAccountModel`

```text
TradingAccountModel.simulated: boolean
```

来源: swagger `TradingAccountModel`,字段 `simulated: true | false`(见 §3.2)。也即一个 user 可以同时有 simulated 账户和 live 账户,**走的是同一份 API URL**。从 trader 角度看,sim 账户 = sandbox。

#### (b) `live: boolean` 字段在多个 read 端点上

- `POST /api/Contract/search` 必填 `live: bool` ("Whether to search for contracts using the sim/live data subscription") — https://gateway.docs.projectx.com/docs/api-reference/market-data/search-contracts/
- `POST /api/Contract/available` 必填 `live: bool` — 同上
- `POST /api/History/retrieveBars` 必填 `live: bool` — https://gateway.docs.projectx.com/docs/api-reference/market-data/retrieve-bars/

这个 `live` 不是 "production switch",而是**"使用 live data subscription 还是 sim/delayed data"** 选择。trader 通常需要为 live data 单独付费;sim data 可能延迟或合成。

**结论**: 没有独立 sandbox 域名。**所有测试都走同一份 prod URL,在一个 simulated 账户上做**。这是一个**重要风险**(详见 §11):

- 测试代码上线前后没有**域名级别的环境隔离**。一个 `accountId` 数字传错就可能从 sim 账户切到 live 账户。
- Stage C 期间 ICT 项目要把 `account_id` 视为**配置项 + 强制启动校验**(校验 `simulated == True`)的硬约束,不能凭信任。

### 2.7 支持的合约族

来源: `POST /api/Contract/available` 示例响应 — https://gateway.docs.projectx.com/docs/api-reference/market-data/available-contracts/(返回的 27 个合约示例):

| Asset class | Symbols (来自 example response) | NQ/MNQ 状态 |
| --- | --- | --- |
| Equity index | ES, NQ, RTY, EMD, NKD (Nikkei) | ✅ NQ 主力支持 |
| Equity index micros | MES, MNQ, M2K | ✅ MNQ 主力支持 |
| FX (大) | EUR, GBP, AUD, CAD, JPY, MXN, NZD, CHF | |
| FX (E-Micro) | E-Micro variants of major pairs | |
| Crypto micros | MBT (Micro Bitcoin), GMET (Micro Ether) | |
| Agricultural | Feeder Cattle, Live Cattle, Lean Hogs | |
| Interest rates | 3-Month SOFR | |

**显著缺失** (with example NQ tickSize=0.25/tickValue=$5,所以这个 universe 是 TopstepX-curated 的):

- ❌ **CL** (Crude Oil)
- ❌ **GC** (Gold)
- ❌ **NG** (Natural Gas)
- ❌ **HG** (Copper)
- ❌ **ZN/ZB/ZF** (Treasury futures)

**对 ICT 项目意义**:

- M1/M2 主力品种 NQ + MNQ(参考 `instructions/Phase1_Kickoff_Prompt_v2.md` 的"股指组" baseline) → ✅ 支持。
- 后续 Phase 11+ 想扩"金属组"(GC) → ❌ TopstepX 暂不支持。Stage C 不会被这个挡住,但 Stage D 后扩品种会被 TopstepX 限制。
- ADR-003 contract rollover 策略不受影响,仍要走我们这边的 continuous-contract symbol convention。

### 2.8 API gateway "shape" 一句话总结

ProjectX gateway = 多租户 prop firm API,TopstepX 是当前可见租户。19 个 REST endpoint(post-only,除一个 `/api/Status/ping` GET) + 两个 SignalR hub(user / market)。整套基于 ASP.NET Core(swagger 2.0 spec dialect)。

---

## 3. Auth 模型

### 3.1 总体

文档明示:

> "We utilize JSON Web Tokens to authenticate all requests sent to the API." — https://gateway.docs.projectx.com/docs/getting-started/authenticate/authenticate-api-key/

> "session tokens are only valid for 24 hours" — https://gateway.docs.projectx.com/docs/getting-started/validate-session/

也即 **JWT bearer token,TTL = 24h**,通过 HTTP `Authorization: Bearer <token>` 头(swagger 中默认)和 SignalR `?access_token=<token>` query string 携带。

### 3.2 两条登录路径

#### (a) `POST /api/Auth/loginKey` — API key 路径

URL: https://gateway.docs.projectx.com/docs/getting-started/authenticate/authenticate-api-key/
Swagger: https://api.topstepx.com/swagger/index.html#/Auth/Auth_LoginKey

请求:
```json
{ "userName": "string", "apiKey": "string" }
```

响应:
```json
{ "token": "...", "success": true, "errorCode": 0, "errorMessage": null }
```

错误码 (`LoginErrorCode`,共 11 个,来自 swagger `LoginErrorCode`):

| 值 | 名称 | 含义/我们的处理 |
| --- | --- | --- |
| 0 | Success | |
| 1 | UserNotFound | 配置 username 错;启动时校验 |
| 2 | PasswordVerificationFailed | (loginApp 用) |
| 3 | InvalidCredentials | API key 错;启动时校验 |
| 4 | AppNotFound | (loginApp 用) |
| 5 | AppVerificationFailed | (loginApp 用) |
| 6 | InvalidDevice | (loginApp 用) |
| 7 | AgreementsNotSigned | TopstepX 端用户协议未签 — Patrick 必须在 TopstepX 客户端先点 |
| 8 | UnknownError | 通用 |
| 9 | **ApiSubscriptionNotFound** | **API access 是付费订阅**,subscription 缺失 |
| 10 | **ApiKeyAuthenticationDisabled** | API key 路径被 firm 禁用,可能是 trader 触发风控 |

适用范围: **trader 自己持有的 API key**,典型情况下 ICT 项目接入用这条路径。

#### (b) `POST /api/Auth/loginApp` — Application 路径

URL: https://gateway.docs.projectx.com/docs/getting-started/authenticate/authenticate-as-application/

请求:
```json
{
  "userName": "admin_user",
  "password": "...",
  "deviceId": "...",
  "appId": "...",
  "verifyKey": "..."
}
```

响应同 loginKey。

适用范围: **firm-admin / 第三方应用对接**(例如平台代多账户调用)。**ICT 项目不应该用 loginApp** — 它假设我们有 firm-admin 凭证,我们没有也不需要。

### 3.3 Token 刷新

`POST /api/Auth/validate` — https://gateway.docs.projectx.com/docs/getting-started/validate-session/

请求: 无 body(只在 header 里带当前 token)。
响应: `{ "success": true, "errorCode": 0, "errorMessage": null, "newToken": "NEW_TOKEN" }`

错误码 (`ValidateErrorCode`):

| 值 | 名称 |
| --- | --- |
| 0 | Success |
| 1 | InvalidSession |
| 2 | SessionNotFound |
| 3 | ExpiredToken |
| 4 | UnknownError |

设计语义:

- token 有效但即将到期 → 用 validate 续期,得到新 token,旧 token 失效。
- token 已经 ExpiredToken → validate 也救不回来,要重走 loginKey。

**ICT adapter 实现要点 (供 trading-flow 后续 impl 参考,本调研不实现)**:

- Adapter 要内置一个 token-manager,每 ~20h 主动 refresh(留 4h 余量),不要等 401。
- 收到 HTTP 401 → 一次自动 loginKey 重登 + 重试(只允许一次,防止 loop)。
- 主动登出走 `POST /api/Auth/logout` (swagger `LogoutErrorCode`: Success/InvalidSession/UnknownError),进程退出时 best-effort 调用。

### 3.4 sandbox vs prod 分离

**没有 URL 级别 sandbox**。详见 §2.6。Auth 角度看,没有专门的 dev/staging token。

### 3.5 Secret 管理建议(供后续 impl)

- API key 落 `.env` / `config/broker.yaml`(`broker.projectx.api_key`),走 `pydantic-settings`,不入 git。
- token 落进程内 / Redis,**不持久化到 disk**(24h 内有效,泄漏面下降)。
- 生产部署时,API key 必须走 secret manager(GCP Secret Manager / AWS Secrets Manager / 等)。
- ⚠️ **CSO 关注点**: Stage C 启用前必须跑一次 `/cso` 安全审计,确认 token / API key 不被 logged 到 stdout / log file / panic stack trace。

---

## 4. Market Data

### 4.1 提供的 feed 类型

按 §2.8 分类:

| Feed | 协议 | 实时还是延迟 | Endpoint / hub |
| --- | --- | --- | --- |
| Historical bars | REST POST | 历史 | `/api/History/retrieveBars` |
| Realtime quote (best bid/best ask/last) | SignalR | 实时(订阅 contractId) | Market Hub `SubscribeContractQuotes(contractId)`,事件 `GatewayQuote` |
| Realtime trade tape | SignalR | 实时 | Market Hub `SubscribeContractTrades`,事件 `GatewayTrade` |
| Realtime market depth (DOM) | SignalR | 实时(L2,深度未明示几档) | Market Hub `SubscribeContractMarketDepth`,事件 `GatewayDepth` |

**没有** Realtime closed-bar / tick-by-tick canonical 流(见 §4.2),L1 quote 需要从 `GatewayQuote` 自行聚合,closed bar 需要 (a) 在 Trade tape 上自聚合,或 (b) 周期性 `retrieveBars` 拉取最近一根 1m,丢弃 partial 仅取 closed。两种路径在 §10 / §11 有详述。

### 4.2 Historical bars — `POST /api/History/retrieveBars`

URL: https://gateway.docs.projectx.com/docs/api-reference/market-data/retrieve-bars/
Swagger: `RetrieveBarRequest` / `RetrieveBarResponse` / `RetrieveBarErrorCode`

请求 (swagger ground truth):
```json
{
  "contractId": "string",                   // ← swagger 是 string
  "live": true,                              // sim or live data subscription
  "startTime": "2026-05-01T00:00:00Z",
  "endTime": "2026-05-06T00:00:00Z",
  "unit": 2,                                 // AggregateBarUnit (见下)
  "unitNumber": 1,
  "limit": 1000,
  "includePartialBar": false                 // ⚠️ 必填字段
}
```

⚠️ **DOC-INCONSISTENCY-1**: Docusaurus retrieve-bars 页声称 `contractId: integer`,但 swagger.json 是 `string`。以 swagger 为准。

`AggregateBarUnit` 枚举(swagger):

| 值 | 含义 |
| --- | --- |
| 0 | Unspecified |
| 1 | Second |
| 2 | Minute |
| 3 | Hour |
| 4 | Day |
| 5 | Week |
| 6 | Month |

→ M1/M2 用 `unit=2, unitNumber=1` 拿 1m,`unit=2, unitNumber=5` 拿 5m,`unit=3, unitNumber=1` 拿 1h,`unit=4, unitNumber=1` 拿 1d。覆盖我们 `Timeframe` enum 现状。

`AggregateBarModel`(响应每根 bar):
```json
{
  "t": "2026-05-06T13:30:00+00:00",   // string(date-time)
  "o": 22300.25,
  "h": 22305.50,
  "l": 22298.00,
  "c": 22302.75,
  "v": 12345                          // int64
}
```

⚠️ **DOC-GAP-7**: `t` 字段语义(open-time vs close-time)未在文档明示。我们 contracts.md §2.7 要求所有 normalized closed candle 必须 `ts_utc = open-time`。**ProjectX adapter impl 必须先做经验性确认**(对一根已知 1m bar,看 `t` 是 13:30 还是 13:31)然后在 adapter 内 normalize。**这是 BLOCKER-3**(adapter impl 阶段必决);本调研不发请求所以无法直接验证,但 §2.7 closed candle 的语义本来就要求 adapter 兜底。

`includePartialBar`:
- `false` → 仅返回完整 closed bar。**ICT 项目应该硬编码 `false`**。
- `true` → 包含当前 partial bar。**禁止使用** — 违反 contracts.md §2.7 closedness 不变量。

`limit`:
- 文档明示: "The maximum number of bars that can be retrieved in a single request is 20,000." — https://gateway.docs.projectx.com/docs/api-reference/market-data/retrieve-bars/
- → 1m bar × 20000 ≈ 13.9 天。LTF 回填一周内 OK;如果要拉一个月 1m 数据,要分页 ~3 次。
- 5m × 20000 ≈ 69 天;1h × 20000 ≈ 833 天 → 通常一次拉够。

错误码 (`RetrieveBarErrorCode`):
| 值 | 名称 |
| --- | --- |
| 0 | Success |
| 1 | ContractNotFound |
| 2 | UnitInvalid |
| 3 | UnitNumberInvalid |
| 4 | LimitInvalid |

历史深度 → **DOC-GAP-8**(文档不写"我们提供多少天/年的历史")。**impl 阶段必测**:在不同 unit 上找最早可拉日期。M1 现状(local_historical replay)不依赖 ProjectX 历史,Stage D 才需要长历史。

### 4.3 Realtime quote — `GatewayQuote`

来源: https://gateway.docs.projectx.com/docs/realtime/

订阅: `SubscribeContractQuotes(CONTRACT_ID)` (在 Market Hub 上)
事件: `GatewayQuote`

字段:
| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `symbol` | string | 实际是 contractId / symbolId(文档措辞含混 — DOC-GAP-9) |
| `lastPrice` | decimal | |
| `bestBid` | decimal | |
| `bestAsk` | decimal | |
| `change` | decimal | day change |
| `volume` | int | day volume(累计) |
| `timestamp` | datetime | 报价时刻 |

**不是** closed-bar 推送 — 这是 L1 quote tick 流,推送频率受 prop firm + market data subscription 等级影响。

### 4.4 Realtime trade tape — `GatewayTrade`

订阅: `SubscribeContractTrades` (注意不带 contractId 参数 — 订阅所有 contract 还是 firm 默认 contract 范围未明示 — DOC-GAP-10)
事件: `GatewayTrade`

字段:
| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `symbolId` | string | |
| `price` | decimal | |
| `timestamp` | datetime | |
| `type` | enum (TradeLogType) | trade 性质,具体值未在公开文档列 — DOC-GAP-11 |
| `volume` | int | |

⚠️ 注意 `GatewayUserTrade`(用户自身的 trade,在 user hub)和 `GatewayTrade`(市场 trade tape,在 market hub)是两个不同事件。**两边都用 `Trade` 名字,容易混**。impl 时 adapter 必须严格分桶。

### 4.5 Realtime depth (DOM) — `GatewayDepth`

字段:
| 字段 | 类型 |
| --- | --- |
| `timestamp` | datetime |
| `type` | enum (DomType) — 具体值未列 |
| `price` | decimal |
| `volume` | int |
| `currentVolume` | int |

DOM 几档(2/5/10)未文档化 — DOC-GAP-12。M1 / M2 不消费 DOM,Stage D 才考虑。

### 4.6 限频(market data 角度)

`/api/History/retrieveBars` 限频:
- **50 requests / 30 seconds** (≈ 1.67 req/s) — https://gateway.docs.projectx.com/docs/getting-started/rate-limits/

→ M1 fixture 回填如果一次拉 30 天 1m 数据需要 3 次请求;1.67 req/s 充足。
→ Stage D realtime gap-fill(每根新 closed bar 后追加 retrieveBars 校核)单 contract 单 1m → 1 req/min,完全在限频内;多 contract × 多 timeframe 累加要监控。

SignalR hub 限频 → **DOC-GAP-13**(没说每 hub 几个连接 / 每秒几条消息)。

### 4.7 历史回填可观测性

✅ 有 `retrieveBars` REST endpoint,可批量回填。
✅ `includePartialBar=false` 可严格只取 closed。
⚠️ 历史深度未文档化(DOC-GAP-8)。
⚠️ closed bar timestamp 语义(open-time vs close-time)未文档化(DOC-GAP-7)。

---

## 5. Order Entry

### 5.1 端点矩阵

| 操作 | Endpoint | swagger 定义 |
| --- | --- | --- |
| 下单 | `POST /api/Order/place` | `PlaceOrderRequest` → `PlaceOrderResponse` |
| 撤单 | `POST /api/Order/cancel` | `CancelOrderRequest` → `CancelOrderResponse` |
| 改单 | `POST /api/Order/modify` | `ModifyOrderRequest` → `ModifyOrderResponse` |
| 查全部订单 | `POST /api/Order/search` | `SearchOrderRequest` → `SearchOrderResponse` |
| 查 open 订单 | `POST /api/Order/searchOpen` | `SearchOpenOrderRequest` → `SearchOrderResponse` |

### 5.2 OrderType 矩阵 — **完整 swagger 枚举**

```text
0 = Unknown
1 = Limit
2 = Market
3 = StopLimit            ← Docusaurus place-order 页 OMITTED;只有 swagger 列出
4 = Stop
5 = TrailingStop
6 = JoinBid              ← passive bid join
7 = JoinAsk              ← passive ask join
```

⚠️ **DOC-INCONSISTENCY-2**: Docusaurus place-order 页 https://gateway.docs.projectx.com/docs/api-reference/order/order-place/ 列出的 OrderType 是 `1=Limit, 2=Market, 4=Stop, 5=TrailingStop, 6=JoinBid, 7=JoinAsk`,**遗漏了 `3=StopLimit`**。Swagger 是 ground truth — `StopLimit=3` 存在,我们用得上(详见 §10 mapping)。

ICT 项目角度的对应:

| ICT `OrderIntent.order_type` | ProjectX `type` | 备注 |
| --- | --- | --- |
| `"limit"` | 1 (Limit) | ✅ 直接映射 |
| `"market"` | 2 (Market) | ✅ |
| `"stop_limit"` | 3 (StopLimit) | ✅(尽管 Docusaurus 没列) |
| (未来) Stop | 4 (Stop) | |
| (未来) Trailing | 5 (TrailingStop) | 我们 `TVPaperBrokerAdapter._CAPS.supports_trailing_sl=False`,Stage C 可以打开 |

OCO / bracket → 不是独立 type,而是通过 `stopLossBracket` + `takeProfitBracket` 子对象表达,详见 §5.5。

### 5.3 OrderSide 矩阵

```text
0 = Bid    ← Bid = "买进"(我们 buy)
1 = Ask    ← Ask = "卖出"(我们 sell)
```

⚠️ **直觉陷阱**: Bid/Ask 的常见含义是"挂单价",这里被借用作 buy/sell 方向。`OrderSide=0` 表示**挂在 Bid 一侧 (i.e. 买方挂单 / market buy)**,`OrderSide=1` 表示**挂在 Ask 一侧 (i.e. 卖方挂单 / market sell)**。

**对照 ICT contracts.md §6.4**:
| ICT `OrderIntent.side` | ProjectX `side` |
| --- | --- |
| `"buy"` | 0 (Bid) |
| `"sell"` | 1 (Ask) |

→ adapter impl 要在两个映射表之间显式转换,**绝不能"直接传"**。**这是常见 bug 来源,要在 adapter unit test 里专门写 truth-table 测试**。

### 5.4 OrderStatus 矩阵 — 完整 swagger 枚举

```text
0 = None
1 = Open
2 = Filled
3 = Cancelled
4 = Expired
5 = Rejected
6 = Pending
7 = PendingCancellation
8 = Suspended
```

→ ProjectX 比我们当前 `BrokerAdapter.OrderStatus` 多两个状态(`Pending`, `PendingCancellation`)。映射表见 §10。

### 5.5 Bracket(SL / TP)— **关键发现:tick offset,不是绝对价**

`PlaceOrderBracket` (swagger):
```json
{
  "ticks": "int32",
  "type": "OrderType"      // 通常 Stop=4 配 SL,Limit=1 配 TP
}
```

也即 SL 和 TP 用**相对入场价的 tick 偏移量**表达,不是 absolute price。

例: 我们要在 NQ (tickSize=0.25) 上 long entry @22300.00,SL @22290.00,TP1 @22320.00:
- `stopLossBracket = { ticks: int(round((22300 - 22290) / 0.25)) = 40, type: 4 }`
- `takeProfitBracket = { ticks: int(round((22320 - 22300) / 0.25)) = 80, type: 1 }`

**这是 contract 层面最大的 mapping 工作**。我们 `OrderIntent.stop_price` 和 `OrderIntent.target_prices` 是 **absolute Decimal**。adapter 需要:

1. 读 `Contract.tickSize`(从 `contract-search` 缓存)。
2. 把 `entry_price` 与 `stop_price` 之差除 tickSize round 到 int → `stopLossBracket.ticks`。
3. **舍入策略**: 必须 round to nearest tick;`floor` / `ceil` 都会偏置 SL 距离从而扭曲 RiskDecision 的 sizing 假设。我们 §10 CCR draft 会列这一项。

⚠️ **关键限制**:

- bracket 只能在 entry place 时一次性带上,**不能事后单独加 bracket**。意味着 entry order 还在 Pending / Open 时,SL 已经登记。
- bracket 只支持单 TP(一个 `takeProfitBracket`)。**M2 INN-121 的 TP1 / TP2 多档 TP 不能用 ProjectX 原生 bracket** — 必须由我们的 PostFillBarStepMonitor 在 fill 后基于 closed bar 触发,然后通过 `partialCloseContract` / `closeContract` 平仓。详见 §10 §11。
- **bracket 只支持 OCO 关联到本仓位**,不支持把多仓位一起 bracket。

### 5.6 PlaceOrderRequest 完整 schema

```json
{
  "accountId": 12345,             // int32, required
  "contractId": "CON.F.US.ENQ.U25",  // string, required
  "type": 1,                       // OrderType enum, required (1=Limit)
  "side": 0,                       // OrderSide enum, required (0=Bid=buy)
  "size": 1,                       // int32 contracts, required
  "limitPrice": 22300.00,          // decimal, optional (required for Limit/StopLimit)
  "stopPrice": 22290.00,           // decimal, optional (required for Stop/StopLimit)
  "trailPrice": null,              // decimal, optional (TrailingStop only)
  "customTag": "ict-OI-9f3b...",   // string, optional — 我们的 idempotency hook
  "stopLossBracket": { "ticks": 40, "type": 4 },
  "takeProfitBracket": { "ticks": 80, "type": 1 }
}
```

PlaceOrderResponse:
```json
{
  "success": true,
  "errorCode": 0,                  // PlaceOrderErrorCode
  "errorMessage": null,
  "orderId": 9056                  // int64
}
```

关键观察:

1. **没有 `timeInForce` 字段** — ProjectX 不支持 TIF 输入。**这是 contracts.md §6.4 与 ProjectX 之间的语义 gap**:我们 `OrderIntent.time_in_force` 字段必须在 adapter 层 drop 掉,并且**M2 / Stage C 期间所有提交到 ProjectX 的 OrderIntent.time_in_force 必须固定为某一个值**(实际默认行为未文档化 — DOC-GAP-14;经验法则是 day order / GTC 视品种而定,需要 impl 测试)。

   → **CCR-draft (见 §10):** 要么 (a) 把 `OrderIntent.time_in_force` 改成 `Literal["broker_default"]` for ProjectX 路径并加文档注释,要么 (b) 接受文档差异在 adapter projection 层吃掉但在 OrderIntent 层保留 enum,impl 文档显式说"ProjectX 不读 TIF"。

2. **没有 `linkedOrderId`** — 同一 OCO group 不能跨 entry 复用。

3. **`customTag`** — string,无长度限制(swagger 未约束)。**这是我们的 `OrderIntent.id` UUID round-trip 工具** — 把我们 UUID 写进 `customTag`,broker reflect 回来在 OrderModel.customTag 字段里能查到 → adapter 可以做 idempotent dedup / 根据 broker_ref 反查我们 OrderIntent。**注意**: `customTag` 是用户写值,但 `orderId` 是 broker assign。两者都不是 idempotency key — ProjectX 没有原生 idempotency,**重复提交同一 customTag 不会被拒**。adapter 层要自己保留 in-flight set 或 outbox table 来防重。

4. `accountId: int32` — 与我们 `OrderIntent` 的 UUID 字段不直接对应(我们没 accountId);**accountId 在 adapter 层从配置读**。

### 5.7 Modify Order

```json
{
  "accountId": 12345,
  "orderId": 9056,
  "size": 2,                  // optional
  "limitPrice": 22301.00,     // optional
  "stopPrice": 22291.00,      // optional
  "trailPrice": null
}
```

只能改 size / limitPrice / stopPrice / trailPrice。**不能改 type / side / TIF / bracket**(bracket 一旦 place,后续要单独 cancel / replace)。

错误码 (`ModifyOrderErrorCode`): Success(0), AccountNotFound(1), OrderNotFound(2), Rejected(3), Pending(4), UnknownError(5), AccountRejected(6), ContractNotFound(7).

`Pending(4)` — 订单处于 pending 状态时不能 modify。Polling 后再试。

### 5.8 Cancel Order

```json
{ "accountId": 12345, "orderId": 9056 }
```

错误码 (`CancelOrderErrorCode`): Success(0), AccountNotFound(1), OrderNotFound(2), Rejected(3), Pending(4), UnknownError(5), AccountRejected(6).

### 5.9 Search Orders

`SearchOrderRequest`:
```json
{
  "accountId": 12345,
  "startTimestamp": "2026-05-01T00:00:00Z",
  "endTimestamp": "2026-05-06T23:59:59Z"     // optional
}
```

⚠️ **没有按 status/contractId/side 过滤的字段**。也即如果当天 600 个 order,我们要全部拉回来 client-side 过滤。

⚠️ **没有分页**(no offset / no limit / no continuation token)— **DOC-GAP-15**。如果当日 order 量很大,response 大小未知。**风险**: 大 response 可能撑爆内存或被网关 truncate。impl 必备一个 chunked startTimestamp 切片策略。

`SearchOrderResponse` 返回的每个 order 是 `OrderModel`(完整 shape 见 §3.2 / §10):

```text
OrderModel = {
  id: int64,
  accountId: int32,
  contractId: str,
  symbolId: str,
  creationTimestamp: datetime,
  updateTimestamp: datetime?,
  status: OrderStatus,
  type: OrderType,
  side: OrderSide,
  size: int32,
  limitPrice: decimal?,
  stopPrice: decimal?,
  fillVolume: int32,                  // 累计已成交手数
  filledPrice: decimal?,              // VWAP fill price?(语义不明 — DOC-GAP-16)
  customTag: str?
}
```

### 5.10 Search Open Orders

`SearchOpenOrderRequest`:
```json
{ "accountId": 12345 }
```

返回当前未终结的 orders(status ∈ {Open, Pending, PendingCancellation, Suspended})。比 Search Orders 简单,不要时间窗。

---

## 6. 撮合行为 / Fill Semantics

### 6.1 Partial fill

`OrderModel.fillVolume` 字段累加,`size` 不变。要判断"还差多少"用 `size - fillVolume`。Status:

- 未成交: `Open` (1) 或 `Pending` (6)
- 部分成交但仍 Open: 文档没明示是否仍 `Open` 直到 fully filled — **DOC-GAP-17**。从 OrderStatus 枚举推测:`Open` 仍是 active state,partial fill 期间 status 不切到独立 "PartiallyFilled" 状态(没这个值)。adapter 必须用 `fillVolume` 推断 partial。
- 完全成交: `Filled` (2)
- 撤掉: `Cancelled` (3)
- 过期: `Expired` (4)
- 拒绝: `Rejected` (5)

→ 我们 `ExecutionReport.status` 之 `partially_filled` 不能直接读 OrderStatus,要 adapter 根据 `fillVolume > 0 && fillVolume < size && status==Open` 推断。详见 §10 mapping。

### 6.2 Fill timestamp 精度

`HalfTradeModel.creationTimestamp: string(date-time)` — ISO 8601。examples 显示 microsecond precision (`+00:00` offset, e.g. "2025-04-21T19:52:32.175721+00:00")。

`OrderModel.updateTimestamp` 为 fill 后的 update 时刻;不必然等于 fill 时刻,但通常是。**fill 时刻应优先取 `Trade.creationTimestamp`,不要取 OrderModel 的字段**。

**对 ICT contract 意义** — 我们 `ExecutionReport.filled_at` 必须 timezone-aware UTC,`+00:00` 满足条件。✅

### 6.3 Slippage 文档化承诺

❌ 文档**完全没说**预期 slippage / 最坏 slippage / latency SLA。

`HalfTradeModel.price` 是实际成交价,但**没有 reference price** 字段(submit 时的 mid?bid?ask?)— 即 broker 不告诉我们"原本应该 fill 在哪"。我们 `ExecutionReport.slippage` 字段需要 adapter 在本地计算: `slippage = avg_fill_price - submit_reference_price`,后者从 SignalR Quote 取最近 mid 或 bid/ask 的 snapshot。

→ **DOC-GAP-18**: ProjectX 不提供 reference price → ICT 项目要自己保留 submit-时刻的 quote snapshot。

### 6.4 Latency SLA

❌ 完全没文档化 — **DOC-GAP-19**。M1/M2 期间 paper 路径无所谓;Stage D 加 production trader 监控时要自己测 p50/p99。

### 6.5 拒单延迟

PlaceOrderResponse 是同步 — REST POST 返回时已经知道 success/errorCode。**但** "Order accepted (success=true) → broker confirmed live on book" 不是同步:订单可能先 Pending(6),要等 SignalR `GatewayUserOrder` 推送 Pending → Open 转换 / 或轮询 `searchOpen` 确认。

### 6.6 Same-bar 竞争: SL 与 TP 同时 hit

ProjectX 没文档化 bracket 在 same-bar SL+TP 同时被价格穿越时 fill 哪一边 — **DOC-GAP-20**。

我们 contracts.md §6.5.2.4 明确 conservative pessimistic = 先 SL 再 TP。**ProjectX bracket 是 server-side OCO**,fill 顺序由对家所撮合的市场行为决定,不受我们控制。这意味着:

- **ProjectX bracket OCO 不一定遵守我们 §6.5.2.4 的 same-bar 顺序**。
- → 进一步加强我们 M2 INN-121 PostFillBarStepMonitor 的必要性: **Stage C/D adapter 应该不依赖 ProjectX server-side bracket,只用它做 hard backstop**(防 monitor 挂掉、防网络断),主路径用 closed bar 触发 partial close / close。
- → CCR draft (§10): 明确 ICT 项目对 ProjectX bracket 的使用策略 — 仅作为安全网,主路径走 PostFillBarStepMonitor。

---

## 7. 风控 / 限频

### 7.1 全局 rate limit

来源: https://gateway.docs.projectx.com/docs/getting-started/rate-limits/

| Endpoint scope | Limit |
| --- | --- |
| `POST /api/History/retrieveBars` | 50 req / 30s (≈1.67 req/s) |
| 所有其他 endpoint | 200 req / 60s (≈3.33 req/s) |

429 行为: HTTP 429 Too Many Requests + 文字 "reduce your request frequency and try again after a short delay"。**没文档化 backoff 推荐值**,**没 X-RateLimit-* 响应头** — DOC-GAP-21。

ICT adapter 实现要点:
- token-bucket 包裹所有 REST 调用,200/60s 全局桶 + 50/30s 历史桶。
- 429 收到 → 指数 backoff 1s/2s/4s/8s,3 次失败 → 抛 BrokerConnectionError。
- 不做 wallclock-blocking sleep — 用 `asyncio.sleep`。

### 7.2 Per-account daily order quota

❌ 文档未说。**很可能 firm 级别有 quota**(TopstepX 评估账户有日 max position size、daily loss、max loss 等"评估规则",但这些不在 gateway docs 范围)— DOC-GAP-22。

### 7.3 Concurrent SignalR connections

❌ 文档未说每 user 几连接、每 firm 几连接、是否有 sticky subscription 限制 — DOC-GAP-23。

### 7.4 Server-side dead-man switch / heartbeat-based auto-cancel

❌ **完全没有原生 dead-man switch**。
- SignalR 自身有 `withAutomaticReconnect`,但只是恢复连接,不会代我们撤单 / 平仓。
- 没有"server-side: 如果 client 断连 X 秒,自动平所有仓"这种保护。

→ **关键风险**(详见 §11)。ICT 项目 Stage D 要自己做 heartbeat-driven safety:adapter 心跳 + 进程外 watchdog,断连超过阈值 → 走 `closeContract` 全平。

### 7.5 OutsideTradingHours

`PlaceOrderErrorCode.OutsideTradingHours = 5` — broker 拒非交易时段下单。我们要内置 session-calendar awareness(参考 contracts.md §4 SessionCalendar / CCR-0004)以避免无意义提交。

### 7.6 AccountViolation / AccountRejected

`PlaceOrderErrorCode`:
- `AccountViolation = 4` — 触发 prop firm 风控(daily loss / drawdown / max contracts)
- `AccountRejected = 10` — 账户级别被禁(suspended)
- `AccountNotFound = 1` — 配置错的 accountId

→ adapter 收到 AccountViolation / AccountRejected → 不要重试,触发 `AppShutdown` 级 alert,通知 trader。Stage D 要明确 trip-and-stop 策略。

---

## 8. 合约 / Instrument Spec

### 8.1 Contract endpoint 矩阵

| Endpoint | 用途 |
| --- | --- |
| `POST /api/Contract/search` | 按 `searchText` 搜文本 |
| `POST /api/Contract/searchById` | 按 `contractId` 精确查 |
| `POST /api/Contract/available` | 列当前可交易的 contract |

### 8.2 ContractModel 字段

```text
ContractModel = {
  id: str,                  // 完整 contractId,e.g. "CON.F.US.ENQ.U25"
  name: str,                // 显示符,e.g. "NQU5"
  description: str,         // e.g. "E-mini NASDAQ-100: September 2025"
  tickSize: decimal,        // e.g. 0.25
  tickValue: decimal,       // e.g. 5  ← 单 tick 的账户美元价值
  activeContract: bool,     // 当前是否为主力 / 是否还可交易
  symbolId: str             // e.g. "F.US.ENQ" ← 跨月统一根
}
```

**关键映射**:

- ICT `point_value` (账户货币 per point per contract) = `tickValue / tickSize`
- 例: NQ tickSize=0.25, tickValue=$5 → point_value = $20 ✅(与 contracts.md §6.3.1 内置默认 20 一致)
- 例: MNQ tickSize=0.25, tickValue=$0.50 → point_value = $2 ✅(与默认 micro $2 一致)

→ Stage C adapter 可以**自动从 ContractModel 推 point_value**,补完我们 contracts.md §6.3.1 中"caller 必须显式传值"的痛点。CCR-0004 / `InstrumentMetadata` registry 可以以 ProjectX 数据为初始 source,offline replay 用其 cached snapshot。

### 8.3 contractId convention

格式: `CON.F.US.<SYMBOL_ROOT>.<MONTH_LETTER><YEAR_DIGIT>`

例:
- `CON.F.US.ENQ.U25` = E-mini NASDAQ September 2025 (U=Sep)
- `CON.F.US.ENQ.H25` = E-mini NASDAQ March 2025 (H=Mar)
- `CON.F.US.MNQ.U25` = Micro E-mini NASDAQ Sep 2025
- `CON.F.US.GMET.J25` = Micro Ether April 2025 (示例响应)

CME 月份字母编码标准:

| 月 | 字母 |
| --- | --- |
| Jan | F |
| Feb | G |
| Mar | H |
| Apr | J |
| May | K |
| Jun | M |
| Jul | N |
| Aug | Q |
| Sep | U |
| Oct | V |
| Nov | X |
| Dec | Z |

`symbolId` 是跨月稳定根(`F.US.ENQ` for NQ family)。

**对 ICT 项目意义**: 我们的 continuous contract symbol convention(ADR-003 决议的)与 ProjectX 不一致 — 我们用 `NQ1!` / `NQ` 这种连续合约符号。**adapter 要负责 (a) "我们的连续符号" → "当前主力 ProjectX contractId" 的映射**,通过 (b) `Contract/available + activeContract=true` 周期 refresh 拿主力 + 月份切换检测。

### 8.4 Rollover policy

❌ 文档不写 ProjectX 自己的 rollover policy。`activeContract` boolean 是唯一信号 — 当一个 contract 切到非主力,`activeContract` 变 false。

→ **ICT 项目继续按 ADR-003 自管 rollover**;adapter 周期(每分钟 / 每小时)轮询 `Contract/available`,检测当前主力切换,并在切换时机触发我们的 `RolloverBoundary` 事件(contracts.md §6.4 / SessionCalendar 相关)。

### 8.5 session calendar

❌ 文档不提供 trading session 时间 / holiday calendar / maintenance window。我们要在 client 自己维护(已经在 ADR-003 / SessionCalendar 范围内)。

---

## 9. 对账 / 复盘 / Trade History

### 9.1 主端点:`POST /api/Trade/search`

`SearchTradeRequest`:
```json
{
  "accountId": 12345,
  "startTimestamp": "2026-05-01T00:00:00Z",
  "endTimestamp": "2026-05-06T23:59:59Z"     // optional
}
```

`SearchHalfTradeResponse.trades[]` — 每条 `HalfTradeModel`。

### 9.2 HalfTradeModel — **关键发现:half-turn 模型**

```text
HalfTradeModel = {
  id: int64,
  accountId: int32,
  contractId: str,
  creationTimestamp: datetime (ISO 8601, microsecond),
  price: decimal,
  profitAndLoss: decimal?,        // ← null = "half-turn" / opening leg
  fees: decimal,
  commissions: decimal,           // ← swagger 才有,Docusaurus 没列
  side: OrderSide,
  size: int32,
  voided: bool,                   // ← retro-bust flag
  orderId: int64
}
```

**关键语义**:

1. **HalfTrade = 单边成交**。一笔 round-turn (open + close) 在 ProjectX 里是**两条 HalfTrade 记录**:opening leg `profitAndLoss=null`,closing leg `profitAndLoss=<计算值>`。
2. `fees` + `commissions` 拆开,我们可以 sum 拿总扣费(Trade.fees + Trade.commissions)。**比 Tradovate 一些视图更细**。
3. `voided=true` — 交易被 retroactively bust(多发生在交易所判错单 / clearing 错误)。**ICT 项目对账时必须 filter voided=false** 或在 reconciliation 时显式重算。
4. `orderId` 关联 `OrderModel.id` — 可以从 trade 反查到原 order。
5. **没有 reference / submit price**,所以 slippage 要自算(见 §6.3)。

### 9.3 与 OrderModel 的关系

| 来源 | 看到的事实 |
| --- | --- |
| OrderModel | order 状态机、累计 fillVolume、average filledPrice |
| HalfTradeModel | 每个独立 fill(可能多笔同一 order)、price、fees、commissions、voided |

⚠️ **partial fill 多次撮合**: 同一 OrderId 可能对应多条 HalfTrade(每笔成交一条),OrderModel 的 `filledPrice` 是 VWAP 推测,但不在文档中明示。**保险做法是从 HalfTrade 自算 VWAP**:

```text
avg_fill_price = sum(trade.price * trade.size for trade in trades_for_order) / sum(trade.size for ...)
```

### 9.4 Position lifecycle event stream

❌ **没有专门的 "PositionEvent" 流**。ICT 项目要自己拼接 lifecycle:

- `GatewayUserOrder` (SignalR) → entry order PendingCancellation/Open/Filled/Cancelled
- `GatewayUserPosition` → averagePrice / size 更新(open / partial / closed via size→0)
- `GatewayUserTrade` → 每笔 fill(包含 orderId 链接回 OrderIntent)

重建逻辑: 当 `GatewayUserPosition.size==0` 视为 closed;之前的 `size>0` 是 open。

### 9.5 Commission breakdown

`HalfTradeModel.fees` + `commissions`(两个字段)— 比某些 broker 一个总数更友好。但是**没有进一步拆成 exchange fee / NFA fee / firm markup** — DOC-GAP-24。对 ICT 内部 P&L 复盘够用。

### 9.6 实际 position close 路径

| 操作 | Endpoint |
| --- | --- |
| 平全部某 contract | `POST /api/Position/closeContract` (accountId, contractId) |
| 平部分 | `POST /api/Position/partialCloseContract` (accountId, contractId, size) |

**注意**: close 是**通过下一个市场单实现**,不是 broker 内部 transfer。所以会产生新 OrderId + 新 HalfTrade,close 价格不可预知(market order)。

→ ICT M2 INN-121 PostFillBarStepMonitor 触发 SL/TP 时,在 ProjectX 调用 `closeContract` 而非自己 place 一个反向 market order。

→ ⚠️ closeContract 没有"按价格 limit 平"的选项 — 它就是 market exit。如果想 SL 用 stop limit 优于 market,**只能走 OrderModel place(reverse Stop / StopLimit order)** 而不是 `closeContract`。**这是一个潜在 surprise**:M2 INN-121 默认走 stop trigger price 作为 fill price 的语义需要 adapter impl 决定到底 (a) 用 closeContract 走 market(可能滑点)还是 (b) 用 place + side 反向 + Stop type 用我们记录的 stop_price(更精确但更多 API surface)。

→ **CCR draft (§10):** ICT 项目要在 spec 中决定 ProjectX exit path 是 closeContract 还是反向 Stop order。建议默认 (b) 反向 Stop,close 失败时退回 closeContract。

---

## 10. ICT 项目契约对照(字段级)

### 10.1 `OrderIntent` (contracts.md §6.4) ↔ `PlaceOrderRequest` + `OrderModel`

| ICT 字段 | 类型 | ProjectX 映射 | 备注 / Gap |
| --- | --- | --- | --- |
| `id` | UUID | `customTag` (string,无长度上限) | adapter 把 UUID hex 写进 customTag,broker 反射回来即可对账。**注意**:customTag 不是 idempotency key — 重复提交不会被 broker dedup。adapter 要自维护 in-flight set。 |
| `candidate_id` | UUID | (不投影到 broker) | 仅本地;adapter 不传 |
| `risk_decision_id` | UUID | (不投影到 broker) | 仅本地 |
| `symbol` | str (我们连续符号 e.g. "NQ1!") | `contractId` (string,e.g. "CON.F.US.ENQ.U25") | adapter 维护 `(symbol, ts) → contractId` mapping(基于 `Contract/available + activeContract=true`)。Rollover 时切。**这是 adapter 主要工作之一**。 |
| `side` | "buy" \| "sell" | `side`: 0 (Bid=buy) \| 1 (Ask=sell) | 反直觉但定义清晰。adapter 内显式 mapping 函数 + truth-table unit test。 |
| `order_type` | "limit" \| "market" \| "stop_limit" | `type`: 1 (Limit) \| 2 (Market) \| 3 (StopLimit) | 直接映射。**注意**:Docusaurus 漏掉 `3=StopLimit`,以 swagger 为准。 |
| `quantity` | Decimal(integer contracts) | `size`: int32 | int 投影。如果我们 RiskDecision sizing 出 1.5 contracts(理论不应该,§6.3.1 要 floor),adapter 要 raise。 |
| `entry_price` | Decimal | `limitPrice` (when type ∈ {Limit, StopLimit}) | Market order 不传 limitPrice。 |
| `stop_price` | Decimal | (a) `stopPrice` (when type ∈ {Stop, StopLimit, TrailingStop});(b) `stopLossBracket.ticks = round((entry - stop) / tickSize)` for bracket SL | **关键 mapping**:绝对价 → tick offset。需要 contract.tickSize cache。 |
| `target_prices` | list[Decimal] | (a) 单 TP 用 `takeProfitBracket.ticks = round((tp - entry) / tickSize)`;(b) 多 TP **不能用原生 bracket** — 由 PostFillBarStepMonitor 在 fill 后通过 `partialCloseContract` 实现 | M2 §6.5.2 spec 已经设计了 monitor 路径 ✅。Stage C 重要约束:bracket 仅用于 hard backstop,主路径走 monitor。 |
| `time_in_force` | str | (无对应) | **DOC-GAP-14**。CCR draft 见下。 |
| `status` | "draft" \| "ready" \| "submitted" \| "cancelled" \| "rejected" | adapter 维护(投影 OrderModel.status) | adapter 端状态机驱动。 |
| `created_at` | datetime | `creationTimestamp` (来自 OrderModel) | adapter 在收到 PlaceOrderResponse 后 echo broker 时间。 |

### 10.2 `ExecutionReport` (contracts.md §6.5) ↔ `OrderModel` + `HalfTradeModel` + SignalR events

| ICT 字段 | ProjectX 来源 | 备注 |
| --- | --- | --- |
| `id` | 我们 mint UUID | adapter 内部唯一性。 |
| `order_intent_id` | 通过 `OrderModel.customTag` ↔ 我们的 OrderIntent.id 反查 | adapter 必须维护 `customTag → OrderIntent.id` map(即使 customTag 已 echo,adapter 还要确认 mint 一致)。 |
| `symbol` | 来自 OrderIntent / OrderModel.contractId(反向 reverse-mapping) | |
| `side` | 同上 |  |
| `status` | (映射规则见下表) | 关键 |
| `source` | 固定 `"broker"` | (M1/M2 还在 paper_sim;Stage C 启用后变 broker) |
| `reported_at` | adapter 接收时刻 | timezone-aware UTC |
| `filled_at` | 来自 `HalfTradeModel.creationTimestamp`(用最早一条该 orderId 的 HalfTrade);entry phase / exit phase 区分见 §10.3 | microsecond precision ✅ |
| `filled_quantity` | sum(`HalfTradeModel.size` for orderId);或 `OrderModel.fillVolume`(累计) | 用 HalfTrade 自算更安全(避免 voided=true 干扰) |
| `avg_fill_price` | sum(price*size) / sum(size) for HalfTrades(orderId, voided=false) | 自算 VWAP |
| `fees` | sum(HalfTrade.fees + HalfTrade.commissions) for orderId,voided=false | 总扣费 |
| `slippage` | adapter 自算: `avg_fill_price - submit_reference_price` | 需要 submit 时刻 quote snapshot(SignalR `GatewayQuote`) |
| `rejection_reasons` | OrderModel.status == Rejected → `[errorMessage from PlaceOrderResponse / GatewayUserOrder]` + 翻译的 errorCode | 配 PlaceOrderErrorCode 0..10 表 |
| `raw_ref` | `EntityRef(kind="broker_order", context="broker_adapter", id=<adapter local sanitized id>)` | adapter 端落 sanitized evidence record(去掉 raw payload),只留 broker_order_id + customTag + 时间戳 + status + sanitized message。**符合 contracts.md §6.5.1 broker projection 边界**。 |
| `intent_phase` (M2 INN-121) | "entry"(下单);"exit"(monitor 平仓) | adapter 在 emit ExecutionReport 时打 |
| `exit_reason` | sl_hit / tp1_hit / tp2_hit / trailing_sl / eod_force_close(由 monitor 决定,不是 broker 报) | |
| `triggered_by` | 来自 monitor 的 closed bar EntityRef | broker 不参与 |

#### `ExecutionReport.status` 映射表(关键)

| ProjectX 状态 / 事实 | ICT `ExecutionReport.status` | 触发条件 |
| --- | --- | --- |
| PlaceOrderResponse.success=true && OrderStatus.Open(1) && fillVolume==0 | `accepted` | broker 接受,still resting |
| OrderStatus.Pending(6) | `accepted` (preliminary) | 短期等;adapter 应该 polling 直到 Open |
| OrderStatus.Suspended(8) | `accepted` (with warning) | 极少见;通知 trader |
| fillVolume > 0 && fillVolume < size && status==Open | `partially_filled` | 推断 partial(没原生 status) |
| OrderStatus.Filled(2) (status 切到 Filled) | `filled` | 成交完毕 |
| OrderStatus.Cancelled(3) | `cancelled` | 撤单成功 |
| OrderStatus.Expired(4) | `expired` | TIF 不在我们手上,但 broker 决定后映射 |
| OrderStatus.Rejected(5) (含 PlaceOrderErrorCode 1..10) | `rejected` | rejection_reasons 必填 |
| OrderStatus.PendingCancellation(7) | (不投影 — 仍属 in-flight cancel) | adapter 等终态 |
| HTTP 异常 / 模糊状态 | (按 contracts.md §6.5.1 规则,**不投影 filled**;视证据 → `rejected` 或 `expired`,或挂起等下次 reconcile) | |

### 10.3 `PositionState` (contracts.md §7.1) ↔ `PositionModel` + `GatewayUserPosition`

| ICT 字段 | ProjectX 来源 |
| --- | --- |
| `id` | 我们 mint UUID |
| `order_intent_id` | adapter 通过 first entry HalfTrade.orderId → OrderModel.customTag → OrderIntent.id 反查 |
| `symbol` | reverse-map from PositionModel.contractId |
| `status` | 由 SignalR PositionModel.size + 触发 ExecutionReport 推 (`open`/`partial`/`closed`) |
| `opened_at` | first entry HalfTrade.creationTimestamp |
| `closed_at` | size→0 时刻(由最后一条 exit HalfTrade.creationTimestamp 推) |
| `avg_entry_price` | `PositionModel.averagePrice`(broker 端聚合) — 与我们自算 HalfTrade VWAP 双重核对 |
| `realized_pnl` | sum(HalfTradeModel.profitAndLoss for closed legs of this orderId) |
| `lifecycle_events` | append EntityRef(kind="execution_report", context="execution", id=<报告id>) for entry + each exit |

### 10.4 `TradeReview` (contracts.md §7.2)

无新 broker 字段。`TradeReview.execution_notes` 列出 entry + 每 exit 的 ExecutionReport id + exit_reason(M2 §7.1.1 已要求);adapter 不参与生成,review 端组装。

### 10.5 `MarketData` (contracts.md §2 / §2.7) ↔ `AggregateBarModel`

| ICT 字段 | ProjectX |
| --- | --- |
| `Candle.symbol` | reverse-map(contractId → 我们连续符号) |
| `Candle.timeframe` | 由请求时 unit + unitNumber 决定 |
| `Candle.ts_utc` (open-time) | `AggregateBarModel.t` — **DOC-GAP-7**: 是 open-time 还是 close-time 需经验确认。adapter 在 normalize 时验证 + 调整。 |
| `Candle.open / high / low / close` | `o/h/l/c` |
| `Candle.volume` | `v` (int64) |
| `Candle.is_closed` | adapter 强制设 True(只用 `includePartialBar=false`) |

### 10.6 `RolloverBoundary` (contracts.md §4 SessionCalendar / ADR-003)

ProjectX `Contract.activeContract: bool` 是 broker 端主力切换信号。ICT 项目的 `RolloverBoundary` 仍由我们端 SessionCalendar 决定,adapter 在 `activeContract` 转换时(通过定期轮询 `Contract/available`)发出本地事件辅助。

### 10.7 缺字段 / 需要 CCR 的 contract 改动 (CCR-draft 草案)

#### CCR-draft-PX-1: `OrderIntent.time_in_force` 在 ProjectX 路径下的语义澄清

**问题**: `OrderIntent.time_in_force: str` 在 contracts.md §6.4 是 free-form string。ProjectX `PlaceOrderRequest` 没有 `timeInForce` 字段,broker 默认行为(day order? GTC?)未文档化(DOC-GAP-14)。

**两个选项,二选一,Patrick 决:**

- **选项 A**: 保留 `OrderIntent.time_in_force` 在我们 contract 中作为内部 hint,**在 ProjectX adapter 投影时直接 drop**,并在 `ExecutionReport.raw_ref` 的 sanitized evidence 里记录 "tif=<value> dropped at projection"。优点:不改 contract;缺点:"我们 contract 说的"≠"broker 实际做的",有歧义。
- **选项 B**: 将 `OrderIntent.time_in_force` 改为 `Literal["broker_default", "day", "gtc", "ioc", "fok"]`,并由各 adapter 决定哪些值能支持。ProjectX 仅支持 `"broker_default"`,其他 raise(adapter level)。

**推荐**: 选项 B + 在 ProjectX adapter 内**强制写文档**说明"broker_default 在 ProjectX 上的实际行为待经验确认(DOC-GAP-14)"。

#### CCR-draft-PX-2: ICT bracket 使用策略

**问题**: ProjectX 原生 bracket(`stopLossBracket` + 单 `takeProfitBracket`)只支持单 TP,且 same-bar SL/TP 顺序由市场决定,不遵守我们 §6.5.2.4 conservative pessimistic。

**决议方向**: 在 ICT 项目 spec / impl 中明确:

- entry place 时**仍提交** `stopLossBracket` 作为 hard backstop(防 monitor 挂或网络断),tick 数等于我们 stop_price 对应的 tick 距离。
- **不提交** `takeProfitBracket`(M2 多档 TP 走 monitor)。
- exit phase 一律由 PostFillBarStepMonitor 触发 `closeContract` / `partialCloseContract` / 反向 Stop。
- 若 monitor 输出与 broker bracket 同时触发(同根 bar 价格穿过两端),adapter 要 reconcile:以 monitor 决议为准,broker 端实际 fill 报上来作为 ExecutionReport 的 evidence,差额作为 reconciliation diff 在 review 中标注。

**这条不一定改 contracts.md,可能只在 ADR-projectx-broker-stage-c 里写**。

#### CCR-draft-PX-3: `ExecutionReport.slippage` 计算来源

**问题**: ProjectX 不返回 reference price,我们计算 slippage 必须依赖 SignalR Quote snapshot at submit time。这给 adapter 增加状态(submit 前要存 quote)。

**决议方向**: 不改 contract 字段,在 adapter spec 中明确:

- `ExecutionReport.slippage` 计算公式:`avg_fill_price - submit_reference_price`,其中 `submit_reference_price = (best_bid + best_ask) / 2 at submit instant` 或 limit 价(对 limit order),否则为 None(market order 没 quote 时)。
- adapter 必须缓存最近 quote;断流期间 slippage 设 None 而非编造。

#### CCR-draft-PX-4: `MarketData.ts_utc` 的 vendor → ICT 时间语义校准

**问题**: ProjectX `AggregateBarModel.t` 时间语义未文档(open vs close)。ICT contracts.md §2.7 强制 `ts_utc = open-time`。

**决议方向**: adapter spec 强制:

- 启动时跑一个**经验性自检**:对 NQ 1m(已知 closes-on-the-minute)取一根明确时间的 bar,验证 `t` 取 13:30:00 还是 13:31:00。
- 如果 broker 用 close-time,adapter 在 normalize 时减 timeframe.seconds() 投影到 open-time。
- 在 adapter raw_ref 的 sanitized evidence 里记录"vendor_ts_kind=open|close"作为审计字段。

(此条不改 contracts.md,落 ADR-projectx-broker-stage-c。)

#### CCR-draft-PX-5: `account_equity` 来源

contracts.md §6.3.1: 当前由 caller 显式传 `account_equity`(默认 100k)。

ProjectX `TradingAccountModel.balance: decimal` ✅。Stage C 启用后,RiskEngine 可以直接从 broker pull `balance` 作为 `account_equity`。但 prop firm 有 max contracts / day loss / max trailing drawdown rule,**balance ≠ effective trading equity**。Stage C 期间应保持 caller 传值,impl 以"broker 拉值 + caller override"双路。

(此条已在 §6.3.1 留口子 — "live broker 接入后从 broker account snapshot 拉",不需要改 contract,只需在 ADR 里 spec 实现细节。)

### 10.8 必须经过 CCR 的 contract 改动 — 最小集合

总结:**严格阅读后,只有 CCR-draft-PX-1(time_in_force semantics)需要走 CCR 改 contracts.md**。其他几项可以在 ADR 中规定 adapter 行为,不改 contract。

→ Patrick 决策点: 选 CCR-draft-PX-1 选项 A 还是 B。

---

## 11. 风险点

### 11.1 文档不全(DOC-GAP 总表)

| ID | Gap | 影响 | 缓解 |
| --- | --- | --- | --- |
| DOC-GAP-1 | 没有 changelog / release notes 入口 | API 演进不可观测,break change 无法预警 | 在 adapter test 中加 swagger schema-fingerprint 监测;CI 周期拉 swagger.json diff |
| DOC-GAP-2 | 没有 status page | broker outage 不可观测 | adapter 健康轮询 `/api/Status/ping` + SignalR 连通 + 报警 |
| DOC-GAP-3 | hedge fund / FCM 受众不明 | 对 long-term 选型方向不清(Stage D++) | Patrick 关注;若想跳出 prop firm 框架,ProjectX 不是答案 |
| DOC-GAP-4 | API key 自助签发流程不公开 | onboarding 时间未知 | Patrick 跟 TopstepX 客服 |
| DOC-GAP-5 | fee/commission rate 不公开 | 实盘 P&L 不可估 | Patrick 在 TopstepX 客户端 / 客服查 |
| DOC-GAP-6 | 清算商不明 | 不影响 Stage C,Stage D 合规审计要 | Patrick 在 TopstepX 网站文档查 |
| DOC-GAP-7 | `AggregateBarModel.t` open vs close time | 与 contracts.md §2.7 closedness 不变量直接相关 | adapter 启动自检 + ADR 规定 normalize 行为 |
| DOC-GAP-8 | retrieveBars 历史深度上限 | Stage D 长历史回填可能受限 | impl 测试,找最早可拉日期 |
| DOC-GAP-9 | GatewayQuote.symbol 是 contractId 还是 symbolId | 反向映射可能错 | adapter 启动 cross-check;以 `symbolId` 处理可能更稳 |
| DOC-GAP-10 | SubscribeContractTrades 没有参数 | 不知道默认订阅范围 | 经验性自检,可能要逐 contract 订 |
| DOC-GAP-11 | TradeLogType 枚举不公开 | 市场 trade tape 解读受限 | M1/M2 不消费,Stage D 关注 |
| DOC-GAP-12 | DOM 深度档数不公开 | M1/M2 不消费 | Stage D 关注 |
| DOC-GAP-13 | SignalR 连接 / 消息上限不公开 | 多账户 / 多品种规模化时未知 | impl 经验测试 |
| DOC-GAP-14 | PlaceOrder 无 TIF;默认行为不公开 | 直接 contract semantics gap (CCR-draft-PX-1) | CCR 走 |
| DOC-GAP-15 | SearchOrder 无分页/无 status filter | 大 response 可能撑爆 | adapter 切时间窗策略 |
| DOC-GAP-16 | OrderModel.filledPrice VWAP 还是 last-fill | adapter 自算 VWAP 即可 | bypass |
| DOC-GAP-17 | partial fill 期间 OrderStatus 不切到独立值 | 必须靠 fillVolume 推断 | 见 §10.2 status mapping |
| DOC-GAP-18 | 没有 reference price → slippage 自算 | adapter 复杂度增 | CCR-draft-PX-3 说明;quote snapshot at submit |
| DOC-GAP-19 | latency SLA 不公开 | impl 阶段实测 | bypass |
| DOC-GAP-20 | bracket same-bar SL+TP 顺序未明 | 与 §6.5.2.4 不一致 | CCR-draft-PX-2:bracket 仅作 backstop |
| DOC-GAP-21 | 429 backoff 推荐值不公开 | adapter 自决策 | 指数 backoff |
| DOC-GAP-22 | per-account daily order quota 不公开 | 可能日内被限 | 收到 AccountViolation 即停 |
| DOC-GAP-23 | concurrent SignalR 限制不公开 | impl 测试 | adapter 单连接策略 |
| DOC-GAP-24 | fees/commissions 不进一步拆分 | Stage D 合规审计可能要更细 | bypass for ICT 内部使用 |

### 11.2 行为不可观测

- **没有 server-side dead-man switch**(§7.4)。这是**最大单点风险**:断连超过几秒,broker 不会代我们平仓。Stage D production 必须自己加 watchdog 进程外监控。
- **partial fill 状态不切独立 enum**,只能靠 fillVolume 推。少 polling 一次就漏 partial 时刻。**adapter 必须订 SignalR `GatewayUserOrder` 而不是仅靠 REST 轮询**。
- **bracket 行为同根 bar SL+TP 顺序由市场决定**,与我们 §6.5.2.4 conservative-first-SL 不一致(§6.6 / CCR-draft-PX-2)。

### 11.3 Vendor lock-in

- ProjectX 是 prop firm 平台。**整套 trading account 在 prop firm 名下,我们(Patrick)不持仓位、不收盈利全部**(prop firm 截一部分 split)。这本质上是一个 funded trader 模式,**与"自有资金 retail futures 账户"不一样**。
- contractId convention(`CON.F.US.<root>.<my>`)和我们 ADR-003 continuous-symbol convention 不同 → adapter 端隔离成本可控,但 vendor 切换时要重写 mapping。
- API 形态(REST + SignalR + customTag)与 Tradovate(REST + WebSocket + clientOrderId)结构相近,**我们 contracts.md §6.5.1 broker projection 边界本来就是为这种场景设计的**(adapter projection,broker-native shape 不进 core contract)→ vendor lock-in 中等。

### 11.4 合规红线

- **TopstepX 是评估 / funded account 平台,非 retail broker**。Patrick 必须以 TopstepX 客户身份调用 API,接受 TopstepX 的评估规则 / 风控规则 / split。
- TopstepX 评估账户的"max position size / max daily loss / consistency rule"等不在 gateway docs 内,**违规会触发 AccountViolation 拒单 / 账户暂停**,这需要 ICT 项目自己内置规则镜像(我们的 RiskBudget + RiskEngine 要 mirror prop firm 限制),否则会被 broker 端拒掉。
- US futures retail 合规 → 不直接相关,因为 Patrick 不是 retail account。

### 11.5 Stage C → Stage D 升级风险

- Stage C 在 simulated 账户上 paper-fire orders,验证 ExecutionReport projection ✅。
- Stage D 切 live 账户需要:
  - simulated → live 账户切换是**配置项 + 启动校验**(同一份 URL,不同 accountId,极易跑错环境)。
  - latency / slippage 实测(DOC-GAP-19)。
  - dead-man watchdog 上线(§11.2)。
  - SignalR 多账户 / 多品种连接稳定性实测(DOC-GAP-23)。
  - prop firm 风控规则 mirror(§11.4)。
- 若 Patrick 只想做 evaluation account 验证,不上 live funded → Stage D 可以延后或跳过。

---

## 12. 可行性结论

### 12.1 总体结论:**GO-WITH-CAVEAT**

理由(每条都有 §X.X anchor):

1. ✅ **API 完整度足够**(§5 § 9): place / modify / cancel / partial close / close / search 都齐;成交流通过 SignalR 实时推 + Trade history REST 对账两路冗余;OrderType 涵盖 Limit/Market/StopLimit/Stop/TrailingStop;字段精度足(microsecond timestamp,decimal price)。
2. ✅ **Bar 数据干净**(§4.2): `includePartialBar=false` 满足 contracts.md §2.7 closedness 不变量;tickSize / tickValue 直接给(§8.2)→ 我们 `point_value` 自动推导,补完 §6.3.1 痛点。
3. ✅ **Realtime 通过 SignalR 标准化** — 比 TV UI scrape 稳定百倍,符合 ADR-001 v2 Stage C/D 路线图。
4. ✅ **支持的 instrument 覆盖 M1/M2 主力**(NQ, MNQ, ES, MES)— §2.7。
5. ✅ **fees + commissions 拆开**(§9.5),对账复盘字段够用。
6. ✅ **错误码完整**(§5,§6,§7)— PlaceOrderErrorCode 0..10 / 各 endpoint 错误码独立可枚举。
7. ✅ **JWT auth + 24h refresh** 是行业标准(§3),token 管理实现简单。

Caveat(每条 ≥1 个,共 ≥3):

1. ⚠️ **CAVEAT-1: 没有独立 sandbox URL**(§2.6,§11.5)。所有测试都在 prod URL 上跑,只靠 `simulated: true` 账户分隔 → adapter 启动校验和 alert 必备。
2. ⚠️ **CAVEAT-2: TIF 字段缺失**(§5.6,§11.1 DOC-GAP-14)→ contracts.md §6.4 走 CCR-draft-PX-1。
3. ⚠️ **CAVEAT-3: bracket 是 tick offset 而非绝对价**,且 same-bar SL+TP 顺序由市场决定,与 contracts.md §6.5.2.4 的 conservative pessimistic 不一致(§5.5,§6.6,CCR-draft-PX-2)→ ICT 项目策略:bracket 仅作 hard backstop,主路径走 PostFillBarStepMonitor。
4. ⚠️ **CAVEAT-4: 没有 server-side dead-man switch**(§7.4,§11.2)→ Stage D 必须有 watchdog。
5. ⚠️ **CAVEAT-5: ProjectX 不是 retail broker**;Patrick 必须先成为 TopstepX 客户,且账户受 TopstepX prop firm 评估规则约束(§2.2,§11.4)→ ICT RiskEngine 必须 mirror prop firm 规则,不止内部 RiskBudget。
6. ⚠️ **CAVEAT-6: API access 极可能是付费 subscription**(§3.2 LoginErrorCode.ApiSubscriptionNotFound)→ 选型前 Patrick 要在 TopstepX 客户端确认实际 subscription 价格。
7. ⚠️ **CAVEAT-7: 多档 TP 不能用原生 bracket**(§5.5,§10.1),M2 INN-121 多档 TP 仍走 monitor 路径 → 我们已经在做的事,但要在 ADR 里明确不依赖 broker bracket。
8. ⚠️ **CAVEAT-8: Bar timestamp open vs close 语义未文档化**(DOC-GAP-7,CCR-draft-PX-4)→ adapter 启动自检 + normalize 兜底。

### 12.2 不是 NO-GO 的原因

- 核心契约对得上:OrderIntent / ExecutionReport / PositionState / TradeReview 都有可行的字段映射,大多数 caveat 落在 adapter spec 而非 contract 改动 — **只有 1 项需要 CCR 改 contract**(CCR-draft-PX-1 time_in_force semantics)。
- 没有"无法表达"的根本性 gap(对比 Tradovate § 13)。
- closed-bar 数据干净,无需我们重写 §2.7。

### 12.3 不是无条件 GO 的原因

- TIF / sandbox / dead-man 三项是**真 gap**,要 ADR + impl 投入额外工作。
- ProjectX 把我们绑在 TopstepX prop firm 模型上,不是 retail futures account → 业务模式改变(funded trader,有 split,有评估规则镜像成本)。

---

## 13. vs Tradovate / 现有 ADR-001 路线对照矩阵

> **Tradovate 一栏的内容来自现有 ADR-001 v2 / Project_Memory_and_Strategy.md / IMPLEMENTATION_PLAN Phase 13 的现有计划假设和广泛公开知识**;Tradovate 端没有同等深度的本调研,**该列仅作 Patrick 选型参考。Patrick 如要严格对照,需另派一份 Tradovate 调研 issue**。任何打 ⚠️ 的 Tradovate 项是"based on widely-known general convention,未在本 issue 内 deep-dive 验证"。

| 维度 | ProjectX (本调研 ground truth) | Tradovate (ADR-001 v2 假设 / 公开知识 ⚠️) | 备注 |
| --- | --- | --- | --- |
| 注册 + KYC 难度 | 必须先在 TopstepX 拿 evaluation / funded account;KYC 走 TopstepX。无 retail self-service。(§2.2 §2.3) | retail self-service,信用卡 / wire transfer 入金;KYC 走 Tradovate ⚠️ | ProjectX 先决条件更强 |
| API 完整度 | 19 REST + 2 SignalR;OrderType 8 个枚举;cancel/modify/close/partialClose 都有;Trade history with fees+commissions 拆分(§5,§9) | REST + WebSocket;Tradovate API 文档历史良好,Order types 类似覆盖;有 native FCM 接入 ⚠️ | 接近相当;ProjectX 没 TIF 字段是劣势 |
| 合约族支持 | NQ/MNQ/ES/MES/RTY/M2K/EMD/NKD + FX(major + E-Micro)+ MBT/GMET 加农产品 + SOFR;**无 CL/GC/NG**(§2.7) | 全 CME 合约(含 CL/GC/NG)⚠️ | Tradovate 优势(覆盖更广) |
| 限频宽度 | 200 req/60s 全局;50 req/30s 历史;无 X-RateLimit 头;无 per-account 公开 quota(§7.1) | Tradovate REST limit ~120 req/min,WebSocket 单连接;有响应头报余量 ⚠️ | 接近相当;ProjectX 历史限频更慷慨 |
| sandbox 质量 | **无独立 sandbox URL,只有 simulated account 同 URL**(§2.6) | **独立 demo.tradovateapi.com host**,独立 demo 账户;明显的 dev/prod 分离 ⚠️ | **Tradovate 显著优势** |
| 文档质量 | Docusaurus + swagger 双源,有不一致(§4.2 §5.2)— 但 swagger.json 完整;**无 changelog**;**无 status page**(DOC-GAP-1, -2) | Tradovate 文档历史较稳定,有 changelog;status page 公开 ⚠️ | Tradovate 优势 |
| community + Stack Overflow | 极少 — ProjectX 是相对新的 platform;TopstepX trader community 在 Discord / Reddit,**API 用例讨论不多** | Tradovate 有 ~10 年用户群,API client 库(Python / Node / .NET)社区较活跃 ⚠️ | Tradovate 优势 |
| 业务模式 | **必须走 prop firm 评估**(TopstepX),split + 风控规则 + max trailing drawdown 强加于 trading | Self-funded retail account,Patrick 全自留 P&L,自决风控 ⚠️ | **维度不同 — 不是 strict better/worse,是路径选择** |
| Server-side dead-man switch | ❌ 无(§7.4) | ⚠️ Tradovate 有 "ResetSession" + connection-loss-cancel 选项(基于公开 client lib) | Tradovate 优势 |
| 多档 TP / OCO | 单 TP bracket;多档 TP 必须 client-side 实现 monitor(§5.5) | 同样单 TP bracket;多档 TP client-side ⚠️ | 持平 |
| TIF 支持 | ❌ 无(DOC-GAP-14,CCR-draft-PX-1) | ✅ 标准 TIF 字段(GTC/DAY/IOC) ⚠️ | Tradovate 优势 |
| Auth | API key (24h JWT) + 应用 OAuth-like;**API access 是 paid subscription**(§3.2) | REST API 走 username+password+secret token (CTRADE) ⚠️ | 接近相当 |
| Bar data 时间语义 | t 字段 open vs close 未文档(DOC-GAP-7) | t 字段语义清晰(open-time UTC 标准)⚠️ | Tradovate 略优 |
| 主力合约切换信号 | `Contract.activeContract: bool`(§8.4) | `Contract.maturityDate` + 我们自管 rollover ⚠️ | 持平,convention 不同 |
| Fee + commission 字段拆分 | ✅ `fees` + `commissions` 双字段(§9.2) | Tradovate 也拆 ⚠️ | 持平 |
| 业务持续可观测性(changelog/status) | ❌ 无文档化(DOC-GAP-1, -2) | ✅ 有 ⚠️ | Tradovate 优势 |

**矩阵结论解读**:
- **ProjectX 在"已有 prop firm 评估通道 + 主力品种 NQ/MNQ"场景下完全够用**。
- **Tradovate 在"自筹资金 retail futures 账户 + 跨品种 (CL/GC/NG)"场景下完整度更高**。
- **两者不是对立**,是**路径选择**:Patrick 想做 prop firm funded(用 TopstepX 资金) → ProjectX;想做自筹 → Tradovate。
- 如果 Patrick 当前主力是 prop firm 路径(节约个人资本风险),**ProjectX 是合理 Stage C 候选**;但 ADR-001 v2 当前写的是 "Phase 13: Tradovate" — 这意味着**ADR-001 v2 假设了 self-funded 路径**。**Patrick 现要做的决策是:商业模式上选哪条**,然后再选 broker。这个决策超出本调研范围。

---

## 14. 后续工作建议(如 Patrick 决议 GO-with-caveat)

### 14.1 ADR draft

- **ADR-008 ProjectX Broker Stage C Evaluation**(本调研同时附 draft `docs/ADR/008-projectx-broker-stage-c.md`)。Status: Proposed (Draft) — pending Patrick 决议。
  - 注:issue 描述里写 `docs/m1/adr/` 或 `docs/m2/adr/`;实际仓库 ADR 约定是顶层 `docs/ADR/NNN-...`(对照 `docs/ADR/000-adr-template.md` 与 ADR-001..007 编号)。本 ADR 接续编号,放 `docs/ADR/008-...`。
- 若选项是"ProjectX **替代** Tradovate(ADR-001 v2 Phase 13)" → 起 ADR-001 v3 修订,supersede v2,改 Stage C broker 为 ProjectX,Stage D 单独决定。
- 若选项是"ProjectX 与 Tradovate **并存**" → ADR-008 描述 ProjectX 作为 Stage C 候选 #1(prop firm 路径),Tradovate 仍是 self-funded 路径候选。
- 若选项是"NO-GO,继续 Tradovate" → 不需要 ADR,本调研归档为参考,Tradovate 调研要单独派 issue。

### 14.2 CCR 列表

| ID | 起源 | 改动范围 |
| --- | --- | --- |
| **CCR-draft-PX-1** | §10.7 / DOC-GAP-14 | `OrderIntent.time_in_force` 选项 A vs B(强制 CCR 改 contract) |
| (落 ADR,非 CCR) | §10.7 / CCR-draft-PX-2..5 | bracket 使用策略 / slippage 计算 / bar t 语义 / account_equity 来源 — 全在 ADR-008 内 spec,不改 contract |

### 14.3 INN-EXEC 工作建议(供 Main Session 派 trading-flow,**不由本调研开**)

按 ADR-008 approved 后的实施顺序:

1. **INN-EXEC-PX-A: ProjectX adapter scaffolding** — 实现 `BrokerAdapter` Protocol 的 9 个方法 stub(`base.py`),`projectx.py` 注册到 `factory.py` (`kind="projectx"`)。**不接 live API**,先 fakes-only 跑 mypy / unit test。
2. **INN-EXEC-PX-B: ProjectX REST client** — token 管理(loginKey + validate auto-refresh + logout)、限频 token-bucket、429 backoff、错误码 → `BrokerError` 翻译表。**只对 stub server / mock httpx 跑**。
3. **INN-EXEC-PX-C: ProjectX SignalR client** — 用 `signalrcore` 或类似库;两 hub(user/market);自动重连 + 重订阅;消息 → adapter 内部 event。**只对 mock 跑**。
4. **INN-EXEC-PX-D: Order entry path 实现** — PlaceOrderRequest 构造(side / type / size 映射 + bracket tick 计算);customTag = OrderIntent.id;OrderModel 接收 → ExecutionReport projection(走 contracts.md §6.5.1 边界)。**测试用 fakes**,不发真单。
5. **INN-EXEC-PX-E: Position / Trade reconciliation** — `searchOpen` + Trade.search 周期对账;HalfTrade VWAP 自算 → ExecutionReport.avg_fill_price;voided=true 处理。
6. **INN-EXEC-PX-F: Closed-bar source adapter** — `retrieveBars(includePartialBar=false)` + bar `t` open-time 校准 + 投影到 contracts.md §2.7 ClosedBarSourceStep。
7. **INN-EXEC-PX-G: Acceptance against simulated account** — Patrick 提供 simulated TopstepX 凭证后,跑 entry → fill → exit (close) round-trip test。**这是第一次 live API 调用,要先做 CSO 审计 + 凭证只读 sandbox 验证**。
8. **INN-EXEC-PX-H: Dead-man watchdog** (Stage D 入口前的硬门槛) — 进程外 healthcheck,断连 N 秒 → trigger flatten_all。
9. **INN-EXEC-PX-I: Stage D readiness 综合验收** — latency 测、commission 实测、prop firm 风控 mirror、CSO 二次审计。

### 14.4 风险 mitigation 优先级

按优先级:

1. **P0**: 凭证泄漏 / token 写日志 — CSO 审计前置(P0)。
2. **P0**: simulated → live 账户配置错 — 启动校验 + 强制 explicit live=true 二次确认(双因子)。
3. **P1**: dead-man missing — 进程外 watchdog,Stage D 硬门槛。
4. **P1**: prop firm 规则 mirror — RiskEngine 扩,Stage D 前必须。
5. **P2**: bar t 时间语义自检 — adapter 启动 self-test。
6. **P2**: 429 / SignalR 重连鲁棒性 — adapter test + chaos test。
7. **P3**: TIF semantic CCR 走流程。
8. **P3**: bracket 多档 TP 策略明确(monitor-driven,bracket as backstop)— ADR 内 spec。
9. **P3**: 限频细化(SignalR 连接数等)— impl 期实测。

---

## 15. Self-question 4 答(strict,不允许"差不多")

1. **我真访问了 ProjectX 文档站点么?有具体 URL + section anchor 引用?**
   ✅ 是。访问了 `gateway.docs.projectx.com` 全部 19 个公开 page + `api.topstepx.com/swagger/v1/swagger.json`(已下载到 /tmp,46 KB 完整 OpenAPI 2.0 spec)。每个 section 有具体 URL 和 anchor。Swagger 是 ground truth,Docusaurus 部分对照(§4.2 §5.2 列出明确不一致)。
2. **我覆盖了 mandatory 输出 14 大段每段么?哪段缺失?**
   ✅ 全 14 段都填了内容(本文 §1-§14)。其中:
   - §11 风险点列出 24 个 DOC-GAP(完整不漏)
   - §10 ICT 契约对照表为字段级,5 个 contract entity(OrderIntent / ExecutionReport / PositionState / TradeReview / MarketData)+ RolloverBoundary 都映射
   - §13 矩阵 16 个维度,每行 ProjectX 是 ground truth,Tradovate 是公开知识 ⚠️ 标注
   - 没有任何段省略
3. **我有没有把"难做的部分"悄悄略过?**
   ❌ 没有。明确没略过的硬部分:
   - WebSocket / SignalR 协议(§4 §3 §realtime/)
   - 错误码矩阵(§3.2 LoginErrorCode 11 个 / §7 PlaceOrderErrorCode 11 个)
   - rollover policy(§8.4)
   - bracket same-bar 语义不一致(§5.5 §6.6 CCR-draft-PX-2)
   - server-side dead-man 缺失(§7.4 §11.2)
   - sandbox URL 缺失(§2.6 §11.5)
   - bar t 时间语义未文档化(DOC-GAP-7 §4.2 CCR-draft-PX-4)
   - TIF 字段缺失(DOC-GAP-14 §5.6 CCR-draft-PX-1)
   每个都给了对应的 mitigation 路径。
4. **我的 GO / GO-WITH-CAVEAT / NO-GO 结论有 evidence 支撑么?**
   ✅ 见 §12。GO-with-caveat,7 个肯定理由 + 8 个 caveat,每个都 cite 回 §X.X / DOC-GAP-N。无凭印象判断。

---

## Appendix A: REST endpoint inventory(swagger.json verified)

| Path | Method | swagger 定义 |
| --- | --- | --- |
| `/api/Status/ping` | GET | (健康检查) |
| `/api/Auth/loginKey` | POST | LoginApiKeyRequest → LoginResponse |
| `/api/Auth/loginApp` | POST | LoginAppRequest → LoginResponse |
| `/api/Auth/validate` | POST | (无 body) → ValidateResponse |
| `/api/Auth/logout` | POST | (无 body) → LogoutResponse |
| `/api/Account/search` | POST | SearchAccountRequest → SearchAccountResponse |
| `/api/Contract/search` | POST | SearchContractRequest → SearchContractResponse |
| `/api/Contract/searchById` | POST | SearchContractByIdRequest → SearchContractByIdResponse |
| `/api/Contract/available` | POST | ListAvailableContractRequest → ListAvailableContractResponse |
| `/api/History/retrieveBars` | POST | RetrieveBarRequest → RetrieveBarResponse |
| `/api/Order/place` | POST | PlaceOrderRequest → PlaceOrderResponse |
| `/api/Order/cancel` | POST | CancelOrderRequest → CancelOrderResponse |
| `/api/Order/modify` | POST | ModifyOrderRequest → ModifyOrderResponse |
| `/api/Order/search` | POST | SearchOrderRequest → SearchOrderResponse |
| `/api/Order/searchOpen` | POST | SearchOpenOrderRequest → SearchOrderResponse |
| `/api/Position/searchOpen` | POST | SearchPositionRequest → SearchPositionResponse |
| `/api/Position/closeContract` | POST | CloseContractPositionRequest → ClosePositionResponse |
| `/api/Position/partialCloseContract` | POST | PartialCloseContractPositionRequest → PartialClosePositionResponse |
| `/api/Trade/search` | POST | SearchTradeRequest → SearchHalfTradeResponse |

## Appendix B: SignalR hub event inventory(realtime docs verified)

User Hub (`https://rtc.topstepx.com/hubs/user?access_token=<JWT>`):
- Subscribes: `SubscribeAccounts()`, `SubscribeOrders(accountId)`, `SubscribePositions(accountId)`, `SubscribeTrades(accountId)`
- Events: `GatewayUserAccount`, `GatewayUserOrder`, `GatewayUserPosition`, `GatewayUserTrade`

Market Hub (`https://rtc.topstepx.com/hubs/market?access_token=<JWT>`):
- Subscribes: `SubscribeContractQuotes(contractId)`, `SubscribeContractTrades`, `SubscribeContractMarketDepth`
- Events: `GatewayQuote`, `GatewayTrade`, `GatewayDepth`

Reconnect: `withAutomaticReconnect()` + `rtcConnection.onreconnected()`(client-side)。Server-side 无原生 dead-man cancel(§7.4)。

## Appendix C: enum reference(swagger.json verified)

```text
OrderStatus:    None(0) Open(1) Filled(2) Cancelled(3) Expired(4) Rejected(5) Pending(6) PendingCancellation(7) Suspended(8)
OrderType:      Unknown(0) Limit(1) Market(2) StopLimit(3) Stop(4) TrailingStop(5) JoinBid(6) JoinAsk(7)
OrderSide:      Bid(0)=buy  Ask(1)=sell
PositionType:   Undefined(0) Long(1) Short(2)
AggregateBarUnit: Unspecified(0) Second(1) Minute(2) Hour(3) Day(4) Week(5) Month(6)
PlaceOrderErrorCode:  Success(0) AccountNotFound(1) OrderRejected(2) InsufficientFunds(3) AccountViolation(4) OutsideTradingHours(5) OrderPending(6) UnknownError(7) ContractNotFound(8) ContractNotActive(9) AccountRejected(10)
LoginErrorCode:       Success(0) UserNotFound(1) PasswordVerificationFailed(2) InvalidCredentials(3) AppNotFound(4) AppVerificationFailed(5) InvalidDevice(6) AgreementsNotSigned(7) UnknownError(8) ApiSubscriptionNotFound(9) ApiKeyAuthenticationDisabled(10)
ValidateErrorCode:    Success(0) InvalidSession(1) SessionNotFound(2) ExpiredToken(3) UnknownError(4)
LogoutErrorCode:      Success(0) InvalidSession(1) UnknownError(2)
CancelOrderErrorCode: Success(0) AccountNotFound(1) OrderNotFound(2) Rejected(3) Pending(4) UnknownError(5) AccountRejected(6)
ModifyOrderErrorCode: Success(0) AccountNotFound(1) OrderNotFound(2) Rejected(3) Pending(4) UnknownError(5) AccountRejected(6) ContractNotFound(7)
SearchOrderErrorCode: Success(0) AccountNotFound(1)
SearchPositionErrorCode: Success(0) AccountNotFound(1)
ClosePositionErrorCode:  Success(0) AccountNotFound(1) PositionNotFound(2) ContractNotFound(3) ContractNotActive(4) OrderRejected(5) OrderPending(6) UnknownError(7) AccountRejected(8)
PartialClosePositionErrorCode: Success(0) AccountNotFound(1) PositionNotFound(2) ContractNotFound(3) ContractNotActive(4) InvalidCloseSize(5) OrderRejected(6) OrderPending(7) UnknownError(8) AccountRejected(9)
SearchTradeErrorCode: Success(0) AccountNotFound(1)
SearchAccountErrorCode: Success(0)
RetrieveBarErrorCode: Success(0) ContractNotFound(1) UnitInvalid(2) UnitNumberInvalid(3) LimitInvalid(4)
SearchContractByIdErrorCode: Success(0) ContractNotFound(1)
ListAvailableContractErrorCode: Success(0)
SearchContractErrorCode: Success(0)
```

---

## Appendix D: 调研访问的 URL 完整清单

每个 URL 在本调研期间都被 WebFetch 实际访问;swagger.json 还被 `curl` 下载到 `/tmp/projectx_swagger.json` 用 Python 验证(见 §1)。

1. https://gateway.docs.projectx.com/docs/intro (301 → http://...)
2. http://gateway.docs.projectx.com/docs/intro/
3. http://gateway.docs.projectx.com/docs/category/getting-started/
4. http://gateway.docs.projectx.com/docs/category/api-reference/
5. http://gateway.docs.projectx.com/docs/category/realtime-updates/
6. http://gateway.docs.projectx.com/docs/category/authenticate/
7. http://gateway.docs.projectx.com/docs/getting-started/connection-urls/
8. http://gateway.docs.projectx.com/docs/getting-started/rate-limits/
9. http://gateway.docs.projectx.com/docs/getting-started/placing-your-first-order/
10. http://gateway.docs.projectx.com/docs/getting-started/validate-session/
11. http://gateway.docs.projectx.com/docs/getting-started/authenticate/authenticate-api-key/
12. http://gateway.docs.projectx.com/docs/getting-started/authenticate/authenticate-as-application/
13. http://gateway.docs.projectx.com/docs/category/orders/
14. http://gateway.docs.projectx.com/docs/category/positions/
15. http://gateway.docs.projectx.com/docs/category/market-data/
16. http://gateway.docs.projectx.com/docs/category/account/
17. http://gateway.docs.projectx.com/docs/category/trades/
18. http://gateway.docs.projectx.com/docs/api-reference/order/order-place/
19. http://gateway.docs.projectx.com/docs/api-reference/order/order-modify/
20. http://gateway.docs.projectx.com/docs/api-reference/order/order-cancel/
21. http://gateway.docs.projectx.com/docs/api-reference/order/order-search/
22. http://gateway.docs.projectx.com/docs/api-reference/order/order-search-open/
23. http://gateway.docs.projectx.com/docs/api-reference/positions/search-open-positions/
24. http://gateway.docs.projectx.com/docs/api-reference/positions/close-positions/
25. http://gateway.docs.projectx.com/docs/api-reference/positions/close-positions-partial/
26. http://gateway.docs.projectx.com/docs/api-reference/trade/trade-search/
27. http://gateway.docs.projectx.com/docs/api-reference/account/search-accounts/
28. http://gateway.docs.projectx.com/docs/api-reference/market-data/search-contracts/
29. http://gateway.docs.projectx.com/docs/api-reference/market-data/search-contracts-by-id/
30. http://gateway.docs.projectx.com/docs/api-reference/market-data/available-contracts/
31. http://gateway.docs.projectx.com/docs/api-reference/market-data/retrieve-bars/
32. http://gateway.docs.projectx.com/docs/realtime/
33. https://api.topstepx.com/swagger/index.html (UI shell only — 内容空白,确认 swagger UI 存在)
34. https://api.topstepx.com/swagger/v1/swagger.json (✅ 完整 OpenAPI 2.0 spec,46 KB,本调研 ground truth)

无任何 URL 是凭印象写的。所有 §1-§14 的 anchor 都来自这 34 个 URL 之一。

---

## Appendix E: 不在本调研范围 / 显式不查的项

按 issue 描述的 "不职责" 范围列:

- ❌ 没接 live API,没发任何 REST/SignalR 请求(只下载 swagger.json 这一个文件)
- ❌ 没申请 demo / API key
- ❌ 没动 contracts.md / ADR-001 / SOUL / Project_Memory
- ❌ 没替 Patrick 选 ProjectX vs Tradovate(§13 矩阵留给 Patrick 决)
- ❌ 没开 INN-EXEC issue(只在 §14 列出建议的工作分解,由 Main Session 派)
- ❌ 没实现 WebSocket / order entry 测试 client
- ❌ 没动 src/ict_trader/adapters/broker/ 任何文件
- ❌ 没查 TopstepX 平台业务条款(commission rate / split / 评估规则 — Patrick 自查)

---

## Changelog

- 2026-05-06 v0.1 — Initial findings doc by ict-broker-research (INN-139). GO-WITH-CAVEAT 结论,8 caveat,1 CCR draft (PX-1 time_in_force),4 ADR-internal spec note (PX-2..5)。 Pending Patrick 决议(选项 A vs B,broker 路线图与 ADR-001 v2 关系)。
