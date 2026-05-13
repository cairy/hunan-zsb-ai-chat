/**
 * Markdown 解析工具
 * 将 Markdown 文本转换为微信小程序 rich-text 组件支持的节点数组格式
 */

/**
 * LLM 常把多行表格压成一行（表头与 |---|、数据行之间只有 ` | `），插入换行便于按行解析
 * @param {string} text
 * @returns {string}
 */
function normalizeMarkdownTableLines(text) {
  if (!text || !text.includes('|')) return text
  return text
    .split('\n')
    .map(line => {
      const pipeN = (line.match(/\|/g) || []).length
      if (pipeN < 6 || !/-{2,}/.test(line)) return line
      return line
        .replace(/\|\s+\|(?=[-|])/g, '|\n|')
        .replace(/\|\s+\|(?=\s*[\u4e00-\u9fff])/g, '|\n|')
        .replace(/\|\s+\|(?=\s*\d)/g, '|\n|')
    })
    .join('\n')
}

const TABLE_WRAP_STYLE =
  'width:100%;max-width:100%;border-collapse:collapse;margin:14rpx 0;font-size:26rpx;border:1rpx solid #e6ebf2;border-radius:10rpx;overflow:hidden;display:table;table-layout:fixed;box-sizing:border-box;'
const TH_STYLE =
  'border:1rpx solid #e6ebf2;padding:14rpx 12rpx;background:#eef4fc;font-weight:600;color:#1a1a1a;word-break:break-all;vertical-align:top;'
const TD_STYLE =
  'border:1rpx solid #e6ebf2;padding:12rpx;word-break:break-word;vertical-align:top;line-height:1.55;color:#333;'

/**
 * 将管道符行拆成单元格（支持首列可有前导 |）
 * @param {string} line
 * @returns {string[]|null}
 */
function splitTableRow(line) {
  let s = line.trim()
  if (!s.startsWith('|')) return null
  s = s.replace(/\|$/, '')
  if (!s.startsWith('|')) s = '|' + s
  let raw = s.split('|').slice(1).map(c => c.trim())
  while (raw.length && raw[raw.length - 1] === '') raw.pop()
  while (raw.length && raw[0] === '') raw.shift()
  return raw.length ? raw : null
}

/** 是否为 GFM 表分隔行 */
function isTableSeparatorRow(line) {
  const cells = splitTableRow(line)
  if (!cells || cells.length < 2) return false
  return cells.every(c => /^:?-{2,}:?$/.test(c.replace(/\s+/g, '')))
}

/**
 * 解析 GFM 表格为 rich-text 节点（依赖 table/tbody/tr/td 在微信 rich-text 中的支持）
 * @param {string[]} lines
 * @param {number} startIndex
 * @returns {{ node: object, nextIndex: number } | null}
 */
