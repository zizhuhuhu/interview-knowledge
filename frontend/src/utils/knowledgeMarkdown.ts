import MarkdownIt from 'markdown-it'
import hljs from 'highlight.js/lib/common'
import katex from 'katex'

type BlockRuleFn = Parameters<InstanceType<typeof MarkdownIt>['block']['ruler']['before']>[2]
type InlineRuleFn = Parameters<InstanceType<typeof MarkdownIt>['inline']['ruler']['after']>[2]
type StateBlock = Parameters<BlockRuleFn>[0]
type StateInline = Parameters<InlineRuleFn>[0]
type RenderRuleFn = NonNullable<InstanceType<typeof MarkdownIt>['renderer']['rules'][string]>
type Token = Parameters<RenderRuleFn>[0][number]

function normalizeMathForKatex(expression: string, displayMode: boolean): string {
  // MathJax accepts unbraced operator/root subscripts like f_\min or \int_0^\sqrt{3},
  // while KaTeX requires braces around multi-token functions in sub/superscripts.
  let expr = expression.trim()
    .replace(/([_^])\\(min|max|sum|inf|sup|lim)(?![a-zA-Z{])/g, '$1{\\$2}')
    .replace(/([_^])\\sqrt(\[[^\]]*\])?\{([^{}]*)\}/g, '$1{\\sqrt$2{$3}}')
  if (!displayMode && /\\tag\b/.test(expr)) {
    expr = expr.replace(/\\tag\{([^}]*)\}/g, '\\quad ($1)')
  }
  return expr
}

function renderKatex(expression: string, displayMode: boolean): string {
  const rendered = katex.renderToString(normalizeMathForKatex(expression, displayMode), {
    displayMode,
    throwOnError: false,
    strict: 'ignore',
    trust: false,
  })
  return displayMode ? `<div class="math-block">${rendered}</div>\n` : rendered
}

function isEscaped(src: string, index: number): boolean {
  let backslashes = 0
  for (let i = index - 1; i >= 0 && src.charCodeAt(i) === 0x5c; i--) {
    backslashes++
  }
  return backslashes % 2 === 1
}

function mathBlockRule(state: StateBlock, startLine: number, endLine: number, silent: boolean): boolean {
  const start = state.bMarks[startLine] + state.tShift[startLine]
  const max = state.eMarks[startLine]
  if (start + 2 > max || state.src.slice(start, start + 2) !== '$$') return false

  let firstLine = state.src.slice(start + 2, max)
  if (silent) return true

  // Single-line display math: $$ ... $$
  const trimmedFirst = firstLine.trimEnd()
  if (trimmedFirst.length >= 2 && trimmedFirst.endsWith('$$') && !isEscaped(trimmedFirst, trimmedFirst.length - 2)) {
    const content = trimmedFirst.slice(0, -2).trim()
    if (!content) return false
    const token = state.push('math_block', 'math', 0)
    token.block = true
    token.content = content
    token.map = [startLine, startLine + 1]
    state.line = startLine + 1
    return true
  }

  // Multi-line display math:
  // $$
  // \begin{align*} ... \end{align*}
  // $$
  let nextLine = startLine
  let found = false
  let lastLine = ''
  while (++nextLine < endLine) {
    const lineStart = state.bMarks[nextLine] + state.tShift[nextLine]
    const lineMax = state.eMarks[nextLine]
    const lineText = state.src.slice(lineStart, lineMax)
    const trimmed = lineText.trimEnd()
    if (trimmed.endsWith('$$') && !isEscaped(trimmed, trimmed.length - 2)) {
      lastLine = trimmed.slice(0, -2)
      found = true
      break
    }
  }
  if (!found) return false

  const middle = state.getLines(startLine + 1, nextLine, state.tShift[startLine], true)
  const parts = [firstLine.trim(), middle.trim(), lastLine.trim()].filter(Boolean)
  const token = state.push('math_block', 'math', 0)
  token.block = true
  token.content = parts.join('\n')
  token.map = [startLine, nextLine + 1]
  state.line = nextLine + 1
  return true
}

