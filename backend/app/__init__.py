"""KV —— 自托管中文博客：FastAPI 后台 + Hugo（Chirpy）静态站点。

包结构（单向依赖，越靠下越不知道上层）：

    settings/clock/db     运行时基础：目录、配置、SQLite
    core                  无业务依赖的工具：密码、会话、IP、限流、CSRF、图片校验
    services              业务逻辑：文章、媒体、评论、设置、统计、备份、Hugo 构建
    api                   HTTP 路由：admin/ 与 public/
    middleware            ASGI 中间件：安全头、主机守卫、请求体限制、访客记录
    main                  create_app()，唯一组装入口
"""

__version__ = "1.0.0"
