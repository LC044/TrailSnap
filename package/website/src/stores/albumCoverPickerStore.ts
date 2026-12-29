import { defineStore } from 'pinia'
import { photoStoreSetup } from './photoStore'

// 相册封面选择器专用：按相册上下文加载，与全局照片 store / 添加照片选择器互不干扰
export const useAlbumCoverPickerStore = defineStore('albumCoverPicker', photoStoreSetup)
