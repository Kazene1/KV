# 改功能手册

每个常见的改动都给出「改哪几个文件、怎么验证」。照着做就不会把结构改歪。
（架构约束由 `tests/test_architecture.py` 守着，越界会直接测试失败。）

先读 [AGENTS.md](../AGENTS.md) 的目录地图与硬性约束，再回来看具体配方。

---

## 1. 加一个后台接口

以「导出评论 CSV」为例。

**a. 业务逻辑放 service**（`backend/app/services/comments.py`）

```python
def export_csv() -> str:
    rows = db.query("SELECT author, body, created_at FROM comments WHERE status = 'approved'")
    lines = ["作者,内容,时间"] + [f"{r['author']},{r['body']},{r['created_at']}" for r in rows]
    return "\n".join(lines)
```

规则：service 不认识 HTTP，不 import fastapi；异常用本模块的 `CommentError`。

**b. 路由放 api**（`backend/app/api/admin/comments.py`）

```python
@router.get("/comments/export")
def export_comments() -> dict:
    return {"text": comments.export_csv()}
```

**c. 如果新建了模块**，加进 `backend/app/api/admin/__init__.py` 的 `protected` 元组，
否则 `test_admin_routes_require_login` 会失败（这是故意的）。

**d. 写测试**（`tests/test_media_and_comments.py` 或新文件）：用 `admin_client` 调一次，
断言成功与越权两种情况。

---

## 2. 加一个设置项

以「首页显示阅读时长」为例，四个文件，缺一个就会「保存了但没生效」。

1. `backend/app/services/site_settings.py`
   - `FIELDS` 里加 `"show_reading_time": (bool, True)`
   - 需要裁剪/校验就加 `_validate` 分支
2. `backend/app/api/admin/settings.py`
   - 一般不用动（未知键会自动拒绝、已知键走 FIELDS）
3. 前端 `backend/app/static/admin/assets/js/views/settings.js`
   - 在「展示与语言」的 `form-grid` 里加一个 `<label class="checkbox">`
   - 提交时把 `data.get('show_reading_time') === 'on'` 放进 payload
4. 用它的地方：`backend/app/services/hugo.py` 的 `params` 映射（写进 `hugo.yaml`）
   或站点模板（`site/layouts/`）

验证：`pytest tests/test_backup_and_site.py -k settings`，再在后台点一次保存看前台。

---

## 3. 加一张表 / 一列

1. 改 `backend/app/schema.sql`（**只追加**，全部 `IF NOT EXISTS`）。
   每次启动都会 `executescript` 这个文件，所以新表/新索引会自动建好。
2. 已存在的表加列要写 `ALTER TABLE`：放在文件末尾的「迁移」区，并在
   `backend/app/db.py::init_db` 之后执行（参考现有写法）。
3. 数据访问只写在 `services/`；不要从 `api/` 直接 `db.query`（测试会拦）。
4. 加一个字段的常见联动：`services/posts.py`（serialize/create/update）、
   编辑器表单、`services/hugo.py` 的 front matter、导入导出（`services/backup.py`）。

验证：跑 `pytest`，再对一个旧库副本执行一次启动（`KV_HOME=/tmp/kv-old …`）确认迁移不报错。

---

## 4. 加一个后台页面

1. 建 `backend/app/static/admin/assets/js/views/<name>.js`，导出 `render(container, ctx)`：

```js
import { api } from '../api.js';
import { pageHead } from '../ui.js';

export async function render(container, ctx) {
  const data = await api.get('/api/admin/xxx');
  container.innerHTML = `${pageHead('标题', '', '这页管什么')}<div class="card">…</div>`;
}
```

2. 在 `assets/js/app.js` 的 `ROUTES` 里注册（`test_every_view_module_is_routed` 会检查）。
3. 在 `index.html` 的侧栏加一条链接，`data-route` 与 `ROUTES` 的 key 一致。
4. 类名先查 [DESIGN.md](DESIGN.md) 的组件清单；不要写内联 `style`（也会被测试拦）。
5. 在 `scripts/ui-smoke.mjs` 的 `CASES` 里加一条渲染断言。
6. 跑 `npm run ui:smoke` 与 `pytest`。

---

## 5. 加一个公开接口（前台调用）

公开接口没有登录保护，所以每个写操作都必须有：同源校验、限流、输入长度限制。

```python
# 业务与限流都在 service（services/xxx.py）
def create(payload: dict, ip: str) -> dict:
    allowed, _ = limits.window.hit(f"xxx:{ip}", limit=5, window_seconds=600)
    if not allowed:
        raise limits.RateLimited(limits.window.retry_after(f"xxx:{ip}", 600), "操作太频繁了")
    ...

# 路由只做 HTTP 映射（api/public/xxx.py）
@router.post("/api/xxx", dependencies=[Depends(http_core.require_same_origin)])
def create_xxx(body: XxxBody, request: Request) -> dict:
    try:
        return xxx.create(body.model_dump(), ips.client_ip(request))
    except limits.RateLimited as exc:
        raise HTTPException(429, exc.message, headers={"Retry-After": str(exc.retry_after)}) from exc
```

清单：

- `Depends(http_core.require_same_origin)`（`test_public_write_routes_require_same_origin` 会检查）
- 限流放在 service，返回值里不要带原始 IP
- 输入用 pydantic 的 `Field(max_length=…)` 卡死长度
- 如果是可枚举的资源，加 `ip` 封禁检查（`services/bans`）与分页上限
- 补 `tests/test_security.py` 用例：跨站 Origin 被拒、超频被拒

---

## 6. 改博客前台（主题相关）

| 想改 | 放这里 |
| --- | --- |
| 字体与阅读排版 | `site/static/assets/kv/typography.css` |
| 评论组件 | `site/layouts/_partials/comments/kv.html` + `site/static/assets/kv/comments.*` |
| 首页/文章页结构 | `site/layouts/` 下放同名覆盖文件（Hugo 会优先用站点版本） |
| 颜色/间距 | `site/assets/scss/`（需要 Hugo extended 编译）或加覆盖 CSS |
| 菜单、社交链接 | 后台「站点设置」（写进生成的 `hugo.yaml`） |
| 主题本体 | **不要改** `site/themes/chirpy-hugo/`；升级时会被覆盖 |

改完模板后用后台「站点设置 → 站点构建 → 重新构建」看结果；
`hugo` 报错会原样显示在仪表盘上。

---

## 7. 换主题

1. 新主题放进 `site/themes/<name>/`
2. 改 `backend/app/services/hugo.py`：`theme:`、`params` 映射、`menus` 生成
3. 评论组件、打点脚本、字体是站点级 partial/static，通常可以原样保留
4. 更新 `site/themes/VENDOR.md` 记录来源与改动
5. 跑 `pytest tests/test_backup_and_site.py`（会真的构建一次站点）

---

## 8. 什么时候该拆文件

- 一个 service 文件超过 ~400 行，或出现两组互不相关的函数 → 拆成两个 service
- 一个视图文件超过 ~250 行 → 把可复用的部分提成组件放进 `ui.js`
- CSS 超过 ~600 行 → 说明混进了别的层：检查是不是把组件写进了 views

拆分时保持「一个文件一件事」，文件名即职责；顺手在同一次提交里更新
`docs/ARCHITECTURE.md` 的模块表。
