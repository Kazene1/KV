Vendored copy of https://github.com/cpalau/chirpy-hugo (commit 18262c6afd67f55c8d38c3c5a885e6ac10822622).
Do not edit files here: they are upstream assets. Site overrides live in site/layouts,
site/assets and site/static.

Also removed `config/_default/languages.toml` on purpose: KV generates a single-language
`languages` block in site/hugo.yaml (Hugo merges language maps, so keeping the theme
default would build a second English tree).
