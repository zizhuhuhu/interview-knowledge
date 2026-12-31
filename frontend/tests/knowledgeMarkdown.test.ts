import test from 'node:test'
import assert from 'node:assert/strict'
import { codeFence, renderKnowledgeInline, renderKnowledgeMarkdown } from '../src/utils/knowledgeMarkdown.ts'

test('reading preserves code, tables, images and source links', () => {
  const html = renderKnowledgeMarkdown('### 实现\n\n```java\npublic class HashSet {}\n```\n\n| 类型 | 实现 |\n| --- | --- |\n| Set | HashMap |\n\n![流程](https://example.com/flow.png)\n\n[原文](https://example.com/article)')
  assert.match(html, /<h3>实现<\/h3>/)
  assert.match(html, /<pre><code class="language-java">/)
  assert.match(html, /hljs-keyword/)
  assert.match(html, /<table>/)
  assert.match(html, /loading="lazy"/)
  assert.match(html, /rel="noopener noreferrer"/)
})

test('uploaded text cannot execute HTML or unsafe links', () => {
  const html = renderKnowledgeMarkdown('<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[bad](javascript:alert(1))\n\n![bad](data:image/svg+xml;base64,abc)\n\n[local](file:///C:/secret)')
  assert.doesNotMatch(html, /<script|<img|href="javascript:|href="file:|src="data:/)
  assert.match(html, /&lt;script&gt;/)
  assert.doesNotMatch(renderKnowledgeMarkdown('```html\n<script>alert(1)</script>\n```'), /<script>/)
})

test('stored code examples render as one highlighted block', () => {
  const html = renderKnowledgeMarkdown(codeFence('int size = 10;', 'java'))
  assert.match(html, /<pre><code class="language-java">/)
  assert.match(html, /hljs-/)
  assert.equal(html.match(/<pre>/g)?.length, 1)
})

test('code that itself contains fences stays in one block', () => {
  const html = renderKnowledgeMarkdown(codeFence('```\ninner\n```', 'text'))
  assert.equal(html.match(/<pre>/g)?.length, 1)
  assert.match(html, /```/)
  assert.doesNotMatch(html, /<script/)
})

test('renders inline and block LaTeX math with KaTeX while preserving currency and code', () => {
  const sample = [
    '函数在$x=0$连续，满足 $\\displaystyle \\lim_{\\Delta x\\to 0}\\dfrac{\\Delta y}{\\Delta x}=f\'(x_0)$。',
    '',
    '$$',
    '\\begin{align*}',
    'f\'(x_0)&=\\lim_{h\\to 0}\\dfrac{f(x_0+h)-f(x_0)}{h}\\\\',
    '&=\\lim_{x\\to x_0}\\dfrac{f(x)-f(x_0)}{x-x_0}',
    '\\end{align*}',
    '$$',
    '',
    '行内代码 `$x^2$` 与价格 $100 到 $200 不应被误渲染为公式。',
  ].join('\n')
  const html = renderKnowledgeMarkdown(sample)
  assert.match(html, /class="katex"/)
  assert.match(html, /class="math-block"/)
  assert.match(html, /<code>\$x\^2\$<\/code>/)
  assert.match(html, /价格 \$100 到 \$200/)
  assert.doesNotMatch(html, /katex-error/)
})

test('renders inline formulas for answers, questions, table cells and claims without block wrappers', () => {
  const html = renderKnowledgeInline(
    '一般形式可写为 $F(x_1,\\dots,x_n,u,u_{x_1},\\dots,u_{x_n})=0$，其中 $u=u(x_1,\\dots,x_n)$ 是未知函数。',
  )
  assert.match(html, /class="katex"/)
  assert.doesNotMatch(html, /^<p>/)
  assert.doesNotMatch(html, /katex-error/)
})

test('allows internal MinIO document asset images while rejecting traversal', () => {
  const html = renderKnowledgeMarkdown(
    '![引例](/api/v1/document-assets/advanced-math/2/yinli21.png)\n\n![bad](/api/v1/document-assets/../secret.png)\n\n![rel](../assets/2/yinli21.png)',
  )
  assert.match(html, /src="\/api\/v1\/document-assets\/advanced-math\/2\/yinli21\.png"/)
  assert.doesNotMatch(html, /src="[^"]*secret\.png/)
  assert.doesNotMatch(html, /src="[^"]*\.\.\/assets/)
})
