<template>
  <Teleport to="body">
  <Transition name="fade">
    <div
      v-if="visible"
      ref="lightboxRoot"
      class="photo-lightbox-shell fixed inset-0 z-[100] flex"
      :class="{
        'viewer-immersive': !controlsVisible && !isEditing,
        'viewer-framed': controlsVisible && !isEditing && !isCurrentVideo && !panoramaActive,
        'viewer-has-strip': thumbnailWindow.length > 0,
        'details-active': mobileDetailsProgress > 0.01,
        'details-settling': isMobileDetailsSettling,
      }"
      :style="{ ...mobileDetailsRootStyle, zIndex: layerZIndex, '--viewer-mobile-toolbar-height': `${mobileToolbarHeight}px` }"
      @click="handleShellClick"
      tabindex="0"
    >

      <!-- Top Toolbar (Desktop) — hidden in edit mode；移动端见下方专用布局 -->
      <Transition name="viewer-controls">
      <div v-if="!isEditing && controlsVisible" data-testid="photo-lightbox-toolbar" class="fixed top-0 left-0 right-0 z-[102] hidden md:flex items-center justify-between pointer-events-none">
        <div class="viewer-ident">
            <button type="button" @click.stop="close" class="viewer-close pointer-events-auto" aria-label="关闭照片查看器" title="关闭 (Esc)">
                <X class="w-5 h-5" />
            </button>
            <div class="viewer-caption min-w-0">
                <div class="truncate" :title="image?.filename">{{ image?.filename || '照片' }}</div>
                <div v-if="captureDateText || captureLocationText" class="truncate">{{ [captureDateText, captureLocationText].filter(Boolean).join(' · ') }}</div>
            </div>
        </div>

        <div class="viewer-desktop-actions viewer-chrome-pill flex items-center pointer-events-auto" role="group" aria-label="照片工具栏">
            <button v-if="isPanoramaPhoto" type="button" class="ts-glass-button" :disabled="panoramaState.busy" :aria-pressed="panoramaActive" :aria-label="panoramaActive ? '切换平面查看' : '切换360°全景查看'" :title="panoramaActive ? '切换平面查看' : '切换360°全景查看'" @click.stop="panoramaViewerRef?.toggleMode()"><Globe2 class="h-5 w-5" /></button>
            <div v-if="!isCurrentVideo" class="viewer-zoom flex items-center" role="group" aria-label="缩放">
                <button type="button" class="ts-glass-button" aria-label="缩小" title="缩小 (-)" @click.stop="zoomOut"><ZoomOut class="h-5 w-5" /></button>
                <button type="button" class="ts-glass-button viewer-zoom-reset" :aria-label="panoramaActive ? '重置全景视角' : '恢复适屏'" :title="panoramaActive ? '重置全景视角 (0)' : '恢复适屏 (0)'" @click.stop="resetZoom">
                    <RotateCcw v-if="panoramaActive" class="h-4 w-4" />
                    <span v-else>{{ Math.round(scale * 100) }}%</span>
                </button>
                <button type="button" class="ts-glass-button" aria-label="放大" title="放大 (+)" @click.stop="zoomIn"><ZoomIn class="h-5 w-5" /></button>
            </div>
            <button v-if="canShowFaces" type="button" class="ts-glass-button" :class="{ 'ts-is-pressed': showFaces }" :aria-pressed="showFaces" :aria-label="showFaces ? '隐藏人物' : '显示人物'" :title="showFaces ? '隐藏人物' : '显示人物'" @click.stop="toggleFaces"><ScanFace class="h-5 w-5" /></button>
            <span v-if="!isCurrentVideo" class="viewer-toolbar-divider" aria-hidden="true"></span>
            <button @click.stop="downloadImage" class="ts-glass-button" aria-label="下载图片" title="下载图片 (D)">
                <Download class="h-5 w-5" />
            </button>
             <button v-if="allowEdit && image && image.file_type === 'image'" @click.stop="enterEditMode" class="ts-glass-button" aria-label="编辑图片" title="编辑图片 (E)">
                <Pencil class="h-5 w-5" />
            </button>
            <button @click.stop="toggleSidebar" class="ts-glass-button" aria-label="查看元数据" :aria-expanded="showSidebar" title="查看元数据 (I)">
                <Info class="h-5 w-5" />
            </button>

            <div v-if="menuGroups.length" @click.stop @mousedown.stop class="flex items-center">
                <el-dropdown trigger="click" max-height="min(32rem, calc(100dvh - 5rem))" @command="handleCommand" @visible-change="desktopMoreVisible = $event">
                    <button
                        class="ts-glass-button"
                        :aria-expanded="desktopMoreVisible"
                        aria-haspopup="menu"
                        aria-label="更多"
                        title="更多"
                    >
                        <MoreHorizontal class="h-5 w-5" />
                    </button>
                    <template #dropdown>
                        <el-dropdown-menu class="viewer-more-menu">
                          <template v-for="(group, groupIndex) in menuGroups" :key="group.id">
                            <template v-for="(action, actionIndex) in group.actions" :key="action.command">
                            <div v-if="action.command === 'processing'" class="px-1" :class="{ 'viewer-menu-break': groupIndex && actionIndex === 0 }" @click.stop>
                                <el-popover
                                    v-model:visible="processingMenuVisible"
                                    placement="left-start"
                                    trigger="click"
                                    :width="220"
                                    :disabled="!canProcessCurrentPhoto"
                                >
                                    <template #reference>
                                        <button
                                            type="button"
                                            data-testid="photo-processing-menu"
                                            class="w-full min-h-8 px-3 py-1.5 flex items-center gap-2 rounded text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 focus-visible:outline-none"
                                            :aria-expanded="processingMenuVisible"
                                            :disabled="action.disabled"
                                            title="为当前照片单独执行任务"
                                        >
                                            <WandSparkles class="w-4 h-4" />
                                            <span class="flex-1 text-left">重新识别</span>
                                            <ChevronLeft class="w-4 h-4" />
                                        </button>
                                    </template>

                                    <div class="space-y-1" data-testid="photo-processing-operations">
                                        <div class="px-2 pb-1 text-xs text-gray-500 dark:text-gray-400">选择要重新执行的任务</div>
                                        <button
                                            v-for="item in photoProcessingOperations"
                                            :key="item.operation"
                                            type="button"
                                            class="w-full min-h-9 px-2 py-1.5 flex items-center gap-2 rounded text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 disabled:cursor-wait disabled:opacity-60 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 focus-visible:outline-none"
                                            :disabled="isPhotoProcessingActive(item.operation)"
                                            @click.stop="startPhotoProcessing(item.operation)"
                                        >
                                            <component :is="item.icon" class="w-4 h-4 shrink-0" />
                                            <span class="flex-1 text-left">{{ item.label }}</span>
                                            <LoaderCircle
                                                v-if="isPhotoProcessingActive(item.operation)"
                                                class="w-4 h-4 animate-spin text-primary-500"
                                            />
                                            <span
                                                v-else-if="photoProcessingStatusLabel(item.operation)"
                                                class="text-xs"
                                                :class="photoProcessingStatusClass(item.operation)"
                                            >
                                                {{ photoProcessingStatusLabel(item.operation) }}
                                            </span>
                                        </button>
                                    </div>
                                </el-popover>
                            </div>
                            <el-dropdown-item
                                v-else
                                :command="action.command"
                                :disabled="action.disabled"
                                :class="{ 'viewer-menu-break': groupIndex && actionIndex === 0, 'viewer-menu-danger': group.id === 'danger' }"
                            >
                                <component :is="action.icon" class="w-4 h-4 shrink-0" />
                                <span class="flex-1">{{ action.label }}</span>
                                <kbd v-if="action.shortcut" class="viewer-menu-shortcut" aria-hidden="true">{{ action.shortcut }}</kbd>
                            </el-dropdown-item>
                            </template>
                          </template>
                        </el-dropdown-menu>
                    </template>
                </el-dropdown>
            </div>
        </div>
      </div>
      </Transition>

      <!-- Feature pages can add compact contextual information without forking the lightbox. -->
      <slot name="context-overlay"></slot>

      <section v-if="(showFaces || selectedPhotoFace) && canShowFaces && !isEditing && !showOCR && controlsVisible"
        class="viewer-people-panel ts-surface fixed left-1/2 z-[103] -translate-x-1/2 p-3 shadow-lg"
        aria-label="人物标记" @click.stop @mousedown.stop @touchstart.stop>
        <template v-if="selectedPhotoFace">
          <div class="flex items-center gap-3">
            <FaceThumbnail :face="selectedPhotoFace" class="h-12 w-12 shrink-0 rounded-xl" />
            <div class="min-w-0 flex-1"><p class="truncate text-sm font-semibold">{{ selectedPhotoFace.identity_name || '未标记的人脸' }}</p><p class="ts-muted mt-1 text-xs">只修改选中的这张脸</p></div>
            <button class="ts-icon-button ts-button-ghost" aria-label="取消选择人脸" @click="selectedPhotoFace = null"><X class="h-4 w-4" /></button>
          </div>
          <div v-if="allowAddToPerson" class="mt-3 flex gap-2">
            <button class="ts-button ts-button-primary flex-1" :disabled="isAddingPerson" @click="showPersonSelector = true">{{ selectedPhotoFace.identity_id ? '更正人物' : '标记人物' }}</button>
            <button v-if="selectedPhotoFace.identity_id" class="ts-button ts-button-secondary" :disabled="isAddingPerson" @click="saveFaceIdentity(null)">移除标记</button>
          </div>
          <button v-if="allowAddToPerson" type="button" class="ts-button ts-button-secondary mt-2 w-full"
            :disabled="isAddingPerson" @click="openSimilarFaces"><ScanSearch class="h-4 w-4" />查找相似人脸 · 批量更正</button>
        </template>
        <p v-else-if="facesLoading" class="ts-muted text-sm" role="status">正在读取人脸…</p>
        <div v-else-if="facesError" class="flex items-center gap-3"><p class="ts-muted flex-1 text-sm">人脸信息加载失败</p><button class="ts-button ts-button-secondary" @click="loadPhotoFaces">重试</button></div>
        <div v-else-if="!photoFaces.some(face => face.face_rect?.length === 4)"><p class="text-sm">还没有检测到可标记的人脸</p><button v-if="canProcessCurrentPhoto" class="ts-button ts-button-secondary mt-2 w-full" :disabled="isPhotoProcessingActive('RECOGNIZE_FACE')" @click="startPhotoProcessing('RECOGNIZE_FACE')">{{ isPhotoProcessingActive('RECOGNIZE_FACE') ? '正在识别人脸…' : '识别当前照片的人脸' }}</button></div>
        <p v-else class="ts-muted text-xs leading-5"><span class="font-medium">点击脸框查看或修改人物</span></p>
      </section>

      <!-- Photo Editor (replaces viewer when editing) -->
      <PhotoEditor
        v-if="isEditing && image"
        :image-url="image.url"
        :image-width="image.width"
        :image-height="image.height"
        @save="handleEditorSave"
        @cancel="exitEditMode"
      />

      <!-- Main Image Area (hidden when editing) -->
      <div v-else class="viewer-stage flex-1 relative flex items-center justify-center h-full overflow-hidden group">
        <!-- 暗房自适应色彩投射光晕：提取当前影像微光漫射于画框后方 -->
        <div v-if="image && !isCurrentVideo && !panoramaActive" class="viewer-ambient-halo pointer-events-none" aria-hidden="true">
          <img :key="`halo-${image.id}`" :src="adjacentPreviewSrc(image)" alt="" />
        </div>

        <!-- Navigation -->
        <button
            v-if="hasPrev && controlsVisible"
            @click.stop="prev"
            aria-label="上一张照片"
            :class="panoramaActive ? 'flex' : 'hidden md:flex'"
            class="absolute left-4 z-[101] w-12 h-12 items-center justify-center rounded-full transition-all p-0"
        >
            <ChevronLeft class="w-8 h-8" />
        </button>
        <button
            v-if="hasNext && controlsVisible"
            @click.stop="next"
            aria-label="下一张照片"
            :class="panoramaActive ? 'flex' : 'hidden md:flex'"
            class="absolute right-4 z-[101] w-12 h-12 items-center justify-center rounded-full transition-all p-0"
        >
            <ChevronRight class="w-8 h-8" />
        </button>


        <div
          ref="mediaViewport"
          data-testid="photo-lightbox-media"
          class="photo-lightbox-media relative w-full h-full flex items-center justify-center overflow-hidden touch-none"
          @click.stop="handleMediaTap"
          @dblclick.stop="handleMediaDoubleClick"
          @wheel.prevent="handleWheel"
          @touchstart="startTouch"
        >
          <div
            data-testid="photo-lightbox-track"
            class="absolute inset-y-0 left-0 flex h-full will-change-transform"
            style="width: 300%"
            :style="swipeTrackStyle"
          >
            <div class="h-full flex items-center justify-center" style="width: 33.333333%">
              <img
                v-if="previousImage"
                :key="previousImage.id + ':' + adjacentPreviewSrc(previousImage)"
                :src="adjacentPreviewSrc(previousImage)"
                class="block w-full h-full object-contain pointer-events-none select-none"
                draggable="false"
                decoding="async"
                alt=""
              />
            </div>

            <div class="relative h-full flex items-center justify-center overflow-hidden" style="width: 33.333333%">
              <PanoramaViewer ref="panoramaViewerRef" v-if="visible && image && isPanoramaPhoto && !isEditing" :key="image.id + image.url + panoramaRevision" :photo-id="image.id" class="z-20" @active="panoramaActive = $event" @state="panoramaState = $event" @tap="handleMediaTap" />
              <div
                v-if="image && (!image.file_type || image.file_type === 'image' || image.file_type === 'live_photo')"
                :key="image.id"
                class="relative w-full h-full origin-center select-none flex items-center justify-center"
                :class="{ 'transition-transform duration-200 ease-out': !isDragging && !isPinching }"
                :style="{ transform: `translate(${translateX}px, ${translateY}px) scale(${scale})` }"
                @mousedown="startDrag"
              >
                <!-- Keep the target photo visible while its original loads. -->
                <img
                  v-if="!currentImageLoaded && displayImageSrc !== adjacentPreviewSrc(image)"
                  :key="image.id + ':preview:' + adjacentPreviewSrc(image)"
                  data-testid="photo-lightbox-preview"
                  :src="adjacentPreviewSrc(image)"
                  class="absolute inset-0 w-full h-full object-contain pointer-events-none select-none"
                  draggable="false"
                  alt=""
                />
                <!-- Image Wrapper for Correct Overlay Positioning -->
                <div class="relative flex justify-center items-center h-full">
                    <img
                        :key="image.id + ':' + displayImageSrc"
                        ref="imageRef"
                        data-testid="photo-lightbox-current-image"
                        :src="displayImageSrc"
                        @load="onCurrentImageLoad"
                        class="block w-full h-full object-contain pointer-events-none"
                        draggable="false"
                    />
                    
                    <PhotoFaceOverlay v-if="canShowFaces && !showOCR && !isPlayingLive"
                      :faces="photoFaces" :image-element="imageRef" :loaded="currentImageLoaded"
                      :selected-id="selectedPhotoFace?.id ?? null" :zoom="scale" :reveal-all="showFaces" />

                    <!-- Face Highlight Overlay -->
                    <div 
                        v-if="!showFaces && highlightedFace && faceBoxStyle"
                        class="absolute rounded-full border-2 border-primary-400 z-20 pointer-events-none"
                        :style="faceBoxStyle"
                    >
                         <div class="viewer-image-label absolute -top-8 left-0 text-xs px-2 py-1 rounded whitespace-nowrap flex items-center gap-1">
                            <span class="font-bold">{{ highlightedFaceName }}</span>
                            <span v-if="highlightedFaceConfidence" class="text-yellow-400">
                                {{ highlightedFaceConfidence }}% {{ highlightedFaceRecognitionConfidence }}%
                            </span>
                        </div>
                    </div>

                    <!-- OCR Live Text & Highlight Overlay -->
                    <PhotoTextOverlay
                        v-if="ocrRecords.length > 0 && !isPlayingLive && !showFaces && !selectedPhotoFace"
                        ref="ocrOverlayRef"
                        :records="ocrRecords"
                        :image-element="imageRef"
                        :loaded="currentImageLoaded"
                        :zoom="scale"
                        :reveal-all="showOCR"
                        :highlighted-id="highlightedOCR?.id ?? null"
                        @select-record="onOCRRecordClick"
                        @selection-change="hasOCRSelection = $event"
                    />

                    <!-- Live Photo Video Overlay -->
                    <video
                        v-if="isPlayingLive"
                        ref="liveVideoRef"
                        :key="image.id"
                        class="live-photo-video absolute inset-0 w-full h-full object-contain z-10 pointer-events-none transition-opacity duration-200"
                        :class="isLiveVideoVisible ? 'opacity-100' : 'opacity-0'"
                        :style="videoStyle"
                        autoplay
                        preload="auto"
                        playsinline
                        x5-playsinline
                        webkit-playsinline
                        controlslist="nodownload noplaybackrate nofullscreen"
                        disablepictureinpicture
                        :loop="false"
                        @playing="onLivePlaying"
                        @ended="onLiveEnded"
                        @error="onLiveError"
                        @loadedmetadata="onVideoLoaded"
                    >
                        <source :src="image.live_photo_video_url" :type="privateMedia ? undefined : 'video/mp4'" />
                    </video>
                </div>
              </div>

              <div
                v-else-if="image && image.file_type === 'video'"
                data-testid="photo-lightbox-video"
                class="viewer-video relative w-full h-full flex items-center justify-center"
                @click.stop
              >
                <div ref="videoPlayer" class="w-full h-full"></div>
              </div>
            </div>

            <div class="h-full flex items-center justify-center" style="width: 33.333333%">
              <img
                v-if="nextImage"
                :key="nextImage.id + ':' + adjacentPreviewSrc(nextImage)"
                :src="adjacentPreviewSrc(nextImage)"
                class="block w-full h-full object-contain pointer-events-none select-none"
                draggable="false"
                decoding="async"
                alt=""
              />
            </div>
          </div>

          <button
            v-if="image && image.file_type === 'live_photo' && (!privateMedia || image.has_live_video) && controlsVisible"
            data-testid="photo-lightbox-live-badge"
            type="button"
            :aria-label="isPlayingLive ? '暂停实况照片' : '播放实况照片'"
            :aria-pressed="isPlayingLive"
            class="viewer-live-badge absolute left-4 md:left-8 z-[101] cursor-pointer"
            @click.stop="toggleLivePlayback"
          >
            <span class="viewer-image-label flex items-center gap-1 rounded-full px-2 py-1 transition-colors">
              <span class="icon-[tabler--live-photo] w-4 h-4" :class="{ 'animate-spin': isPlayingLive }"></span>
              <span class="text-xs font-medium">LIVE</span>
            </span>
          </button>
        </div>
      </div>

      <!-- Top Bar (Mobile)：左上角拍摄时间与地点，右上角合并为单一功能入口 -->
      <Transition name="viewer-controls">
        <div
          v-if="!isEditing && controlsVisible"
          data-testid="photo-lightbox-mobile-toolbar"
          ref="mobileToolbar"
          class="mobile-viewer-toolbar md:hidden fixed top-0 left-0 right-0 z-[102] flex justify-between gap-2 pointer-events-none"
        >
          <div class="flex items-start gap-1 min-w-0">
            <BackButton class="viewer-close pointer-events-auto" @click.stop="close" />
            <div class="viewer-caption min-w-0 pt-0.5 leading-tight">
              <div class="text-sm font-medium truncate">{{ captureDateText || image?.filename || '照片' }}</div>
              <div v-if="captureTimeText || captureLocationText" class="flex items-center gap-1 min-w-0">
                <span v-if="captureTimeText" class="shrink-0">{{ captureTimeText }}</span>
                <template v-if="captureLocationText">
                  <span v-if="captureTimeText" class="opacity-50 shrink-0">·</span>
                  <MapPin class="w-3 h-3 shrink-0" />
                  <span class="truncate">{{ captureLocationText }}</span>
                </template>
              </div>
            </div>
          </div>

          <div class="viewer-mobile-tools viewer-chrome-pill flex pointer-events-auto shrink-0">
            <button class="ts-glass-button" aria-label="照片信息" :aria-expanded="showSidebar" @click.stop="toggleSidebar"><Info class="h-5 w-5" /></button>
          </div>
        </div>
      </Transition>

      <Transition name="viewer-thumbnails">
        <div
          v-if="!isEditing && !isCurrentVideo && controlsVisible && thumbnailWindow.length > 0 && (!showSidebar || isMobileDetailsDragging || isMobileDetailsSettling)"
          data-testid="photo-lightbox-thumbnails"
          class="viewer-thumbnail-layer fixed inset-x-0 bottom-0 z-[102] flex justify-center px-3 pt-8 pb-[calc(0.75rem+var(--ts-safe-area-bottom))] pointer-events-none"
          @click.stop
        >
          <div ref="thumbnailStrip" class="photo-thumbnail-strip flex max-w-full items-center gap-2 overflow-x-auto px-1 py-1 pointer-events-auto">
            <button
              v-for="entry in thumbnailWindow"
              :key="entry.item.id"
              type="button"
              :data-photo-index="entry.index"
              class="h-12 w-12 sm:h-14 sm:w-14 shrink-0 overflow-hidden rounded-md border-2 transition-all focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 focus-visible:outline-none"
              :aria-current="entry.index === resolvedCurrentIndex ? 'true' : undefined"
              :aria-label="`查看第 ${entry.index + 1} 张照片`"
              @click.stop="navigateToIndex(entry.index)"
            >
              <img :src="entry.item.thumbnail || entry.item.preview || entry.item.url" class="h-full w-full object-cover" alt="" />
            </button>
          </div>
        </div>
      </Transition>

      <!-- Bottom Actions (Mobile)：最常用的几个操作，参考系统相册。位于缩略图条下方 -->
      <Transition name="viewer-dock">
        <div
          v-if="mobileDockVisible"
          data-testid="photo-lightbox-mobile-actions"
          class="mobile-viewer-dock md:hidden fixed bottom-0 left-0 right-0 z-[103] pt-2"
          @click.stop
        >
          <div class="viewer-action-pill viewer-chrome-pill flex items-center">
            <button v-if="isPanoramaPhoto" type="button" class="ts-glass-button" :class="{ 'ts-is-pressed': panoramaActive }" :disabled="panoramaState.busy" :aria-pressed="panoramaActive" :aria-label="panoramaActive ? '切换平面查看' : '切换360°全景查看'" @click.stop="panoramaViewerRef?.toggleMode()"><Globe2 class="h-5 w-5" /></button>
            <button class="ts-glass-button" aria-label="下载" @click.stop="downloadImage"><Download class="h-5 w-5" /></button>
            <button v-if="privateMedia" class="ts-glass-button" aria-label="查看元数据" :aria-expanded="showSidebar" @click.stop="toggleSidebar"><Info class="h-5 w-5" /></button>
            <button v-if="canShowFaces" type="button" class="ts-glass-button" :class="{ 'ts-is-pressed': showFaces }" :aria-pressed="showFaces" :aria-label="showFaces ? '隐藏人物' : '显示人物'" @click.stop="toggleFaces"><ScanFace class="h-5 w-5" /></button>
            <button v-if="allowEdit && isStillImage" class="ts-glass-button" aria-label="编辑" @click.stop="enterEditMode"><Pencil class="h-5 w-5" /></button>
            <button v-if="menuGroups.length" data-testid="photo-lightbox-mobile-more" class="ts-glass-button" aria-label="更多功能" :aria-expanded="showMobileMenu" @click.stop="openMobileMenu"><MoreHorizontal class="h-5 w-5" /></button>
          </div>
        </div>
      </Transition>

      <!-- 更多功能面板（Mobile）：承接右上角合并入口 -->
      <Transition name="sheet">
        <div v-if="showMobileMenu" class="md:hidden fixed inset-0 z-[104]" data-testid="photo-lightbox-mobile-sheet" @click.stop="closeMobileMenu">
          <div class="absolute inset-0 bg-[var(--ts-color-overlay)] backdrop-blur-[2px]"></div>
          <div
            class="sheet-panel absolute"
            @click.stop
          >
            <div class="viewer-menu-header"><h2>更多</h2><button class="ts-icon-button ts-button-ghost" aria-label="关闭更多功能" @click.stop="closeMobileMenu"><X class="h-5 w-5" /></button></div>

            <div v-for="group in menuGroups" :key="group.id" class="viewer-menu-section">
              <div :class="group.id === 'danger' ? 'flex' : 'viewer-menu-grid grid grid-cols-4 gap-x-1'">
                <button
                  v-for="action in group.actions"
                  :key="action.command"
                  type="button"
                  :class="group.id === 'danger' ? 'viewer-menu-danger w-full flex items-center gap-2 rounded-xl px-3 py-2 text-sm' : 'flex flex-col items-center gap-1 rounded-xl px-1 py-1 text-[11px] leading-tight'"
                  :aria-expanded="action.command === 'processing' ? showMobileProcessing : undefined"
                  :disabled="action.disabled"
                  @click.stop="action.command === 'processing' ? showMobileProcessing = !showMobileProcessing : runMobileAction(() => handleCommand(action.command))"
                >
                  <component :is="action.icon" class="h-5 w-5 shrink-0" />
                  <span>{{ action.label }}</span>
                </button>
              </div>
                <!-- 重新识别的二级列表就地展开，避免再叠一层弹窗 -->
                <Transition name="fade">
                  <div v-if="group.id === 'manage' && showMobileProcessing && canProcessCurrentPhoto" data-testid="photo-lightbox-mobile-processing" class="mt-3 pt-3 border-t ts-divider space-y-1">
                    <button
                      v-for="item in photoProcessingOperations"
                      :key="item.operation"
                      class="w-full min-h-10 px-2 flex items-center gap-3 rounded-lg text-sm active:bg-[var(--ts-journal-active)] disabled:opacity-50 bg-transparent"
                      :disabled="isPhotoProcessingActive(item.operation)"
                      @click.stop="startPhotoProcessing(item.operation)"
                    >
                      <component :is="item.icon" class="w-4 h-4 shrink-0" />
                      <span class="flex-1 text-left">{{ item.label }}</span>
                      <LoaderCircle v-if="isPhotoProcessingActive(item.operation)" class="w-4 h-4 animate-spin text-primary-600 dark:text-primary-400" />
                      <span v-else-if="photoProcessingStatusLabel(item.operation)" class="text-xs" :class="photoProcessingStatusClass(item.operation)">
                        {{ photoProcessingStatusLabel(item.operation) }}
                      </span>
                    </button>
                  </div>
                </Transition>
            </div>
          </div>
        </div>
      </Transition>

      <!-- Sidebar (Metadata) — hidden in edit mode -->
      <PhotoMetadataSidebar
        v-if="!isEditing"
        :visible="showSidebar"
        :image="image"
        :metadata="metadata"
        :loading="loading"
        :allow-edit="allowEdit"
        :allow-delete="allowDelete"
        :force-open-location-edit="forceOpenLocationEdit"
        :mobile-progress="mobileDetailsProgress"
        :mobile-dragging="isMobileDetailsDragging"
        :mobile-settling="isMobileDetailsSettling"
        @close="closeDetails"
        @mobile-drag-start="startDetailsSheetDrag"
        @mobile-drag-move="moveDetailsSheetDrag"
        @mobile-drag-end="endDetailsSheetDrag"
        @update="handleSidebarUpdate"
        @delete="handleDelete"
        @highlight-face="handleHighlightFace"
      >
        <template v-if="!privateMedia && image" #actions>
          <button type="button" class="ts-button ts-button-ghost" @click.stop="handleCommand('viewDescription')">
            <Sparkles class="h-4 w-4" /> 查看 AI 分析结果
          </button>
        </template>
      </PhotoMetadataSidebar>

      <!-- OCR Panel (Separate) — hidden in edit mode -->
      <PhotoOCRPanel
        v-if="!isEditing"
        :visible="showOCR"
        :loading="ocrLoading"
        :records="ocrRecords"
        :highlighted-record="highlightedOCR"
        @close="showOCR = false"
        @click-record="onOCRRecordClick"
      />

      <!-- First-launch shortcut hint toast -->
      <!-- <Transition name="fade">
        <div
          v-if="!isEditing && showShortcutHint"
          class="viewer-image-label fixed bottom-6 left-1/2 -translate-x-1/2 z-[103] rounded-lg px-4 py-2 text-sm pointer-events-none select-none"
        >
          <span class="text-primary-500 font-medium">←/→</span> 切换 ·
          <span class="text-primary-500 font-medium">+/-</span> 缩放 ·
          <span class="text-primary-500 font-medium">I</span> 信息 ·
          <span class="text-primary-500 font-medium">D</span> 下载 ·
          <span class="text-primary-500 font-medium">Del</span> 删除 ·
          <span class="text-primary-500 font-medium">?</span> 查看全部
        </div>
      </Transition> -->

      <!-- Shortcut help panel -->
      <el-dialog
        v-model="showShortcutHelp"
        :show-close="false"
        align-center
        class="shortcut-help-dialog"
        append-to-body
        width="auto"
        @opened="shortcutHelpOpened = true"
        @closed="shortcutHelpOpened = false"
      >
        <template #header>
          <div class="text-lg font-semibold text-gray-900 dark:text-gray-100">键盘快捷键</div>
        </template>
        <div class="grid grid-cols-1 md:grid-cols-3 gap-x-8 gap-y-4 text-sm">
          <!-- Navigation -->
          <div>
            <h4 class="text-gray-500 dark:text-gray-400 font-medium mb-2 text-xs uppercase tracking-wider">导航</h4>
            <div class="space-y-1.5">
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">上一张 / 下一张</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">←</kbd><span class="text-gray-400 dark:text-gray-500">/</span><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">→</kbd></div></div>
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">下一张</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">Space</kbd></div></div>
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">关闭灯箱</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">Esc</kbd></div></div>
            </div>
          </div>
          <!-- Zoom -->
          <div>
            <h4 class="text-gray-500 dark:text-gray-400 font-medium mb-2 text-xs uppercase tracking-wider">缩放</h4>
            <div class="space-y-1.5">
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">放大</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">+</kbd><span class="text-gray-400 dark:text-gray-500">/</span><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">=</kbd></div></div>
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">缩小</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">-</kbd><span class="text-gray-400 dark:text-gray-500">/</span><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">_</kbd></div></div>
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">重置缩放</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">0</kbd></div></div>
            </div>
          </div>
          <!-- Edit -->
          <div v-if="allowEdit || allowDelete">
            <h4 class="text-gray-500 dark:text-gray-400 font-medium mb-2 text-xs uppercase tracking-wider">编辑</h4>
            <div class="space-y-1.5">
              <div v-if="allowEdit" class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">进入编辑</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">E</kbd></div></div>
              <div v-if="allowDelete" class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">删除图片</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">Del</kbd></div></div>
            </div>
          </div>
          <!-- Media -->
          <div>
            <h4 class="text-gray-500 dark:text-gray-400 font-medium mb-2 text-xs uppercase tracking-wider">媒体</h4>
            <div class="space-y-1.5">
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">下载图片</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">D</kbd></div></div>
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">查看原图</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">Shift+O</kbd></div></div>
            </div>
          </div>
          <!-- Info -->
          <div>
            <h4 class="text-gray-500 dark:text-gray-400 font-medium mb-2 text-xs uppercase tracking-wider">信息</h4>
            <div class="space-y-1.5">
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">元数据侧栏</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">I</kbd><span class="text-gray-400 dark:text-gray-500">/</span><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">M</kbd></div></div>
              <div class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">文字识别</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">O</kbd></div></div>
            </div>
          </div>
          <!-- Organize -->
          <div v-if="allowAddToAlbum || allowAddToPerson || allowMoveToFolder">
            <h4 class="text-gray-500 dark:text-gray-400 font-medium mb-2 text-xs uppercase tracking-wider">整理</h4>
            <div class="space-y-1.5">
              <div v-if="allowAddToAlbum" class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">添加到相册</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">A</kbd></div></div>
              <div v-if="allowAddToPerson" class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">添加到人物</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">P</kbd></div></div>
              <div v-if="allowMoveToFolder" class="flex items-center justify-between gap-3"><span class="text-gray-600 dark:text-gray-300">移动到目录</span><div class="flex gap-1"><kbd class="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 text-xs font-mono border border-gray-200 dark:border-gray-700">F</kbd></div></div>
            </div>
          </div>
        </div>
      </el-dialog>

      <PersonSelector
        v-if="!isEditing"
        v-model:visible="showPersonSelector"
        :title="selectedPhotoFace ? '标记选中的人脸' : '添加到人物相册'"
        :submitting="isAddingPerson"
        @select="handlePersonSelected"
      />

      <SimilarFacesDialog v-if="batchFaceReference && !isEditing" v-model:visible="showSimilarFaces"
        :reference="batchFaceReference" @applied="handleBatchFacesUpdated" />

      <ResponsiveDialog v-model="showDescription" title="AI 智能分析" max-width="38rem">
        <div v-loading="descriptionLoading" class="analysis-content min-h-40">
          <div v-if="imageDescription" class="space-y-4">
            <section v-if="imageDescription.narrative || imageDescription.description" class="ts-surface p-4 space-y-3">
              <p v-if="imageDescription.narrative" class="text-base font-semibold leading-7">{{ imageDescription.narrative }}</p>
              <p v-if="imageDescription.description" class="text-sm leading-7 text-gray-600 dark:text-gray-300">{{ imageDescription.description }}</p>
            </section>
            <div class="grid grid-cols-2 gap-3">
              <div v-if="imageDescription.memory_score != null" class="ts-surface p-4"><p class="text-xs text-gray-500 dark:text-gray-400">回忆值</p><p class="mt-2 text-xl font-semibold">{{ Number(imageDescription.memory_score).toFixed(1) }}</p></div>
              <div v-if="imageDescription.quality_score != null" class="ts-surface p-4"><p class="text-xs text-gray-500 dark:text-gray-400">质量分</p><p class="mt-2 text-xl font-semibold">{{ Number(imageDescription.quality_score).toFixed(1) }}</p></div>
            </div>
            <section v-if="imageDescription.tags?.length" class="ts-surface p-4"><h3 class="mb-3 text-sm font-semibold">画面标签</h3><div class="flex flex-wrap gap-2"><span v-for="tag in imageDescription.tags" :key="tag" class="analysis-tag">{{ tag }}</span></div></section>
            <section v-if="imageDescription.reason" class="ts-surface p-4"><h3 class="mb-2 text-sm font-semibold">评分理由</h3><p class="text-sm leading-7 text-gray-600 dark:text-gray-300">{{ imageDescription.reason }}</p></section>
          </div>
          <p v-else-if="!descriptionLoading" class="py-8 text-center text-gray-500 dark:text-gray-400">暂无描述信息</p>
        </div>
      </ResponsiveDialog>

    </div>
  </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import BackButton from '@/components/ui/BackButton.vue'
