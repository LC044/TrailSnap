import request from '@/utils/request';

export type AIInferenceRuntime = {
  onnx_provider: string
  onnx_device: string | null
  sessions: Record<string, string[]>
  llm: { configured: string; active: string | null }
}

export type GalleryRemoval = {
  id: string
  path: string
  status: 'pending' | 'processing' | 'completed' | 'failed' | 'cancelled'
  processed_items: number
  total_items: number
}

export type LLMUsageCounts = {
  requests: number
  reported_requests: number
  cache_reported_requests: number
  input_tokens: number
  output_tokens: number
  cached_input_tokens: number
}

export type LLMUsageReport = {
  totals: LLMUsageCounts
  models: (LLMUsageCounts & { source: string; connection_id: string; model: string })[]
}

let _settingsCache: { at: number; data: any } | null = null
let _settingsInflight: Promise<any> | null = null
let _sysConfigCache: { at: number; data: any } | null = null
let _sysConfigInflight: Promise<any> | null = null
const SETTINGS_DEDUP_TTL_MS = 5000

export function invalidateSettingsApiCache() {
  _settingsCache = null
  _sysConfigCache = null
}

export const settingsApi = {
  async getStorageRoot() {
    const { data } = await request.get('/api/settings/storage-root')
    return data
  },
  async updateStorageRoot(storageRoot: string) {
    invalidateSettingsApiCache()
    const { data } = await request.put('/api/settings/storage-root', { storage_root: storageRoot })
    return data
  },
  async rebuildIndex() {
    const { data } = await request.post('/api/index/rebuild')
    return data
  },
  async getIndexStatus() {
    const { data } = await request.get('/api/index/status')
    return data
  },
  async getIndexLogs(limit = 100) {
    const { data } = await request.get('/api/index/logs', { params: { limit } })
    return data
  },
  async getDirectories(user_id?: string) {
    const { data } = await request.get('/api/settings/directories', { params: { user_id } })
    return data
  },
  async getDirectoryTree(path?: string) {
    const { data } = await request.get('/api/settings/directories/tree', { params: { path } })
    return data
  },
  async addDirectory(path: string, user_id?: string) {
    invalidateSettingsApiCache()
    const { data } = await request.post('/api/settings/directories', { path, user_id })
    return data
  },
  async removeDirectory(path: string, user_id?: string) {
    invalidateSettingsApiCache()
    const { data } = await request.delete<{ task_id: string }>('/api/settings/directories', { data: { path, user_id } })
    return data
  },
  async getGalleryRemovals(user_id?: string) {
    const { data } = await request.get<GalleryRemoval[]>('/api/settings/directories/removals', {
      params: { user_id }, silentError: true, retry: false,
    })
    return data
  },
  async scanAllDirectories(user_id?: string) {
    const { data } = await request.post('/api/settings/directories/scan-all', { user_id })
    return data
  },
  // 外部图库一键接入：候选发现 / 单路径校验 / 批量添加（均返回 BaseResponse {code,msg,data}）
  async getDirectoryCandidates(user_id?: string) {
    const { data } = await request.get('/api/settings/directories/candidates', { params: { user_id } })
    return data
  },
  async validateDirectory(path: string, user_id?: string) {
    const { data } = await request.post('/api/settings/directories/validate', { path, user_id })
    return data
  },
  async batchAddDirectories(paths: string[], user_id?: string) {
    invalidateSettingsApiCache()
    const { data } = await request.post('/api/settings/directories/batch', { paths, user_id })
    return data
  },
  async getSettings(options?: { force?: boolean }) {
    if (!options?.force && _settingsCache && Date.now() - _settingsCache.at < SETTINGS_DEDUP_TTL_MS) {
      return _settingsCache.data
    }
    if (_settingsInflight) return _settingsInflight
    _settingsInflight = request.get('/api/settings/').then(({ data }) => {
      _settingsCache = { at: Date.now(), data }
      return data
    }).finally(() => {
      _settingsInflight = null
    })
    return _settingsInflight
  },
  async getLLMUsage(days: number, signal?: AbortSignal): Promise<LLMUsageReport> {
    const { data } = await request.get<{ data: LLMUsageReport }>('/api/settings/llm-usage', {
      params: { days }, signal, silentError: true,
    })
    return data
  },
  async getMapRuntime() {
    const { data } = await request.get('/api/settings/map/runtime')
    return data
  },
  async testMapKey(apiKey: string, provider: 'tianditu' | 'maptiler' = 'tianditu') {
    const { data } = await request.post('/api/settings/map/test-key', { api_key: apiKey, provider })
    return data
  },
  async getSystemConfig(options?: { force?: boolean }) {
    if (!options?.force && _sysConfigCache && Date.now() - _sysConfigCache.at < SETTINGS_DEDUP_TTL_MS) {
      return _sysConfigCache.data
    }
    if (_sysConfigInflight) return _sysConfigInflight
    _sysConfigInflight = request.get('/api/system/config').then(({ data }) => {
      _sysConfigCache = { at: Date.now(), data }
      return data
    }).finally(() => {
      _sysConfigInflight = null
    })
    return _sysConfigInflight
  },
  async updateSystemConfig(config: any) {
    invalidateSettingsApiCache()
    const { data } = await request.put('/api/system/config', config)
    return data
  },
  async updateSettings(config: any) {
    invalidateSettingsApiCache()
    const { data } = await request.put('/api/settings/', config)
    return data
  },
  async exportSettings() {
    const { data } = await request.get('/api/settings/export')
    return data
  },
  async importSettings(config: any) {
    invalidateSettingsApiCache()
    const { data } = await request.post('/api/settings/import', config)
    return data
  },
  async getMapCountries() {
    const { data } = await request.get('/api/settings/map/countries')
    return data
  },
  async browseExternalDirectories(path?: string) {
    const { data } = await request.get('/api/settings/directories/browse', { params: { path } })
    return data
  },
  async getDownloadedMapData() {
    const { data } = await request.get('/api/settings/map/downloaded')
    return data
  },
  async downloadMapData(code: string) {
    const { data } = await request.post('/api/settings/map/download', { code })
    return data
  },
  async uploadMapData(file: File) {
    const formData = new FormData()
    formData.append('file', file)
    const { data } = await request.post('/api/settings/map/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data'
      }
    })
    return data
  },
  async downloadMapFile(filename: string) {
    // responseType: 'blob' makes axios return the blob as data
    const { data } = await request.get(`/api/settings/map/files/${filename}`, {
      responseType: 'blob'
    })
    return data
  },
  async deleteMapData(filename: string) {
    const { data } = await request.delete(`/api/settings/map/files/${filename}`)
    return data
  },
  async applyFilter() {
    const { data } = await request.post('/api/settings/filter/apply')
    return data
  },
  async getModels() {
    const { data } = await request.get('/api/settings/models')
    return data
  },
  async verifyConnection(apiBase: string, apiKey: string) {
    const { data } = await request.post('/api/settings/verify-connection', { api_base: apiBase, api_key: apiKey })
    return data
  },
  async verifyAIService(apiUrl: string) {
    const { data } = await request.post('/api/settings/verify-ai-service', { api_url: apiUrl })
    return data
  },
  async getAIInferenceRuntime(): Promise<AIInferenceRuntime> {
    const { data } = await request.get('/api/settings/ai-runtime', { silentError: true, retry: false })
    return data
  },
  async getAIModels() {
    const { data } = await request.get('/api/settings/ai-models', { silentError: true })
    return data
  },
  async downloadAIModel(modelId: string) {
    const { data } = await request.post(`/api/settings/ai-models/${encodeURIComponent(modelId)}/download`)
    return data
  },
  async deleteAIModel(modelId: string) {
    const { data } = await request.delete(`/api/settings/ai-models/${encodeURIComponent(modelId)}`)
    return data
  },
  async selectAIModel(task: string, model: string) {
    const { data } = await request.put('/api/settings/ai-models/selection', { task, model })
    return data
  }
}