function parseTableBlock(lines, startIndex) {
  const headerLine = lines[startIndex]
  const headerCells = splitTableRow(headerLine)
  if (!headerCells || headerCells.length < 2) return null

  const sepLine = lines[startIndex + 1]
  if (sepLine === undefined || !isTableSeparatorRow(sepLine)) return null

  const alignRow = splitTableRow(sepLine).map(c => {
    const t = c.replace(/\s+/g, '')
    const left = t.startsWith(':')
    const right = t.endsWith(':')
    if (left && right) return 'center'
    if (right) return 'right'
    return 'left'
  })

  const bodyRows = []
  let i = startIndex + 2
  while (i < lines.length) {
    const tl = lines[i].trim()
    if (!tl) break
    if (!tl.startsWith('|')) break
    if (isTableSeparatorRow(tl)) {
      i++
      continue
    }
    const cells = splitTableRow(lines[i])
    if (!cells) break
    bodyRows.push(cells)
    i++
  }

  const colWidths = Math.max(headerCells.length, ...bodyRows.map(r => r.length))

  function alignStyle(a) {
    return a === 'right' ? 'text-align:right;' : a === 'center' ? 'text-align:center;' : 'text-align:left;'
  }

  const theadTr = {
    type: 'node',
    name: 'tr',
    attrs: { style: 'background:#f0f6ff;' },
    children: headerCells.map((cell, idx) => ({
      type: 'node',
      name: 'th',
      attrs: {
        style: TH_STYLE + alignStyle(alignRow[idx] || 'left')
      },
      children: parseInline(cell.replace(/<br\s*\/?>/gi, ' '))
    }))
  }

  const tbodyChildren = bodyRows.map(row => ({
    type: 'node',
    name: 'tr',
    attrs: { style: '' },
    children: Array.from({ length: colWidths }, (_, idx) => {
      const rawCell = row[idx] != null ? row[idx] : ''
      const safe = rawCell.replace(/<br\s*\/?>/gi, ' ')
      const a = alignRow[idx] || 'left'
      return {
        type: 'node',
        name: 'td',
        attrs: { style: TD_STYLE + alignStyle(a) },
        children: parseInline(safe)
      }
    })
  }))

  return {
    node: {
      type: 'node',
      name: 'div',
      attrs: {
        style: 'overflow-x:auto;width:100%;-webkit-overflow-scrolling:touch;margin:12rpx 0;'
      },
      children: [
        {
          type: 'node',
          name: 'table',
          attrs: { style: TABLE_WRAP_STYLE },
          children: [
            {
              type: 'node',
              name: 'thead',
              attrs: { style: 'display:table-header-group;' },
              children: [theadTr]
            },
            {
              type: 'node',
              name: 'tbody',
              attrs: { style: 'display:table-row-group;' },
              children: tbodyChildren
            }
          ]
        }
      ]
    },
    nextIndex: i
  }
}

/**
 * 解析 Markdown 为 rich-text 节点数组
 * @param {string} markdown - Markdown 文本
 * @returns {Array} 节点数组
 */
function parseMarkdown(markdown) {
  if (!markdown || typeof markdown !== 'string') {
    return []
  }

  markdown = normalizeMarkdownTableLines(markdown)

  const lines = markdown.split('\n')
  const nodes = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    const trimmedLine = line.trim()

    // 空行跳过
    if (!trimmedLine) {
      i++
      continue
    }

    // GFM 水平分割线（必须优于段落解析：单行 "---" 以 '-' 开头，否则会落入 parseParagraph 且 i 不进位导致死循环）
    if (/^(?:-\s*){3,}$/.test(trimmedLine) || /^(\*\s*){3,}$/.test(trimmedLine)) {
      nodes.push({
        type: 'node',
        name: 'div',
        attrs: {
          style: 'height:0;border-top:1rpx solid #e6ebf2;margin:18rpx 0;'
        },
        children: []
      })
      i++
      continue
    }

    // 代码块
    if (trimmedLine.startsWith('```')) {
      const codeBlock = parseCodeBlock(lines, i)
      nodes.push(codeBlock.node)
      i = codeBlock.nextIndex
      continue
    }

    // 标题
    if (trimmedLine.startsWith('#')) {
      nodes.push(parseHeading(trimmedLine))
      i++
      continue
    }

    // 引用
    if (trimmedLine.startsWith('>')) {
      const quoteBlock = parseQuote(lines, i)
      nodes.push(quoteBlock.node)
      i = quoteBlock.nextIndex
      continue
    }

    // 无序列表
    if (trimmedLine.match(/^[-*]\s/)) {
      const listBlock = parseUnorderedList(lines, i)
      nodes.push(listBlock.node)
      i = listBlock.nextIndex
      continue
    }

    // 有序列表
    if (trimmedLine.match(/^\d+\.\s/)) {
      const listBlock = parseOrderedList(lines, i)
      nodes.push(listBlock.node)
      i = listBlock.nextIndex
      continue
    }

    // GFM 表格（支持多行；单行挤压表格需先经 normalizeMarkdownTableLines）
    if (trimmedLine.startsWith('|')) {
      const tableBlock = parseTableBlock(lines, i)
      if (tableBlock) {
        nodes.push(tableBlock.node)
        i = tableBlock.nextIndex
        continue
      }
    }

    // 普通段落
    const paraBlock = parseParagraph(lines, i)
    nodes.push(paraBlock.node)
    i = paraBlock.nextIndex
  }

  return nodes
}