import { ref, watch, computed, onUnmounted, nextTick, onMounted, defineAsyncComponent, type Component } from 'vue'
import {
    X, ChevronLeft, ChevronRight, ZoomIn, ZoomOut, Download, FolderPlus, Info, Globe2, RotateCcw,
    ImagePlus, ScanSearch,
    ScanText,
    MoreHorizontal, LockKeyhole,
    Image as ImageIcon,
    Trash2,
    Aperture,
    Maximize2,
    Focus,
    UserPlus,
    FileText,
    FolderOutput,
    Pencil,
    MapPin,
    WandSparkles,
    ScanFace,
    Tags,
    Sparkles,
    Binary,
    LoaderCircle,
    History,
    Film } from 'lucide-vue-next'
// xgplayer 体积大（~数百 KB），且只在查看视频时需要，故改为按需动态导入；
// 这里仅保留类型，运行时在 initPlayer 内 await import('xgplayer')。
import type Player from 'xgplayer'
import { albumService } from '@/api/album'
import { ocrApi, type OCRRecord } from '@/api/ocr'
import { faceApi, type PhotoFace } from '@/api/face'
import PhotoFaceOverlay from './PhotoFaceOverlay.vue'
import PhotoTextOverlay from './PhotoTextOverlay.vue'
import FaceThumbnail from './FaceThumbnail.vue'
const SimilarFacesDialog = defineAsyncComponent(() => import('./SimilarFacesDialog.vue'))
import { containFaceCircle } from '@/utils/photoFaces'
import { tasksApi, type PhotoProcessingOperation } from '@/api/tasks'
import type { PhotoMetadata, AlbumImage, CoverPhotoInfo } from '@/types/album'
import { ElMessageBox, ElMessage, useZIndex } from 'element-plus'
import { nextDialogZIndex } from '@/utils/pickerDate'
import PhotoMetadataSidebar from './PhotoMetadataSidebar.vue'
import PhotoOCRPanel from './PhotoOCRPanel.vue'
import PersonSelector from './PersonSelector.vue'
// PhotoEditor 依赖 fabric（~数百 KB），只在用户点击编辑时才需要，异步化以延迟加载。
const PanoramaViewer = defineAsyncComponent(() => import('./PanoramaViewer.vue'))
const panoramaActive = ref(false)
const panoramaViewerRef = ref<{
    zoomIn: () => void; zoomOut: () => void; resetView: () => void
    toggleMode: () => void; toggleHigh: () => void; toggleFullscreen: () => void
} | null>(null)
const panoramaState = ref({ available: false, busy: false, high: false, allowHigh: false })
const refreshedPanorama = ref<{ photoId: string; projection: string | null } | null>(null)
const panoramaRevision = ref(0)
const isPanoramaPhoto = computed(() => props.image?.file_type === 'image' && !!(
    refreshedPanorama.value?.photoId === props.image.id
        ? refreshedPanorama.value.projection
        : props.image.panorama_projection
))
const PhotoEditor = defineAsyncComponent(() => import('./PhotoEditor.vue'))
import { useHotkeys, type HotkeyDef } from '@/composables/useHotkeys'
import ResponsiveDialog from './ui/ResponsiveDialog.vue'
import { useOverlayStack } from '@/composables/useOverlayStack'
import { useModalScrollLock } from '@/composables/useModalScrollLock'
import { locationService } from '@/api/location'
import { originalFileUrl } from '@/utils/mediaUrl'
import { useOriginalPhoto } from '@/composables/useOriginalPhoto'
import { useResizeObserver } from '@vueuse/core'
import { constrainPhotoPan, zoomPhotoAt } from '@/utils/photoZoom'
import { useRouter } from 'vue-router'
import { privacyApi } from '@/api/privacy'
import { useDataRevisionStore } from '@/stores/dataRevisionStore'
import { usePrivacyStore } from '@/stores/privacy'
import { useUserStore } from '@/stores/user'


