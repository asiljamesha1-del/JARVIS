import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'

export function Panel({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  return <section className={`panel ${className}`}>{children}</section>
}

export function PageHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="page-heading">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
        {description && <p className="muted">{description}</p>}
      </div>
      {action}
    </div>
  )
}

export function MetricCard({
  label,
  value,
  detail,
  icon: Icon,
  tone = 'cyan',
}: {
  label: string
  value: string | number
  detail: string
  icon: LucideIcon
  tone?: 'cyan' | 'blue' | 'violet' | 'green'
}) {
  return (
    <div className={`metric-card tone-${tone}`}>
      <div className="metric-top">
        <span>{label}</span>
        <span className="metric-icon"><Icon size={18} /></span>
      </div>
      <strong>{value}</strong>
      <small>{detail}</small>
    </div>
  )
}

export function StatusBadge({
  state,
  label,
}: {
  state: 'online' | 'offline' | 'checking' | 'unknown' | 'warning'
  label: string
}) {
  return (
    <span className={`status-badge status-${state}`}>
      <span className="status-dot" />
      {label}
    </span>
  )
}

export function EmptyState({
  icon: Icon,
  title,
  description,
}: {
  icon: LucideIcon
  title: string
  description: string
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon"><Icon size={22} /></span>
      <strong>{title}</strong>
      <p>{description}</p>
    </div>
  )
}

export function ErrorBanner({
  message,
  onDismiss,
}: {
  message: string
  onDismiss?: () => void
}) {
  return (
    <div className="error-banner" role="alert">
      <span>{message}</span>
      {onDismiss && <button className="icon-button" aria-label="Dismiss error" onClick={onDismiss}>×</button>}
    </div>
  )
}

export function LoadingLine({ label = 'Loading data…' }: { label?: string }) {
  return <div className="loading-line"><span className="spinner" />{label}</div>
}

export function Button({
  children,
  variant = 'secondary',
  className = '',
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
}) {
  return (
    <button className={`button button-${variant} ${className}`} {...props}>
      {children}
    </button>
  )
}
