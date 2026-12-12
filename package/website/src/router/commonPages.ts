// Shared by the router, idle preloader, and navigation-intent prefetcher.
// Importing a module never mounts a page.
export const HomePage = () => import('@/views/HomePage.vue')
export const PhotosPage = () => import('@/views/PhotosPage.vue')
export const AlbumList = () => import('@/views/album/AlbumList.vue')
export const TicketPage = () => import('@/views/ticket/TicketPage.vue')
export const PeopleList = () => import('@/views/album/people/PeopleList.vue')
export const LocationList = () => import('@/views/album/location/LocationList.vue')
export const MemoryList = () => import('@/views/memory/MemoryList.vue')
export const ChapterList = () => import('@/views/chapter/ChapterList.vue')
export const RelationsPage = () => import('@/views/explore/RelationsPage.vue')

export const commonPageLoaders = [
  PhotosPage,
  AlbumList,
  TicketPage,
  PeopleList,
  LocationList,
  MemoryList,
]