interface Props {
    initialDetails?: boolean
    privateMedia?: boolean
    metadataLoader?: (id: string) => Promise<PhotoMetadata>
    originalLoader?: (id: string, signal?: AbortSignal) => Promise<Blob>
    visible: boolean
    image: AlbumImage | null
    images?: AlbumImage[]
    currentIndex?: number
    hasPrev?: boolean
    hasNext?: boolean
    allowEdit?: boolean
    allowDelete?: boolean
    allowAddToAlbum?: boolean
    allowAddToPerson?: boolean
    allowMoveToFolder?: boolean
    confirmDelete?: boolean
    deleteTitle?: string
    deleteMessage?: string
}

const props = withDefaults(defineProps<Props>(), {
    images: () => [],
    currentIndex: -1,
    allowEdit: false,
    allowDelete: false,
    allowAddToAlbum: false,
    allowAddToPerson: true,
    allowMoveToFolder: false,
    confirmDelete: true,
    deleteTitle: '删除确认',
    deleteMessage: '确定要删除这张照片吗？删除后将移入回收站，可稍后恢复。'
})
const router = useRouter()
const userStore = useUserStore()
const privacy = usePrivacyStore()
const movingToPrivate = ref(false)
const canMoveToPrivate = computed(() => Boolean(!props.privateMedia && userStore.token && props.image && !props.image.deleted_at && (
    !props.image.ownerId || props.image.ownerId === userStore.userInfo?.id
)))
const canSetDailyFrame = computed(() => !!props.image && props.image.hasPhotoTime !== false)

const { showOriginal, displayImageSrc: defaultImageSrc, toggleOriginal } = useOriginalPhoto(props)
const privateOriginal = ref('')
watch([() => props.visible, () => props.image?.id, showOriginal], ([visible, id, original], _, onCleanup) => {
    const loader = props.originalLoader
    if (!visible || !id || !original || !loader || props.image?.file_type === 'video') return
    const request = new AbortController()
    onCleanup(() => {
        request.abort()
        if (privateOriginal.value) URL.revokeObjectURL(privateOriginal.value)
        privateOriginal.value = ''
    })
    void loader(id, request.signal).then(blob => {
        if (!request.signal.aborted && blob.type.startsWith('image/')) {
            privateOriginal.value = URL.createObjectURL(blob)
        }
    }).catch(() => {
        if (!request.signal.aborted) ElMessage.error('原图加载失败')
    })
}, { immediate: true })
const displayImageSrc = computed(() => privateOriginal.value || defaultImageSrc.value)
const currentImageLoaded = ref(false)
watch([() => props.image?.id, displayImageSrc], () => {
    currentImageLoaded.value = false
}, { flush: 'sync' })
const isEditing = ref(false)
const controlsVisible = ref(true)
const showFaces = ref(false)
const photoFaces = ref<PhotoFace[]>([])
const selectedPhotoFace = ref<PhotoFace | null>(null)
const showSimilarFaces = ref(false)
const batchFaceReference = ref<PhotoFace | null>(null)
const facesLoading = ref(false)
const facesError = ref(false)
let facesRequest = 0
let facesLoadTimer: ReturnType<typeof setTimeout> | null = null
const desktopMoreVisible = ref(false)
const mediaViewport = ref<HTMLElement | null>(null)
const mobileToolbar = ref<HTMLElement | null>(null)
const mobileToolbarHeight = ref(76)
useResizeObserver(mobileToolbar, () => {
    if (mobileToolbar.value) mobileToolbarHeight.value = mobileToolbar.value.getBoundingClientRect().height
}, { box: 'border-box' })
const thumbnailStrip = ref<HTMLElement | null>(null)
const swipeOffset = ref(0)
const isSwipeAnimating = ref(false)
let swipeAnimationTimer: ReturnType<typeof setTimeout> | null = null
const isPlayingLive = ref(false)
const isLiveVideoVisible = ref(false)
const liveVideoRef = ref<HTMLVideoElement | null>(null)
const videoStyle = ref<Record<string, string>>({})

// Shortcut hint & help state
const SHORTCUT_HINT_KEY = 'trailsnap_seen_shortcut_hint'
const showShortcutHint = ref(false)
let shortcutHintTimer: ReturnType<typeof setTimeout> | null = null
const showShortcutHelp = ref(false)
const shortcutHelpOpened = ref(false)

const toggleShortcutHelp = () => {
  showShortcutHelp.value = !showShortcutHelp.value
  // Permanently dismiss the first-launch hint when user opens the help panel
  if (showShortcutHelp.value && showShortcutHint.value) {
    showShortcutHint.value = false
    localStorage.setItem(SHORTCUT_HINT_KEY, '1')
    if (shortcutHintTimer) {
      clearTimeout(shortcutHintTimer)
      shortcutHintTimer = null
    }
  }
}

const handleEscKey = () => {
  if (showMobileMenu.value) {
    closeMobileMenu()
  } else if (showDescription.value) {
    showDescription.value = false
  } else if (shortcutHelpOpened.value) {
    showShortcutHelp.value = false
  } else if (clearActiveOCRSelection()) {
    return
  } else {
    close()
  }
}

// Register lightbox hotkeys (priority 100, only when visible and not editing)
useHotkeys([
  { key: 'Escape', handler: handleEscKey },
  { key: 'ArrowLeft', handler: () => prev(), when: () => !!props.hasPrev },
  { key: 'ArrowRight', handler: () => next(), when: () => !!props.hasNext },
  { key: ' ', handler: (event) => {
      if (event.target instanceof Element && event.target.closest('[data-face-id]')) handleMediaTap(event)
      else if (event.target instanceof HTMLElement && event.target.closest('.viewer-people-panel button')) event.target.closest<HTMLButtonElement>('button')?.click()
      else next()
    }, when: () => !!props.hasNext },
  { key: '+', handler: () => zoomIn() },
  { key: '=', handler: () => zoomIn() },
  { key: '-', handler: () => zoomOut() },
  { key: '_', handler: () => zoomOut() },
  { key: '0', handler: () => resetZoom() },
  { key: 'i', handler: () => toggleSidebar() },
  { key: 'I', handler: () => toggleSidebar() },
  { key: 'm', handler: () => toggleSidebar() },
  { key: 'M', handler: () => toggleSidebar() },
  { key: 'o', handler: () => toggleOCR() },
  { key: 'O', handler: () => toggleOriginal(), shift: true },
  { key: 'd', handler: () => downloadImage() },
  { key: 'D', handler: () => downloadImage() },
  { key: 'e', handler: () => enterEditMode(), when: () => props.allowEdit && !!props.image && props.image.file_type === 'image' },
  { key: 'E', handler: () => enterEditMode(), when: () => props.allowEdit && !!props.image && props.image.file_type === 'image' },
  { key: 'Delete', handler: () => handleDelete(), when: () => props.allowDelete },
  { key: 'Backspace', handler: () => handleDelete(), when: () => props.allowDelete },
  { key: 'a', handler: () => emit('add-to-album', props.image), when: () => props.allowAddToAlbum },
  { key: 'A', handler: () => emit('add-to-album', props.image), when: () => props.allowAddToAlbum },
  { key: 'p', handler: () => { showPersonSelector.value = true }, when: () => props.allowAddToPerson },
  { key: 'P', handler: () => { showPersonSelector.value = true }, when: () => props.allowAddToPerson },
  { key: 'f', handler: () => emit('transfer', 'move'), when: () => props.allowMoveToFolder },
  { key: 'F', handler: () => emit('transfer', 'move'), when: () => props.allowMoveToFolder },
  { key: 'l', handler: () => { openDetails(); forceOpenLocationEdit.value = true; nextTick(() => { forceOpenLocationEdit.value = false }) }, when: () => props.allowEdit },
  { key: 'L', handler: () => { openDetails(); forceOpenLocationEdit.value = true; nextTick(() => { forceOpenLocationEdit.value = false }) }, when: () => props.allowEdit },
  { key: '?', handler: () => toggleShortcutHelp() },
  { key: 'h', handler: () => toggleShortcutHelp() },
  { key: 'H', handler: () => toggleShortcutHelp() },
], { priority: 100, enabled: () => props.visible && !isEditing.value })

const resolvedCurrentIndex = computed(() => {
    if (props.currentIndex >= 0) return props.currentIndex
    if (!props.image) return -1
    return props.images.findIndex(item => item.id === props.image?.id)
})

const previousImage = computed(() => {
    const index = resolvedCurrentIndex.value
    return index > 0 ? props.images[index - 1] : null
})

const nextImage = computed(() => {
    const index = resolvedCurrentIndex.value
    return index >= 0 && index < props.images.length - 1 ? props.images[index + 1] : null
})

const adjacentPreviewSrc = (item: AlbumImage | null) => item?.preview || item?.thumbnail || item?.url || ''

// 轨道只挂 n±1，连续快划时 n±2 还得现拉，仍会闪一下空白。
// 这里在当前帧稳定（120ms 防抖）且不处于扫描风暴时把 n±1/n±2 预解码进浏览器缓存，
// 快速连按方向键时自动取消中间帧的未完成预取，把全部带宽优先留给当前图。
const prefetchedSrc = new Set<string>()
const activePreloadElements: HTMLImageElement[] = []
let neighborPrefetchTimer: ReturnType<typeof setTimeout> | null = null