/**
 * 解析代码块
 */
function parseCodeBlock(lines, startIndex) {
  const fence = lines[startIndex].trim().match(/^```(\w*)/)
  const lang = fence ? fence[1] : ''
  let code = []
  let i = startIndex + 1

  while (i < lines.length && !lines[i].trim().startsWith('```')) {
    code.push(lines[i])
    i++
  }

  return {
    node: {
      type: 'node',
      name: 'pre',
      attrs: {
        style: 'background:#f8fafc;border:1rpx solid #e6ebf2;padding:18rpx 16rpx;border-radius:10rpx;margin:14rpx 0;overflow-x:auto;box-sizing:border-box;'
      },
      children: [{
        type: 'node',
        name: 'code',
        attrs: {
          style: 'display:block;font-family:monospace;font-size:25rpx;line-height:1.6;color:#1f2937;white-space:pre;word-break:normal;'
        },
        children: [{
          type: 'text',
          text: code.join('\n')
        }]
      }]
    },
    nextIndex: i + 1
  }
}

/**
 * 解析标题
 */
function parseHeading(line) {
  const match = line.match(/^(#{1,6})\s+(.+)$/)
  if (!match) return parseParagraphLine(line)

  const level = match[1].length
  const text = match[2].trim()

  const sizes = ['36rpx', '34rpx', '32rpx', '30rpx', '28rpx', '26rpx']
  const margins = ['20rpx', '16rpx', '16rpx', '12rpx', '12rpx', '8rpx']

  return {
    type: 'node',
    name: 'h' + level,
    attrs: {
      style: `font-size:${sizes[level - 1]};font-weight:600;color:#1a1a1a;margin:${margins[level - 1]} 0;line-height:1.4;`
    },
    children: parseInline(text)
  }
}

/**
 * 解析引用块
 */
function parseQuote(lines, startIndex) {
  const contents = []
  let i = startIndex

  while (i < lines.length && lines[i].trim().startsWith('>')) {
    contents.push(lines[i].trim().substring(1).trim())
    i++
  }

  const text = contents.join('\n')

  return {
    node: {
      type: 'node',
      name: 'blockquote',
      attrs: {
        style: 'border-left:6rpx solid #4a90d9;padding-left:16rpx;margin:12rpx 0;color:#666;font-style:italic;background:#f9fbfc;padding:12rpx 16rpx;border-radius:0 8rpx 8rpx 0;'
      },
      children: parseInline(text)
    },
    nextIndex: i
  }
}

/**
 * 解析无序列表
 */
function parseUnorderedList(lines, startIndex) {
  const items = []
  let i = startIndex

  while (i < lines.length) {
    const line = lines[i].trim()
    if (!line.match(/^[-*]\s/)) break

    const text = line.substring(2).trim()
    items.push({
      type: 'node',
      name: 'li',
      attrs: {
        style: 'display:block;margin:8rpx 0;line-height:1.6;'
      },
      children: [{ type: 'text', text: '• ' }, ...parseInline(text)]
    })
    i++
  }

  return {
    node: {
      type: 'node',
      name: 'ul',
      attrs: {
        style: 'display:block;margin:10rpx 0;padding-left:0;'
      },
      children: items
    },
    nextIndex: i
  }
}

/**
 * 解析有序列表
 */
function parseOrderedList(lines, startIndex) {
  const items = []
  let i = startIndex

  while (i < lines.length) {
    const line = lines[i].trim()
    const match = line.match(/^(\d+)\.\s(.+)$/)
    if (!match) break

    const num = match[1]
    const text = match[2]

    items.push({
      type: 'node',
      name: 'li',
      attrs: {
        style: 'display:block;margin:8rpx 0;line-height:1.6;'
      },
      children: [{ type: 'text', text: num + '. ' }, ...parseInline(text)]
    })
    i++
  }

  return {
    node: {
      type: 'node',
      name: 'ol',
      attrs: {
        style: 'display:block;margin:10rpx 0;padding-left:0;'
      },
      children: items
    },
    nextIndex: i
  }
}

/**
 * 解析段落（连续多行合并）
 */
function parseParagraph(lines, startIndex) {
  const texts = []
  let i = startIndex

  while (i < lines.length) {
    const line = lines[i].trim()
    // 与主循环列表规则一致：「-」「*」后须有空格，避免「---」「**加粗**」误判为列表边界导致 i 不递增而死循环
    if (!line || line.startsWith('#') || line.startsWith('>') ||
        line.match(/^-\s/) || line.match(/^\*\s/) ||
        line.startsWith('|') ||
        line.match(/^\d+\.\s/) || line.startsWith('```')) {
      break
    }
    texts.push(line)
    i++
  }

  return {
    node: {
      type: 'node',
      name: 'p',
      attrs: {
        style: 'margin:8rpx 0;line-height:1.6;'
      },
      children: parseInline(texts.join(' '))
    },
    nextIndex: i
  }
}

/**
 * 解析单行文本（行内元素）
 */
function parseParagraphLine(line) {
  return {
    type: 'node',
    name: 'p',
    attrs: {
      style: 'margin:8rpx 0;line-height:1.6;'
    },
    children: parseInline(line)
  }
}

/**
 * 解析行内元素（加粗、斜体、代码、链接等）
 */
function parseInline(text) {
  const nodes = []
  let remaining = text

  while (remaining.length > 0) {
    let matched = false

    // 加粗 **text**
    const boldMatch = remaining.match(/^(.*?)\*\*(.+?)\*\*(.*)$/)
    if (boldMatch) {
      if (boldMatch[1]) {
        nodes.push(...parseInlineCode(boldMatch[1]))
      }
      nodes.push({
        type: 'node',
        name: 'strong',
        attrs: { style: 'font-weight:600;color:#1a1a1a;' },
        children: parseInlineCode(boldMatch[2])
      })
      remaining = boldMatch[3]
      matched = true
      continue
    }

    // 斜体 *text*（不包括**）
    const italicMatch = remaining.match(/^(.*?)\*([^*]+?)\*(.*)$/)
    if (italicMatch) {
      if (italicMatch[1]) {
        nodes.push(...parseInlineCode(italicMatch[1]))
      }
      nodes.push({
        type: 'node',
        name: 'em',
        attrs: { style: 'font-style:italic;color:#555;' },
        children: parseInlineCode(italicMatch[2])
      })
      remaining = italicMatch[3]
      matched = true
      continue
    }

    // 没有匹配到，按行内代码解析剩余部分
    if (!matched) {
      nodes.push(...parseInlineCode(remaining))
      break
    }
  }

  return nodes.length > 0 ? nodes : [{ type: 'text', text: text }]
}

/**
 * 行内 Markdown 链接 [label](href) → rich-text 的 a 节点（由 parseInlineCode 在反引号段外调用）
 *
 * href 经 ``sanitizeLinkHref`` 白名单过滤：仅放行 http(s) / mailto / tel，其它（含
 * ``javascript:``、``data:``、协议相对 URL）一律降级为纯文本展示，避免 LLM 输出里夹带的
 * 可疑链接被 rich-text 渲染为可点击节点。
 * @param {string} text
 * @returns {Array}
 */
function parseInlineLinks(text) {
  if (!text) return []
  const nodes = []
  let remaining = text

  while (remaining.length > 0) {
    const m = remaining.match(/^(.*?)\[([^\]]*)\]\(([^)]+)\)(.*)$/)
    if (!m) {
      nodes.push({ type: 'text', text: remaining })
      break
    }
    if (m[1]) {
      nodes.push(...parseInline(m[1]))
    }
    const rawHref = (m[3] || '').trim()
    const label = (m[2] || '').trim()
    const safeHref = sanitizeLinkHref(rawHref)
    const linkChildren = label
      ? parseInline(m[2])
      : [{ type: 'text', text: rawHref || '链接' }]

    if (!safeHref) {
      // 不安全或非白名单协议：降级为纯文本（保留 label，避免静默吞掉）
      const fallback = label ? parseInline(m[2]) : [{ type: 'text', text: rawHref }]
      nodes.push(...fallback)
    } else {
      nodes.push({
        type: 'node',
        name: 'a',
        attrs: {
          href: safeHref,
          style: 'color:#2b6cb0;text-decoration:underline;'
        },
        children: linkChildren.length ? linkChildren : [{ type: 'text', text: safeHref }]
      })
    }
    remaining = m[4]
  }

  return nodes.length > 0 ? nodes : [{ type: 'text', text: text }]
}

