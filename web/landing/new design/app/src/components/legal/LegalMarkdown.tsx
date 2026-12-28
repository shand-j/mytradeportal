import { Fragment, type ReactNode } from 'react'

function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/g).filter(Boolean).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={index} className="font-semibold text-[var(--ink)]">{part.slice(2, -2)}</strong>
    }
    const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
    if (link) {
      return <a key={index} href={link[2]} className="text-[var(--ink)] underline decoration-[var(--accent)] underline-offset-2">{link[1]}</a>
    }
    return <Fragment key={index}>{part}</Fragment>
  })
}

function cells(line: string): string[] {
  return line.trim().split('|').slice(1, -1).map((cell) => cell.trim())
}

export default function LegalMarkdown({ content }: { content: string }) {
  const lines = content.split('\n')
  const blocks: ReactNode[] = []
  let index = 0

  while (index < lines.length) {
    const line = lines[index].trim()
    if (!line || line === '---') {
      index += 1
      continue
    }

    if (line.startsWith('|')) {
      const tableLines: string[] = []
      while (index < lines.length && lines[index].trim().startsWith('|')) {
        tableLines.push(lines[index].trim())
        index += 1
      }
      const headers = cells(tableLines[0])
      const rows = tableLines.slice(2).map(cells)
      blocks.push(
        <div key={blocks.length} className="my-5 max-w-full overflow-x-auto border border-[var(--rule)]">
          <table className="w-full min-w-[680px] border-collapse text-left text-[12.5px] leading-relaxed">
            <thead className="bg-[var(--paper-2)]">
              <tr>{headers.map((header, i) => <th key={i} scope="col" className="border-b border-[var(--rule)] px-3 py-3 font-display font-bold text-[var(--ink)]">{inline(header)}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="align-top">
                  {row.map((cell, cellIndex) => <td key={cellIndex} className="border-b border-[var(--rule)] px-3 py-3">{inline(cell)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
      continue
    }

    if (line.startsWith('### ') || line.startsWith('## ')) {
      const heading = line.replace(/^#{2,3}\s+/, '')
      blocks.push(
        <h2 key={blocks.length} className="mt-9 font-display text-[22px] font-extrabold leading-tight text-[var(--ink)] first:mt-0">
          {inline(heading)}
        </h2>,
      )
      index += 1
      continue
    }

    if (line.startsWith('- ')) {
      const items: string[] = []
      while (index < lines.length && lines[index].trim().startsWith('- ')) {
        items.push(lines[index].trim().slice(2))
        index += 1
      }
      blocks.push(
        <ul key={blocks.length} className="my-4 list-disc space-y-2 pl-5">
          {items.map((item, itemIndex) => <li key={itemIndex}>{inline(item)}</li>)}
        </ul>,
      )
      continue
    }

    const quote = line.startsWith('> ')
    const paragraph: string[] = []
    while (index < lines.length) {
      const next = lines[index].trim()
      if (!next || next === '---' || next.startsWith('#') || next.startsWith('|') || next.startsWith('- ')) break
      paragraph.push(next.replace(/^>\s+/, ''))
      index += 1
    }
    blocks.push(
      quote
        ? <blockquote key={blocks.length} className="my-5 border-l-2 border-[var(--accent)] bg-[var(--paper-2)] px-4 py-3">{inline(paragraph.join(' '))}</blockquote>
        : <p key={blocks.length} className="my-4">{inline(paragraph.join(' '))}</p>,
    )
  }

  return <div className="text-[14.5px] leading-[1.8] text-[var(--muted)]">{blocks}</div>
}
