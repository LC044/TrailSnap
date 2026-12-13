import request from '@/utils/request';
import type { FaceIdentity, GroupAlbumItem } from '@/types/album';

export interface PhotoFace {
  id: number;
  photo_id: string;
  face_rect: number[] | null;
  identity_id: string | null;
  identity_name: string | null;
}

export type SimilarFaceScope = 'all' | 'current' | 'current_low' | 'other' | 'unassigned';
export type SimilarFaceMatch = 'strict' | 'balanced' | 'broad';

export interface SimilarFaceCandidate extends PhotoFace {
  photo_time: string | null;
  similarity: number;
  manually_confirmed: boolean;
  review_token: string;
}

export interface SimilarFacesResult {
  reference: SimilarFaceCandidate;
  items: SimilarFaceCandidate[];
  face_count: number;
  photo_count: number;
  has_more: boolean;
}

export interface BatchFaceAssignmentResult {
  face_count: number;
  photo_ids: string[];
  undo_token: string | null;
}

export interface FaceRescanCandidate {
  face_id: number;
  photo_id: string;
  face_rect?: number[] | null;
  distance: number;
  confidence: number;
  recommended: boolean;
  current_identity_id?: string | null;
  current_identity_name?: string | null;
  assignment_type: 'unassigned' | 'reassign' | 'remove';
}

export interface FaceRescanPreview {
  status: string;
  reason?: string | null;
  reference_count: number;
  threshold: number;
  candidate_threshold: number;
  removal_threshold: number;
  add_candidates: FaceRescanCandidate[];
  remove_candidates: FaceRescanCandidate[];
  summary: { add_count: number; remove_count: number; reassign_count: number };
}

export interface FaceClusteringStatus {
  phase: 'initializing' | 'ready' | 'resetting' | 'failed';
  checkpoint?: number;
  error?: string;
}

const MAX_IDENTITY_CACHE_SIZE = 500;
const identityCache = new Map<string, FaceIdentity>();
const MAX_LIST_CACHE_ENTRIES = 8;
const identitiesListCache = new Map<string, FaceIdentity[]>();
const inflightIdentitiesList = new Map<string, Promise<FaceIdentity[]>>();
let groupAlbumsCache: GroupAlbumItem[] | null = null;
let inflightGroupAlbums: Promise<GroupAlbumItem[]> | null = null;

function buildIdentitiesListKey(page = 1, limit = 20, types?: string[], minPhotos?: number): string {
  const normalizedTypes = Array.isArray(types) ? [...types].sort().join(',') : '';
  return `${page}|${limit}|${normalizedTypes}|${minPhotos ?? ''}`;
}

export function invalidateIdentitiesListCache(): void {
  identitiesListCache.clear();
  groupAlbumsCache = null;
}

export function peekCachedIdentitiesList(
  page = 1,
  limit = 100,
  types?: string[],
  minPhotos?: number,
): FaceIdentity[] | null {
  const cached = identitiesListCache.get(buildIdentitiesListKey(page, limit, types, minPhotos));
  return cached ? [...cached] : null;
}

export function peekCachedGroupAlbums(): GroupAlbumItem[] | null {
  return groupAlbumsCache ? [...groupAlbumsCache] : null;
}

export function cacheIdentity(identity: FaceIdentity | null | undefined): FaceIdentity | null {
  if (!identity?.id) return null;
  if (identityCache.has(identity.id)) {
    identityCache.delete(identity.id);
  } else if (identityCache.size >= MAX_IDENTITY_CACHE_SIZE) {
    const oldestKey = identityCache.keys().next().value;
    if (oldestKey !== undefined) identityCache.delete(oldestKey);
  }
  identityCache.set(identity.id, identity);
  return identity;
}

export function cacheIdentities(items: FaceIdentity[] | null | undefined): void {
  if (!Array.isArray(items)) return;
  for (const item of items) {
    cacheIdentity(item);
  }
}

export function peekCachedIdentity(id: string | null | undefined): FaceIdentity | null {
  if (!id) return null;
  return identityCache.get(id) ?? null;
}

export function evictCachedIdentity(id: string | null | undefined): void {
  if (!id) return;
  identityCache.delete(id);
}

/**
 * PUT /api/faces/identities/{id} returns the base ORM row without aggregated
 * cover_photo / face_count; preserve existing cover and active count when merging.
 */
