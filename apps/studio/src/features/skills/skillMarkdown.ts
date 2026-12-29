import MarkdownIt from 'markdown-it'

// 草稿预览与发布后的阅读器共用规则。禁用原始 HTML 和远程图片，资料只在当前内容中查找。
export const markdown = new MarkdownIt({ html: false }).disable('image')
markdown.validateLink = href => /^https?:\/\//i.test(href) || href.startsWith('references/')

export function followSkillLink(event: MouseEvent, files: string[], select: (file: string) => void) {
  const href = (event.target as Element).closest('a')?.getAttribute('href')
  if (!href) return
  event.preventDefault()
  if (/^https?:\/\//i.test(href)) window.open(href, '_blank', 'noopener,noreferrer')
  else select(files.find(key => markdown.normalizeLink(key) === href.split('#')[0]) ?? '')
}