const cancelPendingNeighborPrefetches = () => {
    if (neighborPrefetchTimer !== null) {
        clearTimeout(neighborPrefetchTimer)
        neighborPrefetchTimer = null
    }
    while (activePreloadElements.length > 0) {
        const el = activePreloadElements.pop()
        if (el && !el.complete) {
            el.src = ''
        }
    }
}

const prefetchImage = (item: AlbumImage | null | undefined) => {
    if (!item) return
    const src = adjacentPreviewSrc(item)
    if (!src || prefetchedSrc.has(src)) return
    // 长会话里避免无上限增长；照片墙可能有上万张
    if (prefetchedSrc.size > 200) prefetchedSrc.clear()
    const img = new Image()
    img.decoding = 'async'
    img.onload = () => {
        prefetchedSrc.add(src)
        const idx = activePreloadElements.indexOf(img)
        if (idx >= 0) activePreloadElements.splice(idx, 1)
    }
    img.onerror = () => {
        const idx = activePreloadElements.indexOf(img)
        if (idx >= 0) activePreloadElements.splice(idx, 1)
    }
    activePreloadElements.push(img)
    img.src = src
}

watch([resolvedCurrentIndex, () => props.visible], () => {
    cancelPendingNeighborPrefetches()
    if (!props.visible) return
    const index = resolvedCurrentIndex.value
    if (index < 0) return
    neighborPrefetchTimer = setTimeout(() => {
        neighborPrefetchTimer = null
        if (!props.visible || resolvedCurrentIndex.value !== index) return
        const burstActive = Boolean((globalThis as any).__tsIsScanBurstActive?.())
        const offsets = burstActive ? [1, -1] : [1, -1, 2, -2]
        for (const offset of offsets) {
            prefetchImage(props.images[index + offset])
        }
    }, 120)
}, { immediate: true })

const thumbnailWindow = computed(() => {
    const index = resolvedCurrentIndex.value
    if (props.privateMedia || index < 0 || props.images.length < 2) return []
    const start = Math.max(0, index - 3)
    const end = Math.min(props.images.length, index + 4)
    return props.images.slice(start, end).map((item, offset) => ({ item, index: start + offset }))
})

const swipeTrackStyle = computed(() => ({
    transform: `translate3d(calc(-33.333333% + ${swipeOffset.value}px), 0, 0)`,
    transition: isSwipeAnimating.value ? 'transform 240ms cubic-bezier(0.22, 1, 0.36, 1)' : 'none',
}))

// ---------------------------------------------------------------------------
// 移动端布局：左上角时间地点、右上角合并入口、底部常用操作
// ---------------------------------------------------------------------------
const showMobileMenu = ref(false)
const showMobileProcessing = ref(false)

const openMobileMenu = () => {
    showMobileMenu.value = true
    showMobileProcessing.value = false
}

const closeMobileMenu = () => {
    showMobileMenu.value = false
    showMobileProcessing.value = false
}

// 动作执行后收起面板，避免遮挡刚打开的侧栏 / 弹窗
const runMobileAction = (action: () => void) => {
    closeMobileMenu()
    action()
}

const isStillImage = computed(() => !props.image?.file_type || props.image.file_type === 'image')
const canShowFaces = computed(() => !props.privateMedia && !!props.image && (isStillImage.value || props.image.file_type === 'live_photo') && !panoramaActive.value)
const isCurrentVideo = computed(() => props.image?.file_type === 'video')

const mobileDockVisible = computed(() =>
    !isEditing.value
    && controlsVisible.value
    && !!props.image
    && !isCurrentVideo.value
    && (!showSidebar.value || isMobileDetailsDragging.value || isMobileDetailsSettling.value)
)

// 缩略图条与底部操作栏的垂直间距统一在 <style> 的移动端媒体查询里管理
//（操作栏本身是 md:hidden，让位只应发生在移动端，故不能放进无断点的内联类）。

const WEEKDAY_LABELS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

const captureDate = computed(() => {
    const ts = props.image?.photoTime !== undefined
        ? (props.image.photoTime ? new Date(props.image.photoTime).getTime() : NaN)
        : props.image?.hasPhotoTime === true ? NaN : props.image?.timestamp
    if (!ts) return null
    const date = new Date(ts)
    return Number.isNaN(date.getTime()) ? null : date
})

