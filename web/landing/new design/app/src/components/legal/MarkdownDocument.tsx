import { Fragment, type ReactNode } from 'react'

function Inline({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g).filter(Boolean)

  return parts.map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={index} className="font-semibold text-[var(--ink)]">
          {part.slice(2, -2)}
        </strong>
      )
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code key={index} className="bg-[var(--paper-2)] px-1 py-0.5 font-mono text-[0.9em] text-[var(--ink)]">
          {part.slice(1, -1)}
        </code>
      )
    }
    if (part.startsWith('*') && part.endsWith('*')) {
      return <em key={index}>{part.slice(1, -1)}</em>
    }
    return <Fragment key={index}>{part}</Fragment>
  })
}

function isTableDivider(line: string) {
  return /^\|?(?:\s*:?-+:?\s*\|)+$/.test(line.trim())
}

function tableCells(line: string) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim())
}

function isBlockStart(line: string) {
  return /^(?:#{1,3}\s|>\s?|---$|\||-\s+|\d+\.\s+)/.test(line.trim())
}

export function MarkdownDocument({ source }: { source: string }) {
  const lines = source.replaceAll('\r\n', '\n').split('\n')
  const blocks: ReactNode[] = []
  let index = 0

  while (index < lines.length) {
    const line = lines[index].trim()
    if (!line) {
      index += 1
      continue
    }

    if (line === '---') {
      blocks.push(<hr key={index} className="border-[var(--rule)]" />)
      index += 1
      continue
    }

    const heading = line.match(/^(#{1,3})\s+(.+)$/)
    if (heading) {
      const level = heading[1].length
      const text = heading[2]
      if (level === 1) {
        blocks.push(
          <h1 key={index} className="font-display text-[clamp(1.8rem,4vw,3rem)] font-extrabold uppercase leading-[1.05] tracking-[-0.015em] text-[var(--ink)]">
            <Inline text={text} />
          </h1>,
        )
      } else if (level === 2) {
        blocks.push(
          <h2 key={index} className="!mt-[var(--space-xl)] font-display text-[clamp(1.25rem,2vw,1.65rem)] font-extrabold uppercase leading-[1.15] text-[var(--ink)]">
            <Inline text={text} />
          </h2>,
        )
      } else {
        blocks.push(
          <h3 key={index} className="!mt-[var(--space-lg)] font-display text-[1.1rem] font-bold leading-[1.25] text-[var(--ink)]">
            <Inline text={text} />
          </h3>,
        )
      }
      index += 1
      continue
    }

    if (line.startsWith('>')) {
      const quote: string[] = []
      while (index < lines.length && lines[index].trim().startsWith('>')) {
        quote.push(lines[index].trim().replace(/^>\s?/, ''))
        index += 1
      }
      blocks.push(
        <blockquote key={index} className="border-l-4 border-[var(--accent-dark)] bg-[var(--paper-2)] px-4 py-3 text-[14px] font-medium leading-[1.7] text-[var(--ink)]">
          <Inline text={quote.join(' ')} />
        </blockquote>,
      )
      continue
    }

    if (line.startsWith('|')) {
      const tableLines: string[] = []
      while (index < lines.length && lines[index].trim().startsWith('|')) {
        tableLines.push(lines[index].trim())
        index += 1
      }
      const headers = tableCells(tableLines[0])
      const rows = tableLines.slice(isTableDivider(tableLines[1] ?? '') ? 1 : 0).slice(1)
      blocks.push(
        <div key={index} className="max-w-full overflow-x-auto border border-[var(--rule)]">
          <table className="w-full min-w-[640px] border-collapse text-left text-[13px] leading-[1.6]">
            <thead className="bg-[var(--paper-2)] text-[var(--ink)]">
              <tr>
                {headers.map((header, cellIndex) => (
                  <th key={cellIndex} className="border-b border-[var(--rule)] px-3 py-2 align-top font-semibold">
                    <Inline text={header} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="border-b border-[var(--rule)] last:border-0">
                  {tableCells(row).map((cell, cellIndex) => (
                    <td key={cellIndex} className="px-3 py-2 align-top">
                      <Inline text={cell} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
      continue
    }

    if (/^-\s+/.test(line) || /^\d+\.\s+/.test(line)) {
      const ordered = /^\d+\.\s+/.test(line)
      const items: string[] = []
      const itemPattern = ordered ? /^\d+\.\s+/ : /^-\s+/
      while (index < lines.length && itemPattern.test(lines[index].trim())) {
        items.push(lines[index].trim().replace(itemPattern, ''))
        index += 1
      }
      const List = ordered ? 'ol' : 'ul'
      blocks.push(
        <List key={index} className={`space-y-2 pl-6 ${ordered ? 'list-decimal' : 'list-disc'}`}>
          {items.map((item, itemIndex) => (
            <li key={itemIndex} className="pl-1 leading-[1.75]">
              <Inline text={item} />
            </li>
          ))}
        </List>,
      )
      continue
    }

    const paragraph = [line]
    index += 1
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines[index])) {
      paragraph.push(lines[index].trim())
      index += 1
    }
    blocks.push(
      <p key={index} className="max-w-[78ch] leading-[1.8]">
        <Inline text={paragraph.join(' ')} />
      </p>,
    )
  }

  return <div className="space-y-[var(--space-md)] text-[14.5px] text-[var(--muted)]">{blocks}</div>
}
