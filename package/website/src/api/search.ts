import request from '@/utils/request';
import type { Photo } from '@/types/album';

export interface SearchResult {
  photo: Photo;
  score: number;
}

export interface SearchSuggestion {
  type: string;
  value: string;
  label: string;
}

export interface TextSearchRequest {
  text: string;
  limit?: number;
  skip?: number;
  threshold?: number;
  type?: string;
  start_time?: string;
  end_time?: string;
}

export const SEARCH_WARMUP_COOLDOWN_MS = 240_000;

let lastSearchWarmAt = 0;
let warmupPromise: Promise<void> | null = null;
let nowProvider: () => number = () => Date.now();

export function markSearchWarm(timestamp = nowProvider()) {
  lastSearchWarmAt = timestamp;
}

export function resetSearchWarmupState(customNow?: () => number) {
  lastSearchWarmAt = 0;
  warmupPromise = null;
  nowProvider = customNow ?? (() => Date.now());
}

const searchService = {
  /**
   * Search photos by text
   */
  async searchByText(data: TextSearchRequest) {
    const res = await request.post<SearchResult[]>('/api/search/text', data, {
      timeout: 60000
    });
    if (!data.type) {
      markSearchWarm();
    }
    return res.data;
  },

  /**
   * Fire-and-forget semantic search warmup with cooldown & in-flight deduplication.
   * Re-warms after backend idle unload window (~5 min) while avoiding redundant requests.
   */
  warmupSearch(cooldownMs: number = SEARCH_WARMUP_COOLDOWN_MS): Promise<void> {
    if (warmupPromise) return warmupPromise;
    const now = nowProvider();
    if (lastSearchWarmAt > 0 && now - lastSearchWarmAt < cooldownMs) {
      return Promise.resolve();
    }
    warmupPromise = searchService
      .searchByText({ text: 'warmup', limit: 1 })
      .then(() => {
        markSearchWarm();
      })
      .catch((err) => {
        lastSearchWarmAt = 0;
        console.warn('AI warmup failed:', err);
      })
      .finally(() => {
        warmupPromise = null;
      });
    return warmupPromise;
  },

  /**
   * Get search suggestions
   */
  async getSuggestions(q: string) {
    const res = await request.get<SearchSuggestion[]>('/api/search/suggestions', {
      params: { q },
      timeout: 60000
    });
    return res.data;
  },
  
  /**
   * Search photos by image
   */
  async searchByImage(file: File, limit: number = 20, threshold: number = 0.0) {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('limit', limit.toString());
    formData.append('threshold', threshold.toString());

    const res = await request.post<SearchResult[]>('/api/search/image', formData, {
      headers: {
        'Content-Type': 'multipart/form-data'
      },
      timeout: 60000
    });
    return res.data;
  },

  async searchByPhoto(photoId: string, limit: number = 100, threshold: number = 0.0) {
    const res = await request.post<SearchResult[]>('/api/search/photo', {
      photo_id: photoId, limit, threshold
    }, { timeout: 60000 });
    return res.data;
  }
};

export default searchService;
