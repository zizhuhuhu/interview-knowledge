import MarkdownIt from 'markdown-it'
import hljs from 'highlight.js/lib/common'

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
const validateLink = markdown.validateLink.bind(markdown)
markdown.validateLink = value => validateLink(value) && /^(https?:\/\/|#)/i.test(value)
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

/** Raw HTML is disabled; only validated HTTP(S) links/images are rendered. */
export function renderKnowledgeMarkdown(value: string): string {
  return markdown.render(value)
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
