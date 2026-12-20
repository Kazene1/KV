# 常用动作的快捷入口（不用 make 也可以，命令都在 README 里）
PY ?= .venv/bin/python
SITE ?= site

.PHONY: help venv seed test lint fmt build preview smoke

help:
	@echo "make venv        创建虚拟环境并装好依赖（含 hugo）"
	@echo "make test        跑测试"
	@echo "make lint        代码检查"
	@echo "make fmt         格式化"
	@echo "make seed        生成带演示数据的实例（.devhome/）"
	@echo "make smoke       后台界面冒烟（需先 make seed 并启动后端）"
	@echo "make build       用当前 site/ 目录构建一次静态站"
	@echo "make preview     启动本地同源预览（需先 make build）"

venv:
	python3 -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -r requirements-dev.txt "hugo==0.172.1"

seed:
	$(PY) scripts/dev-seed.py --home .devhome --build

smoke:
	node scripts/ui-smoke.mjs

test:
	$(PY) -m pytest -q

lint:
	.venv/bin/ruff check backend tests
	.venv/bin/ruff format --check backend tests

fmt:
	.venv/bin/ruff format backend tests
	.venv/bin/ruff check --fix backend tests

build:
	cd backend && KV_HOME=.. ../$(PY) -c "from app.services import hugo; r = hugo.build('make', wait=True); print(r['message']); print(r.get('output') or '')"

preview:
	KV_SITE_DIR=$(SITE) $(PY) scripts/dev-preview.py --port 3000
