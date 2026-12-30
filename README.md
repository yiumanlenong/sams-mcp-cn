# sams-mcp-cn（山姆会员商店大陆版只读 MCP，非官方）

让 AI 助手通过 MCP（模型上下文协议，Model Context Protocol）只读查询
山姆会员商店（中国大陆版）的新品、商品搜索、门店与库存。

**新品/搜索/门店/库存匿名可用，不需要会员登录**（2026-12-21 实测）。
商品详情接口匿名被拒，需会员登录态；可选导入已于 2026-12-21 真实账号验证通过（Stream 抓山姆 App 的 auth-token+uid 导入后 queryDetail 返回完整详情）；令牌有效期/互踢仍未验证，订单仍未做（见下文）。

只读设计：不下单、不加购、不领券、不改地址/收藏。登录时的验证码等
认证全部由你本人在 App/小程序里完成，本工具不处理、不绕过任何验证码。

## 原理说明

山姆官网只是品牌宣传页，没有商品搜索/登录/订单入口，购物全引导到
App/微信小程序。本工具走小程序同款接口：

```
POST https://api-sams.walmartmobile.cn/api/v1/sams/merchant/storeApi/getRecommendStoreListByLocation
POST https://api-sams.walmartmobile.cn/api/v1/sams/goods-portal/spu/search
POST https://api-sams.walmartmobile.cn/api/v1/sams/goods-portal/spu/queryDetail   （需登录态）
```

关键请求头（缺了会返回参数错误或被网站应用防火墙拦截，2026-12-21 实测）：

- `device-type: mini_program`、`rcs: 5`（渠道来源；H5 渠道的
  `rcs: 4` 在测试出口实测被拦截）
- `js-version: 1.0.5`、`h5-key: md5(uid)`（匿名 uid 为空串）
- `treq-id: <uuid去横线>.301.<毫秒时间戳×10000>`
- `auth-token:` 匿名为空串；导入登录态后填真实值

搜索必须先按经纬度拿到推荐门店列表，把整组门店作为
`storeInfoVOList` 传入，空门店列表会被接口拒绝。
价格字段单位是分，工具已换算成元。

## 工具

| 工具 | 说明 |
|---|---|
| `auth_status` | 匿名可用范围、是否已导入登录态（不回显凭证） |
| `list_stores` | 按城市/经纬度查推荐门店 |
| `search_products` | 关键词搜索，含价格、单位价、库存、标签、副标题（亮点） |
| `new_products` | 新品：搜索关键词「新品」频道（2026-12-23 起搜索结果不再带「新品」标签，默认不做标签过滤；`only_new_tag=true` 可恢复过滤） |
| `get_product` | 商品详情；匿名时可传 `title` 回退到搜索精确匹配 |

## 安装与启动

需要 Python 3.10+，零依赖（只用标准库），手写 stdio（标准输入输出）
JSON-RPC 实现 MCP 的 initialize / tools/list / tools/call。

```bash
git clone https://github.com/yiumanlenong/sams-mcp-cn.git
cd sams-mcp-cn
python3 bin/sams_mcp.py
```

在支持 MCP 的客户端里把 `python3 /path/to/sams-mcp-cn/bin/sams_mcp.py`
配置为 server 启动命令即可。

位置配置：默认城市深圳，环境变量 `SAMS_CITY=dongguan` 可改默认；
每个工具也可传 `city`（`shenzhen`/`dongguan`）或
`longitude`+`latitude` 覆盖。预设坐标是城市级公开定位，
价格/库存随门店变化，其他城市请传经纬度。

## 登录态导入（可选，仅完整详情需要）

新品推送不需要登录。只有想要 `queryDetail` 的完整详情时才需要
会员登录态，获取方式（你本人操作，出现验证码/风控停下自理）：

1. iPhone 安装 Stream，安装 CA 证书并在证书信任设置里开启完全
   信任；打开山姆会员商店 App 并登录会员账号，进购物车/收货
   地址等业务页面触发请求。（2026-12-21 实测此路线成功；
   小程序部分请求 auth-token 为空，优先抓 App。）
2. 在 Stream 里过滤 `api-sams.walmartmobile.cn` 的请求，任选
   一条业务请求，复制请求头里的 `auth-token` 值，以及请求体
   里的 `uid` 值。这是账号凭证，不要发到公开渠道；抓包原文件
   同样含凭证，提取后删除。
3. 导入（写入 `~/.sams-cn/auth.json`，权限 0600，不回显）：

   ```bash
   echo '{"auth_token":"<抓到的值>","uid":"<抓到的值>"}' | \
     python3 bin/import_auth.py
   ```

## 说明与限制（如实标注）

- `new_products` 接口无上新时间字段，顺序是搜索默认排序，
  不声称按上新时间排。做新品推送建议定时拉取后按 `spu_id`
  与上次结果比对增量。
- `search_products` 的 `sort` 参数原样透传，取值含义未验证，
  不要声称是销量/价格排序。
- 登录态已验证（2026-12-21 真实账号验证通过（Stream 抓山姆 App 的 auth-token+uid 导入后 queryDetail 返回完整详情）；令牌有效期/互踢仍未验证，订单仍未做）。
  仍未验证：`auth-token` 有效期、是否与 App/小程序会话互踢。
- 订单查询未实现/未验证，不做空壳。
- 返回 403 拦截页时不要循环重试，换时段或检查请求头组合。
- 运行现状（截至 2026-12-30）：2026-12-21 导入的登录令牌到
  12-29 仍可用（至少 8 天，未重抓）；每日新品增量检查
  12-22 至 12-29 均成功取数。12-30 一次连接被对方关闭
  （RemoteDisconnected），重试一次仍失败，未循环重试，
  是否恢复待后续观察。整体可用性是三家超市里最稳的。
- 凭证文件（`~/.sams-cn/auth.json`）等同于登录态，
  不要提交到任何仓库、不要外发。
- 请控制请求频率，仅用于查询公开商品信息。

## 许可证

MIT。非山姆会员商店官方产品，与山姆/沃尔玛公司无关联；
接口为公开前端资源逆向，可能随官方改版失效。
