# 设计系统（后台 UI + 博客排版）

后台是原生 ES 模块 + 手写 CSS，没有构建步骤。为了让「加一个页面」不需要重新发明样式，
样式被拆成四层，组件全部有名字。改样式只改 `backend/app/static/admin/assets/css/`。

## 1. 字体

| 用途 | 字体 | 文件 | 许可 |
| --- | --- | --- | --- |
| 博客全文（正文、标题、导航、按钮） | **霞鹜文楷**（LXGW WenKai 400 + 700，每个字重 97 个 unicode-range 分片） | `site/static/assets/fonts/wenkai/` | SIL OFL 1.1 |
| 代码、日期、统计数字 | **JetBrains Mono**（400/700，latin） | `site/static/assets/fonts/mono/` | SIL OFL 1.1 |
| 后台界面 | **Inter + Noto Sans SC**（变量字重，中文分片按需加载） | `backend/.../admin/assets/fonts/` | SIL OFL 1.1 |

为什么是这个组合：

- 博客**全站**只用文楷：中文比黑体更耐读，英文也不会和中文「两张皮」，整站像一个字体家族
- 文楷有真实的 400/700，标题用真粗体而不是浏览器合成的「糊粗体」
- 后台是高频操作的工具界面，用 Inter 搭配自托管 Noto Sans SC，避免无中文系统字体时出现方块；想统一成文楷只改 `tokens.css` 的一个变量
- 代码与数字用 JetBrains Mono：`0/O`、`1/l/I` 区分明显，等宽数字让列表不跳动

落地方式：

- 后台：`index.html` 里 `preload` Inter 拉丁子集 + 引入 `fonts/inter.css`、`fonts/noto-sans-sc.css`、`fonts/mono.css`
- 博客：`site/layouts/_partials/metadata-hook.html` 引入 `fonts/wenkai.css`、`fonts/mono.css`
  与 `assets/kv/typography.css`
- 中日韩字体是**按页取片**的：文楷两个字重各 97 个子集带 `unicode-range`，浏览器只下载当前页面
  用到的字形（一篇文章通常 200–500 KB，而不是整包 9 MB）
- 字体的版权声明在 `site/static/assets/fonts/LICENSE-*.txt` 与后台 `assets/fonts/LICENSE-*.txt`

想换字体：改 `tokens.css` 的三个变量 + 换 `fonts/` 下的文件，**不要**在组件里写死 `font-family`。

## 2. 令牌（`tokens.css`）

```css
--kv-color-canvas / surface / surface-sunken / surface-hover / border
--kv-color-ink / ink-soft / ink-muted / ink-faint
--kv-color-accent / accent-hover / accent-soft
--kv-color-success|warning|danger  +  -soft 版本
--kv-font-sans / --kv-font-mono
--kv-text-2xs … --kv-text-2xl（11 / 12 / 13 / 14 / 16 / 20 / 28px）
--kv-space-1 … --kv-space-7（4 / 8 / 12 / 16 / 24 / 32 / 48px）
--kv-radius-sm|md|lg|pill
--kv-shadow-sm|md|lg
--kv-ease, --kv-duration, --kv-duration-fast
--kv-sidebar-width, --kv-content-max, --kv-topbar-height
```

规则：组件与视图里**不出现颜色字面量、px 间距、font-size 数字**，全部引用变量。
深色模式只在 `tokens.css` 里重定义同一批变量，其它文件不需要知道主题存在。

## 3. 层级（4 个 CSS 文件）

| 文件 | 负责 | 不负责 |
| --- | --- | --- |
| `tokens.css` | 颜色/字号/间距/圆角/阴影/动效/布局尺寸 | 任何选择器 |
| `base.css` | 重置、排版、焦点、滚动条、少量工具类（`.muted .small .mono .nowrap .spacer .mt-* .input--narrow`） | 组件 |
| `components.css` | 按钮、输入、卡片、表格、徽章、分页、弹窗、提示、骨架屏、分段控件 | 页面结构 |
| `layout.css` | 应用骨架（侧栏/顶栏/内容区）、栅格（`.grid-cards .grid-2 .split`）、登录页、响应式抽屉 | 视觉细节 |
| `views.css` | 只在单个页面出现的结构（编辑器、媒体网格、评论卡片、设置分组） | 复用组件 |

判断标准：**两个页面都用 = 组件，只有一个页面用 = 视图**。

## 4. 组件清单

