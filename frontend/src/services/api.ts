const DEFAULT_API_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'
const API_URL_KEY = 'jarvis.apiUrl'

let apiBaseUrl = readStoredApiUrl()

function readStoredApiUrl(): string {
  try {
    return normalizeApiUrl(localStorage.getItem(API_URL_KEY) ?? DEFAULT_API_URL)
  } catch {
    return DEFAULT_API_URL
  }
}

export function normalizeApiUrl(value: string): string {
  const parsed = new URL(value.trim())
  const loopbackHosts = new Set(['localhost', '127.0.0.1', '[::1]'])
  if (!['http:', 'https:'].includes(parsed.protocol) || !loopbackHosts.has(parsed.hostname)) {
    throw new Error('Use a localhost or loopback URL for the local JARVIS backend.')
  }
  return parsed.href.replace(/\/+$/, '')
}

export function getApiBaseUrl(): string {
  return apiBaseUrl
}

export function setApiBaseUrl(value: string): string {
  const normalized = normalizeApiUrl(value)
  apiBaseUrl = normalized
  try {
    localStorage.setItem(API_URL_KEY, normalized)
  } catch {
    // Keep the in-memory setting if browser storage is unavailable.
  }
  return normalized
}

export class ApiError extends Error {
  readonly status: number
  readonly payload: unknown

  constructor(
    message: string,
    status: number,
    payload: unknown,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.payload = payload
  }

  get sessionId(): string | null {
    if (!isRecord(this.payload) || !isRecord(this.payload.detail)) return null
    return typeof this.payload.detail.session_id === 'string'
      ? this.payload.detail.session_id
      : null
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function errorMessage(payload: unknown, fallback: string): string {
  if (!isRecord(payload)) return fallback
  const detail = payload.detail
  if (typeof detail === 'string') return detail
  if (isRecord(detail) && typeof detail.message === 'string') return detail.message
  if (typeof payload.message === 'string') return payload.message
  return fallback
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, options)
  } catch {
    throw new ApiError(
      'Cannot reach the JARVIS backend. Check that FastAPI is running.',
      0,
      null,
    )
  }

  const responseText = response.status === 204 ? '' : await response.text()
  let payload: unknown = null
  if (responseText) {
    try {
      payload = JSON.parse(responseText) as unknown
    } catch {
      payload = responseText
    }
  }
  if (!response.ok) {
    throw new ApiError(
      errorMessage(payload, `The backend returned HTTP ${response.status}.`),
      response.status,
      payload,
    )
  }
  if (response.status === 204) return undefined as T
  return payload as T
}

export async function apiBlob(path: string, options: RequestInit = {}): Promise<Blob> {
  let response: Response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, options)
  } catch {
    throw new ApiError(
      'Cannot reach the JARVIS backend. Check that FastAPI is running.',
      0,
      null,
    )
  }
  if (!response.ok) {
    const text = await response.text()
    let payload: unknown = null
    try {
      payload = JSON.parse(text) as unknown
    } catch {
      payload = text
    }
    throw new ApiError(
      errorMessage(payload, `The backend returned HTTP ${response.status}.`),
      response.status,
      payload,
    )
  }
  return response.blob()
}

export function jsonOptions(method: string, value?: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    ...(value === undefined ? {} : { body: JSON.stringify(value) }),
  }
}
