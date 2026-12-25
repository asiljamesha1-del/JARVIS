import type { Task, TaskCreate, TaskPatch } from '../types/api'
import { apiRequest, jsonOptions } from './api'

export const taskService = {
  list(): Promise<Task[]> {
    return apiRequest('/api/tasks')
  },
  upcoming(): Promise<Task[]> {
    return apiRequest('/api/tasks/upcoming')
  },
  overdue(): Promise<Task[]> {
    return apiRequest('/api/tasks/overdue')
  },
  create(task: TaskCreate): Promise<Task> {
    return apiRequest('/api/tasks', jsonOptions('POST', task))
  },
  update(taskId: string, patch: TaskPatch): Promise<Task> {
    return apiRequest(`/api/tasks/${encodeURIComponent(taskId)}`, jsonOptions('PATCH', patch))
  },
  delete(taskId: string): Promise<void> {
    return apiRequest(`/api/tasks/${encodeURIComponent(taskId)}`, { method: 'DELETE' })
  },
}
