import request from '@/utils/request'
import type { PhotoMetadata } from '@/types/album'

export interface PrivatePhoto {
  id: string
  filename: string | null
  photo_time: string | null
  upload_time: string | null
  width: number | null
  height: number | null
  size: number | null
  duration: number | null
  file_type: 'image' | 'video' | 'live_photo'
}

export interface PrivateAlbum {
  id: string
  name: string
}

const root = '/api/privacy'
const grantHeader = (grant: string) => ({ headers: { 'X-TrailSnap-Vault': grant } })
const selection = (ids: string[]) => ({ photo_ids: ids })

export const privacyApi = {
  status: async () => (await request.get<{ exists: boolean; password_required: boolean }>(root + '/status')).data,
  setup: (password: string | null) => request.post(root + '/setup', { password }),
  unlock: async (password: string) => (await request.post<string>(root + '/unlock', { password })).data,
  lock: () => request.post(root + '/lock', undefined, { silentError: true }),
  changePassword: (password: string | null, next: string | null) =>
    request.put(root + '/password', { password, new_password: next === null ? null : { password: next } }),
  recoverPassword: (accountPassword: string, next: string) => request.post(root + '/password/recover', {
    account_password: accountPassword, new_password: { password: next },
  }, { silentError: true }),
  albums: async (grant: string) => (await request.get<PrivateAlbum[]>(root + '/albums', grantHeader(grant))).data,
  createAlbum: (grant: string, name: string) => request.post(root + '/albums', { name }, grantHeader(grant)),
  deleteAlbum: (grant: string, album: string) => request.delete(root + '/albums/' + album, grantHeader(grant)),
  photos: async (grant: string, cursor?: PrivatePhoto, album?: string) => (await request.get<PrivatePhoto[]>(root + '/photos', {
    ...grantHeader(grant), params: { before_id: cursor?.id, before_time: cursor?.photo_time, album_id: album, limit: 50 },
  })).data,
  moveIntoAlbum: (grant: string, album: string, ids: string[]) =>
    request.put(root + '/albums/' + album + '/photos', selection(ids), grantHeader(grant)),
  restore: (grant: string, ids: string[]) => request.put(root + '/photos/restore', selection(ids), grantHeader(grant)),
  removeFromAlbum: (grant: string, album: string, ids: string[]) =>
    request.delete(root + '/albums/' + album + '/photos', { ...grantHeader(grant), data: selection(ids) }),
  move: (ids: string[]) => request.put<number>(root + '/photos/move', selection(ids)),
  movePerson: (id: string) => request.put<number>(root + '/people/' + id + '/photos/move'),
  preview: async (grant: string, id: string, signal?: AbortSignal) => (await request.get<Blob>(
    root + '/photos/' + id + '/thumbnail',
    { ...grantHeader(grant), responseType: 'blob', signal, silentError: Boolean(signal) },
  )).data,
  original: async (grant: string, id: string, signal?: AbortSignal) => (await request.get<Blob>(root + '/photos/' + id + '/file', {
    ...grantHeader(grant), responseType: 'blob', signal, silentError: true,
  })).data,
  liveVideo: async (grant: string, id: string, signal: AbortSignal) => (await request.get<Blob>(root + '/photos/' + id + '/live-video', {
    ...grantHeader(grant), responseType: 'blob', signal, silentError: true,
  })).data,
  metadata: async (grant: string, id: string) => (await request.get<PhotoMetadata>(root + '/photos/' + id + '/metadata', {
    ...grantHeader(grant), silentError: true,
  })).data,
}
