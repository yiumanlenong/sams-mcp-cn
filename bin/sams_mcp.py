#!/usr/bin/env python3
"""山姆会员商店（大陆版）只读 MCP（stdio，零依赖手写 JSON-RPC）。

实测结论（2026-12-21）：小程序通道匿名可查门店、商品搜索、新品
（关键词「新品」频道；2026-12-23 起搜索结果不再带新品标签），含价格与库存；商品详情接口
queryDetail 匿名返回 AUTH_FAIL，需会员登录态（auth-token + uid），
可经 bin/import_auth.py 导入到 ~/.sams-cn/auth.json（0600）后使用，
该路径已于 2026-12-21 真实账号验证通过（Stream 抓山姆 App 的 auth-token+uid 导入后 queryDetail 返回完整详情）；令牌有效期/互踢仍未验证，订单仍未做。

只读边界：只调用 getConfig / 门店推荐 / 商品搜索 / 商品详情四个
查询接口；不下单、不加购、不领券、不改地址/收藏。
"""
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

API_BASE = "https://api-sams.walmartmobile.cn"
AUTH_PATH = os.path.expanduser("~/.sams-cn/auth.json")

# 城市级公开定位预设（门店级，非用户精确地址）；可用经纬度参数覆盖。
CITY_PRESETS = {
    "shenzhen": {
        "longitude": "114.0579", "latitude": "22.5431",
        "provinceName": "广东省", "cityName": "深圳市", "districtName": "福田区",
    },
    "dongguan": {
        "longitude": "113.7518", "latitude": "23.0207",
        "provinceName": "广东省", "cityName": "东莞市", "districtName": "南城街道",
    },
}
DEFAULT_CITY = os.environ.get("SAMS_CITY", "shenzhen")

_store_cache = {}


def load_auth():
    try:
        with open(AUTH_PATH, encoding="utf-8") as f:
            data = json.load(f)
        token = str(data.get("auth_token") or "")
        uid = str(data.get("uid") or "")
        return token, uid
    except Exception:
        return "", ""


def headers():
    token, uid = load_auth()
    h = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "auth-token": token,
        "device-type": "mini_program",
        "rcs": "5",
        "js-version": "1.0.5",
        "h5-key": hashlib.md5(uid.encode()).hexdigest(),
        "system-language": "CN",
        "language": "CN",
        "treq-id": "%s.301.%d" % (uuid.uuid4().hex, int(time.time() * 10000)),
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 MicroMessenger/8.0.49 MiniProgramEnv/iOS"
        ),
    }
    return h


