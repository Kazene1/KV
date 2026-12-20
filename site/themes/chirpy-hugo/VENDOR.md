Vendored copy of https://github.com/cpalau/chirpy-hugo (commit 18262c6afd67f55c8d38c3c5a885e6ac10822622).
Do not edit files here: they are upstream assets. Site overrides live in site/layouts,
site/assets and site/static.

Also removed `config/_default/languages.toml` on purpose: KV generates a single-language
`languages` block in site/hugo.yaml (Hugo merges language maps, so keeping the theme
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
