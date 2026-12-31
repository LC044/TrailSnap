<template>
<SettingsSection v-model="activeNames" name="map" title="地图设置">
<div class="px-4 pb-4 md:px-6 md:pb-6">
          <div class="max-w-3xl rounded-xl border border-gray-200 bg-gray-50 p-4 sm:p-5 dark:border-gray-700 dark:bg-gray-900">
            <div class="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
              <div class="flex min-w-0 items-start gap-3">
                <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary-500/10 text-primary-600 dark:text-primary-500">
                  <KeyRound class="h-5 w-5" />
                </div>
                <div>
                  <h3 class="font-medium text-gray-900 dark:text-white">地图服务</h3>
                  <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">网页、桌面端和手机 App 的地图、地点搜索和逆地理编码都通过 TrailSnap Server 访问地图服务，真实 Key 只保存在服务端，不会进入地图资源 URL。保存前会自动验证每个 Key。</p>
                </div>
              </div>
              <el-select v-model="mapForm.provider" aria-label="地图提供商" class="w-full sm:w-48" @change="resetMapKeyTests">
                <el-option label="天地图 (Tianditu)" value="tianditu" />
                <el-option label="MapTiler" value="maptiler" />
                <el-option label="OpenStreetMap" value="osm" />
              </el-select>
            </div>

            <div v-if="mapForm.provider === 'maptiler'" class="mt-4 space-y-3 rounded-lg border border-gray-200 bg-white p-3 dark:border-gray-700 dark:bg-gray-800">
              <p class="text-sm text-gray-600 dark:text-gray-300">MapTiler 需要你自己的 Key（有免费额度），在中国大陆以外也能使用。</p>
              <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
                <span class="shrink-0 text-sm text-gray-700 dark:text-gray-300 sm:w-20">显示方式</span>
                <el-radio-group v-model="mapForm.maptiler_mode" aria-label="MapTiler 显示方式">
                  <el-radio-button value="raster">标准瓦片地图</el-radio-button>
                  <el-radio-button value="vector">本地绘制地图</el-radio-button>
                </el-radio-group>
              </div>
              <p class="text-xs text-gray-500 dark:text-gray-400">
                {{ mapForm.maptiler_mode === 'vector'
                  ? '由设备根据矢量数据实时绘制，文字清晰，地名在中国大陆和台湾显示中文，在日本显示中文、日文和英文，在香港、澳门和新加坡显示中文和英文，在其他地区显示英文（国家、首都和州 / 省会同时显示中文），可使用自定义地图样式；需要设备支持 WebGL，不支持时自动改用标准瓦片地图。'
                  : '使用 MapTiler 预先渲染好的地图图片，加载轻、兼容所有设备；地名按 MapTiler 默认语言显示。' }}
              </p>
              <div v-if="mapForm.maptiler_mode === 'vector'" class="flex flex-col gap-2 sm:flex-row sm:items-center">
                <span class="shrink-0 text-sm text-gray-700 dark:text-gray-300 sm:w-20">地图 ID</span>
                <el-input
                  v-model="mapForm.maptiler_map_id"
                  class="min-w-0 flex-1"
                  placeholder="streets-v4"
                  aria-label="MapTiler 地图 ID"
                  clearable
                />
              </div>
              <p v-if="mapForm.maptiler_mode === 'vector'" class="text-xs text-gray-500 dark:text-gray-400">默认 streets-v4；也可以填写 MapTiler Cloud 中的其他地图或自定义地图 ID。</p>
            </div>

            <div v-if="mapForm.provider === 'osm'" class="mt-4 flex items-start gap-3 rounded-lg border border-gray-200 bg-white p-3 text-gray-700 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-300">
              <AlertCircle class="mt-0.5 h-5 w-5 shrink-0 text-primary-500" />
              <div class="text-sm leading-6">
                <p>OpenStreetMap 无需 Key，地图瓦片来自 tile.openstreetmap.org，地点搜索使用 Nominatim。适合轻量的个人使用，请遵守 OpenStreetMap 的
                  <a href="https://operations.osmfoundation.org/policies/tiles/" target="_blank" rel="noopener noreferrer" class="text-primary-600 hover:underline dark:text-primary-500">瓦片</a> 与
                  <a href="https://operations.osmfoundation.org/policies/nominatim/" target="_blank" rel="noopener noreferrer" class="text-primary-600 hover:underline dark:text-primary-500">Nominatim</a> 使用政策。Nominatim 不支持边输入边搜索，输入地点名后选择“搜索此地点”即可。</p>
              </div>
            </div>

            <div v-if="mapForm.provider === 'tianditu'" class="mt-4 flex items-start gap-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200">
              <AlertCircle class="mt-0.5 h-5 w-5 shrink-0" />
              <div class="text-sm leading-6">
                <p class="font-medium">旧版本升级用户需要更换 Key</p>
                <p class="mt-1">旧版本使用的是浏览器端 Key，升级后不会自动转换。请前往天地图控制台创建“服务端”Key，在此替换原 Key；如启用 IP 白名单，请填写 TrailSnap Server 的公网出口 IP。</p>
              </div>
            </div>

            <div v-if="providerNeedsKey" class="mt-5 space-y-3">
              <div
                v-for="(_, index) in activeMapKeys"
                :key="index"
                class="rounded-lg border border-gray-200 bg-white p-3 dark:border-gray-700 dark:bg-gray-800"
              >
                <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
                  <el-input
                    v-model="activeMapKeys[index]"
                    class="min-w-0 flex-1"
                    type="password"
                    show-password
                    clearable
                    :placeholder="`${mapForm.provider === 'maptiler' ? 'MapTiler' : '天地图'} API Key ${index + 1}`"
                    :aria-label="`地图 API Key ${index + 1}`"
                    @input="resetMapKeyTest(index)"
                  />
                  <div class="flex gap-2">
                    <el-button class="flex-1 sm:flex-none" :loading="mapKeyTests[index]?.status === 'testing'" @click="testMapKey(index)">测试</el-button>
                    <el-button
                      circle
                      plain
                      aria-label="删除 API Key"
                      :disabled="activeMapKeys.length === 1"
                      @click="removeMapKey(index)"
                    >
                      <Trash2 class="h-4 w-4" />
                    </el-button>
                  </div>
                </div>
                <div v-if="mapKeyTests[index]?.status !== 'idle'" class="mt-2 flex items-center gap-1.5 text-xs">
                  <Loader2 v-if="mapKeyTests[index]?.status === 'testing'" class="h-3.5 w-3.5 animate-spin text-primary-500" />
                  <CheckCircle2 v-else-if="mapKeyTests[index]?.status === 'valid'" class="h-3.5 w-3.5 text-green-500" />
                  <XCircle v-else class="h-3.5 w-3.5 text-red-500" />
                  <span :class="mapKeyTests[index]?.status === 'valid' ? 'text-green-600 dark:text-green-400' : mapKeyTests[index]?.status === 'invalid' ? 'text-red-600 dark:text-red-400' : 'text-gray-500 dark:text-gray-400'">
                    {{ mapKeyTests[index]?.message }}
                  </span>
                </div>
              </div>
            </div>

            <div v-if="providerNeedsKey" class="mt-3 flex flex-wrap items-center justify-between gap-3">
              <button
                type="button"
                class="inline-flex items-center gap-1.5 text-sm text-primary-600 hover:text-primary-700 dark:text-primary-500 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 focus-visible:outline-none"
                @click="addMapKey"
              >
                <Plus class="h-4 w-4" /> 添加 Key
              </button>
              <a
                v-if="mapForm.provider === 'tianditu'"
                href="http://trailsnap.cn/docs/guide/settings/mapsetting.html"
                target="_blank"
                rel="noopener noreferrer"
                class="text-sm text-primary-600 hover:text-primary-700 hover:underline dark:text-primary-500 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 focus-visible:outline-none"
              >获取与配置 API Key</a>
              <a
                v-else-if="mapForm.provider === 'maptiler'"
                href="https://cloud.maptiler.com/account/keys/"
                target="_blank"
                rel="noopener noreferrer"
                class="text-sm text-primary-600 hover:text-primary-700 hover:underline dark:text-primary-500 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 focus-visible:outline-none"
              >获取 MapTiler Key</a>
            </div>

            <div class="mt-2 flex flex-wrap items-center justify-end gap-3 border-t ts-divider pt-3">
              <el-button v-if="providerNeedsKey" :loading="testingAllMapKeys" @click="testAllMapKeys">测试全部</el-button>
              <el-button type="primary" :loading="savingMapSettings" @click="saveMapSettings">{{ providerNeedsKey ? '验证并保存' : '保存' }}</el-button>
            </div>
          </div>

      <div class="mt-6 pt-6 border-t border-gray-100 dark:border-gray-700">
        <h3 class="text-md font-semibold mb-3 dark:text-white">离线地图数据</h3>
        <p class="text-sm text-gray-500 dark:text-gray-400 mb-1">下载或上传城市数据以支持离线解析照片拍摄位置。（下载越多解析的时候占用内存越大，请根据实际情况选择下载）<a href="http://trailsnap.cn/docs/guide/settings/mapsetting.html#_4-离线地图数据-offline-map-data" target="_blank" class="text-blue-500 hover:underline">查看详细说明</a></p>
        <p class="text-sm text-gray-500 dark:text-gray-400 mb-4">修改后需要到任务管理里重新执行元数据提取任务（元数据提取 → 重建元数据…，可只选择地址为空的照片）</p>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div>
             <h4 class="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">下载国家数据</h4>
             <div class="flex gap-2">
               <el-select v-model="selectedCountry" placeholder="选择国家" filterable class="flex-1">
                 <el-option v-for="c in countries" :key="c.code" :label="c.name" :value="c.code">
                    <span class="float-left">{{ c.name }}</span>
                    <span class="float-right text-gray-400 dark:text-gray-500 text-xs">{{ c.code }}</span>
                 </el-option>
               </el-select>
               <el-button type="primary" @click="downloadCountry" :loading="downloading">下载</el-button>
             </div>
          </div>

          <div>
            <h4 class="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">上传自定义数据</h4>
             <el-upload
                :auto-upload="true"
                :show-file-list="false"
                accept=".csv"
                :http-request="handleUploadMapData"
              >
                <el-button>点击上传 CSV 文件</el-button>
                <template #tip>
                  <div class="el-upload__tip">
                    格式要求: longitude,latitude,country,admin_1,admin_2,admin_3,admin_4
                  </div>
                </template>
              </el-upload>
          </div>
        </div>

        <!-- 下载进度提示：模拟进度推进，完成时以真实列表命中收尾 -->
        <div v-if="downloadPhase !== 'idle'" class="mt-4 p-3 bg-gray-50 dark:bg-gray-900 rounded-lg border border-gray-100 dark:border-gray-700">
          <div class="flex items-center justify-between mb-2">
            <span class="text-sm text-gray-700 dark:text-gray-300 flex items-center gap-2">
              <Loader2 v-if="downloadPhase === 'downloading'" class="w-4 h-4 animate-spin text-primary-500" />
              <CheckCircle2 v-else-if="downloadPhase === 'done'" class="w-4 h-4 text-green-500" />
              <AlertCircle v-else class="w-4 h-4" :class="downloadPhase === 'timeout' ? 'text-amber-500' : 'text-red-500'" />
              {{ downloadStatusText }}
            </span>
            <span class="text-xs text-gray-500 dark:text-gray-400 font-mono">{{ Math.round(downloadProgress) }}%</span>
          </div>
          <el-progress
            :percentage="Math.round(downloadProgress)"
            :status="downloadProgressStatus"
            :stroke-width="12"
            :show-text="false"
            striped
            :striped-flow="downloadPhase === 'downloading'"
          />
          <div class="text-xs text-gray-500 dark:text-gray-400 mt-2">{{ downloadHint }}</div>
        </div>

        <div class="mt-6">
           <div class="flex items-center justify-between mb-2">
             <h4 class="text-sm font-medium text-gray-700 dark:text-gray-300">已下载数据</h4>
             <el-button size="small" @click="handleRefreshMapData" :loading="refreshingMapData" plain>
               <RefreshCw class="w-4 h-4 mr-1" /> 刷新
             </el-button>
           </div>
           <div class="bg-gray-50 dark:bg-gray-900 rounded border dark:border-gray-700 overflow-hidden">
             <div v-if="downloadedCountries.length === 0" class="p-4 text-center text-gray-500 dark:text-gray-400 text-sm">暂无数据</div>
             <table v-else class="min-w-full text-sm">
               <thead class="bg-gray-100 dark:bg-gray-800">
                 <tr>
                   <th class="px-4 py-2 text-left font-medium text-gray-600 dark:text-gray-300">国家/地区</th>
                   <th class="px-4 py-2 text-left font-medium text-gray-600 dark:text-gray-300">代码</th>
                   <th class="px-4 py-2 text-left font-medium text-gray-600 dark:text-gray-300">文件名</th>
                 </tr>
               </thead>
               <tbody class="divide-y divide-gray-200 dark:divide-gray-700">
                 <tr v-for="item in downloadedCountries" :key="item.filename">
                   <td class="px-4 py-2 text-gray-800 dark:text-gray-200">{{ item.name }}</td>
                   <td class="px-4 py-2 text-gray-600 dark:text-gray-300 dark:text-gray-400">{{ item.code }}</td>
                   <td class="px-4 py-2 text-gray-500 dark:text-gray-400 font-mono text-xs flex items-center justify-end gap-2">
                      <span class="mr-auto">{{ item.filename }}</span>
                      <button
                        @click="downloadFile(item.filename)"
                        class="text-blue-500 hover:text-blue-700 p-1 disabled:opacity-50 disabled:cursor-not-allowed"
                        :title="downloadingFiles.has(item.filename) ? '下载中...' : '下载到本地'"
                        :disabled="downloadingFiles.has(item.filename)"
                      >
                        <Loader2 v-if="downloadingFiles.has(item.filename)" class="w-4 h-4 animate-spin" />
                        <Download v-else class="w-4 h-4" />
                      </button>
                      <button
                        @click="deleteFile(item.filename)"
                        class="text-red-500 hover:text-red-700 p-1 disabled:opacity-50 disabled:cursor-not-allowed"
                        title="删除文件"
                        :disabled="downloadingFiles.has(item.filename)"
                      >
                        <Trash2 class="w-4 h-4" />
                      </button>
                   </td>
                 </tr>
               </tbody>
             </table>
           </div>
        </div>
      </div>
        </div>
</SettingsSection>
</template>
<script setup lang="ts">
import SettingsSection from '@/components/ui/SettingsSection.vue'
import { useBasicSettingsContext } from '@/composables/settings/useBasicSettings'
import { CheckCircle2, AlertCircle, Download, Loader2, Trash2, RefreshCw, KeyRound, Plus, XCircle } from 'lucide-vue-next'
const { activeMapKeys, activeNames, addMapKey, countries, deleteFile, downloadCountry, downloadFile, downloadHint, downloadPhase, downloadProgress, downloadProgressStatus, downloadStatusText, downloadedCountries, downloading, downloadingFiles, handleRefreshMapData, handleUploadMapData, mapForm, mapKeyTests, providerNeedsKey, refreshingMapData, removeMapKey, resetMapKeyTest, resetMapKeyTests, saveMapSettings, savingMapSettings, selectedCountry, testAllMapKeys, testMapKey, testingAllMapKeys } = useBasicSettingsContext()
</script>
