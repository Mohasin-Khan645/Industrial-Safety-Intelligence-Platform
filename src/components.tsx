import { useEffect, useMemo, useRef, useState, type ButtonHTMLAttributes, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Search, X } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { severityConfig, type Severity, type TableItem } from './data'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'quiet' | 'danger'; icon?: LucideIcon; size?: 'sm' | 'md' }

export function Button({ variant = 'secondary', icon: Icon, size = 'md', className = '', children, ...props }: ButtonProps) {
  return <button className={`button button-${variant} button-${size} ${className}`} {...props}>{Icon && <Icon size={15} strokeWidth={1.8} />}{children}</button>
}

export function IconButton({ icon: Icon, label, className = '', ...props }: ButtonProps & { icon: LucideIcon; label: string }) {
  return <button className={`icon-button ${className}`} aria-label={label} title={label} {...props}><Icon size={17} strokeWidth={1.8} /></button>
}

export function Badge({ children, tone = 'neutral', dot = false }: { children: ReactNode; tone?: 'neutral' | 'critical' | 'high' | 'medium' | 'low' | 'success' | 'info' | 'warning'; dot?: boolean }) {
  const severity = (Object.keys(severityConfig) as Severity[]).find(item => item.toLowerCase() === tone)
  return <span className={`badge badge-${tone}`} style={severity ? { '--badge-severity-color': severityConfig[severity].color } as React.CSSProperties : undefined}>{dot && <i />}{children}</span>
}

export interface NormalizedDetectionOverlayData {
  x: number
  y: number
  width: number
  height: number
  label: string
  confidence: number
  trackingId: string
  severity: Severity
}

export function DetectionOverlay({ detection }: { detection: NormalizedDetectionOverlayData }) {
  const x = Math.min(100, Math.max(0, detection.x))
  const y = Math.min(100, Math.max(0, detection.y))
  const width = Math.min(100 - x, Math.max(0, detection.width))
  const height = Math.min(100 - y, Math.max(0, detection.height))
  return <div className="detection-overlay" aria-label="Illustrative detection overlay">
    <span className="overlay-demo-label">Illustrative overlay</span>
    <div className={`detection-box detection-${detection.severity.toLowerCase()}`} style={{ left: `${x}%`, top: `${y}%`, width: `${width}%`, height: `${height}%`, '--overlay-severity-color': severityConfig[detection.severity].color } as React.CSSProperties}>
      <span className="detection-label">{detection.label} · {Math.round(detection.confidence * 100)}%</span>
      <span className="detection-tracking">{detection.trackingId}</span>
    </div>
  </div>
}

export function PageHeading({ eyebrow, title, description, actions, children }: { eyebrow: string; title: string; description: string; actions?: ReactNode; children?: ReactNode }) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p>{children}</div>{actions && <div className="page-heading-actions">{actions}</div>}</div>
}

export function Panel({ title, subtitle, action, children, className = '' }: { title?: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}>{(title || action) && <header className="panel-header"><div>{title && <h2>{title}</h2>}{subtitle && <p>{subtitle}</p>}</div>{action}</header>}{children}</section>
}

export function Metric({ label, value, foot, icon: Icon, tone = 'normal', onClick, title }: { label: string; value: string; foot: string; icon: LucideIcon; tone?: 'normal' | 'amber' | 'red' | 'green'; onClick?: () => void; title?: string }) {
  const content = <><div className="metric-top"><span>{label}</span><span className="metric-icon"><Icon size={16} /></span></div><strong>{value}</strong><small>{foot}</small></>
  return onClick ? <button type="button" className={`metric metric-${tone} metric-clickable`} onClick={onClick} title={title ?? `Open ${label.toLowerCase()}`} aria-label={`${label}: ${value}. ${foot}. Open details.`}>{content}</button> : <div className={`metric metric-${tone}`} title={title}>{content}</div>
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty-state"><div className="empty-mark">—</div><h3>{title}</h3><p>{description}</p>{action}</div>
}

export function SearchInput({ value, onChange, placeholder = 'Search records…' }: { value: string; onChange: (value: string) => void; placeholder?: string }) {
  return <label className="search-input"><Search size={15} /><input value={value} onChange={e => onChange(e.target.value)} placeholder={placeholder} /><kbd>⌘ K</kbd></label>
}

function badgeTone(value: string): 'neutral' | 'critical' | 'high' | 'medium' | 'low' | 'success' | 'info' | 'warning' {
  const text = value.toLowerCase()
  if (text.includes('critical')) return 'critical'
  if (text.includes('high') || text.includes('offline') || text.includes('false positive')) return 'high'
  if (text.includes('medium') || text.includes('investigating') || text.includes('pending')) return 'medium'
  if (text.includes('low')) return 'low'
  if (text.includes('online') || text.includes('resolved') || text.includes('verified') || text.includes('active') || text.includes('acknowledged')) return 'success'
  if (text.includes('unread') || text.includes('staged') || text.includes('maintenance')) return 'warning'
  if (text.includes('demo') || text.includes('connected')) return 'info'
  return 'neutral'
}

