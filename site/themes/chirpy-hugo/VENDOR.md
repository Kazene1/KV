Vendored copy of https://github.com/cpalau/chirpy-hugo (commit 18262c6afd67f55c8d38c3c5a885e6ac10822622).
Do not edit files here: they are upstream assets. Site overrides live in site/layouts,
site/assets and site/static.

Also removed `config/_default/languages.toml` on purpose: KV sets a single `defaultContentLanguage` and `locale` in site/hugo.yaml (Hugo merges language maps, so keeping the theme
default would build a second English tree).

### 站点字体 preload（本地补丁）

`layouts/_partials/head.html` 里删掉了 Lato / Source Sans Pro 的三个字体 preload 与
`title_font_preload` 分支：KV 的站点样式把字体换成霞鹜文楷后，这些文件不再被任何页面用到，
预加载只会白白占用首屏带宽。要恢复主题默认字体，把这段 `{{- if .Site.Params.assets.self_host.enabled }}`
块加回去即可。

### 主题数据与演示配置

`data/origin/{basic,cors}.yml` 和 `data/theme.yaml` 保持上游原样。
前者不是运行期数据：`head.html` 和 `js-selector.html` 用它解析 Font Awesome、
搜索、代码复制等资源 URL。部署只排除安装目录根部的 `/data/`，不能排除主题数据。
站点自己的 `site/data/{contact,media,share}.yml` 来自同一提交的 `exampleSite/data/`，
不引入演示站账号、作者资料或文章。默认头像使用主题随附图标，可在后台替换。

`config/_default/module.toml` 不随包部署：KV 用本地主题和预编译 CSS，
安装器可使用标准版 Hugo，不要求该模块声明里的 Extended 版。
`assets/js/data/mathjax.js` 和 `static/assets/js/data/mathjax.js` 来自上游（静态副本仅清理行尾空格）；
它们是公式初始化脚本，不是运行期数据。

### KV 的前台配色与本地化接入

保留上游 `Theme` 与 `modeWatcher()` 实现，不修改 JS bundle。
`head.html` 和 `js-selector.html` 用 Hugo 的资源指纹发布配色及页面 bundle，
避免部署后 HTML 与缓存的旧 JS 混用。`sidebar.html` 的配色按钮使用原生 `details/summary`
展开菜单，不依赖 Bootstrap Dropdown。`site/assets/kv/theme-menu.*` 保留主题样式，
并在主题脚本或浏览器存储不可用时提供回退。
`topbar.html` 的分类、标签和归档复用 `display-title`（KV 覆盖），与正文标题及面包屑统一。
本地日期包位于 `site/static/assets/kv/dayjs/`（Day.js 1.11.13，MIT）；
`js-selector.html` 为两种中文追加 `zh` 别名，兼容上游只取 HTML 语言前两位的日期格式化器。
