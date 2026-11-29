import { defineStore } from 'pinia'
import { usePhotoStore, usePhotosPageStore, useSearchPhotosStore } from '@/stores/photoStore'

export const usePrivacyStore = defineStore('photoPrivacy', () => {
  function invalidatePhotos(removedIds: string[] = []) {
    for (const store of [usePhotosPageStore(), usePhotoStore(), useSearchPhotosStore()]) {
      if (removedIds.length) store.removeLocalPhotos(removedIds)
      store.markDataStale()
    }
  }

  return { invalidatePhotos }
})