export function mergeIdentityPatch(
  previous: FaceIdentity | null | undefined,
  updated: Partial<FaceIdentity> & { id: string },
): FaceIdentity {
  const merged: FaceIdentity = {
    ...(previous || {}),
    ...updated,
    face_count:
      updated.face_count && updated.face_count > 0
        ? updated.face_count
        : (previous?.face_count ?? updated.face_count ?? 0),
    cover_photo: updated.cover_photo ?? previous?.cover_photo ?? undefined,
    cover: updated.cover ?? previous?.cover ?? undefined,
  } as FaceIdentity;
  cacheIdentity(merged);
  return merged;
}

export const faceApi = {
  async retryClustering(): Promise<FaceClusteringStatus> {
    const response = await request.post('/api/faces/clustering/retry');
    return response.data;
  },

  async clusteringStatus(): Promise<FaceClusteringStatus> {
    const response = await request.get('/api/faces/clustering/status');
    return response.data;
  },

  async resetClustering(requestId: string): Promise<FaceClusteringStatus> {
    const response = await request.post('/api/faces/clustering/reset', { request_id: requestId });
    invalidateIdentitiesListCache();
    return response.data;
  },

  async getPhotoFaces(photoId: string) {
    const res = await request.get<PhotoFace[]>(`/api/faces/photos/${photoId}`);
    return res.data;
  },

  async assignPhotoFace(photoId: string, faceId: number, identityId: string | null) {
    const res = await request.put(`/api/faces/photos/${photoId}/${faceId}/identity`, { identity_id: identityId });
    invalidateIdentitiesListCache();
    return res.data;
  },

  async searchSimilarFaces(photoId: string, faceId: number, params: {
    scope: SimilarFaceScope; match: SimilarFaceMatch; skip: number; limit: number;
    exclude_identity_id?: string;
    threshold?: number;
    include_confirmed?: boolean;
  }, signal?: AbortSignal) {
    const res = await request.get<SimilarFacesResult>(`/api/faces/photos/${photoId}/${faceId}/similar`, {
      params, signal, silentError: true,
    });
    return res.data;
  },

  async assignSimilarFaces(photoId: string, faceId: number, identityId: string | null, items: SimilarFaceCandidate[]) {
    const res = await request.post<BatchFaceAssignmentResult>(`/api/faces/photos/${photoId}/${faceId}/similar/assign`, {
      identity_id: identityId,
      selections: items.map(item => ({ face_id: item.id, review_token: item.review_token })),
    }, { silentError: true });
    invalidateIdentitiesListCache();
    return res.data;
  },

  async undoFaceAssignment(undoToken: string) {
    const res = await request.post<BatchFaceAssignmentResult>('/api/faces/assignments/undo', {
      undo_token: undoToken,
    }, { silentError: true });
    invalidateIdentitiesListCache();
    return res.data;
  },

  async listIdentities(page = 1, limit = 20, types?: string[], minPhotos?: number) {
    const key = buildIdentitiesListKey(page, limit, types, minPhotos);
    const existing = inflightIdentitiesList.get(key);
    if (existing) return existing;

    const req = request
      .get<FaceIdentity[]>('/api/faces/identities', {
        params: { skip: (page - 1) * limit, limit, types, min_photos: minPhotos },
      })
      .then(data => {
        const list = Array.isArray(data.data) ? data.data : [];
        cacheIdentities(list);
        if (identitiesListCache.has(key)) {
          identitiesListCache.delete(key);
        } else if (identitiesListCache.size >= MAX_LIST_CACHE_ENTRIES) {
          const oldest = identitiesListCache.keys().next().value;
          if (oldest !== undefined) identitiesListCache.delete(oldest);
        }
        identitiesListCache.set(key, list);
        return list;
      })
      .finally(() => {
        inflightIdentitiesList.delete(key);
      });

    inflightIdentitiesList.set(key, req);
    return req;
  },

  async prefetchPeopleDefaultView() {
    let viewMode = 'solo';
    let filterTypes = ['named', 'unnamed'];
    try {
      if (typeof localStorage !== 'undefined') {
        const savedMode = localStorage.getItem('people_view_mode');
        if (savedMode === 'solo' || savedMode === 'group') viewMode = savedMode;
        const savedFilter = localStorage.getItem('people_filter');
        if (savedFilter) {
          const parsed = JSON.parse(savedFilter);
          if (Array.isArray(parsed)) filterTypes = parsed;
        }
      }
    } catch {
      /* ignore storage errors */
    }
    if (viewMode === 'group') {
      return this.listGroupAlbums();
    }
    return this.listIdentities(1, 100, filterTypes);
  },

  async getIdentity(id: string) {
    const data = await request.get<FaceIdentity | FaceIdentity[]>(`/api/faces/identities/${id}`);
    const raw = data.data;
    const item = Array.isArray(raw) ? (raw.find(entry => entry?.id === id) ?? null) : (raw ?? null);
    if (item) cacheIdentity(item);
    return item;
  },

  async getIdentityPhotos(id: string, page = 1, limit = 50) {
    const data = await request.get<any[]>(`/api/faces/identities/${id}/photos`, {
      params: { skip: (page - 1) * limit, limit }
    });
    return data.data;
  },

  async listGroupAlbums() {
    if (inflightGroupAlbums) return inflightGroupAlbums;
    const req = request
      .get<GroupAlbumItem[]>('/api/faces/group-albums')
      .then(data => {
        const list = Array.isArray(data.data) ? data.data : [];
        groupAlbumsCache = list;
        return list;
      })
      .finally(() => {
        inflightGroupAlbums = null;
      });
    inflightGroupAlbums = req;
    return req;
  },

  async getGroupAlbumPhotos(identityIds: string[], page = 1, limit = 500) {
    const data = await request.get<any[]>('/api/faces/group-albums/photos', {
      params: { identity_ids: identityIds, skip: (page - 1) * limit, limit }
    });
    return data.data;
  },

  async deleteIdentity(id: string) {
    const data = await request.delete(`/api/faces/identities/${id}`);
    evictCachedIdentity(id);
    invalidateIdentitiesListCache();
    return data.data;
  },

  async updateIdentity(id: string, data: { identity_name?: string; description?: string; tags?: string[]; is_hidden?: boolean }) {
    const res = await request.put<FaceIdentity>(`/api/faces/identities/${id}`, data);
    invalidateIdentitiesListCache();
    if (res.data?.id) {
      return mergeIdentityPatch(peekCachedIdentity(id), res.data);
    }
    return res.data;
  },

  async rescanIdentity(id: string) {
    const data = await request.post(`/api/faces/identities/${id}/rescan`);
    return data.data;
  },

  async previewIdentityRescan(id: string, threshold?: number, signal?: AbortSignal, removalThreshold?: number) {
    const data = await request.post<FaceRescanPreview>(`/api/faces/identities/${id}/rescan/preview`, undefined, {
      params: { threshold, removal_threshold: removalThreshold }, signal, silentError: true,
    });
    return data.data;
  },

  async applyIdentityRescan(id: string, selection: { add_face_ids: number[]; remove_face_ids: number[]; threshold?: number; removal_threshold?: number }) {
    const data = await request.post(`/api/faces/identities/${id}/rescan/apply`, selection);
    invalidateIdentitiesListCache();
    return data.data;
  },

  async mergeIdentities(targetId: string, sourceIds: string[], identityName?: string) {
    const data = await request.post('/api/faces/identities/merge', {
      target_id: targetId,
      source_ids: sourceIds,
      identity_name: identityName
    });
    for (const sid of sourceIds) {
      if (sid !== targetId) evictCachedIdentity(sid);
    }
    invalidateIdentitiesListCache();
    return data.data;
  },

  async removePhotos(identityId: string, photoIds: string[]) {
    const data = await request.post(`/api/faces/identities/${identityId}/remove-photos`, {
      photo_ids: photoIds
    });
    invalidateIdentitiesListCache();
    return data.data;
  },

  async setCover(identityId: string, photoId: string) {
    const data = await request.put(`/api/faces/identities/${identityId}/cover`, {
      photo_id: photoId
    });
    invalidateIdentitiesListCache();
    return data.data;
  },

  async createIdentity(data: { identity_name: string; description?: string }) {
    const res = await request.post<FaceIdentity>('/api/faces/identities', data);
    if (res.data) cacheIdentity(res.data);
    invalidateIdentitiesListCache();
    return res.data;
  },

  async addPhotosToIdentity(id: string, photoIds: string[]) {
    const data = await request.post(`/api/faces/identities/${id}/add-photos`, {
      photo_ids: photoIds
    });
    invalidateIdentitiesListCache();
    return data.data;
  }
};
