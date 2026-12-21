import test from 'node:test'
import assert from 'node:assert/strict'
import { documentReadingText } from '../src/utils/documentPreview.ts'

test('document reading omits YAML metadata while keeping the full article',()=>{
 const raw='---\ntitle: MySQL\ntags:\n  - 数据库\n---\n\n## 前言\n正文。\n\n```sql\nSELECT 1;\n```'
 assert.equal(documentReadingText(raw),'## 前言\n正文。\n\n```sql\nSELECT 1;\n```')
 assert.ok(raw.startsWith('---'))
})
test('ordinary horizontal rules and code fences are preserved',()=>{
 for(const raw of ['---\n## 前言\n正文。\n---\n后续。','```yaml\ntitle: example\n```','普通正文。'])assert.equal(documentReadingText(raw),raw)
})
