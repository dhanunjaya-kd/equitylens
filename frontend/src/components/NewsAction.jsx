import { useId, useRef } from 'react'

// The native link covers its story. Stock buttons and the dismiss control sit above it.
export default function NewsAction({ item }) {
  const dialog = useRef(null)
  const titleId = useId()
  const label = item.related ? 'Related coverage' : item.kind === 'filing' ? 'Open filing'
    : item.kind === 'official' ? 'Open release' : 'Read article'

  if (item.article_id) {
    return (
      <a className="nw-action" href={'/api/news/open/' + encodeURIComponent(item.article_id)}
        target="_blank" rel="noopener noreferrer" aria-label={label + ' in a new tab — ' + item.title}>
        {label} <span aria-hidden="true">↗</span>
      </a>
    )
  }

  return (
    <>
      <button type="button" className="nw-action" aria-haspopup="dialog"
        aria-label={'View details — ' + item.title} onClick={() => dialog.current.showModal()}>
        View details <span aria-hidden="true">›</span>
      </button>
      <dialog ref={dialog} className="nw-details" aria-labelledby={titleId}>
        <div className="row between">
          <time className="small muted" dateTime={item.time}>{new Date(item.time).toLocaleString('en-IN')}</time>
          <button type="button" className="btn small" onClick={() => dialog.current.close()}>Close</button>
        </div>
        <h3 id={titleId}>{item.title}</h3>
        {item.summary && item.summary !== item.title && <p>{item.summary}</p>}
        <div className="small muted">{item.breaking === 'index' ? 'Index alert' : 'No external link is available for this item.'}</div>
      </dialog>
    </>
  )
}