/**
 * 链接 href 白名单：仅允许 http(s) / mailto / tel，其它返回空串。
 * @param {string} href
 * @returns {string} 安全的 href，或 '' 表示应降级为纯文本
 */
function sanitizeLinkHref(href) {
  if (typeof href !== 'string') return ''
  const s = href.trim()
  if (!s) return ''
  // 协议相对 URL（//evil.com/x）若被点击会跟随当前页面协议；小程序场景一律拒绝。
  if (s.startsWith('//')) return ''
  // 不含 ``:`` 视为相对路径或锚点，一律拒绝；rich-text 内的相对路径无意义，避免歧义。
  const colon = s.indexOf(':')
  if (colon < 0) return ''
  const scheme = s.slice(0, colon).toLowerCase()
  if (scheme === 'http' || scheme === 'https' || scheme === 'mailto' || scheme === 'tel') {
    return s
  }
  return ''
}

/**
 * 解析行内代码 `code`
 */
function parseInlineCode(text) {
  const nodes = []
  let remaining = text

  while (remaining.length > 0) {
    const codeMatch = remaining.match(/^(.*?)`([^`]+)`(.*)$/)
    if (codeMatch) {
      if (codeMatch[1]) {
        nodes.push(...parseInlineLinks(codeMatch[1]))
      }
      nodes.push({
        type: 'node',
        name: 'code',
        attrs: {
          style: 'background:#f0f0f0;padding:2rpx 6rpx;border-radius:4rpx;font-family:monospace;font-size:26rpx;color:#d63384;'
        },
        children: [{ type: 'text', text: codeMatch[2] }]
      })
      remaining = codeMatch[3]
    } else {
      nodes.push(...parseInlineLinks(remaining))
      break
    }
  }

  return nodes.length > 0 ? nodes : [{ type: 'text', text: text }]
}

/**
 * 检查文本是否包含 Markdown 语法
 * @param {string} text - 要检查的文本
 * @returns {boolean} 是否包含 Markdown
 */
function hasMarkdown(text) {
  if (!text || typeof text !== 'string') {
    return false
  }

  const patterns = [
    /^#{1,6}\s+/m,      // 标题
    /\*\*.+?\*\*/,       // 加粗
    /\*[^*]+?\*/,        // 斜体
    /`.+?`/,             // 行内代码
    /^```[\s\S]*?```/m,  // 代码块
    /^>\s+/m,            // 引用
    /^\s*[-*]\s+/m,      // 无序列表
    /^\s*\d+\.\s+/m,     // 有序列表
    /^\s*\|.+\|\s*\n\s*\|[\s\-:|]+/m, // GFM 表格（表头+分隔行）
    /\|[-:\s]{2,}\|/,   // 表格分隔行片段
    /\[[^\]]*\]\([^)]+\)/, // 行内链接
  ]

  return patterns.some(pattern => pattern.test(text))
}

module.exports = {
  parseMarkdown,
  hasMarkdown,
  sanitizeLinkHref
}