```html
<!-- 按钮 -->
<button class="btn">主要动作</button>
<button class="btn btn--ghost">次要动作</button>
<button class="btn btn--quiet">低干扰（删除、移除）</button>
<button class="btn btn--danger btn--small">危险</button>
<button class="btn" aria-busy="true">进行中</button>   <!-- 自动出现转圈，配合 ui.js 的 busy() -->

<!-- 图标按钮 -->
<button class="icon-btn" aria-label="切换主题"><svg><use href="#i-sun"></use></svg></button>

<!-- 卡片 -->
<div class="card">
  <div class="card__head"><h3>标题</h3><span class="badge badge--ok">状态</span></div>
  …内容…
  <p class="card__note">补充说明放在卡片底部（虚线分隔）</p>
</div>

<!-- 表单 -->
<div class="field">
  <label for="slug">固定链接</label>
  <input id="slug" name="slug">
  <p class="field__hint">帮助文字：写清楚约束，不要只写「请输入」</p>
</div>

<!-- 分组的表单（设置页） -->
<section class="form-section">
  <header><h3>基本信息</h3><p>这一组管什么</p></header>
  <div class="form-grid"> … </div>
</section>

<!-- 表格 -->
<div class="table-wrap">
  <table><thead><tr><th>标题</th></tr></thead><tbody><tr><td>…</td></tr></tbody></table>
</div>

<!-- 空状态 -->
<div class="empty"><strong>还没有评论</strong><p>解释为什么是空的、下一步做什么。</p></div>

<!-- 提示条 / 弹窗（用 ui.js，不要自己拼） -->
toast('已保存', 'ok');
const answer = await confirmAction('删除这篇内容？', '删除');
```

`ui.js` 提供的公共函数：`esc` `$` `$$` `fmtDate` `fmtBytes` `fmtNumber` `toast` `modal`
`confirmAction` `pageHead` `busy` `emptyState` `pagination` `delegate`。

**新代码优先用 `busy(button, fn)`**：它负责禁用按钮、`aria-busy` 转圈、结束后恢复，
是「防重复提交」的唯一正确写法。

## 5. 页面骨架

```js
import { api } from '../api.js';
import { busy, delegate, esc, pageHead, toast } from '../ui.js';

const state = { page: 1 };

export async function render(container, ctx) {
  const data = await api.get(`/api/admin/xxx?page=${state.page}`);

  container.innerHTML = `
    ${pageHead('页面标题', '<button class="btn" data-action="new">新建</button>', '一句话说明这页在管什么')}
    <div class="card">…</div>`;

  delegate(container, '[data-action="new"]', 'click', (event, button) =>
    busy(button, async () => {
      try { …; toast('完成', 'ok'); } catch (error) { toast(error.message, 'error'); }
    })
  );
}
```

约定：

1. `render(container, ctx)` 是唯一导出；`ctx = { params, navigate, siteUrl, user }`
2. 用 `delegate` 绑事件，别给循环里的每行绑一次
3. 所有插入 HTML 的用户数据必须 `esc()`（模板字符串里也一样）
4. 报错一律 `toast(error.message, 'error')`，不要 `alert`
5. 需要「未保存」拦截时写 `container.dataset.dirty = '1'`（`#view` 即 container）
6. 页面顶部用 `pageHead(title, actions, subtitle)`，`subtitle` 写给第一次进来的自己看

## 6. 可访问性

- 所有交互元素可键盘到达；焦点样式统一由 `:focus-visible` 提供，不要 `outline: none`
- 图标按钮必须有 `aria-label`
- 弹窗：`role="dialog" aria-modal="true"`，Esc 关闭，关闭后焦点回到触发元素（`ui.js` 已实现）
- 抽屉菜单：`aria-expanded` 随开关更新，Esc 关闭，`body.nav-open` 控制遮罩
- 颜色不作为唯一信息载体：状态用「徽章文字 + 颜色」
- `prefers-reduced-motion` 下动画自动关闭（`base.css`）

## 7. 博客排版（`site/static/assets/kv/typography.css`）

- 只在主题样式**之后**加载，只覆盖字体与阅读排版，不改布局与颜色
- 全站 `body` 用文楷；正文 1.06rem、行高 1.95、`text-align: justify`（移动端改回左对齐）
- 标题：文楷 700，`letter-spacing` 归零（西文字距会把中文拉开）
- 代码：`code/pre/kbd` 用 JetBrains Mono，关闭连字
- 元信息（时间、归档计数、分页）：JetBrains Mono + `tabular-nums`，数字不跳动
- 想加深色模式排版差异：写到 `typography.css` 末尾的 `[data-bs-theme='dark']` 块里

### 后台 Flat Design 2.0

蓝灰画布、实色顶栏、白色圆角卡片和靛紫主按钮由 `tokens.css` 统一维护。
页面进入时只做一次淡入与轻移；按钮、导航图标有短反馈；减少动态效果设置下不播放这些微动效。
仪表盘优先展示写作入口、内容状态和待审评论，手动重建集中到「站点设置 → 站点构建」。
访客统计和封禁不再占用后台入口；已有 API、封禁规则和数据不随这次 UI 精简删除。