def api_post(path, body):
    req = urllib.request.Request(
        API_BASE + path,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers=headers(),
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raw = e.read(2000).decode("utf-8", "replace")
        return e.code, {"code": "HTTP_%d" % e.code, "msg": raw[:300], "data": None}
    except Exception as e:  # 网络层错误，原样上报
        return 0, {"code": "NETWORK_ERROR", "msg": "%s: %s" % (type(e).__name__, e), "data": None}


def resolve_location(args):
    city = str(args.get("city") or DEFAULT_CITY).lower()
    preset = dict(CITY_PRESETS.get(city, CITY_PRESETS["shenzhen"]))
    if args.get("longitude") and args.get("latitude"):
        preset["longitude"] = str(args["longitude"])
        preset["latitude"] = str(args["latitude"])
    for key in ("provinceName", "cityName", "districtName"):
        if args.get(key):
            preset[key] = str(args[key])
    preset["city_key"] = city if city in CITY_PRESETS else "custom"
    return preset


def get_stores(loc):
    key = (loc["longitude"], loc["latitude"])
    if key in _store_cache:
        return _store_cache[key]
    status, res = api_post(
        "/api/v1/sams/merchant/storeApi/getRecommendStoreListByLocation",
        {"longitude": loc["longitude"], "latitude": loc["latitude"]},
    )
    if res.get("code") != "Success":
        raise RuntimeError("门店查询失败 HTTP %s code=%s msg=%s" % (status, res.get("code"), res.get("msg")))
    stores = (res.get("data") or {}).get("storeList") or []
    _store_cache[key] = stores
    return stores


def store_vo_list(stores):
    return [
        {
            "storeId": s.get("storeId"),
            "storeType": str(s.get("storeType")),
            "storeDeliveryAttr": s.get("allDeliveryAttrList") or [],
        }
        for s in stores
    ]


def format_goods(g):
    prices = []
    for p in g.get("priceInfo") or []:
        try:
            yuan = int(p.get("price")) / 100.0
        except Exception:
            yuan = None
        prices.append({"name": p.get("priceTypeName"), "price_yuan": yuan})
    tags = []
    for t in g.get("tagInfo") or []:
        title = t.get("title") or ""
        if title and not title.startswith("{"):
            tags.append(title)
    stock = g.get("stockInfo") or {}
    return {
        "spu_id": g.get("spuId"),
        "title": g.get("title"),
        "subtitle": g.get("subTitle"),
        "prices": prices,
        "unit_price": g.get("smallPackagePriceDisplay"),
        "store_id": g.get("storeId"),
        "stock_quantity": stock.get("stockQuantity"),
        "is_stock": g.get("isStock"),
        "is_available": g.get("isAvailable"),
        "is_put_on_sale": g.get("isPutOnSale"),
        "tags": tags,
        "is_new": "新品" in tags,
        "image": g.get("image"),
    }


def search(keyword, loc, page=1, page_size=20, sort=0):
    stores = get_stores(loc)
    _, uid = load_auth()
    body = {
        "filter": [],
        "uid": uid,
        "uidType": 3,
        "pageSize": int(page_size),
        "sort": int(sort),
        "storeInfoVOList": store_vo_list(stores),
        "keyword": keyword,
        "userUid": uid,
        "addressVO": {
            "detailAddress": "",
            "cityName": loc["cityName"],
            "countryName": "中国",
            "districtName": loc["districtName"],
            "provinceName": loc["provinceName"],
        },
        "isFastDelivery": False,
        "pageNum": int(page),
    }
    status, res = api_post("/api/v1/sams/goods-portal/spu/search", body)
    if res.get("code") != "Success":
        raise RuntimeError("搜索失败 HTTP %s code=%s msg=%s" % (status, res.get("code"), res.get("msg")))
    data = res.get("data") or {}
    return {
        "keyword": keyword,
        "city": loc["cityName"],
        "stores": [{"store_id": s.get("storeId"), "store_name": s.get("storeName")} for s in stores],
        "page": data.get("pageNum"),
        "page_size": data.get("pageSize"),
        "total_count": data.get("totalCount"),
        "has_next_page": data.get("hasNextPage"),
        "products": [format_goods(g) for g in data.get("dataList") or []],
    }


def tool_auth_status(args):
    token, uid = load_auth()
    return {
        "anonymous_search": True,
        "note": "门店/搜索/新品匿名可用（2026-12-21 实测）；商品详情 queryDetail 匿名返回 AUTH_FAIL，导入会员登录态后已实测放行（2026-12-21）。",
        "has_imported_auth": bool(token),
        "has_uid": bool(uid),
        "auth_file": AUTH_PATH,
        "default_city": DEFAULT_CITY,
    }


def tool_list_stores(args):
    loc = resolve_location(args)
    stores = get_stores(loc)
    return {
        "city": loc["cityName"],
        "query_longitude": loc["longitude"],
        "query_latitude": loc["latitude"],
        "stores": [
            {
                "store_id": s.get("storeId"),
                "store_name": s.get("storeName"),
                "store_type": s.get("storeType"),
                "store_address": s.get("storeAddress"),
                "all_delivery_attr": s.get("allDeliveryAttrList"),
            }
            for s in stores
        ],
    }


def tool_search_products(args):
    keyword = str(args.get("keyword") or "").strip()
    if not keyword:
        raise ValueError("keyword 不能为空（空关键词实测返回 0 条）")
    loc = resolve_location(args)
    return search(keyword, loc, args.get("page", 1), args.get("page_size", 20), args.get("sort", 0))


def tool_new_products(args):
    """新品：搜索关键词「新品」，默认只保留带「新品」标签的商品。

    实测（深圳，2026-12-21）：该搜索共 139 条，首页多数带新品标签。
    2026-12-23 复测：搜索结果已不再带「新品」标签，标签过滤返回 0 件，
    故默认 only_new_tag=false，直接用关键词「新品」频道列表；
    only_new_tag=true 时仍按标签过滤（标签恢复时可用）。
    接口未提供上新时间字段，顺序为搜索默认排序，不声称按上新时间排序。
    """
    loc = resolve_location(args)
    page = int(args.get("page", 1))
    page_size = int(args.get("page_size", 20))
    only_new = args.get("only_new_tag", False)
    # 过滤会缩水，多取一些再截断
    fetch_size = min(50, page_size * 2) if only_new else page_size
    result = search("新品", loc, page, fetch_size, 0)
    products = result["products"]
    if only_new:
        products = [p for p in products if p["is_new"]]
    result["products"] = products[:page_size]
    result["method"] = "keyword=新品" + (" + 新品标签过滤" if only_new else "（未过滤）")
    result["returned_count"] = len(result["products"])
    return result


def tool_get_product(args):
    spu_id = str(args.get("spu_id") or "").strip()
    title = str(args.get("title") or "").strip()
    if not spu_id and not title:
        raise ValueError("spu_id 与 title 至少给一个")
    loc = resolve_location(args)
    stores = get_stores(loc)
    token, uid = load_auth()
    if spu_id:
        body = {"spuId": spu_id, "storeInfoVOList": store_vo_list(stores)}
        if uid:
            body["uid"] = uid
        status, res = api_post("/api/v1/sams/goods-portal/spu/queryDetail", body)
        if res.get("code") == "Success":
            return {"source": "queryDetail", "spu_id": spu_id, "detail": res.get("data")}
        detail_error = "queryDetail HTTP %s code=%s msg=%s" % (status, res.get("code"), res.get("msg"))
        if not title:
            return {
                "source": "queryDetail",
                "spu_id": spu_id,
                "error": detail_error,
                "hint": "详情被拒（AUTH_FAIL，匿名或登录态失效）。可传 title 走搜索回退，或（重新）导入会员登录态后重试；导入路径已于 2026-12-21 真实账号验证通过。",
            }
    # 搜索回退：按标题搜索，优先精确匹配 spu_id
    result = search(title, loc, 1, 20, 0)
    products = result["products"]
    if spu_id:
        exact = [p for p in products if str(p["spu_id"]) == spu_id]
        if exact:
            return {"source": "search_fallback", "detail_error": detail_error, "product": exact[0]}
    return {
        "source": "search_fallback",
        "detail_error": detail_error if spu_id else None,
        "candidates": products[:5],
    }


TOOLS = [
    {
        "name": "auth_status",
        "description": "登录状态：匿名可用范围与是否已导入会员登录态（不回显凭证）。",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_auth_status,
    },
    {
        "name": "list_stores",
        "description": "按城市/经纬度查推荐门店（匿名）。city 可选 shenzhen/dongguan，或传 longitude+latitude。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "enum": ["shenzhen", "dongguan"]},
                "longitude": {"type": "string"},
                "latitude": {"type": "string"},
            },
        },
        "handler": tool_list_stores,
    },
    {
        "name": "search_products",
        "description": "商品搜索（匿名，含价格/库存/标签）。sort 原样透传：实测 0 与 2/3 结果相同、1 不同，含义未验证，默认 0。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string"},
                "page": {"type": "integer", "default": 1},
                "page_size": {"type": "integer", "default": 20},
                "sort": {"type": "integer", "default": 0},
                "city": {"type": "string", "enum": ["shenzhen", "dongguan"]},
                "longitude": {"type": "string"},
                "latitude": {"type": "string"},
            },
            "required": ["keyword"],
        },
        "handler": tool_search_products,
    },
    {
        "name": "new_products",
        "description": "新品列表（匿名）：关键词「新品」频道搜索，含价格/库存/亮点副标题。无上新时间字段。2026-12-23 起搜索结果不再带新品标签，默认不做标签过滤。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "page": {"type": "integer", "default": 1},
                "page_size": {"type": "integer", "default": 20},
                "only_new_tag": {"type": "boolean", "default": False},
                "city": {"type": "string", "enum": ["shenzhen", "dongguan"]},
                "longitude": {"type": "string"},
                "latitude": {"type": "string"},
            },
        },
        "handler": tool_new_products,
    },
    {
        "name": "get_product",
        "description": "商品详情：先调 queryDetail（匿名 AUTH_FAIL；导入会员登录态后已实测放行，2026-12-21）；传 title 时自动回退到搜索匹配。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spu_id": {"type": "string"},
                "title": {"type": "string"},
                "city": {"type": "string", "enum": ["shenzhen", "dongguan"]},
                "longitude": {"type": "string"},
                "latitude": {"type": "string"},
            },
        },
        "handler": tool_get_product,
    },
]
TOOL_MAP = {t["name"]: t for t in TOOLS}


def handle(req):
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}
    if method == "initialize":
        result = {
            "protocolVersion": params.get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "sams-mcp-cn", "version": "0.1.0"},
        }
    elif method == "notifications/initialized":
        return None
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]}
                for t in TOOLS
            ]
        }
    elif method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        tool = TOOL_MAP.get(name)
        if not tool:
            return {"jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32602, "message": "unknown tool: %s" % name}}
        try:
            out = tool["handler"](args)
            result = {
                "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                "isError": False,
            }
        except Exception as e:
            result = {
                "content": [{"type": "text", "text": "%s: %s" % (type(e).__name__, e)}],
                "isError": True,
            }
    else:
        if req_id is None:
            return None
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32601, "message": "method not found: %s" % method}}
    if req_id is None:
        return None
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        resp = handle(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
