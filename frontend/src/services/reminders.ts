import type { Reminder, ReminderCreate, ReminderEvent, ReminderStatus } from '../types/api'
import { apiRequest, jsonOptions } from './api'

export const reminderService = {
  list(status: ReminderStatus = 'scheduled'): Promise<Reminder[]> {
    return apiRequest(`/api/reminders?status=${encodeURIComponent(status)}`)
  },
  history(limit = 100): Promise<ReminderEvent[]> {
    return apiRequest(`/api/reminders/history?limit=${limit}`)
  },
  create(payload: ReminderCreate): Promise<Reminder> {
    return apiRequest('/api/reminders', jsonOptions('POST', payload))
  },
  snooze(reminderId: string, minutes: 5 | 15 | 30 | 60): Promise<Reminder> {
    return apiRequest(
      `/api/reminders/${encodeURIComponent(reminderId)}/snooze`,
      jsonOptions('POST', { minutes }),
    )
  },
  cancel(reminderId: string): Promise<Reminder> {
    return apiRequest(
      `/api/reminders/${encodeURIComponent(reminderId)}/cancel`,
      { method: 'POST' },
    )
  },
}