export function DataTable({ rows, columns, onSelect, rowActions, emptyTitle = 'No records match', emptyDescription = 'Adjust the search or filters to see available records.' }: { rows: TableItem[]; columns: string[]; onSelect?: (row: TableItem) => void; rowActions?: (row: TableItem) => ReactNode; emptyTitle?: string; emptyDescription?: string }) {
  const [sort, setSort] = useState<{ key: string; direction: 'asc' | 'desc' } | null>(null)
  const [page, setPage] = useState(1)
  const pageSize = 7
  const sorted = useMemo(() => {
    if (!sort) return rows
    return [...rows].sort((a, b) => String(a[sort.key] ?? '').localeCompare(String(b[sort.key] ?? ''), undefined, { numeric: true }) * (sort.direction === 'asc' ? 1 : -1))
  }, [rows, sort])
  const pages = Math.max(1, Math.ceil(sorted.length / pageSize))
  const pageRows = sorted.slice((page - 1) * pageSize, page * pageSize)
  useEffect(() => { setPage(current => Math.min(current, pages)) }, [pages])
  const setColumnSort = (key: string) => {
    setPage(1)
    setSort(current => current?.key === key ? { key, direction: current.direction === 'asc' ? 'desc' : 'asc' } : { key, direction: 'asc' })
  }
  return <>
    {rows.length === 0 ? <EmptyState title={emptyTitle} description={emptyDescription} /> : <div className="table-wrap"><table><thead><tr>{columns.map(col => <th key={col}><button className="th-button" onClick={() => setColumnSort(col)}>{col}<span>{sort?.key === col ? sort.direction === 'asc' ? <ArrowUp size={12} /> : <ArrowDown size={12} /> : <ArrowUpDown size={12} />}</span></button></th>)}{rowActions && <th className="actions-col">Actions</th>}</tr></thead><tbody>{pageRows.map(row => <tr key={row.id} onClick={() => onSelect?.(row)} className={onSelect ? 'clickable-row' : ''}>{columns.map(col => {
        const value = String(row[col] ?? '—')
        const shouldBadge = ['status', 'severity', 'verification', 'role'].includes(col.toLowerCase())
        return <td key={col}>{shouldBadge ? <Badge tone={badgeTone(value)} dot>{value}</Badge> : col.toLowerCase() === 'confidence' && typeof row[col] === 'number' ? <span className="confidence"><b>{Math.round(Number(row[col]) * 100)}%</b><span className="confidence-track"><i style={{ width: `${Math.round(Number(row[col]) * 100)}%` }} /></span></span> : <span className={col.toLowerCase() === 'id' ? 'mono' : ''}>{value}</span>}</td>
      })}{rowActions && <td onClick={event => event.stopPropagation()}>{rowActions(row)}</td>}</tr>)}</tbody></table></div>}
    {rows.length > pageSize && <div className="table-footer"><span>Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, rows.length)} of {rows.length}</span><div><IconButton icon={ChevronLeft} label="Previous page" disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))} /><span className="page-count">{page} / {pages}</span><IconButton icon={ChevronRight} label="Next page" disabled={page >= pages} onClick={() => setPage(p => Math.min(pages, p + 1))} /></div></div>}
  </>
}

export function keepDialogFocus(event: ReactKeyboardEvent<HTMLElement>) {
  if (event.key !== 'Tab') return
  const focusable = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
  const first = focusable[0]
  const last = focusable.at(-1)
  if (!first || !last) { event.preventDefault(); event.currentTarget.focus(); return }
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
}

export function Dialog({ open, title, description, onClose, children, wide = false }: { open: boolean; title: string; description?: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const dialogRef = useRef<HTMLElement>(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  useEffect(() => {
    if (!open) return
    const previous = document.activeElement
    const dialog = dialogRef.current
    dialog?.querySelector<HTMLElement>('button, input, select, textarea, [tabindex]:not([tabindex="-1"])')?.focus()
    const handleEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') closeRef.current() }
    window.addEventListener('keydown', handleEscape)
    return () => { window.removeEventListener('keydown', handleEscape); if (previous instanceof HTMLElement && previous.isConnected) previous.focus() }
  }, [open])
  if (!open) return null
  return <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}><section ref={dialogRef} tabIndex={-1} onKeyDown={keepDialogFocus} className={`dialog ${wide ? 'dialog-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}><header><div><h2>{title}</h2>{description && <p>{description}</p>}</div><IconButton icon={X} label="Close dialog" onClick={onClose} /></header>{children}</section></div>
}

export function Drawer({ open, title, eyebrow, onClose, children }: { open: boolean; title: string; eyebrow?: string; onClose: () => void; children: ReactNode }) {
  const drawerRef = useRef<HTMLElement>(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  useEffect(() => {
    if (!open) return
    const previous = document.activeElement
    const drawer = drawerRef.current
    drawer?.querySelector<HTMLElement>('button, input, select, textarea, [tabindex]:not([tabindex="-1"])')?.focus()
    const handleEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') closeRef.current() }
    window.addEventListener('keydown', handleEscape)
    return () => { window.removeEventListener('keydown', handleEscape); if (previous instanceof HTMLElement && previous.isConnected) previous.focus() }
  }, [open])
  if (!open) return null
  return <div className="drawer-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}><aside ref={drawerRef} tabIndex={-1} onKeyDown={keepDialogFocus} className="drawer" role="dialog" aria-modal="true" aria-label={title}><header><div>{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div><IconButton icon={X} label="Close details" onClick={onClose} /></header><div className="drawer-content">{children}</div></aside></div>
}

export function TextField({ label, value, onChange, placeholder, type = 'text', required = false }: { label: string; value: string; onChange: (value: string) => void; placeholder?: string; type?: string; required?: boolean }) {
  return <label className="form-field"><span>{label}{required && <b> *</b>}</span><input required={required} type={type} value={value} placeholder={placeholder} onChange={e => onChange(e.target.value)} /></label>
}

export function SelectField({ label, value, options, onChange }: { label: string; value: string; options: string[]; onChange: (value: string) => void }) {
  return <label className="form-field"><span>{label}</span><select value={value} onChange={e => onChange(e.target.value)}>{options.map(option => <option key={option}>{option}</option>)}</select></label>
}
