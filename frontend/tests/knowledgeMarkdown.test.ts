import test from 'node:test'
import assert from 'node:assert/strict'
import { codeFence, renderKnowledgeMarkdown } from '../src/utils/knowledgeMarkdown.ts'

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
