<template>
  <div class="ts-settings-page">
    <SettingsPageHeader title="个人资料" description="管理头像、昵称与账号信息" />

    <form class="ts-surface ts-settings-panel" @submit.prevent="handleSave">
      <!-- 头像与身份横幅行 -->
      <div class="flex flex-col gap-4 pb-6 border-b ts-divider sm:flex-row sm:items-center sm:justify-between">
        <div class="flex min-w-0 items-center gap-4">
          <el-avatar
            :size="72"
            :src="toServerUrl(form.avatar || defaultAvatar)"
            class="shrink-0 border-2 border-gray-200 dark:border-gray-700"
          />
          <div class="min-w-0">
            <p class="truncate text-base font-semibold text-gray-900 dark:text-gray-100">
              {{ form.nickname || form.username || '我的账号' }}
            </p>
            <p v-if="form.username" class="mt-0.5 truncate text-xs text-gray-500 dark:text-gray-400">
              @{{ form.username }}
            </p>
            <p class="mt-1.5 text-xs text-gray-500 dark:text-gray-400">
              支持本地上传或从图库选择，确认后自动保存
            </p>
          </div>
        </div>

        <div class="ts-form-actions shrink-0">
          <el-upload
            :auto-upload="true"
            :show-file-list="false"
            accept="image/*"
            :http-request="handleUploadAvatar"
          >
            <el-button type="primary" plain :loading="uploading || savingAvatar" :disabled="saving || uploading || savingAvatar">本地上传</el-button>
          </el-upload>
          <el-button :disabled="saving || uploading || savingAvatar" @click="showGallerySelector = true">从图库选择</el-button>
        </div>
      </div>

      <!-- 双栏对齐资料行 -->
      <div class="divide-y divide-[var(--ts-color-divider)]">
        <div class="grid gap-2 py-5 sm:grid-cols-[200px_minmax(0,1fr)] lg:grid-cols-[240px_minmax(0,1fr)] sm:items-center sm:gap-6">
          <div class="min-w-0">
            <label for="profile-nickname" class="block text-sm font-medium text-gray-900 dark:text-gray-100">昵称</label>
            <p class="ts-muted mt-1 text-xs leading-5">用于导航栏与成员列表展示</p>
          </div>
          <div class="min-w-0 max-w-lg">
            <el-input id="profile-nickname" v-model="form.nickname" placeholder="请输入昵称" />
          </div>
        </div>

        <div class="grid gap-2 py-5 sm:grid-cols-[200px_minmax(0,1fr)] lg:grid-cols-[240px_minmax(0,1fr)] sm:items-center sm:gap-6">
          <div class="min-w-0">
            <label for="profile-username" class="block text-sm font-medium text-gray-900 dark:text-gray-100">用户名</label>
            <p class="ts-muted mt-1 text-xs leading-5">登录账号标识，创建后不可修改</p>
          </div>
          <div class="min-w-0 max-w-lg">
            <el-input id="profile-username" v-model="form.username" disabled />
          </div>
        </div>

        <div class="grid gap-2 py-5 sm:grid-cols-[200px_minmax(0,1fr)] lg:grid-cols-[240px_minmax(0,1fr)] sm:items-center sm:gap-6">
          <div class="min-w-0">
            <label for="profile-email" class="block text-sm font-medium text-gray-900 dark:text-gray-100">邮箱</label>
            <p class="ts-muted mt-1 text-xs leading-5">绑定账号邮箱，暂不支持修改</p>
          </div>
          <div class="min-w-0 max-w-lg">
            <el-input id="profile-email" v-model="form.email" disabled />
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center justify-end gap-3 border-t ts-divider pt-4">
        <el-button type="primary" native-type="submit" :loading="saving" :disabled="uploading || savingAvatar">保存修改</el-button>
      </div>
    </form>

    <PhotoSelectorDialog
      v-model="showGallerySelector"
      title="选择头像"
      :store="selectionStore"
      single-select
      :busy="savingAvatar"
      @select="handleSelectFromGallery"
    />
  </div>
</template>

<script setup lang="ts">
import SettingsPageHeader from '@/components/ui/SettingsPageHeader.vue'
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { userService } from '@/api/user'
import PhotoSelectorDialog from '@/components/PhotoSelectorDialog.vue'
import { useSelectionStore } from '@/stores/selectionStore'
import request from '@/utils/request'
import { toServerUrl } from '@/config/server'
import { thumbnailPath } from '@/utils/mediaUrl'

const userStore = useUserStore()
const selectionStore = useSelectionStore()
const defaultAvatar = new URL('../../assets/default-avatar.svg', import.meta.url).href

const form = reactive({
  username: '',
  email: '',
  nickname: '',
  avatar: ''
})

const saving = ref(false)
const uploading = ref(false)
const savingAvatar = ref(false)
const showGallerySelector = ref(false)

onMounted(async () => {
  if (!userStore.userInfo) {
    await userStore.getUserInfo()
  }
  if (userStore.userInfo) {
    form.username = userStore.userInfo.username || ''
    form.email = userStore.userInfo.email || ''
    form.nickname = userStore.userInfo.nickname || ''
    form.avatar = userStore.userInfo.avatar || ''
  }
})

const handleSave = async () => {
  if (saving.value || uploading.value || savingAvatar.value) return
  saving.value = true
  try {
    await userService.updateCurrentUser({
      nickname: form.nickname,
      avatar: form.avatar
    })
    await userStore.getUserInfo()
    ElMessage.success('个人资料已保存')
  } catch (error) {
    ElMessage.error('保存失败')
  } finally {
    saving.value = false
  }
}

const handleUploadAvatar = async (options: any) => {
  const { file } = options
  if (saving.value || uploading.value || savingAvatar.value) return
  uploading.value = true
  try {
    const formData = new FormData()
    formData.append('file', file)
    
    // We upload it as a generic photo
    const res = await request.post('/api/medias', formData, {
      headers: {
        'Content-Type': 'multipart/form-data'
      }
    })
    
    const photoId = res.data.id
    await persistAvatar(thumbnailPath(photoId, 'medium'))
  } catch (error) {
    ElMessage.error('头像上传失败')
  } finally {
    uploading.value = false
  }
}

// 只保存头像，避免一并提交还未确认的昵称草稿。
const persistAvatar = async (avatar: string) => {
  savingAvatar.value = true
  try {
    const updated = await userService.updateCurrentUser({ avatar })
    form.avatar = updated.avatar || avatar
    userStore.updateUserInfo(updated)
    ElMessage.success('头像已保存')
  } finally {
    savingAvatar.value = false
  }
}

const handleSelectFromGallery = async (ids: string[]) => {
  if (!ids.length || savingAvatar.value || saving.value || uploading.value) return
  try {
    await persistAvatar(thumbnailPath(ids[0], 'medium'))
    showGallerySelector.value = false
  } catch {
    ElMessage.error('头像保存失败，请重试')
  }
}
</script>