const captureDateText = computed(() => {
    const d = captureDate.value
    if (!d) return ''
    return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${WEEKDAY_LABELS[d.getDay()]}`
})

const captureTimeText = computed(() => {
    const d = captureDate.value
    if (!d) return ''
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
})

const captureLocationText = computed(() => {
    const meta = metadata.value
    // 元数据是异步拉取的，切图瞬间可能还是上一张的，用 photo_id 卡一道
    if (!meta || !props.image || meta.photo_id !== props.image.id) return ''
    const parts = [meta.city || meta.province, meta.district]
        .filter((item): item is string => !!item)
    const unique = parts.filter((item, i) => parts.indexOf(item) === i)
    if (unique.length) return unique.join(' ')
    return meta.address || meta.province || ''
})

watch(resolvedCurrentIndex, async (index) => {
    await nextTick()
    thumbnailStrip.value
        ?.querySelector<HTMLElement>(`[data-photo-index="${index}"]`)
        ?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest', inline: 'center' })
})

const onVideoLoaded = (e: Event) => {
    const video = e.target as HTMLVideoElement
    // Explicitly try to play (handling potential autoplay rejections)
    video.play().catch(err => {
        console.warn("Autoplay failed, trying muted play", err)
        video.muted = true
        video.play().catch(e => console.error("Muted autoplay also failed", e))
    })
}

const toggleLivePlayback = () => {
    isLiveVideoVisible.value = false
    if (isPlayingLive.value) {
        // Stop
        isPlayingLive.value = false
    } else {
        // Play
        showFaces.value = false
        selectedPhotoFace.value = null
        isPlayingLive.value = true
    }
}

const onLivePlaying = () => {
    requestAnimationFrame(() => {
        if (isPlayingLive.value) isLiveVideoVisible.value = true
    })
}

const onLiveEnded = () => {
    isLiveVideoVisible.value = false
    isPlayingLive.value = false
}

const onLiveError = () => {
    isLiveVideoVisible.value = false
    isPlayingLive.value = false
}

const emit = defineEmits(['close', 'delete', 'update', 'prev', 'next', 'select', 'add-to-album', 'transfer', 'moved-to-private'])
const lightboxRoot = ref<HTMLElement | null>(null)
const { nextZIndex } = useZIndex()
const layerZIndex = ref(2000)
let lightboxReturnFocus: HTMLElement | null = null
useModalScrollLock(computed(() => props.visible))
watch(() => props.visible, async (visible) => {
    if (visible) {
        layerZIndex.value = nextDialogZIndex(nextZIndex)
        lightboxReturnFocus = document.activeElement as HTMLElement | null
        await nextTick()
        lightboxRoot.value?.focus({ preventScroll: true })
    } else if (lightboxReturnFocus?.isConnected) {
        lightboxReturnFocus.focus({ preventScroll: true })
        lightboxReturnFocus = null
    }
}, { immediate: true })

// Keep the lightbox in the browser history so the mobile browser/gesture back
// action closes it before Vue Router navigates away from the current page.
const LIGHTBOX_HISTORY_KEY = '__trailsnapPhotoLightbox'
const lightboxHistoryId = `${Date.now()}-${Math.random().toString(36).slice(2)}`
let historyEntryActive = false
let historyBackPending = false
let historyListenerMounted = false
let lightboxHistoryUrl = ''
let pendingTimeCompareRoute: { sceneId: string; photoId: string } | null = null
let pendingDailyFramePhoto: string | null = null
let pendingSimilarPhoto: string | null = null

const isCurrentLightboxHistoryEntry = () =>
    window.history.state?.[LIGHTBOX_HISTORY_KEY] === lightboxHistoryId

const pushLightboxHistoryEntry = () => {
    if (!historyListenerMounted || historyEntryActive) return
    lightboxHistoryUrl = window.location.href
    window.history.pushState(
        { ...(window.history.state ?? {}), [LIGHTBOX_HISTORY_KEY]: lightboxHistoryId },
        '',
        window.location.href,
    )
    historyEntryActive = true
}

const removeLightboxHistoryEntry = () => {
    if (!historyEntryActive || historyBackPending) return
    historyEntryActive = false
    if (isCurrentLightboxHistoryEntry()) window.history.back()
}

const handleHistoryPopState = () => {
    historyBackPending = false
    if (!historyEntryActive) return
    // A nested dialog can consume Back while the lightbox entry is still current.
    if (isCurrentLightboxHistoryEntry()) return

    historyEntryActive = false
    if (props.visible && showOCR.value && window.location.href === lightboxHistoryUrl) {
        showOCR.value = false
        pushLightboxHistoryEntry()
        return
    }
    if (props.visible) emit('close')
    if (pendingSimilarPhoto) {
        const photo = pendingSimilarPhoto
        pendingSimilarPhoto = null
        void router.push({ path: '/search/image', query: { photo } })
    }
    if (pendingDailyFramePhoto) {
        const photo = pendingDailyFramePhoto
        pendingDailyFramePhoto = null
        router.push({ path: '/daily-frame', query: { photo } })
    }
    if (pendingTimeCompareRoute) {
        const target = pendingTimeCompareRoute
        pendingTimeCompareRoute = null
        router.push({ name: 'LocationTimeCompare', params: { sceneId: target.sceneId }, query: { photoId: target.photoId } })
    }
}

// State
const showSidebar = ref(false)
const mobileDetailsProgress = ref(0)
const isMobileDetailsDragging = ref(false)
const isMobileDetailsSettling = ref(false)
const forceOpenLocationEdit = ref(false)
const loading = ref(false)
const metadata = ref<PhotoMetadata | null>(null)
const timeCompareLocationKey = ref<string | null>(null)
const MOBILE_DETAILS_SETTLE_MS = 380
let mobileDetailsSettleTimer: ReturnType<typeof setTimeout> | null = null

const mobileDetailsRootStyle = computed(() => {
    const progress = mobileDetailsProgress.value
    return {
        '--mobile-details-progress': progress.toFixed(4),
        '--mobile-details-photo-y': `${(-18 * progress).toFixed(2)}dvh`,
        '--mobile-details-photo-scale': (1 - 0.22 * progress).toFixed(4),
        '--mobile-details-chrome-opacity': (1 - progress).toFixed(4),
    }
})

// OCR State
const showOCR = ref(false)
const ocrLoading = ref(false)
const ocrRecords = ref<OCRRecord[]>([])
const highlightedOCR = ref<OCRRecord | null>(null)
const hasOCRSelection = ref(false)
const ocrOverlayRef = ref<InstanceType<typeof PhotoTextOverlay> | null>(null)
const loadedOCRPhotoId = ref<string | null>(null)
let ocrRequest = 0
let ocrLoadTimer: ReturnType<typeof setTimeout> | null = null
let ocrDragSuppressCloseUntil = 0

function finishOCRSelectionDrag() {
    window.removeEventListener('mouseup', finishOCRSelectionDrag)
    ocrDragSuppressCloseUntil = performance.now() + 350
    suppressNextTap.value = true
    if (suppressTapTimer) clearTimeout(suppressTapTimer)
    suppressTapTimer = setTimeout(() => { suppressNextTap.value = false }, 350)
}

const clearActiveOCRSelection = (): boolean => {
    if (ocrOverlayRef.value?.clearSelection()) {
        hasOCRSelection.value = false
        return true
    }
    if (hasOCRSelection.value) {
        hasOCRSelection.value = false
        return true
    }
    return false
}

const isOCREventTarget = (target: EventTarget | null, actionOnly = false): boolean => {
    if (!(target instanceof Element)) return false
    const selector = actionOnly ? '[data-ocr-action]' : '[data-ocr-selectable], [data-ocr-action]'
    const el = target.closest<HTMLElement>(selector)
    if (!el) return false
    return actionOnly
        ? el.dataset?.ocrAction !== undefined
        : el.dataset?.ocrSelectable !== undefined || el.dataset?.ocrAction !== undefined
}

const handleShellClick = () => {
    if (performance.now() < ocrDragSuppressCloseUntil) return
    if (clearActiveOCRSelection()) return
    close()
}
const imageRef = ref<HTMLImageElement | null>(null)
const onCurrentImageLoad = async (event: Event) => {
    const image = event.target as HTMLImageElement
    try { await image.decode() } catch { return }
    // A decode for a photo that has since been left must not hide the new preview.
    if (imageRef.value === image) currentImageLoaded.value = true
}

interface PhotoProcessingTracker {
    taskId: string
    photoId: string
    operation: PhotoProcessingOperation
    status: string
}

const processingMenuVisible = ref(false)
const photoProcessingTrackers = ref<Record<string, PhotoProcessingTracker>>({})
let photoProcessingPollTimer: ReturnType<typeof setInterval> | null = null

const photoProcessingOperations = [
    { operation: 'EXTRACT_METADATA' as const, label: '元数据识别', icon: FileText },
    { operation: 'VISUAL_DESCRIPTION' as const, label: 'AI 智能分析', icon: Sparkles },
    { operation: 'RECOGNIZE_FACE' as const, label: '人脸识别', icon: ScanFace },
    { operation: 'OCR' as const, label: '文字识别 OCR', icon: ScanText },
    { operation: 'CLASSIFY_IMAGE' as const, label: '场景分类', icon: Tags },
    { operation: 'IMAGE_EMBEDDING' as const, label: '生成搜索特征', icon: Binary },
]

const canProcessCurrentPhoto = computed(() =>
    !!props.image && props.image.file_type !== 'video'
)

const processingTrackerKey = (photoId: string, operation: PhotoProcessingOperation) =>
    `${photoId}:${operation}`

const currentPhotoProcessingTracker = (operation: PhotoProcessingOperation) => {
    if (!props.image) return undefined
    return photoProcessingTrackers.value[processingTrackerKey(props.image.id, operation)]
}

const isPhotoProcessingActive = (operation: PhotoProcessingOperation) => {
    const status = currentPhotoProcessingTracker(operation)?.status
    return status === 'submitting' || status === 'pending' || status === 'processing'
}

const photoProcessingStatusLabel = (operation: PhotoProcessingOperation) => {
    const status = currentPhotoProcessingTracker(operation)?.status
    if (status === 'completed') return '已完成'
    if (status === 'failed') return '失败'
    return ''
}

const photoProcessingStatusClass = (operation: PhotoProcessingOperation) =>
    currentPhotoProcessingTracker(operation)?.status === 'failed'
        ? 'text-red-500 dark:text-red-400'
        : 'text-green-600 dark:text-green-400'

// Zoom & Pan State
const scale = ref(1)
const translateX = ref(0)
const translateY = ref(0)

const startX = ref(0)
const startY = ref(0)
const initialDistance = ref(0)
const isPinching = ref(false)
let gestureStartedZoomed = false
let multiTouchGesture = false
let lastTouchTap: { time: number; x: number; y: number } | null = null
let lastTouchZoomAt = -Infinity
let mediaTapTimer: ReturnType<typeof setTimeout> | null = null
const touchStartX = ref(0)
const touchStartY = ref(0)
const touchStartTime = ref(0)
const touchDeltaX = ref(0)
const touchDeltaY = ref(0)
const touchGestureAxis = ref<'pending' | 'horizontal' | 'vertical'>('pending')
const detailsDragStartProgress = ref(0)
const detailsDragVelocityY = ref(0)
let detailsDragLastY = 0
let detailsDragLastTime = 0
const suppressNextTap = ref(false)
let suppressTapTimer: ReturnType<typeof setTimeout> | null = null

// Video Player State
const videoPlayer = ref<HTMLElement | null>(null)
const player = ref<Player | null>(null)

const initPlayer = async () => {
    if (videoPlayer.value && props.image) {
        if (player.value) {
            player.value.destroy()
            player.value = null
        }
        // 按需加载 xgplayer 及其样式（首次加载后由浏览器/构建缓存命中）
        const [{ default: XgPlayer }] = await Promise.all([
            import('xgplayer'),
            import('xgplayer/dist/index.min.css'),
        ])
        // 动态导入期间组件可能已卸载或切换了图片，再次校验避免在失效节点上创建播放器
        if (!videoPlayer.value || !props.image) return
        player.value = new XgPlayer({
            el: videoPlayer.value,
            url: props.image.url,
            poster: props.image.thumbnail,
            playsinline: true,
            autoplay: true,
            download: true,
            height: '100%',
            width: '100%',
            fitVideoSize: 'fixHeight',
            videoInit: true, // 初始化显示首帧
            lang: 'zh-cn',
            playbackRate: [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 5], // 倍速
            fluid: false, // 禁止流式布局，让width/height生效
            // 针对移动端的特殊配置
            commonStyle: {
                progressColor: 'var(--theme-primary)',
                playedColor: 'var(--theme-primary)',
            },
            // x5 内核适配
            x5: {
                type: 'h5',
                videoType: 'h5', 
                // orientation: 'landscape' 
            },
            fullscreen: {
                index: 1, // 全屏按钮位置
                rotateFullscreen: false // 旋转全屏
            },
            cssFullscreen: false, // 使用原生全屏
            controls: {
                // Keep progress in its own full-width row, including on mobile.
                mode: 'normal',
                height: 80,
            },
            screenShot: {
                saveImg: true,
                quality: 0.92,
                type: 'image/png',
                format: '.png'
            },
            keyShortcut: true,
            keyShortcutStep: { //设置调整步长
                currentTime: 15, //播放进度调整步长，默认10秒
                volume: 0.2 //音量调整步长，默认0.1
            }
        })
    }
}

const disposePlayer = () => {
    if (player.value) {
        player.value.destroy()
        player.value = null
    }
}

onMounted(() => {
    historyListenerMounted = true
    window.addEventListener('popstate', handleHistoryPopState)
    if (props.visible) pushLightboxHistoryEntry()
})

onUnmounted(() => {
    historyListenerMounted = false
    window.removeEventListener('popstate', handleHistoryPopState)
    removeLightboxHistoryEntry()
    disposePlayer()
    cancelPendingNeighborPrefetches()
    stopDrag()
    stopTouch()
    if (shortcutHintTimer) {
        clearTimeout(shortcutHintTimer)
        shortcutHintTimer = null
    }
    if (suppressTapTimer) clearTimeout(suppressTapTimer)
    if (mediaTapTimer) clearTimeout(mediaTapTimer)
    if (facesLoadTimer) clearTimeout(facesLoadTimer)
    ++facesRequest
    if (ocrLoadTimer) clearTimeout(ocrLoadTimer)
    ++ocrRequest
    window.removeEventListener('mouseup', finishOCRSelectionDrag)
    if (swipeAnimationTimer) clearTimeout(swipeAnimationTimer)
    if (mobileDetailsSettleTimer) clearTimeout(mobileDetailsSettleTimer)
    if (photoProcessingPollTimer) {
        clearInterval(photoProcessingPollTimer)
        photoProcessingPollTimer = null
    }
})

const isDragging = ref(false)
watch(() => props.image, async (newImg, oldImg) => {
    if (mediaTapTimer) clearTimeout(mediaTapTimer)
    lastTouchTap = null
    // 1. Reset State
    if (newImg?.id !== oldImg?.id) {
        refreshedPanorama.value = null
        panoramaActive.value = false
        panoramaState.value = { available: false, busy: false, high: false, allowHigh: false }
    }
    metadata.value = null
    loading.value = !!newImg
    isEditing.value = false
    scale.value = 1
    translateX.value = 0
    translateY.value = 0
    ocrRecords.value = []
    loadedOCRPhotoId.value = null
    highlightedOCR.value = null
    hasOCRSelection.value = false
    highlightedFace.value = null
    videoStyle.value = {}
    isLiveVideoVisible.value = false
    isDragging.value = false // Ensure dragging is reset
    isPinching.value = false
    processingMenuVisible.value = false
    closeMobileMenu()

    // 2. Handle Resource Cleanup & Initialization
    if (oldImg?.file_type === 'video') {
        disposePlayer()
    }

    if (newImg && props.visible) {
        // Auto play if live photo
        if (newImg.file_type === 'live_photo') {
            isPlayingLive.value = !showFaces.value && (!props.privateMedia || Boolean(props.image?.has_live_video))
        } else {
            isPlayingLive.value = false
        }

        // Init new player if switching to video
        if (newImg.file_type === 'video') {
            await nextTick()
            await initPlayer()
        }

        // Fetch Data
        // Don't await these to prevent blocking UI updates if they are slow
        fetchMetadata(newImg.id)
        
        if (showOCR.value) {
            fetchOCR(newImg.id)
        }
    } else {
        // If image is null (closed or cleared), dispose
        disposePlayer()
        isPlayingLive.value = false
    }
})

watch(() => props.visible, async (newVal) => {
    isLiveVideoVisible.value = false
    if (newVal && props.image) {
        pushLightboxHistoryEntry()
        resetZoom()
        controlsVisible.value = true
        if (props.initialDetails) openDetails()

        if (props.image.file_type === 'live_photo') {
             isPlayingLive.value = !showFaces.value && (!props.privateMedia || Boolean(props.image?.has_live_video))
        }

        if (props.image.file_type === 'video') {
            await nextTick()
            await initPlayer()
        }

        if (!metadata.value || metadata.value.photo_id !== props.image.id) {
            await fetchMetadata(props.image.id)
        }

        // Show first-launch shortcut hint
        if (!localStorage.getItem(SHORTCUT_HINT_KEY)) {
          showShortcutHint.value = true
          if (shortcutHintTimer) clearTimeout(shortcutHintTimer)
          shortcutHintTimer = setTimeout(() => {
            showShortcutHint.value = false
          }, 3000)
        }
    } else {
        removeLightboxHistoryEntry()
        isEditing.value = false
        disposePlayer()
        isPlayingLive.value = false
        showPersonSelector.value = false
        showDescription.value = false
        showSidebar.value = false
        mobileDetailsProgress.value = 0
        isMobileDetailsDragging.value = false
        isMobileDetailsSettling.value = false
        showOCR.value = false
        hasOCRSelection.value = false
        ocrOverlayRef.value?.clearSelection()
        showShortcutHint.value = false
        showShortcutHelp.value = false
        closeMobileMenu()
        stopDrag()
        stopTouch()
        if (shortcutHintTimer) {
          clearTimeout(shortcutHintTimer)
          shortcutHintTimer = null
        }
    }
})

// Methods
const close = () => {
    if (showOCR.value) {
        showOCR.value = false
        return
    }
    if (historyEntryActive && isCurrentLightboxHistoryEntry()) {
        if (!historyBackPending) {
            historyBackPending = true
            window.history.back()
        }
        return
    }

    historyEntryActive = false
    emit('close')
}

const handleMediaTap = (event?: Event) => {
    if (suppressNextTap.value) {
        suppressNextTap.value = false
        return
    }
    const ocrTarget = event?.target instanceof Element
        ? event.target.closest<HTMLElement>('[data-ocr-selectable], [data-ocr-action]')
        : null
    if (ocrTarget && (ocrTarget.dataset?.ocrSelectable !== undefined || ocrTarget.dataset?.ocrAction !== undefined)) {
        return
    }
    if (mediaTapTimer) clearTimeout(mediaTapTimer)
    const target = event?.target instanceof Element ? event.target.closest<HTMLElement>('[data-face-id]') : null
    const faceId = target && target.dataset?.faceId !== undefined ? Number(target.dataset.faceId) : null
    mediaTapTimer = setTimeout(() => {
        mediaTapTimer = null
        if (faceId !== null) {
            selectedPhotoFace.value = photoFaces.value.find(face => face.id === faceId) || null
            controlsVisible.value = true
            return
        }
        if (typeof clearActiveOCRSelection === 'function' && clearActiveOCRSelection()) {
            return
        }
        selectedPhotoFace.value = null
        if (props.visible && scale.value === 1 && !showSidebar.value && !showOCR.value) controlsVisible.value = !controlsVisible.value
    }, 320)
}

const toggleZoomAt = (clientX: number, clientY: number) => {
    if (isCurrentVideo.value || panoramaActive.value || isEditing.value) return
    if (mediaTapTimer) clearTimeout(mediaTapTimer)
    mediaTapTimer = null
    if (scale.value > 1) resetZoom()
    else setPhotoZoom(2.5, clientX, clientY)
}

const handleMediaDoubleClick = (event: MouseEvent) => {
    const ocrTarget = event?.target instanceof Element
        ? event.target.closest<HTMLElement>('[data-ocr-selectable], [data-ocr-action]')
        : null
    if (ocrTarget && (ocrTarget.dataset?.ocrSelectable !== undefined || ocrTarget.dataset?.ocrAction !== undefined)) {
        return
    }
    event?.preventDefault?.()
    // Touch double-taps are handled on touchend; ignore the following synthetic dblclick.
    if (performance.now() - lastTouchZoomAt < 400) return
    toggleZoomAt(event.clientX, event.clientY)
}

useOverlayStack(computed(() => props.visible), close)
useOverlayStack(computed(() => props.visible && showOCR.value), () => { showOCR.value = false })
// 后注册即后入栈，Android 返回键先收动作面板，再关查看器
useOverlayStack(showMobileMenu, closeMobileMenu)

const isMobileViewport = () => window.matchMedia('(max-width: 767px)').matches

const finishMobileDetailsSettle = (open: boolean) => {
    if (mobileDetailsSettleTimer) clearTimeout(mobileDetailsSettleTimer)
    mobileDetailsSettleTimer = null
    mobileDetailsProgress.value = open ? 1 : 0
    showSidebar.value = open
    isMobileDetailsDragging.value = false
    isMobileDetailsSettling.value = false
}

const settleMobileDetails = (open: boolean) => {
    if (!isMobileViewport() || prefersReducedMotion()) {
        finishMobileDetailsSettle(open)
        return
    }

    if (mobileDetailsSettleTimer) clearTimeout(mobileDetailsSettleTimer)
    showSidebar.value = true
    isMobileDetailsDragging.value = false
    isMobileDetailsSettling.value = true
    requestAnimationFrame(() => {
        mobileDetailsProgress.value = open ? 1 : 0
    })
    mobileDetailsSettleTimer = setTimeout(
        () => finishMobileDetailsSettle(open),
        MOBILE_DETAILS_SETTLE_MS,
    )
}

const openDetails = () => {
    showOCR.value = false
    if (!isMobileViewport()) {
        showSidebar.value = true
        return
    }
    settleMobileDetails(true)
}

const closeDetails = () => {
    if (!isMobileViewport()) {
        showSidebar.value = false
        return
    }
    settleMobileDetails(false)
}

const toggleSidebar = () => {
    if (showSidebar.value) closeDetails()
    else openDetails()
}

async function moveToPrivate() {
    const photoId = props.image?.id
    if (!photoId || !canMoveToPrivate.value || movingToPrivate.value) return
    movingToPrivate.value = true
    try {
        await privacyApi.move([photoId])
        const closeViewer = props.visible && props.image?.id === photoId
        if (closeViewer) {
            // Close the viewer even when OCR is open.
            showOCR.value = false
        hasOCRSelection.value = false
        ocrOverlayRef.value?.clearSelection()
            close()
        }
        privacy.invalidatePhotos([photoId])
        emit('moved-to-private', photoId)
        ElMessage.success('已移入私密空间')
    } catch {
        // The API interceptor displays request errors.
    } finally {
        movingToPrivate.value = false
    }
}

interface ViewerMenuAction {
    command: string
    label: string
    icon: Component
    shortcut?: string
    visible?: boolean
    disabled?: boolean
}

const menuGroups = computed(() => {
    const isPublic = !props.privateMedia
    const groups: { id: string; actions: ViewerMenuAction[] }[] = [
        { id: 'view', actions: [
            { command: 'original', label: showOriginal.value ? '切回预览图' : '查看原图', icon: Focus, shortcut: 'Shift+O', visible: !!props.image && !isCurrentVideo.value && !panoramaActive.value },
            { command: 'panoramaReset', label: '重置全景视角', icon: RotateCcw, visible: panoramaActive.value, disabled: panoramaState.value.busy },
            { command: 'panoramaFullscreen', label: '全景全屏', icon: Maximize2, visible: panoramaActive.value, disabled: panoramaState.value.busy },
            { command: 'panoramaHigh', label: panoramaState.value.high ? '标准全景画质' : '高清全景画质', icon: Focus, visible: panoramaActive.value && panoramaState.value.allowHigh, disabled: panoramaState.value.busy },
            { command: 'similar', label: '搜索相似照片', icon: ScanSearch, visible: isPublic && !!props.image && !isCurrentVideo.value },
            { command: 'ocr', label: showOCR.value ? '关闭文字识别' : '文字识别', icon: ScanText, shortcut: 'O', visible: isPublic },
            { command: 'timeCompare', label: '这里以前', icon: History, visible: isPublic && !!timeCompareLocationKey.value },
        ] },
        { id: 'organize', actions: isPublic ? [
            { command: 'addToAlbum', label: '添加到相册', icon: ImagePlus, shortcut: 'A', visible: props.allowAddToAlbum },
            { command: 'addToPerson', label: '添加到人物', icon: UserPlus, shortcut: 'P', visible: props.allowAddToPerson },
            { command: 'moveToFolder', label: '移动到目录', icon: FolderOutput, shortcut: 'F', visible: props.allowMoveToFolder },
            { command: 'adjustLocation', label: '调整位置', icon: MapPin, shortcut: 'L', visible: props.allowEdit },
            { command: 'dailyFrame', label: '设为当天一帧', icon: Film, disabled: !canSetDailyFrame.value },
        ] : [] },
        { id: 'manage', actions: isPublic ? [
            { command: 'processing', label: '重新识别', icon: WandSparkles, disabled: !canProcessCurrentPhoto.value },
            { command: 'movePrivate', label: '移入私密空间', icon: LockKeyhole, visible: canMoveToPrivate.value, disabled: movingToPrivate.value },
        ] : [] },
        { id: 'danger', actions: [
            { command: 'delete', label: '删除照片', icon: Trash2, shortcut: 'Del', visible: !!props.image && props.allowDelete },
        ] },
    ]
    return groups.map(group => ({ ...group, actions: group.actions.filter(action => action.visible !== false) }))
        .filter(group => group.actions.length > 0)
})

const handleCommand = (command: string) => {
    if (command === 'original') { toggleOriginal(); return }
    if (command === 'delete') { handleDelete(); return }
    if (command === 'similar' && props.image && !isCurrentVideo.value) {
        const photo = props.image.id
        if (historyEntryActive && isCurrentLightboxHistoryEntry()) {
            pendingSimilarPhoto = photo
            historyBackPending = true
            window.history.back()
            return
        }
        emit('close')
        void router.push({ path: '/search/image', query: { photo } })
        return
    }
    if (command === 'panoramaReset') { panoramaViewerRef.value?.resetView(); return }
    if (command === 'panoramaHigh') { panoramaViewerRef.value?.toggleHigh(); return }
    if (command === 'panoramaFullscreen') { panoramaViewerRef.value?.toggleFullscreen(); return }
    if (command === 'dailyFrame') {
        openDailyFrame()
    } else if (command === 'ocr') {
        toggleOCR()
    } else if (command === 'addToAlbum' && props.allowAddToAlbum) {
        emit('add-to-album', props.image)
    } else if (command === 'addToPerson' && props.allowAddToPerson) {
        showPersonSelector.value = true
    } else if (command === 'moveToFolder' && props.allowMoveToFolder) {
        emit('transfer', 'move')
    } else if (command === 'movePrivate') {
        void moveToPrivate()
    } else if (command === 'adjustLocation' && props.allowEdit) {
        openDetails()
        forceOpenLocationEdit.value = true
        nextTick(() => { forceOpenLocationEdit.value = false })
    } else if (command === 'viewDescription') {
        if (props.image) {
            fetchDescription(props.image.id)
        }
    } else if (command === 'timeCompare') {
        openTimeCompare()
    }
}

const openDailyFrame = () => {
    if (!canSetDailyFrame.value || !props.image) return
    const photo = props.image.id
    if (historyEntryActive && isCurrentLightboxHistoryEntry()) {
        pendingDailyFramePhoto = photo
        historyBackPending = true
        window.history.back()
        return
    }
    emit('close')
    router.push({ path: '/daily-frame', query: { photo } })
}

const openTimeCompare = () => {
    if (!timeCompareLocationKey.value || !props.image) return
    const target = { sceneId: timeCompareLocationKey.value, photoId: props.image.id }
    if (historyEntryActive && isCurrentLightboxHistoryEntry()) {
        pendingTimeCompareRoute = target
        historyBackPending = true
        window.history.back()
        return
    }
    emit('close')
    router.push({ name: 'LocationTimeCompare', params: { sceneId: target.sceneId }, query: { photoId: target.photoId } })
}

const photoProcessingOperationLabel = (operation: PhotoProcessingOperation) =>
    photoProcessingOperations.find(item => item.operation === operation)?.label ?? operation

const refreshPhotoProcessingResult = async (tracker: PhotoProcessingTracker) => {
    if (props.image?.id !== tracker.photoId) return

    if (tracker.operation === 'OCR') {
        finishMobileDetailsSettle(false)
        showOCR.value = true
        await fetchOCR(tracker.photoId)
    } else if (tracker.operation === 'VISUAL_DESCRIPTION') {
        await fetchDescription(tracker.photoId)
    } else if (tracker.operation === 'IMAGE_EMBEDDING' || tracker.operation === 'IMAGE_SCORE') {
        if (showDescription.value) await fetchDescription(tracker.photoId, true)
    } else if (tracker.operation === 'EXTRACT_METADATA') {
        const [, photos] = await Promise.all([
            fetchMetadata(tracker.photoId),
            albumService.getPhotosByIds([tracker.photoId]),
        ])
        if (props.image?.id !== tracker.photoId) return
        const photo = photos.find(item => item.id === tracker.photoId)
        if (photo) {
            refreshedPanorama.value = { photoId: photo.id, projection: photo.panorama_projection ?? null }
            panoramaRevision.value += 1
            emit('update', { ...photo, photoId: photo.id, taskType: tracker.operation })
        }
    } else if (tracker.operation === 'RECOGNIZE_FACE' || tracker.operation === 'CLASSIFY_IMAGE') {
        await fetchMetadata(tracker.photoId)
        if (tracker.operation === 'RECOGNIZE_FACE') await loadPhotoFaces()
        emit('update', {
            photoId: tracker.photoId,
            taskType: tracker.operation,
        })
    }
}

let photoProcessingPollRunning = false

const pollPhotoProcessingTasks = async () => {
    if (photoProcessingPollRunning) return
    const activeTrackers = Object.values(photoProcessingTrackers.value).filter(
        tracker => tracker.taskId && (tracker.status === 'pending' || tracker.status === 'processing'),
    )
    if (!activeTrackers.length) {
        if (photoProcessingPollTimer) {
            clearInterval(photoProcessingPollTimer)
            photoProcessingPollTimer = null
        }
        return
    }

    photoProcessingPollRunning = true
    try {
        await Promise.all(activeTrackers.map(async (tracker) => {
            try {
                const task = await tasksApi.getTask(tracker.taskId)
                const status = String(task.status || '').toLowerCase()
                const key = processingTrackerKey(tracker.photoId, tracker.operation)
                const latest = photoProcessingTrackers.value[key]
                if (!latest || latest.taskId !== tracker.taskId) return

                photoProcessingTrackers.value[key] = { ...latest, status }
                if (status === 'completed') {
                    await refreshPhotoProcessingResult(photoProcessingTrackers.value[key])
                    ElMessage.success(`${photoProcessingOperationLabel(tracker.operation)}完成`)
                } else if (status === 'failed') {
                    ElMessage.error(`${photoProcessingOperationLabel(tracker.operation)}失败${task.error ? `：${task.error}` : ''}`)
                }
            } catch (error) {
                // The live notification stream remains the primary global
                // status channel. A transient polling error is retried so a
                // short network interruption does not turn the task into a
                // false failure in the lightbox.
                console.debug('Polling photo processing task failed', error)
            }
        }))
    } finally {
        photoProcessingPollRunning = false
    }
}

const ensurePhotoProcessingPolling = () => {
    if (!photoProcessingPollTimer) {
        photoProcessingPollTimer = setInterval(() => {
            void pollPhotoProcessingTasks()
        }, 1500)
    }
    void pollPhotoProcessingTasks()
}

const startPhotoProcessing = async (operation: PhotoProcessingOperation) => {
    const photo = props.image
    if (!photo || photo.file_type === 'video') return

    const key = processingTrackerKey(photo.id, operation)
    if (isPhotoProcessingActive(operation)) {
        ElMessage.info('该任务已经在处理中')
        return
    }

    photoProcessingTrackers.value[key] = {
        taskId: '',
        photoId: photo.id,
        operation,
        status: 'submitting',
    }
    processingMenuVisible.value = false

    try {
        const result = await tasksApi.createPhotoProcessingTask(photo.id, operation, true)
        photoProcessingTrackers.value[key] = {
            taskId: result.task.id,
            photoId: photo.id,
            operation,
            status: String(result.task.status || 'pending').toLowerCase(),
        }
        ElMessage.success(result.reused ? '该任务已在队列中' : '已加入优先处理队列')
        ensurePhotoProcessingPolling()
    } catch (error) {
        console.error('Failed to create photo processing task', error)
        photoProcessingTrackers.value[key] = {
            taskId: '',
            photoId: photo.id,
            operation,
            status: 'failed',
        }
        ElMessage.error('创建处理任务失败')
    }
}

// Description State
const showDescription = ref(false)
const descriptionLoading = ref(false)
const imageDescription = ref<any>(null)

const revisions = useDataRevisionStore()
let descriptionRequest = 0
const fetchDescription = async (photoId: string, background = false) => {
    const request = ++descriptionRequest
    if (!background) {
        descriptionLoading.value = true
        showDescription.value = true
        imageDescription.value = null
    }
    try {
        const res = await albumService.getImageDescription(photoId)
        if (request === descriptionRequest && props.image?.id === photoId && showDescription.value) {
            imageDescription.value = res
        }
    } catch (e) {
        console.error(e)
    } finally {
        if (request === descriptionRequest) descriptionLoading.value = false
    }
}

// Background re-scoring should never open the dialog or reload the gallery.
watch(() => showDescription.value && revisions.analysisUpdates, (ids, previous) => {
    const id = props.image?.id
    if (previous && ids && id && ids.includes(id)) void fetchDescription(id, true)
}, { flush: 'sync' })

// Person Selector State
const showPersonSelector = ref(false)
const isAddingPerson = ref(false)

const loadPhotoFaces = async () => {
    const photoId = props.image?.id
    const request = ++facesRequest
    photoFaces.value = []
    selectedPhotoFace.value = null
    facesLoading.value = false
    if (!photoId || !props.visible || !canShowFaces.value) return
    facesLoading.value = true
    facesError.value = false
    try {
        const faces = await faceApi.getPhotoFaces(photoId)
        if (request === facesRequest && props.image?.id === photoId) photoFaces.value = faces
    } catch {
        if (request === facesRequest) facesError.value = true
    } finally {
        if (request === facesRequest) facesLoading.value = false
    }
}

const toggleFaces = () => {
    showFaces.value = !showFaces.value
    if (showFaces.value) {
        showOCR.value = false
        finishMobileDetailsSettle(false)
        liveVideoRef.value?.pause()
        isPlayingLive.value = false
        isLiveVideoVisible.value = false
    }
    selectedPhotoFace.value = null
    if (showFaces.value && facesError.value) void loadPhotoFaces()
    controlsVisible.value = true
}

watch([() => props.image?.id, () => props.visible, canShowFaces], () => {
    if (facesLoadTimer) clearTimeout(facesLoadTimer)
    ++facesRequest
    photoFaces.value = []
    selectedPhotoFace.value = null
    facesLoading.value = false
    facesError.value = false
    showPersonSelector.value = false
    if (props.visible && canShowFaces.value) {
        facesLoading.value = true
        facesLoadTimer = setTimeout(() => {
            facesLoadTimer = null
            void loadPhotoFaces()
        }, 150)
    }
}, { immediate: true })

const saveFaceIdentity = async (identityId: string | null) => {
    const face = selectedPhotoFace.value
    const photoId = props.image?.id
    if (!face || !photoId || !props.allowAddToPerson || isAddingPerson.value) return
    isAddingPerson.value = true
    try {
        await faceApi.assignPhotoFace(photoId, face.id, identityId)
        if (props.image?.id !== photoId || !props.visible) return
        showPersonSelector.value = false
        ElMessage.success(identityId ? '已标记此人脸' : '已移除此人脸的标记')
        await loadPhotoFaces()
        if (props.image?.id === photoId) {
            selectedPhotoFace.value = photoFaces.value.find(item => item.id === face.id) || null
            void fetchMetadata(photoId)
            emit('update', { id: photoId })
        }
    } catch {
        ElMessage.error('标记未保存，请重试')
    } finally {
        isAddingPerson.value = false
    }
}

const handlePersonSelected = async (person: any) => {
  if (selectedPhotoFace.value) {
    await saveFaceIdentity(person.id)
    return
  }
  if (!props.image) return
  try {
    isAddingPerson.value = true
    await faceApi.addPhotosToIdentity(person.id, [props.image.id])
    ElMessage.success('添加成功')
    showPersonSelector.value = false
    // Refresh metadata if needed
    fetchMetadata(props.image.id)
  } catch (e) {
    console.error(e)
    ElMessage.error('添加失败')
  } finally {
    isAddingPerson.value = false
  }
}

const openSimilarFaces = () => {
    if (!selectedPhotoFace.value || !props.allowAddToPerson || isAddingPerson.value) return
    batchFaceReference.value = { ...selectedPhotoFace.value }
    showSimilarFaces.value = true
}

const handleBatchFacesUpdated = async (photoIds: string[]) => {
    const photoId = props.image?.id
    const faceId = batchFaceReference.value?.id
    if (photoId && photoIds.includes(photoId)) {
        await loadPhotoFaces()
        if (props.image?.id === photoId) {
            selectedPhotoFace.value = photoFaces.value.find(face => face.id === faceId) || null
            void fetchMetadata(photoId)
        }
    }
    for (const id of photoIds) emit('update', { id, facesChanged: true })
}

watch([() => props.image?.id, () => props.visible], () => {
    showSimilarFaces.value = false
    batchFaceReference.value = null
})

const fetchMetadata = async (photoId: string) => {
    loading.value = true
    metadata.value = null
    timeCompareLocationKey.value = null
    try {
        const data = await (props.metadataLoader?.(photoId) ?? albumService.getMetadata(photoId))
        if (props.image?.id !== photoId) return
        metadata.value = data
        if (data.photo_time !== undefined && props.image) {
            props.image.photoTime = data.photo_time
            props.image.hasPhotoTime = data.photo_time !== null
        }
        const hasGps = data.latitude != null && data.longitude != null
        if (!props.privateMedia && (data.scene_id || hasGps)) {
            try {
                const compare = await locationService.getTimeCompareSummary({ photoId })
                if (props.image?.id === photoId && compare.eligible) timeCompareLocationKey.value = compare.scene_id || 'gps'
            } catch (error) {
                console.warn('Failed to check time comparison availability', error)
            }
        }
    } catch (error) {
        console.error("Failed to fetch metadata", error)
    } finally {
        loading.value = false
    }
}

// OCR Methods
const toggleOCR = async () => {
    if (props.privateMedia) return
    showFaces.value = false
    showOCR.value = !showOCR.value
    if (showOCR.value) {
        finishMobileDetailsSettle(false)
        if (props.image && loadedOCRPhotoId.value !== props.image.id) {
            await fetchOCR(props.image.id)
        }
    }
}

const fetchOCR = async (photoId: string, silent = false) => {
    const request = ++ocrRequest
    ocrLoading.value = true
    try {
        const res = await ocrApi.getOCR(photoId)
        if (request === ocrRequest && props.visible && props.image?.id === photoId) {
            ocrRecords.value = res.records || []
            loadedOCRPhotoId.value = photoId
        }
    } catch (error) {
        if (request === ocrRequest && !silent) {
            console.error("Failed to fetch OCR records", error)
            ElMessage.error("获取OCR记录失败")
        }
    } finally {
        if (request === ocrRequest) {
            ocrLoading.value = false
        }
    }
}

const canLoadOCR = computed(() => canShowFaces.value)

const loadPhotoOCR = async () => {
    const photoId = props.image?.id
    if (!photoId || !props.visible || !canLoadOCR.value) return
    if (loadedOCRPhotoId.value === photoId) return
    await fetchOCR(photoId, true)
}

watch([showFaces, selectedPhotoFace], ([facesVisible, face]) => {
    if (facesVisible || face) {
        hasOCRSelection.value = false
    }
})

watch([() => props.image?.id, () => props.visible, canLoadOCR], () => {
    window.removeEventListener('mouseup', finishOCRSelectionDrag)
    if (ocrLoadTimer) {
        clearTimeout(ocrLoadTimer)
        ocrLoadTimer = null
    }
    const photoId = props.image?.id
    if (!props.visible || !canLoadOCR.value || !photoId) {
        ++ocrRequest
        ocrRecords.value = []
        loadedOCRPhotoId.value = null
        highlightedOCR.value = null
        ocrLoading.value = false
        hasOCRSelection.value = false
        return
    }
    if (loadedOCRPhotoId.value && loadedOCRPhotoId.value !== photoId) {
        ++ocrRequest
        ocrRecords.value = []
        loadedOCRPhotoId.value = null
        highlightedOCR.value = null
        hasOCRSelection.value = false
    }
    ocrLoadTimer = setTimeout(() => {
        ocrLoadTimer = null
        void loadPhotoOCR()
    }, 150)
}, { immediate: true })

const onOCRRecordClick = (record: OCRRecord) => {
    highlightedOCR.value = record
}

// Face Highlight Methods
const highlightedFace = ref<CoverPhotoInfo | null>(null)
const highlightedFaceName = ref('')
const highlightedFaceConfidence = ref<number | null>(null)
const highlightedFaceRecognitionConfidence = ref<number | null>(null)

const handleHighlightFace = (payload: { face: CoverPhotoInfo | null, name: string } | null) => {
    if (!payload || !payload.face) {
        highlightedFace.value = null
        highlightedFaceName.value = ''
        highlightedFaceConfidence.value = 0
        return
    }
    highlightedFace.value = payload.face
    highlightedFaceName.value = payload.name
    
    // Prefer recognize_confidence, fallback to face_confidence
    const conf = payload.face.face_confidence
    highlightedFaceConfidence.value = conf ? Math.round(conf * 100) : null
    highlightedFaceRecognitionConfidence.value = payload.face.recognize_confidence ? Math.round(payload.face.recognize_confidence * 100) : null
}

const faceBoxStyle = computed(() => {
    const face = highlightedFace.value
    const image = imageRef.value
    if (!face || !image) return null
    const circle = containFaceCircle(face.face_rect || null, image.clientWidth, image.clientHeight, image.naturalWidth, image.naturalHeight)
    if (!circle) return null
    return {
        left: `${circle.x}px`, top: `${circle.y}px`, width: `${circle.width}px`, height: `${circle.height}px`
    }
})

// Sidebar Event Handlers
const handleSidebarUpdate = (updates: any) => {
    if (metadata.value && updates.id === metadata.value.photo_id) {
        // Update local metadata
        metadata.value = { ...metadata.value, ...updates }
        emit('update', updates)
    }
}

// Zoom & Pan Methods
const panPhotoTo = (x: number, y: number, nextScale = scale.value) => {
    const viewport = mediaViewport.value
    if (!viewport) return
    const position = constrainPhotoPan({ x, y }, nextScale,
        { width: viewport.clientWidth, height: viewport.clientHeight },
        { width: imageRef.value?.naturalWidth || props.image?.width || viewport.clientWidth,
          height: imageRef.value?.naturalHeight || props.image?.height || viewport.clientHeight })
    translateX.value = position.x
    translateY.value = position.y
}

const setPhotoZoom = (requestedScale: number, clientX?: number, clientY?: number) => {
    if (isCurrentVideo.value || panoramaActive.value) return
    const nextScale = Math.max(1, Math.min(5, requestedScale))
    const bounds = mediaViewport.value?.getBoundingClientRect()
    const point = bounds ? { x: (clientX ?? bounds.left + bounds.width / 2) - bounds.left - bounds.width / 2,
        y: (clientY ?? bounds.top + bounds.height / 2) - bounds.top - bounds.height / 2 } : { x: 0, y: 0 }
    const pan = zoomPhotoAt({ x: translateX.value, y: translateY.value }, scale.value, nextScale, point)
    scale.value = nextScale
    panPhotoTo(pan.x, pan.y, nextScale)
}

const resetZoom = () => {
    if (panoramaActive.value) { panoramaViewerRef.value?.resetView(); return }
    scale.value = 1
    translateX.value = 0
    translateY.value = 0
    isDragging.value = false
}

const zoomIn = () => {
    if (panoramaActive.value) { panoramaViewerRef.value?.zoomIn(); return }
    setPhotoZoom(scale.value + 0.5)
}

const zoomOut = () => {
    if (panoramaActive.value) { panoramaViewerRef.value?.zoomOut(); return }
    setPhotoZoom(scale.value - 0.5)
}

const handleWheel = (e: WheelEvent) => {
    const delta = e.deltaY > 0 ? -0.1 : 0.1
    setPhotoZoom(scale.value + delta, e.clientX, e.clientY)
}

let mouseDragOrigin: { x: number, y: number } | null = null
const startDrag = (e: MouseEvent) => {
    if (e.button !== 0) return
    if (isOCREventTarget(e.target)) {
        ocrDragSuppressCloseUntil = performance.now() + 60_000
        window.addEventListener('mouseup', finishOCRSelectionDrag)
        return
    }
    mouseDragOrigin = { x: e.clientX, y: e.clientY }
    if (scale.value > 1) {
        isDragging.value = true
        startX.value = e.clientX - translateX.value
        startY.value = e.clientY - translateY.value
        window.addEventListener('mousemove', onDrag)
        window.addEventListener('mouseup', stopDrag)
    }
}

const onDrag = (e: MouseEvent) => {
    if (isDragging.value) {
        if (mouseDragOrigin && Math.hypot(e.clientX - mouseDragOrigin.x, e.clientY - mouseDragOrigin.y) > 6) {
            suppressNextTap.value = true
            if (mediaTapTimer) clearTimeout(mediaTapTimer)
            mediaTapTimer = null
        }
        e.preventDefault()
        panPhotoTo(e.clientX - startX.value, e.clientY - startY.value)
    }
}

const stopDrag = () => {
    mouseDragOrigin = null
    if (suppressNextTap.value) {
        if (suppressTapTimer) clearTimeout(suppressTapTimer)
        suppressTapTimer = setTimeout(() => { suppressNextTap.value = false }, 400)
    }
    isDragging.value = false
    window.removeEventListener('mousemove', onDrag)
    window.removeEventListener('mouseup', stopDrag)
}

const beginMobileDetailsDrag = (clientY: number) => {
    if (!isMobileViewport()) return
    if (mobileDetailsSettleTimer) clearTimeout(mobileDetailsSettleTimer)
    mobileDetailsSettleTimer = null
    isMobileDetailsSettling.value = false
    isMobileDetailsDragging.value = true
    detailsDragStartProgress.value = mobileDetailsProgress.value
    detailsDragVelocityY.value = 0
    detailsDragLastY = clientY
    detailsDragLastTime = performance.now()
    showSidebar.value = true
    showOCR.value = false
}

const updateMobileDetailsDrag = (clientY: number) => {
    if (!isMobileDetailsDragging.value) return
    const now = performance.now()
    const elapsed = Math.max(now - detailsDragLastTime, 1)
    detailsDragVelocityY.value = (clientY - detailsDragLastY) / elapsed
    detailsDragLastY = clientY
    detailsDragLastTime = now

    const openDistance = Math.max(window.innerHeight * 0.42, 280)
    const rawProgress = detailsDragStartProgress.value - (clientY - touchStartY.value) / openDistance
    mobileDetailsProgress.value = Math.max(0, Math.min(1, rawProgress))
}

const finishMobileDetailsDrag = () => {
    if (!isMobileDetailsDragging.value) return
    const projectedProgress = mobileDetailsProgress.value
        - detailsDragVelocityY.value * 180 / Math.max(window.innerHeight * 0.42, 280)
    const shouldOpen = detailsDragVelocityY.value < -0.55
        || (detailsDragVelocityY.value <= 0.55 && projectedProgress >= 0.48)
    settleMobileDetails(shouldOpen)
}

const startDetailsSheetDrag = (clientY: number) => {
    touchStartY.value = clientY
    touchStartTime.value = performance.now()
    beginMobileDetailsDrag(clientY)
}

const moveDetailsSheetDrag = (clientY: number) => {
    touchDeltaY.value = clientY - touchStartY.value
    updateMobileDetailsDrag(clientY)
}

const endDetailsSheetDrag = () => {
    finishMobileDetailsDrag()
    touchStartTime.value = 0
    touchDeltaY.value = 0
}

// Touch Support (Pinch & Drag)
const startTouch = (e: TouchEvent) => {
    if (isSwipeAnimating.value) return
    // Keep the player's progress, volume and option menus interactive while
    // allowing horizontal swipes that begin on the video surface.
    if (e.target instanceof Element && e.target.closest('xg-controls')) return
    if (isOCREventTarget(e.target, true)) return
    if (e.touches.length === 1) {
        touchStartX.value = e.touches[0].clientX
        touchStartY.value = e.touches[0].clientY
        touchStartTime.value = performance.now()
        touchDeltaX.value = 0
        touchDeltaY.value = 0
        touchGestureAxis.value = 'pending'
        gestureStartedZoomed = scale.value > 1
        multiTouchGesture = false
    }
    // Only handle pinch or drag if needed
    if (e.touches.length === 2) {
        isPinching.value = true
        multiTouchGesture = true
        lastTouchTap = null
        if (mediaTapTimer) clearTimeout(mediaTapTimer)
        // Pinch start
        const touch1 = e.touches[0]
        const touch2 = e.touches[1]
        initialDistance.value = Math.hypot(touch2.clientX - touch1.clientX, touch2.clientY - touch1.clientY)
        window.addEventListener('touchmove', onTouchMove, { passive: false })
        window.addEventListener('touchend', stopTouch)
        window.addEventListener('touchcancel', stopTouch)
    } else if (e.touches.length === 1 && scale.value > 1) {
        // Drag start
        isDragging.value = true
        startX.value = e.touches[0].clientX - translateX.value
        startY.value = e.touches[0].clientY - translateY.value
        window.addEventListener('touchmove', onTouchMove, { passive: false })
        window.addEventListener('touchend', stopTouch)
        window.addEventListener('touchcancel', stopTouch)
    } else if (e.touches.length === 1) {
        // At the default zoom level, a horizontal gesture navigates between photos.
        // Keep vertical movement inert so a slightly diagonal swipe does not switch accidentally.
        touchStartX.value = e.touches[0].clientX
        touchStartY.value = e.touches[0].clientY
        touchStartTime.value = performance.now()
        touchDeltaX.value = 0
        touchDeltaY.value = 0
        touchGestureAxis.value = 'pending'
        window.addEventListener('touchmove', onTouchMove, { passive: false })
        window.addEventListener('touchend', stopTouch)
        window.addEventListener('touchcancel', stopTouch)
    }
}

const onTouchMove = (e: TouchEvent) => {
    if (e.touches.length === 1) {
        touchDeltaX.value = e.touches[0].clientX - touchStartX.value
        touchDeltaY.value = e.touches[0].clientY - touchStartY.value
        if (Math.hypot(touchDeltaX.value, touchDeltaY.value) >= 10) {
            lastTouchTap = null
            if (mediaTapTimer) clearTimeout(mediaTapTimer)
            mediaTapTimer = null
        }
    }
    if (e.touches.length === 2) {
        // Pinch move
        e.preventDefault()
        const touch1 = e.touches[0]
        const touch2 = e.touches[1]
        const currentDistance = Math.hypot(touch2.clientX - touch1.clientX, touch2.clientY - touch1.clientY)
        if (initialDistance.value > 0) {
            const delta = currentDistance / initialDistance.value
            // Smooth zoom adjustment
            const newScale = scale.value * delta
            setPhotoZoom(newScale, (touch1.clientX + touch2.clientX) / 2, (touch1.clientY + touch2.clientY) / 2)
            initialDistance.value = currentDistance // Reset for continuous zoom
        }
    } else if (e.touches.length === 1 && isDragging.value) {
        // Drag move
        e.preventDefault()
        panPhotoTo(e.touches[0].clientX - startX.value, e.touches[0].clientY - startY.value)
    } else if (e.touches.length === 1 && scale.value === 1 && touchStartTime.value > 0) {
        const touch = e.touches[0]
        touchDeltaX.value = touch.clientX - touchStartX.value
        touchDeltaY.value = touch.clientY - touchStartY.value
        if (touchGestureAxis.value === 'pending') {
            const distance = Math.hypot(touchDeltaX.value, touchDeltaY.value)
            if (distance < 10) return
            touchGestureAxis.value = Math.abs(touchDeltaX.value) > Math.abs(touchDeltaY.value) * 1.15
                ? 'horizontal'
                : 'vertical'
            if (touchGestureAxis.value === 'vertical' && isMobileViewport()) {
                beginMobileDetailsDrag(touch.clientY)
            }
        }

        if (touchGestureAxis.value === 'horizontal') {
            e.preventDefault()
            const atStart = touchDeltaX.value > 0 && !props.hasPrev
            const atEnd = touchDeltaX.value < 0 && !props.hasNext
            swipeOffset.value = (atStart || atEnd) ? touchDeltaX.value * 0.22 : touchDeltaX.value
        } else if (touchGestureAxis.value === 'vertical' && isMobileViewport()) {
            e.preventDefault()
            updateMobileDetailsDrag(touch.clientY)
        }
    }
}

const prefersReducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

const finishSwipeAnimation = (callback?: () => void) => {
    if (swipeAnimationTimer) clearTimeout(swipeAnimationTimer)
    const duration = prefersReducedMotion() ? 0 : 240
    if (duration === 0) {
        swipeOffset.value = 0
        isSwipeAnimating.value = false
        callback?.()
        return
    }
    swipeAnimationTimer = setTimeout(() => {
        // Recenter and change the photo in one Vue update. Keeping the old
        // offset for another tick briefly exposes the newly shifted neighbor.
        isSwipeAnimating.value = false
        swipeOffset.value = 0
        swipeAnimationTimer = null
        callback?.()
    }, duration)
}

const animateSwipeBack = () => {
    if (swipeOffset.value === 0) return
    isSwipeAnimating.value = true
    swipeOffset.value = 0
    finishSwipeAnimation()
}

const animateNavigation = (direction: 'prev' | 'next', callback: () => void) => {
    if (isSwipeAnimating.value) return
    const adjacent = direction === 'prev' ? previousImage.value : nextImage.value
    const width = mediaViewport.value?.clientWidth || window.innerWidth
    if (!adjacent || prefersReducedMotion()) {
        callback()
        swipeOffset.value = 0
        return
    }
    isSwipeAnimating.value = true
    swipeOffset.value = direction === 'next' ? -width : width
    finishSwipeAnimation(callback)
}

const stopTouch = (event?: TouchEvent) => {
    if (event?.touches.length === 1 && multiTouchGesture) {
        isPinching.value = false
        initialDistance.value = 0
        isDragging.value = scale.value > 1
        startX.value = event.touches[0].clientX - translateX.value
        startY.value = event.touches[0].clientY - translateY.value
        return
    }
    if (isMobileDetailsDragging.value && touchGestureAxis.value === 'vertical') {
        const moved = Math.abs(touchDeltaY.value) > 10
        finishMobileDetailsDrag()
        if (moved) {
            suppressNextTap.value = true
            if (suppressTapTimer) clearTimeout(suppressTapTimer)
            suppressTapTimer = setTimeout(() => { suppressNextTap.value = false }, 350)
        }
        touchStartTime.value = 0
        touchDeltaX.value = 0
        touchDeltaY.value = 0
        touchGestureAxis.value = 'pending'
        window.removeEventListener('touchmove', onTouchMove)
        window.removeEventListener('touchend', stopTouch)
        window.removeEventListener('touchcancel', stopTouch)
        return
    }

    const elapsed = performance.now() - touchStartTime.value
    const distance = Math.abs(touchDeltaX.value)
    const width = mediaViewport.value?.clientWidth || window.innerWidth || 1
    const velocity = elapsed > 0 ? distance / elapsed : 0
    // 固定 50px 阈值在大屏上偏短、小屏上偏长，改成按屏宽取比例；
    // 另外补一条速度通道，让快速轻扫（甩）也能翻页，贴近系统相册手感。
    const isHorizontalSwipe = !gestureStartedZoomed && !multiTouchGesture && scale.value === 1
        && Math.abs(touchDeltaX.value) > Math.abs(touchDeltaY.value) * 1.25
        && (distance >= Math.min(80, width * 0.18) || (velocity >= 0.5 && distance >= 30))

    if (isHorizontalSwipe && ((touchDeltaX.value < 0 && props.hasNext) || (touchDeltaX.value > 0 && props.hasPrev))) {
        if (touchDeltaX.value < 0) next()
        if (touchDeltaX.value > 0) prev()
        suppressNextTap.value = true
        if (suppressTapTimer) clearTimeout(suppressTapTimer)
        suppressTapTimer = setTimeout(() => {
            suppressNextTap.value = false
            suppressTapTimer = null
        }, 350)
    } else {
        animateSwipeBack()
        const moved = Math.hypot(touchDeltaX.value, touchDeltaY.value) >= 10
        const tap = event?.type !== 'touchcancel' && !multiTouchGesture && !moved && elapsed > 0 && elapsed < 300
        if (tap && event?.changedTouches[0]) {
            const point = event.changedTouches[0]
            const now = performance.now()
            if (lastTouchTap && now - lastTouchTap.time < 320 && Math.hypot(point.clientX - lastTouchTap.x, point.clientY - lastTouchTap.y) < 32) {
                toggleZoomAt(point.clientX, point.clientY)
                lastTouchZoomAt = now
                lastTouchTap = null
                suppressNextTap.value = true
            } else lastTouchTap = { time: now, x: point.clientX, y: point.clientY }
        } else {
            lastTouchTap = null
            if (moved || multiTouchGesture) suppressNextTap.value = true
        }
    }
    if (suppressNextTap.value) {
        if (suppressTapTimer) clearTimeout(suppressTapTimer)
        suppressTapTimer = setTimeout(() => { suppressNextTap.value = false }, 400)
    }
    isDragging.value = false
    isPinching.value = false
    initialDistance.value = 0
    touchStartTime.value = 0
    touchDeltaX.value = 0
    touchDeltaY.value = 0
    touchGestureAxis.value = 'pending'
    window.removeEventListener('touchmove', onTouchMove)
    window.removeEventListener('touchend', stopTouch)
    window.removeEventListener('touchcancel', stopTouch)
}

const downloadImage = async () => {
    const image = props.image
    if (!image) return
    try {
        const blob = props.originalLoader
            ? await props.originalLoader(image.id)
            : await (await fetch(originalFileUrl(image))).blob()
        if (props.privateMedia && (!props.visible || props.image?.id !== image.id)) return
        const url = window.URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = image.filename || `photo_${image.id}.jpg` // Simple filename
        document.body.appendChild(a)
        a.click()
        window.URL.revokeObjectURL(url)
        document.body.removeChild(a)
        ElMessage.success('下载开始')
    } catch (e) {
        console.error('Download failed', e)
        ElMessage.error('下载失败')
    }
}

const prev = () => {
    if (!props.hasPrev) return
    animateNavigation('prev', () => emit('prev'))
}
const next = () => {
    if (!props.hasNext) return
    animateNavigation('next', () => emit('next'))
}

const navigateToIndex = (index: number) => {
    const current = resolvedCurrentIndex.value
    if (current < 0 || index === current || index < 0 || index >= props.images.length) return
    animateNavigation(index < current ? 'prev' : 'next', () => emit('select', index))
}

const handleDelete = () => {
    if (!props.image || !props.allowDelete) return
    const emitDelete = () => {
        if (props.image) emit('delete', props.image.id)
    }
    if (!props.confirmDelete) {
        emitDelete()
        return
    }
    ElMessageBox.confirm(
        props.deleteMessage,
        props.deleteTitle,
        {
            confirmButtonText: '删除',
            cancelButtonText: '取消',
            type: 'warning',
        }
    )
    .then(emitDelete, () => { /* 取消或关闭确认框 */ })
}

// Edit Mode
const enterEditMode = () => {
    isEditing.value = true
    finishMobileDetailsSettle(false)
    showOCR.value = false
}

const exitEditMode = () => {
    isEditing.value = false
}

const handleEditorSave = async (blob: Blob, filename: string, mode: 'replace' | 'new') => {
    if (!props.image) return
    try {
        if (mode === 'replace') {
            const file = new File([blob], filename, { type: blob.type || 'image/jpeg' })
            await albumService.replacePhotoFile(props.image.id, file, filename)
            ElMessage.success('已替换原图')
            // Bust cache by updating image URLs
            const t = Date.now()
            if (props.image.url) props.image.url = `${props.image.url.split('?')[0]}?t=${t}`
            if (props.image.thumbnail) props.image.thumbnail = `${props.image.thumbnail.split('?')[0]}?t=${t}`
            if (props.image.preview) props.image.preview = `${props.image.preview.split('?')[0]}?t=${t}`
            emit('update', { id: props.image.id, edited: true })
        } else {
            const file = new File([blob], filename, { type: blob.type || 'image/jpeg' })
            await albumService.uploadPhoto(file)
            ElMessage.success('已另存为新图')
        }
        exitEditMode()
    } catch (e: any) {
        console.error('Save failed', e)
        ElMessage.error('保存失败: ' + (e.message || '未知错误'))
    }
}

</script>

<style scoped>
.viewer-people-panel { bottom: 6rem; width: min(22rem, calc(100vw - 2rem)); }
@media (max-width: 767px) { .viewer-people-panel { bottom: calc(10rem + var(--ts-safe-area-bottom)); } }
 .analysis-content { overflow-wrap: anywhere; color: var(--ts-color-text); }
.analysis-tag { max-width: 100%; padding: 6px 10px; border-radius: 10px; background: var(--ts-color-surface-muted); font-size: 12px; line-height: 1.5; }
.photo-lightbox-shell {
  --viewer-background: color-mix(in srgb, var(--theme-primary) 5%, var(--ts-color-page));
  --viewer-chrome-bg: var(--ts-glass-bg);
  --viewer-chrome-hover: var(--ts-journal-active);
  --viewer-chrome-border: var(--ts-color-border);
  --viewer-chrome-text: var(--ts-color-text);
  --viewer-chrome-quiet: var(--ts-color-text-secondary);
  --viewer-chrome-accent: var(--theme-primary);
  background: var(--viewer-background);
  color: var(--ts-color-text);
}
.viewer-video :deep(.xgplayer) { background: var(--viewer-background); }
.viewer-framed .viewer-stage { padding-block: 66px 20px; }
.viewer-framed.viewer-has-strip .viewer-stage { padding-bottom: calc(82px + var(--ts-safe-area-bottom)); }
[data-testid="photo-lightbox-toolbar"] { gap: 16px; background: linear-gradient(var(--viewer-background) 25%, transparent); padding: 12px 16px; }
.viewer-ident { display: flex; align-items: center; gap: 11px; min-width: 0; }
.viewer-ident .viewer-caption { max-width: min(40vw, 420px); }
.viewer-close, .viewer-chrome-pill, .viewer-stage > button {
  border: 1px solid var(--ts-glass-border);
  border-radius: 999px;
  background: var(--viewer-chrome-bg);
  color: var(--viewer-chrome-text);
  box-shadow: var(--ts-shadow-glass);
  -webkit-backdrop-filter: blur(20px) saturate(160%);
  backdrop-filter: blur(20px) saturate(160%);
}
.viewer-ambient-halo {
  position: absolute;
  inset: -12%;
  z-index: 0;
  overflow: hidden;
  opacity: .18;
  filter: blur(88px) saturate(1.75);
  transition: opacity 400ms ease;
}
html.dark .viewer-ambient-halo {
  opacity: .28;
}
.viewer-ambient-halo img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.viewer-close { display: grid; place-items: center; width: 44px; height: 44px; flex-shrink: 0; }
.viewer-close:hover, .viewer-stage > button:hover { background: color-mix(in srgb, var(--theme-primary) 12%, var(--ts-color-surface)); }
.viewer-chrome-pill { padding: 3px; gap: 0; }
.viewer-chrome-pill .ts-glass-button { color: var(--viewer-chrome-text); min-width: 38px; }
.viewer-chrome-pill .ts-glass-button:hover { background: var(--viewer-chrome-hover); }
.viewer-chrome-pill .ts-glass-button:is([aria-pressed='true'], [aria-expanded='true']) { color: var(--ts-journal-accent-text); }
.viewer-toolbar-divider { align-self: center; height: 20px; width: 1px; margin-inline: 5px; background: var(--ts-color-divider); }
.viewer-chrome-pill .viewer-zoom-reset { min-width: 54px; padding-inline: 6px; font-size: 12px; font-variant-numeric: tabular-nums; }
.viewer-more-menu { min-width: 13rem; }
.viewer-more-menu :deep(.el-dropdown-menu__item) { gap: 8px; }
.viewer-more-menu :deep(.viewer-menu-break) { margin-top: 5px; padding-top: 5px; border-top: 1px solid var(--ts-color-divider); border-top-left-radius: 0; border-top-right-radius: 0; }
.viewer-menu-shortcut { margin-inline-start: 12px; color: var(--ts-color-text-secondary); font: inherit; font-size: 11px; white-space: nowrap; }
.viewer-more-menu :deep(.viewer-menu-danger), .sheet-panel .viewer-menu-danger { color: var(--ts-color-danger); }
.viewer-chrome-pill .ts-glass-button:focus-visible, .viewer-close:focus-visible, .viewer-stage > button:focus-visible { outline: 2px solid var(--viewer-chrome-accent); outline-offset: 2px; }
.viewer-desktop-actions .ts-glass-button:disabled { opacity: .45; cursor: not-allowed; }
.viewer-caption { color: var(--viewer-chrome-text); }
.viewer-caption > div:first-child { font-size: 14px; font-weight: 650; }
.viewer-caption > div:nth-child(2) { color: var(--viewer-chrome-quiet); font-size: 11px; margin-top: 4px; }
.mobile-viewer-toolbar { background: linear-gradient(var(--viewer-background) 25%, transparent); padding-inline: 12px; padding-top: calc(9px + var(--ts-safe-area-top)); padding-bottom: 8px; align-items: center; }
.mobile-viewer-toolbar .viewer-close { display: inline-flex; }
.mobile-viewer-toolbar > div:first-child { align-items: center; gap: 10px; }
.viewer-thumbnail-layer { background: linear-gradient(0deg, var(--viewer-background) 12%, transparent); }
.viewer-image-label { background: var(--ts-glass-panel); color: var(--viewer-chrome-text); backdrop-filter: blur(var(--ts-glass-blur-panel)); }
.viewer-live-badge:hover .viewer-image-label { background: var(--ts-color-surface); }
.viewer-live-badge { top: 96px; min-height: 44px; border-radius: 999px; }
.viewer-framed .viewer-live-badge { top: 5px; }
.viewer-live-badge:focus-visible { outline: 2px solid var(--viewer-chrome-accent); outline-offset: 2px; }
.photo-thumbnail-strip button { border-radius: 8px; background: var(--viewer-chrome-bg); border-color: transparent; opacity: .62; }
.photo-thumbnail-strip button[aria-current='true'] { border-color: var(--viewer-chrome-accent); opacity: 1; }
.photo-thumbnail-strip button:hover, .photo-thumbnail-strip button:focus-visible { opacity: 1; }
.photo-thumbnail-strip button:focus-visible { outline: 2px solid var(--viewer-chrome-accent); outline-offset: 2px; }
.mobile-viewer-dock { background: none; padding-inline: 5px; padding-bottom: calc(9px + var(--ts-safe-area-bottom)); }
.viewer-action-pill { width: fit-content; max-width: 100%; margin-inline: auto; }
.viewer-action-pill .ts-glass-button { width: 44px; height: 44px; flex: 0 1 44px; padding: 0; border-radius: 999px; }
.sheet-panel { background: var(--ts-glass-panel); color: var(--ts-color-text); border-color: var(--ts-color-border); border-radius: var(--ts-radius-dialog) var(--ts-radius-dialog) 0 0; box-shadow: var(--ts-shadow-floating); max-height: calc(100dvh - var(--ts-safe-area-top) - 16px); overflow-y: auto; backdrop-filter: blur(var(--ts-glass-blur-panel)); }
.sheet-panel button { color: var(--ts-color-text); }
.sheet-panel button > span:first-child { background: var(--ts-color-surface-muted); }
 .viewer-menu-header { display: flex; align-items: center; justify-content: center; position: relative; min-height: 64px; margin-bottom: 12px; }
.viewer-menu-header h2 { font-size: 18px; font-weight: 600; }
.viewer-menu-header button { position: absolute; right: 0; background: var(--ts-color-surface-muted); border-radius: var(--ts-radius-pill); }
.viewer-menu-section + .viewer-menu-section { margin-top: 6px; padding-top: 6px; border-top: 1px solid var(--ts-color-divider); }
.viewer-menu-grid button { min-height: 44px; justify-content: center; }
.viewer-menu-grid button:disabled { opacity: .45; }
.viewer-menu-grid button[aria-expanded='true'] { color: var(--ts-journal-accent-text); }
.viewer-menu-grid button:active, .sheet-panel .viewer-menu-danger:active { background: var(--ts-color-surface-muted); }
.sheet-panel { inset-inline: 12px; bottom: calc(12px + var(--ts-safe-area-bottom)); border: 1px solid var(--ts-glass-border); border-radius: 32px; padding: 8px 16px 16px; max-height: calc(100dvh - var(--ts-safe-area-top) - var(--ts-safe-area-bottom) - 32px); }

@media (max-width: 767px) {
  .viewer-live-badge { top: calc(var(--viewer-mobile-toolbar-height, 76px) + 12px); }
  .viewer-video :deep(.xgplayer-controls) { bottom: var(--ts-safe-area-bottom); }
  .viewer-video :deep(.xg-center-grid) { top: -32px; padding: 0 8px; }
  .viewer-video :deep(.xgplayer-progress) { height: 32px; }
  .viewer-video :deep(.xgplayer-progress-outer) { height: 4px; }
  /* 为底部操作栏让位：胶囊 ~49px + 底部留白 12px ≈ 61px，72px 留出紧凑的呼吸间距。
     注意 tailwind 的 pb-[calc(...)] 内联类无法按断点区分，移动端让位只能写在这里。 */
  .viewer-thumbnail-layer { padding-top: 16px; padding-bottom: calc(72px + var(--ts-safe-area-bottom)); }
  .viewer-framed .viewer-stage { padding-block: var(--viewer-mobile-toolbar-height, 62px) calc(72px + var(--ts-safe-area-bottom)); }
  .viewer-framed.viewer-has-strip .viewer-stage { padding-bottom: calc(128px + var(--ts-safe-area-bottom)); }
}

@media (max-width: 767px) and (max-height: 450px) {
  .viewer-framed.viewer-has-strip .viewer-stage { padding-bottom: calc(82px + var(--ts-safe-area-bottom)); }
  .viewer-thumbnail-layer { display: none; }
}

.photo-thumbnail-strip {
    scrollbar-width: none;
    -ms-overflow-style: none;
}
.photo-thumbnail-strip::-webkit-scrollbar {
    display: none;
}

.live-photo-video::-webkit-media-controls,
.live-photo-video::-webkit-media-controls-enclosure,
.live-photo-video::-webkit-media-controls-panel,
.live-photo-video::-webkit-media-controls-play-button,
.live-photo-video::-webkit-media-controls-start-playback-button {
    display: none !important;
    -webkit-appearance: none;
}

.viewer-controls-enter-active,
.viewer-controls-leave-active {
    transition: opacity 180ms ease, transform 180ms ease;
}
.viewer-controls-enter-from,
.viewer-controls-leave-to {
    opacity: 0;
    transform: translateY(-0.75rem);
}

.viewer-thumbnails-enter-active,
.viewer-thumbnails-leave-active {
    transition: opacity 180ms ease, transform 180ms ease;
}
.viewer-thumbnails-enter-from,
.viewer-thumbnails-leave-to {
    opacity: 0;
    transform: translateY(1rem);
}

/* 底部操作栏：与缩略图条同向下滑收起 */
.viewer-dock-enter-active,
.viewer-dock-leave-active {
    transition: opacity 180ms ease, transform 180ms ease;
}
.viewer-dock-enter-from,
.viewer-dock-leave-to {
    opacity: 0;
    transform: translateY(1rem);
}

/* 更多功能面板：遮罩淡入 + 面板上滑 */
.sheet-enter-active,
.sheet-leave-active {
    transition: opacity 200ms ease;
}
.sheet-enter-from,
.sheet-leave-to {
    opacity: 0;
}
.sheet-enter-active .sheet-panel,
.sheet-leave-active .sheet-panel {
    transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
}
.sheet-enter-from .sheet-panel,
.sheet-leave-to .sheet-panel {
    transform: translateY(100%);
}

@media (max-width: 767px) {
    .photo-lightbox-media {
        transform: translate3d(0, var(--mobile-details-photo-y), 0)
            scale(var(--mobile-details-photo-scale));
        transform-origin: 50% 38%;
        will-change: transform;
    }

    .mobile-viewer-toolbar,
    .viewer-thumbnail-layer,
    .mobile-viewer-dock {
        opacity: var(--mobile-details-chrome-opacity);
        will-change: opacity;
    }

    .details-active .mobile-viewer-toolbar,
    .details-active .viewer-thumbnail-layer,
    .details-active .mobile-viewer-dock {
        pointer-events: none;
    }

    .details-settling .photo-lightbox-media {
        transition: transform 380ms cubic-bezier(0.16, 1, 0.3, 1);
    }

    .details-settling .mobile-viewer-toolbar,
    .details-settling .viewer-thumbnail-layer,
    .details-settling .mobile-viewer-dock {
        transition: opacity 240ms ease;
    }
}

@media (prefers-reduced-motion: reduce) {
    .viewer-controls-enter-active,
    .viewer-controls-leave-active,
    .viewer-thumbnails-enter-active,
    .viewer-thumbnails-leave-active,
    .viewer-dock-enter-active,
    .viewer-dock-leave-active,
    .sheet-enter-active,
    .sheet-leave-active,
    .sheet-enter-active .sheet-panel,
    .sheet-leave-active .sheet-panel,
    .photo-thumbnail-strip button,
    .details-settling .photo-lightbox-media,
    .details-settling .mobile-viewer-toolbar,
    .details-settling .viewer-thumbnail-layer,
    .details-settling .mobile-viewer-dock {
        transition-duration: 0ms;
    }
}
</style>
