import request from '@/utils/request';
import { toServerUrl } from '@/config/server';
import { useUserStore } from '@/stores/user';
import { createTaskStatusCache } from '@/utils/taskRefresh';

const loadGroupedStatus = createTaskStatusCache<any[]>();

export interface Task {
  id: string
  type: string
  status: string
  priority: number
  created_at: string
  updated_at?: string
  error?: string
  attempt_count?: number
  next_retry_at?: string
  payload?: any
  total_items?: number
  processed_items?: number
  result?: any
  owner_id?: string | null
}

export type PhotoProcessingOperation =
  | 'EXTRACT_METADATA'
  | 'VISUAL_DESCRIPTION'
  | 'RECOGNIZE_FACE'
  | 'OCR'
  | 'CLASSIFY_IMAGE'
  | 'CLASSIFY_IMAGE_CLIP'
  | 'IMAGE_EMBEDDING'
  | 'IMAGE_SCORE'

export interface PhotoProcessingResponse {
  task: Task
  reused: boolean
}

/**
 * Build the URL for the task-event SSE stream. EventSource cannot set
 * headers, so we pass the JWT as a query param. The backend accepts both
 * `Authorization: Bearer <token>` and `?token=<token>`.
 */
export function buildTaskEventsUrl(token: string | null | undefined): string {
  const params = new URLSearchParams({ batch: 'true' });
  if (token) params.set('token', token);
  const qs = params.toString();
  return `${toServerUrl('/api/tasks/events')}${qs ? '?' + qs : ''}`;
}

export const tasksApi = {
  async recoverTicketRecognition() {
    const response = await request.post<{ count: number }>('/api/tasks/recover-ticket-recognition')
    return response.data
  },
  async listTasks(status?: string, type?: string, limit = 50) {
    const params: any = { status, type, limit }
    const data = await request.get<Task[]>('/api/tasks/', { params })
    return data.data
  },

  async getTask(taskId: string) {
    const data = await request.get<Task>(`/api/tasks/${taskId}`)
    return data.data
  },

  async createTask(type: string, payload: any = {}) {
    const data = await request.post<Task>('/api/tasks/', { type, payload })
    return data.data
  },

  async createPhotoProcessingTask(
    photoId: string,
    operation: PhotoProcessingOperation,
    force = true,
  ) {
    const data = await request.post<PhotoProcessingResponse>('/api/tasks/photo-processing', {
      photo_id: photoId,
      operation,
      force,
    })
    return data.data
  },

  async cancelTask(taskId: string) {
    const data = await request.post<Task>(`/api/tasks/${taskId}/cancel`)
    return data.data
  },

  async ignoreFailedTask(taskId: string) {
    const response = await request.post<{ count: number }>(`/api/tasks/${taskId}/ignore`)
    return response.data
  },

  async retryTask(taskId: string) {
    const data = await request.post<Task>(`/api/tasks/${taskId}/retry`)
    return data.data
  },

  async retryAllFailedTasks(types?: string[]) {
    const params: any = {}
    if (types && types.length > 0) {
        params.types = types
    }
    const data = await request.post<{ message: string, count: number }>('/api/tasks/retry-all-failed', null, {
        params
    })
    loadGroupedStatus.invalidate()
    return data.data
  },

  async deleteFailedTasks(types?: string[]) {
    const params: any = {}
    if (types && types.length > 0) {
        params.types = types
    }
    const data = await request.delete<{ message: string, count: number }>('/api/tasks/failed', {
        params
    })
    return data.data
  },

  async getTaskStats() {
    const data = await request.get<{ failed_process_tasks: number }>('/api/tasks/stats')
    return data.data
  },

  async getGroupedStatus() {
    return loadGroupedStatus(buildTaskEventsUrl(useUserStore().token), async () => {
      const data = await request.get<any[]>('/api/tasks/grouped-status')
      return data.data
    })
  },

  async pauseCategory(category: string) {
    const data = await request.post(`/api/tasks/categories/${category}/pause`)
    return data.data
  },

  async resumeCategory(category: string) {
    const data = await request.post(`/api/tasks/categories/${category}/resume`)
    return data.data
  },

  async toggleFastMode(enabled: boolean) {
    const data = await request.post('/api/tasks/fast-mode', { enabled })
    return data.data
  },

  async getGlobalStatus() {
      const data = await request.get('/api/tasks/status')
      return data.data
  },

  /** Fetch tasks updated after a given ISO timestamp (SSE catch-up). */
  async fetchRecent(since: string, limit = 100, token?: string | null) {
    const params: any = { since, limit }
    if (token) params.token = token
    const data = await request.get<Task[]>('/api/tasks/recent', { params })
    return data.data
  },
}
