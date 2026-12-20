"""架构约束测试。

把「分层」从口头约定变成会失败的测试，这样无论是人还是 AI 改代码，
破坏边界的写法都会在 CI 里立刻暴露，而不是三个月后才发现依赖成环。

规则清单（改架构时先改这里，再改代码）：

1. ``services/`` 不认识 HTTP：不能 import fastapi/starlette/pydantic，也不能 import api。
2. ``core/`` 是工具层：不能 import services/api，也不能直接查库。
3. ``api/admin`` 与 ``api/public`` 互不引用；api 层不直接碰 sqlite。
4. 生产代码里不写 ``assert``（``python -O`` 会把它删掉，校验失效）。
5. 生产代码里不 ``print``（除运维 CLI 脚本），不留下 TODO/FIXME。
6. 每个模块都有 docstring：先写「这个文件负责什么」，再写代码。
7. 后台路由必须在集中式依赖里挂登录校验；公开写接口必须挂同源校验。
8. 前端视图不写内联样式（数据驱动的 chart 尺寸除外），样式只出现在 assets/css。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "backend" / "app"
JS_DIR = APP / "static" / "admin" / "assets" / "js"

WEB_FRAMEWORKS = {"fastapi", "starlette", "pydantic"}


# --------------------------------------------------------------- 工具函数
def module_name(path: Path) -> str:
    """app/services/auth.py -> app.services.auth"""
    return ".".join(path.relative_to(APP.parent).with_suffix("").parts)


def resolve(module: str, node: ast.ImportFrom) -> str:
    """把相对 import 还原成绝对模块名，方便做前缀判断。"""
    if not node.level:
        return node.module or ""
    parts = module.split(".")
    base = parts[: len(parts) - node.level]
    if node.module:
        base += node.module.split(".")
    return ".".join(base)


def imports_of(path: Path) -> set[str]:
    module = module_name(path)
    tree = ast.parse(path.read_text())
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve(module, node)
            found.add(base)
            found.update(f"{base}.{alias.name}" for alias in node.names)
    return found


def python_files(subdir: str) -> list[Path]:
    return sorted(p for p in (APP / subdir).rglob("*.py") if "__pycache__" not in str(p))


def matches(imports: set[str], prefixes: tuple[str, ...]) -> list[str]:
    return sorted(name for name in imports if name.startswith(prefixes))


# ------------------------------------------------------------------- 分层
def test_services_do_not_depend_on_web_framework_or_api() -> None:
    offenders = {}
    for path in python_files("services"):
        imports = imports_of(path)
        bad = [name for name in imports if name.split(".")[0] in WEB_FRAMEWORKS]
        bad += matches(imports, ("app.api",))
        if bad:
            offenders[str(path.relative_to(APP))] = sorted(bad)
    assert not offenders, f"services 层不该认识 Web 框架 / api 层：{offenders}"


def test_core_has_no_business_dependencies() -> None:
    """core 可以用基础设施（db/settings），但不能反过来依赖业务层。"""
    offenders = {}
    for path in python_files("core"):
        imports = imports_of(path)
        bad = matches(imports, ("app.services", "app.api"))
        if bad:
            offenders[str(path.relative_to(APP))] = sorted(bad)
    assert not offenders, f"core 层不能依赖业务层：{offenders}"


def test_api_halves_do_not_import_each_other() -> None:
    offenders = {}
    for path in python_files("api/admin"):
        bad = matches(imports_of(path), ("app.api.public",))
        if bad:
            offenders[str(path.relative_to(APP))] = bad
    for path in python_files("api/public"):
        bad = matches(imports_of(path), ("app.api.admin",))
        if bad:
            offenders[str(path.relative_to(APP))] = bad
    assert not offenders, f"后台接口与公开接口不能互相引用：{offenders}"


def test_api_layer_never_touches_sqlite_directly() -> None:
    offenders = {}
    for path in python_files("api"):
        imports = imports_of(path)
        bad = matches(imports, ("sqlite3", "app.db"))
        if bad:
            offenders[str(path.relative_to(APP))] = bad
    assert not offenders, f"api 层只能通过 services 访问数据：{offenders}"


# ------------------------------------------------------------------- 卫生
def test_no_assert_in_production_code() -> None:
    offenders = []
    for subdir in ("api", "services", "core", "middleware"):
        for path in python_files(subdir):
            tree = ast.parse(path.read_text())
            if any(isinstance(node, ast.Assert) for node in ast.walk(tree)):
                offenders.append(str(path.relative_to(APP)))
    assert not offenders, f"生产代码不要用 assert 做校验（-O 会移除）：{offenders}"


def test_no_print_in_production_code() -> None:
    allowed = {"deploy/caddy.py"}  # 运维 CLI：输出就是它的用户界面
    offenders = []
    for path in APP.rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        relative = str(path.relative_to(APP))
        if relative in allowed:
            continue
        tree = ast.parse(path.read_text())
        if any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print"
            for node in ast.walk(tree)
        ):
            offenders.append(relative)
    assert not offenders, f"生产代码请用日志而不是 print：{offenders}"


def test_no_todo_markers() -> None:
    pattern = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
    offenders = []
    for path in list(APP.rglob("*.py")) + list(APP.rglob("*.js")) + list(APP.rglob("*.css")):
        if "__pycache__" in str(path):
            continue
        if pattern.search(path.read_text()):
            offenders.append(str(path.relative_to(APP)))
    assert not offenders, f"待办事项请写进 issue，不要在代码里留标记：{offenders}"


def test_every_module_has_a_docstring() -> None:
    offenders = []
    for path in APP.rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        if not ast.get_docstring(ast.parse(path.read_text())):
            offenders.append(str(path.relative_to(APP)))
    assert not offenders, f"模块缺少说明性 docstring：{offenders}"


# --------------------------------------------------------------- 路由安全
def test_admin_routes_require_login() -> None:
    """除登录/初始化/登出/状态外，/api/admin 下每个路由都必须挂 require_admin。"""
    from fastapi.routing import APIRoute

    from app.main import create_app

    anonymous = {
        "/api/admin/status",
        "/api/admin/setup",
        "/api/admin/login",
        "/api/admin/logout",
    }
    missing = []
    for route in create_app().routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api/admin"):
            continue
        if route.path in anonymous:
            continue
        guards = {getattr(dep.call, "__name__", "") for dep in route.dependant.dependencies}
        if "require_admin" not in guards:
            missing.append(route.path)
    assert not missing, f"后台路由缺少登录依赖：{missing}"


def test_public_write_routes_require_same_origin() -> None:
    from fastapi.routing import APIRoute

    from app.main import create_app

    missing = []
    for route in create_app().routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api/"):
            continue
        if route.path.startswith("/api/admin") or "GET" in route.methods or "HEAD" in route.methods:
            continue
        guards = {getattr(dep.call, "__name__", "") for dep in route.dependant.dependencies}
        if not guards & {"require_same_origin", "same_origin"}:
            missing.append(f"{sorted(route.methods)} {route.path}")
    assert not missing, f"公开写接口缺少同源校验：{missing}"


# --------------------------------------------------------------- 前端约束
def test_admin_views_do_not_use_inline_styles() -> None:
    """内联样式会让主题/深色模式失控；数据驱动的尺寸（chart 高度、进度条宽度）例外。"""
    pattern = re.compile(r'style="(?![^"]*\$\{[^}]*\})')
    offenders = []
    for path in JS_DIR.rglob("*.js"):
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(JS_DIR)}:{number}")
    assert not offenders, f"视图里不要写内联样式，改用 assets/css 里的类：{offenders}"


def test_admin_markup_classes_are_defined_in_css() -> None:
    """视图里写的 class 必须在 CSS 里存在：拼错类名会静默失效，是 UI 最常见的隐性 bug。"""
    css = "\n".join(path.read_text() for path in (APP / "static/admin/assets/css").glob("*.css"))
    defined = set(re.findall(r"\.([a-zA-Z][\w-]*)", css))

    sources = [*JS_DIR.rglob("*.js"), APP / "static/admin/index.html"]
    used: set[str] = set()
    for path in sources:
        text = path.read_text()
        values = re.findall(r'class="([^"]*)"', text) + re.findall(r"className = '([^']*)'", text)
        for raw in values:
            literal = re.sub(r"\$\{[^}]*\}", " ", raw)  # 动态拼接的部分不算
            used.update(token for token in literal.split() if re.fullmatch(r"[a-z][\w-]*", token))

    missing = sorted(used - defined)
    assert not missing, f"这些 class 在 CSS 里没有定义（拼写错误或忘了写样式）：{missing}"


def test_every_view_module_is_routed() -> None:
    """每个 views/*.js 都必须在 app.js 的 ROUTES 里注册，避免留下没人用的死文件。"""
    app_js = (JS_DIR / "app.js").read_text()
    registered = set(re.findall(r"views/([a-z-]+)\.js", app_js))
    actual = {path.stem for path in (JS_DIR / "views").glob("*.js")}
    assert actual == registered, (
        f"未注册的视图：{sorted(actual - registered)}；注册但不存在：{sorted(registered - actual)}"
    )


# ----------------------------------------------------------------- 静态资源
def test_font_stylesheets_reference_existing_files() -> None:
    """字体 CSS 里的 url() 必须指向真实文件，否则会静默回退成系统字体。"""
    font_dirs = [
        APP / "static/admin/assets/fonts",
        Path(__file__).resolve().parents[1] / "site/static/assets/fonts",
    ]
    missing = []
    for directory in font_dirs:
        for css in directory.glob("*.css"):
            for url in re.findall(r"url\('([^']+)'\)", css.read_text()):
                if not (css.parent / url).exists():
                    missing.append(f"{css.relative_to(APP) if directory.is_relative_to(APP) else css}: {url}")
    assert not missing, f"字体文件缺失：{missing}"