function mathInlineRule(state: StateInline, silent: boolean): boolean {
  const src = state.src
  const pos = state.pos
  const max = state.posMax
  if (src.charCodeAt(pos) !== 0x24 /* $ */) return false

  // Inline $$...$$ inside a paragraph
  if (pos + 1 < max && src.charCodeAt(pos + 1) === 0x24) {
    let end = pos + 2
    while (end < max - 1) {
      if (src.charCodeAt(end) === 0x24 && src.charCodeAt(end + 1) === 0x24 && !isEscaped(src, end)) {
        const content = src.slice(pos + 2, end).trim()
        if (!content) return false
        if (!silent) {
          const token = state.push('math_inline_display', 'math', 0)
          token.content = content
        }
        state.pos = end + 2
        return true
      }
      end++
    }
    return false
  }

  // Standard inline $...$
  const nextChar = pos + 1 < max ? src.charCodeAt(pos + 1) : 0
  if (!nextChar || nextChar === 0x20 || nextChar === 0x09 || nextChar === 0x0a) return false

  let end = pos + 1
  while (end < max) {
    const ch = src.charCodeAt(end)
    if (ch === 0x0a) return false
    if (ch === 0x24 && !isEscaped(src, end)) {
      const prevChar = src.charCodeAt(end - 1)
      const afterChar = end + 1 < max ? src.charCodeAt(end + 1) : 0
      const invalidClose =
        prevChar === 0x20 ||
        prevChar === 0x09 ||
        (afterChar >= 0x30 && afterChar <= 0x39)
      if (!invalidClose) {
        const content = src.slice(pos + 1, end)
        if (content.trim()) {
          if (!silent) {
            const token = state.push('math_inline', 'math', 0)
            token.content = content
          }
          state.pos = end + 1
          return true
        }
      }
    }
    end++
  }
  return false
}

function mathPlugin(md: InstanceType<typeof MarkdownIt>): void {
  md.block.ruler.before('fence', 'math_block', mathBlockRule, {
    alt: ['paragraph', 'reference', 'blockquote', 'list'],
  })
  md.inline.ruler.after('backticks', 'math_inline', mathInlineRule)
  md.renderer.rules.math_block = (tokens: Token[], idx: number) => renderKatex(tokens[idx].content, true)
  md.renderer.rules.math_inline_display = (tokens: Token[], idx: number) => renderKatex(tokens[idx].content, true)
  md.renderer.rules.math_inline = (tokens: Token[], idx: number) => renderKatex(tokens[idx].content, false)
}

const markdown = new MarkdownIt({
  html: false,
  linkify: false,
  highlight(code, language) {
    if (language && hljs.getLanguage(language)) {
      return hljs.highlight(code, { language, ignoreIllegals: true }).value
    }
    return ''
  },
})
markdown.use(mathPlugin)

const validateLink = markdown.validateLink.bind(markdown)
markdown.validateLink = value =>
  validateLink(value) && /^(https?:\/\/|#|\/api\/v1\/document-assets\/(?!.*\.\.))/i.test(value)
const renderLink = markdown.renderer.rules.link_open ?? ((tokens, index, options, _env, renderer) => renderer.renderToken(tokens, index, options))
markdown.renderer.rules.link_open = (tokens, index, options, env, renderer) => {
  tokens[index].attrSet('target', '_blank')
  tokens[index].attrSet('rel', 'noopener noreferrer')
  return renderLink(tokens, index, options, env, renderer)
}
const renderImage = markdown.renderer.rules.image!
markdown.renderer.rules.image = (tokens, index, options, env, renderer) => {
  tokens[index].attrSet('loading', 'lazy')
  tokens[index].attrSet('referrerpolicy', 'no-referrer')
  return renderImage(tokens, index, options, env, renderer)
}

/** Raw HTML is disabled; validated HTTP(S)/MinIO asset images and KaTeX math are rendered. */
export function renderKnowledgeMarkdown(value: string): string {
  return markdown.render(value)
}

/** Inline Markdown + KaTeX rendering for summaries, headings, table cells and claims. */
export function renderKnowledgeInline(value: string): string {
  return markdown.renderInline(value)
}

/**
 * Wrap a stored code example in a tilde fence. Tildes keep code that itself
 * contains ``` fences intact, and the info string restores highlighting.
 */
export function codeFence(code: string, language = ''): string {
  const body = code.replace(/\s+$/, '')
  const info = language.trim().replace(/[\s~`]+/g, '')
  return `~~~${info}\n${body}\n~~~`
}
