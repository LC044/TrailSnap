<template>
  <div class="ts-settings-page">
    <SettingsPageHeader title="令牌管理" description="管理外部工具访问相册的授权令牌">
      <template #actions>
      <el-button type="primary" @click="showCreateDialog = true">
        <Plus class="w-4 h-4 mr-1" />新增令牌
      </el-button>
      </template>
    </SettingsPageHeader>

    <!-- Usage Guide -->
    <div class="mb-6 bg-primary-50 dark:bg-gray-800/60 border border-primary-200 dark:border-gray-700 rounded-xl overflow-hidden">
      <div class="px-5 py-4 flex items-center justify-between cursor-pointer select-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-inset focus-visible:outline-none" role="button" tabindex="0" @click="guideExpanded = !guideExpanded" @keydown.enter.space.prevent="guideExpanded = !guideExpanded">
        <div class="flex items-center gap-2">
          <div class="w-8 h-8 rounded-lg bg-primary-500/10 flex items-center justify-center">
            <Info class="w-4 h-4 text-primary-500" />
          </div>
          <span class="font-semibold text-gray-800 dark:text-white">令牌使用说明</span>
        </div>
        <ChevronDown class="w-4 h-4 text-gray-400 transition-transform duration-200" :class="{ 'rotate-180': guideExpanded }" />
      </div>
      <transition name="fade">
        <div v-show="guideExpanded" class="px-5 pb-5 pt-0">
          <p class="text-sm text-gray-600 dark:text-gray-400 mb-4">令牌用于授权外部 AI 工具通过 API 访问或按所选权限操作你的相册数据，无需登录账号。</p>

          <div class="mb-4 rounded-lg border border-primary-200/60 bg-white p-3 dark:border-gray-700 dark:bg-gray-900">
            <p class="mb-1 text-sm font-semibold text-gray-700 dark:text-gray-300">MCP Server</p>
            <p class="mb-2 text-xs text-gray-500 dark:text-gray-400">在支持远程 MCP 的客户端中添加 Streamable HTTP 服务。</p>
            <div class="overflow-x-auto rounded-lg bg-gray-900 px-3 py-2 font-mono text-xs leading-relaxed text-green-400 dark:bg-gray-950">
              URL: &lt;TrailSnap 地址&gt;/api/mcp/<br>
              Authorization: Bearer <span class="text-amber-400">&lt;token&gt;</span>
            </div>
          </div>

          <div class="space-y-5">
            <!-- Step 1 -->
            <div class="flex gap-3">
              <div class="flex-shrink-0 w-6 h-6 rounded-full bg-primary-500 text-white text-xs font-bold flex items-center justify-center mt-0.5">1</div>
              <div class="min-w-0 flex-1">
                <p class="text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">安装 CLI 工具</p>
                <div class="bg-gray-900 dark:bg-gray-950 rounded-lg px-3 py-2 font-mono text-xs text-green-400 break-words leading-relaxed">
                  npm install -g trailsnap-cli<br>
                  trailsnap -v
                </div>
              </div>
            </div>
            <!-- Step 2 -->
            <div class="flex gap-3">
              <div class="flex-shrink-0 w-6 h-6 rounded-full bg-primary-500 text-white text-xs font-bold flex items-center justify-center mt-0.5">2</div>
              <div class="min-w-0 flex-1">
                <p class="text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">配置服务地址和令牌</p>
                <div class="bg-gray-900 dark:bg-gray-950 rounded-lg px-3 py-2 font-mono text-xs text-green-400 break-words leading-relaxed">
                  trailsnap config set --url &lt;url&gt; --token <span class="text-amber-400">&lt;token&gt;</span>
                </div>
              </div>
            </div>
            <!-- Step 3 -->
            <div class="flex gap-3">
              <div class="flex-shrink-0 w-6 h-6 rounded-full bg-primary-500 text-white text-xs font-bold flex items-center justify-center mt-0.5">3</div>
              <div class="min-w-0 flex-1">
                <p class="text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">查询或整理相册数据</p>
                <div class="bg-gray-900 dark:bg-gray-950 rounded-lg px-3 py-2 font-mono text-xs text-green-400 break-words leading-relaxed">
                  trailsnap photos list --limit 10<br>
                  trailsnap albums list<br>
                  trailsnap locations timeline --level city
                </div>
              </div>
            </div>
          </div>

          <!-- Agent Use Cases -->
          <div class="mt-5 pt-4 border-t border-primary-200/50 dark:border-gray-700">
            <p class="text-sm font-semibold text-gray-700 dark:text-gray-300 mb-3">AI Agent 能帮你做什么？</p>
            <div class="space-y-3">
              <div class="bg-white dark:bg-gray-900 rounded-lg p-3 border border-gray-100 dark:border-gray-700">
                <p class="text-xs font-semibold text-gray-700 dark:text-gray-300 mb-1.5">📖 生成旅行手账</p>
                <p class="text-xs text-gray-500 dark:text-gray-400 mb-2">对 AI 说「帮我写一篇去年国庆的旅行日记」，它会自动查询你的足迹时间线、筛选沿途照片、获取照片与描述，最终生成带图文的精美 HTML 手账页面。
                  <a href="https://trailsnap.cn/examples/travel-diary-2025-golden-week.html" target="_blank" class="text-primary-500 hover:underline">查看示例 →</a>
                </p>
              </div>
              <div class="bg-white dark:bg-gray-900 rounded-lg p-3 border border-gray-100 dark:border-gray-700">
                <p class="text-xs font-semibold text-gray-700 dark:text-gray-300 mb-1.5">🔍 智能找照片与自动整理</p>
                <p class="text-xs text-gray-500 dark:text-gray-400 mb-2">对 AI 说「找一下小明在西安的照片」或「把去年上海的照片整理成一个相册」，它会按授予的权限精准检索，或直接完成相册建档、打标与回忆保存。</p>
              </div>
            </div>
          </div>

          <p class="text-xs text-gray-500 dark:text-gray-400 mt-4">
            将令牌配置到 Claude Code / OpenClaw 等 AI Agent 后，即可用自然语言操作相册。详见
            <a href="https://trailsnap.cn/docs/guide/agent" target="_blank" class="text-primary-500 hover:underline">Agent Skills 文档</a>。
          </p>
        </div>
      </transition>
    </div>

    <!-- Desktop View -->
    <div class="hidden md:block ts-surface overflow-hidden">
      <el-table :data="tokens" style="width: 100%" v-loading="loading" class="tokens-table">
        <el-table-column prop="name" label="令牌名称" width="200" />
        <el-table-column label="令牌值" min-width="230">
          <template #default="{ row }">
            <div class="flex items-center gap-2">
              <span class="font-mono text-gray-500 dark:text-gray-400">
                {{ maskToken(row.token) }}
              </span>
              <el-button link type="primary" @click="copyToken(row.token)">
                <Copy class="w-4 h-4" />
              </el-button>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="isExpired(row.expires_at) ? 'danger' : 'success'" size="small" round>
              {{ isExpired(row.expires_at) ? '已过期' : '有效' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="Agent 权限" min-width="260">
          <template #default="{ row }">
            <div class="flex flex-wrap gap-1">
              <el-tag
                v-for="scope in (row.scopes || []).slice(0, 4)"
                :key="scope"
                :type="scopeTagType(scope)"
                size="small"
                effect="plain"
              >
                {{ scopeLabel(scope) }}
              </el-tag>
              <el-tooltip
                v-if="(row.scopes || []).length > 4"
                :content="(row.scopes || []).slice(4).map(scopeLabel).join('、')"
                placement="top"
              >
                <el-tag size="small" type="info" effect="plain" class="cursor-default">
                  +{{ (row.scopes || []).length - 4 }}
                </el-tag>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="过期时间" width="180">
          <template #default="{ row }">
            <span class="text-sm text-gray-600 dark:text-gray-300">{{ formatDate(row.expires_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="180">
          <template #default="{ row }">
            <span class="text-sm text-gray-500 dark:text-gray-400">{{ formatDate(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right" align="center">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click="openConnection(row)">
              <Plug class="w-4 h-4 mr-1" />接入
            </el-button>
            <el-popconfirm title="确定要删除这个令牌吗？删除后该令牌将失效！" @confirm="handleDelete(row.id)">
              <template #reference>
                <el-button type="danger" link size="small">
                  <Trash2 class="w-4 h-4" />
                </el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- Mobile View -->
    <div class="md:hidden space-y-3" v-loading="loading">
      <div v-if="tokens.length === 0 && !loading" class="text-center py-16">
        <div class="w-16 h-16 mx-auto mb-4 rounded-full bg-gray-100 dark:bg-gray-700 flex items-center justify-center">
          <Key class="w-7 h-7 text-gray-400 dark:text-gray-500" />
        </div>
        <p class="text-gray-500 dark:text-gray-400 mb-4">暂无令牌</p>
        <el-button type="primary" size="small" @click="showCreateDialog = true">创建第一个令牌</el-button>
      </div>
      <div v-for="token in tokens" :key="token.id" class="ts-surface ts-settings-panel space-y-3">
        <div class="flex justify-between items-start">
          <div class="font-semibold text-gray-800 dark:text-white">{{ token.name }}</div>
          <el-tag :type="isExpired(token.expires_at) ? 'danger' : 'success'" size="small" round>
            {{ isExpired(token.expires_at) ? '已过期' : '有效' }}
          </el-tag>
        </div>

        <div class="flex items-center gap-2 bg-gray-50 dark:bg-gray-900 p-2.5 rounded-lg">
          <span class="font-mono text-xs text-gray-600 dark:text-gray-300 break-all flex-1">
            {{ maskToken(token.token) }}
          </span>
          <el-button link type="primary" size="small" @click="copyToken(token.token)">
            <Copy class="w-4 h-4" />
          </el-button>
        </div>

        <div class="flex justify-between text-xs text-gray-500 dark:text-gray-400">
          <span>创建：{{ formatDate(token.created_at) }}</span>
          <span>过期：{{ formatDate(token.expires_at) }}</span>
        </div>

        <div class="flex flex-wrap gap-1">
          <el-tag
            v-for="scope in (token.scopes || [])"
            :key="scope"
            :type="scopeTagType(scope)"
            size="small"
            effect="plain"
          >
            {{ scopeLabel(scope) }}
          </el-tag>
        </div>

        <div class="pt-2 border-t border-gray-100 dark:border-gray-700 flex justify-end gap-2">
          <el-button type="primary" size="small" text @click="openConnection(token)">
            <Plug class="w-3.5 h-3.5 mr-1" />接入 Agent
          </el-button>
          <el-popconfirm title="确定要删除这个令牌吗？删除后该令牌将失效！" @confirm="handleDelete(token.id)">
            <template #reference>
              <el-button type="danger" size="small" text>
                <Trash2 class="w-3.5 h-3.5 mr-1" />删除
              </el-button>
            </template>
          </el-popconfirm>
        </div>
      </div>
    </div>

    <!-- Create Token Dialog -->
    <ResponsiveDialog
      v-model="showCreateDialog"
      title="新增令牌"
      max-width="36rem"
      mobile-mode="fullscreen"
      mobile-back
      :close-on-backdrop="false"
      :glass="false"
      history
    >
      <el-form ref="formRef" :model="formData" :rules="rules" label-position="top">
        <el-form-item label="令牌名称" prop="name">
          <el-input v-model="formData.name" size="large" placeholder="例如：Claude Code、OpenClaw" />
        </el-form-item>

        <el-form-item label="过期时间" prop="expires_at">
          <UnifiedDatePicker
            v-model="formData.expires_at"
            type="datetime"
            placeholder="选择过期时间"
            :disabled-date="disabledDate"
            :shortcuts="shortcuts"
            style="width: 100%"
          />
        </el-form-item>

        <el-form-item label="Agent 权限" prop="scopes">
          <div class="w-full space-y-3">
            <!-- Quick Presets -->
            <div class="grid grid-cols-3 gap-2">
              <button
                v-for="preset in scopePresets"
                :key="preset.id"
                type="button"
                class="min-h-[38px] px-2 rounded-xl text-xs font-medium border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500"
                :class="activePresetId === preset.id
                  ? 'border-primary-500 bg-primary-500/10 text-primary-600 dark:text-primary-400'
                  : 'border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-700 dark:text-gray-300 hover:border-primary-300 dark:hover:border-primary-600'"
                @click="applyPreset(preset)"
              >
                {{ preset.label }}
              </button>
            </div>

            <!-- Segmented Tier Tabs -->
            <div
              role="tablist"
              aria-label="权限分类"
              class="grid grid-cols-3 gap-1 rounded-xl bg-gray-100 p-1 dark:bg-gray-800/80"
            >
              <button
                v-for="group in scopeGroups"
                :key="group.key"
                type="button"
                role="tab"
                :aria-selected="activeScopeTab === group.key"
                class="min-h-[36px] rounded-lg px-2 py-1.5 text-xs font-medium transition-all flex items-center justify-center gap-1.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500"
                :class="scopeTabClass(group.key)"
                @click="activeScopeTab = group.key"
              >
                <span>{{ group.shortTitle }}</span>
                <span class="tabular-nums opacity-75">
                  {{ groupSelectedCount(group.key) }}/{{ group.options.length }}
                </span>
              </button>
            </div>

            <!-- Active Tab Sub-header -->
            <div class="flex items-center justify-between gap-2 px-0.5">
              <span
                v-if="activeScopeTab === 'high_risk'"
                class="inline-flex items-center gap-1 text-xs font-medium text-amber-700 dark:text-amber-300"
              >
                <ShieldAlert class="w-3.5 h-3.5 shrink-0" />
                高危权限请仅授予可信工具
              </span>
              <span v-else class="text-xs text-gray-500 dark:text-gray-400">
                已选 {{ formData.scopes.length }} 项
              </span>

              <button
                v-if="activeScopeTab !== 'high_risk'"
                type="button"
                class="text-xs font-medium text-primary-600 dark:text-primary-400 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 rounded px-1 py-0.5"
                @click="toggleGroupAll(activeScopeTab)"
              >
                {{ isGroupAllSelected(activeScopeTab) ? '清空本组' : '本组全选' }}
              </button>
            </div>

            <!-- Full-row Tappable Permission Cards -->
            <div class="space-y-2" role="group" :aria-label="activeScopeGroup.title">
              <button
                v-for="option in activeScopeGroup.options"
                :key="option.value"
                type="button"
                role="checkbox"
                :aria-checked="isScopeSelected(option.value)"
                class="w-full min-h-[52px] px-3.5 py-2.5 rounded-xl border text-left flex items-center justify-between gap-3 transition-all active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500"
                :class="scopeCardClass(option)"
                @click="toggleScope(option.value)"
              >
                <div class="min-w-0 flex-1">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <span class="text-sm font-medium text-gray-900 dark:text-gray-100">
                      {{ option.label }}
                    </span>
                    <span
                      v-if="option.badge"
                      class="inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-semibold bg-amber-500/15 text-amber-700 dark:text-amber-300"
                    >
                      {{ option.badge }}
                    </span>
                  </div>
                  <p class="mt-0.5 text-xs text-gray-500 dark:text-gray-400 leading-relaxed">
                    {{ option.description }}
                  </p>
                </div>

                <span
                  class="w-5 h-5 shrink-0 rounded-full border flex items-center justify-center transition-colors"
                  :class="scopeIndicatorClass(option)"
                  aria-hidden="true"
                >
                  <Check v-if="isScopeSelected(option.value)" class="w-3.5 h-3.5" />
                </span>
              </button>
            </div>

            <p class="text-xs text-gray-500 dark:text-gray-400 leading-relaxed">
              隐私保险箱、账号密码、系统密钥与永久清空回收站始终不开放。
            </p>
          </div>
        </el-form-item>

        <el-form-item label="验证密码" prop="password" class="!mb-0">
          <el-input v-model="formData.password" size="large" type="password" show-password placeholder="请输入当前用户密码" />
        </el-form-item>
      </el-form>

      <template #footer>
        <div class="flex gap-3 md:justify-end">
          <el-button size="large" class="flex-1 md:flex-none !ml-0" @click="showCreateDialog = false">取消</el-button>
          <el-button type="primary" size="large" class="flex-1 md:flex-none !ml-0" :loading="creating" @click="handleCreate">确定</el-button>
        </div>
      </template>
    </ResponsiveDialog>

    <ResponsiveDialog
      v-model="showConnectionDialog"
      title="接入 AI Agent（二选一）"
      max-width="42rem"
      mobile-mode="sheet"
      :glass="false"
      history
    >
      <div v-if="selectedToken" class="space-y-5">
        <div>
          <div class="mb-2 flex items-center justify-between gap-3">
            <div>
              <p class="text-sm font-semibold text-gray-800 dark:text-white">1. SKILL</p>
              <p class="text-xs text-gray-500 dark:text-gray-400">先保存 TrailSnap 配置，再安装 SKILL。</p>
            </div>
            <el-button type="primary" plain size="small" @click="copyText(piSetupCommands, 'SKILL安装命令')"><Copy class="mr-1 h-4 w-4" />复制</el-button>
          </div>
          <pre class="max-h-44 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-gray-900 p-3 text-xs leading-relaxed text-green-400 dark:bg-gray-950">{{ piSetupCommands }}</pre>
          <p class="mt-2 text-xs text-gray-500 dark:text-gray-400">把以上命令复制到你的Agent中运行。</p>
        </div>

        <div>
          <div class="mb-2 flex items-center justify-between gap-3">
            <div>
              <p class="text-sm font-semibold text-gray-800 dark:text-white">2. 通用 Streamable HTTP MCP</p>
              <p class="text-xs text-gray-500 dark:text-gray-400">适用于支持远程 HTTP MCP 配置的客户端。</p>
            </div>
            <el-button type="primary" plain size="small" @click="copyText(genericMcpConfig, 'MCP 配置')"><Copy class="mr-1 h-4 w-4" />复制</el-button>
          </div>
          <pre class="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-gray-900 p-3 text-xs leading-relaxed text-green-400 dark:bg-gray-950">{{ genericMcpConfig }}</pre>
        </div>

        <p class="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-300">
          配置中包含完整令牌。只复制到可信客户端，不要分享给其他人。
        </p>
      </div>
    </ResponsiveDialog>
  </div>
</template>

<script setup lang="ts">
import SettingsPageHeader from '@/components/ui/SettingsPageHeader.vue'
import UnifiedDatePicker from '@/components/ui/UnifiedDatePicker.vue'
import ResponsiveDialog from '@/components/ui/ResponsiveDialog.vue'
import { ref, onMounted, reactive, computed, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { getTokens, createToken, deleteToken, type AgentToken, type AgentTokenScope } from '@/api/token'
import { Copy, Plus, Trash2, Info, ChevronDown, Key, Plug, Check, ShieldAlert } from 'lucide-vue-next'

type ScopeTier = 'read' | 'write' | 'high_risk'

interface ScopeOption {
  value: AgentTokenScope
  label: string
  description: string
  tier: ScopeTier
  badge?: string
}

interface ScopeGroup {
  key: ScopeTier
  shortTitle: string
  title: string
  options: ScopeOption[]
}

interface ScopePreset {
  id: string
  label: string
  defaultTab: ScopeTier
  scopes: AgentTokenScope[]
}

const DEFAULT_SCOPES: AgentTokenScope[] = ['photos:read', 'albums:read', 'people:read']

const scopeGroups: ScopeGroup[] = [
  {
    key: 'read',
    shortTitle: '只读',
    title: '只读权限',
    options: [
      { value: 'photos:read', label: '读取照片', description: '搜索照片、位置、标签与回忆线索', tier: 'read' },
      { value: 'albums:read', label: '读取相册', description: '查询相册列表与相册内照片', tier: 'read' },
      { value: 'people:read', label: '读取人物', description: '查询人物列表与时间线', tier: 'read' },
      { value: 'tasks:read', label: '查看后台任务', description: '查看任务进度、失败记录与挂载目录', tier: 'read' },
    ],
  },
  {
    key: 'write',
    shortTitle: '写入',
    title: '写入与创作',
    options: [
      { value: 'albums:propose', label: '提出相册方案', description: '仅创建待确认计划，不直接修改相册', tier: 'write' },
      { value: 'photos:upload', label: '上传照片', description: '上传照片/视频与分片备份', tier: 'write' },
      { value: 'photos:write', label: '编辑照片信息', description: '修改时间、地点、标签与景区（不动原文件）', tier: 'write' },
      { value: 'albums:write', label: '管理相册', description: '直接创建/修改相册、封面与增删照片', tier: 'write' },
      { value: 'people:write', label: '管理人物与人脸', description: '创建/重命名人物、合并与调整归属', tier: 'write' },
      { value: 'stories:write', label: '创作回忆与作品', description: '保存回忆、篇章日记、日文案与手账 HTML', tier: 'write' },
      { value: 'tasks:write', label: '调度后台任务', description: '触发扫描、重建索引、重试或取消任务', tier: 'write' },
    ],
  },
  {
    key: 'high_risk',
    shortTitle: '高危',
    title: '高危权限',
    options: [
      {
        value: 'photos:delete',
        label: '删除照片（进回收站）',
        description: '软删除或恢复照片，不含永久清空',
        tier: 'high_risk',
        badge: '高危',
      },
      {
        value: 'toolbox:execute',
        label: '工具箱批量整理',
        description: '扫描去重，或移动/重命名磁盘物理文件',
        tier: 'high_risk',
        badge: '改磁盘文件',
      },
    ],
  },
]

const scopeOptions: ScopeOption[] = scopeGroups.flatMap(group => group.options)

const scopePresets: ScopePreset[] = [
  {
    id: 'readonly',
    label: '只读探索',
    defaultTab: 'read',
    scopes: ['photos:read', 'albums:read', 'people:read'],
  },
  {
    id: 'organize',
    label: 'AI 整理',
    defaultTab: 'write',
    scopes: ['photos:read', 'albums:read', 'people:read', 'photos:write', 'albums:write', 'stories:write'],
  },
  {
    id: 'upload',
    label: '上传同步',
    defaultTab: 'write',
    scopes: ['photos:upload', 'tasks:read', 'tasks:write'],
  },
]

const tokens = ref<AgentToken[]>([])
const loading = ref(false)
const guideExpanded = ref(true)
const showConnectionDialog = ref(false)
const selectedToken = ref<AgentToken | null>(null)

const showCreateDialog = ref(false)
const creating = ref(false)
const formRef = ref<FormInstance>()
const activeScopeTab = ref<ScopeTier>('read')

const formData = reactive({
  name: '',
  expires_at: '',
  password: '',
  scopes: [...DEFAULT_SCOPES] as AgentTokenScope[]
})

const activeScopeGroup = computed(
  () => scopeGroups.find(group => group.key === activeScopeTab.value) || scopeGroups[0]
)

const activePresetId = computed(() => {
  const current = [...formData.scopes].sort().join(',')
  return scopePresets.find(preset => [...preset.scopes].sort().join(',') === current)?.id || ''
})

const isScopeSelected = (scope: AgentTokenScope) => formData.scopes.includes(scope)

const groupSelectedCount = (tier: ScopeTier) => {
  const group = scopeGroups.find(item => item.key === tier)
  if (!group) return 0
  return group.options.filter(option => formData.scopes.includes(option.value)).length
}

const isGroupAllSelected = (tier: ScopeTier) => {
  const group = scopeGroups.find(item => item.key === tier)
  if (!group) return false
  return group.options.every(option => formData.scopes.includes(option.value))
}

const toggleScope = (scope: AgentTokenScope) => {
  if (formData.scopes.includes(scope)) {
    formData.scopes = formData.scopes.filter(item => item !== scope)
  } else {
    formData.scopes = [...formData.scopes, scope]
  }
  formRef.value?.validateField('scopes').catch(() => {})
}

const toggleGroupAll = (tier: ScopeTier) => {
  const group = scopeGroups.find(item => item.key === tier)
  if (!group) return
  const groupValues = group.options.map(option => option.value)
  if (isGroupAllSelected(tier)) {
    formData.scopes = formData.scopes.filter(scope => !groupValues.includes(scope))
  } else {
    const next = new Set([...formData.scopes, ...groupValues])
    formData.scopes = Array.from(next)
  }
  formRef.value?.validateField('scopes').catch(() => {})
}

const applyPreset = (preset: ScopePreset) => {
  formData.scopes = [...preset.scopes]
  activeScopeTab.value = preset.defaultTab
  formRef.value?.validateField('scopes').catch(() => {})
}

const scopeTabClass = (tier: ScopeTier) => {
  const active = activeScopeTab.value === tier
  if (tier === 'high_risk') {
    if (active) {
      return 'bg-white dark:bg-gray-900 text-amber-700 dark:text-amber-300 shadow-sm'
    }
    if (groupSelectedCount('high_risk') > 0) {
      return 'text-amber-700 dark:text-amber-300 hover:text-amber-800 dark:hover:text-amber-200'
    }
    return 'text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-200'
  }
  return active
    ? 'bg-white dark:bg-gray-900 text-gray-900 dark:text-white shadow-sm'
    : 'text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-200'
}

const scopeCardClass = (option: ScopeOption) => {
  const selected = isScopeSelected(option.value)
  if (option.tier === 'high_risk') {
    return selected
      ? 'border-amber-400 bg-amber-50 dark:border-amber-600/80 dark:bg-amber-950/35'
      : 'border-gray-200 bg-white dark:border-gray-700/80 dark:bg-gray-900/50 hover:border-amber-300 dark:hover:border-amber-700'
  }
  return selected
    ? 'border-primary-500/70 bg-primary-50/70 dark:border-primary-500/60 dark:bg-primary-500/10'
    : 'border-gray-200 bg-white dark:border-gray-700/80 dark:bg-gray-900/50 hover:border-primary-300 dark:hover:border-primary-600'
}

const scopeIndicatorClass = (option: ScopeOption) => {
  const selected = isScopeSelected(option.value)
  if (!selected) {
    return 'border-gray-300 dark:border-gray-600 bg-transparent'
  }
  return option.tier === 'high_risk'
    ? 'border-amber-500 bg-amber-500 text-white'
    : 'border-primary-500 bg-primary-500 text-white'
}

const resetCreateForm = () => {
  formRef.value?.resetFields()
  formData.scopes = [...DEFAULT_SCOPES]
  activeScopeTab.value = 'read'
}

watch(showCreateDialog, (open) => {
  if (!open) {
    resetCreateForm()
  }
})

const findScopeOption = (scope: AgentTokenScope) => scopeOptions.find(option => option.value === scope)
const scopeLabel = (scope: AgentTokenScope) => findScopeOption(scope)?.label || scope
const scopeTagType = (scope: AgentTokenScope): 'info' | 'primary' | 'danger' | 'warning' => {
  const option = findScopeOption(scope)
  if (!option || option.tier === 'read') return 'info'
  if (option.tier === 'high_risk') return scope === 'photos:delete' ? 'danger' : 'warning'
  return 'primary'
}

const publicTrailSnapUrl = computed(() => window.location.origin.replace(/\/$/, ''))
const piSetupCommands = computed(() => selectedToken.value ? [
  '帮我安装 trailsnap-cli 和 skill：https://trailsnap.cn/install.md',
`我的 TrailSnap 地址是 ${publicTrailSnapUrl.value}`,
`我的token 是 ${selectedToken.value.token}`,
].join('\n') : '')
const genericMcpConfig = computed(() => selectedToken.value ? JSON.stringify({
  mcpServers: {
    trailsnap: {
      type: 'http',
      url: `${publicTrailSnapUrl.value}/api/mcp/`,
      headers: { Authorization: `Bearer ${selectedToken.value.token}` }
    }
  }
}, null, 2) : '')

const openConnection = (token: AgentToken) => {
  selectedToken.value = token
  showConnectionDialog.value = true
}

const shortcuts = [
  {
    text: '一天后',
    value: () => {
      const date = new Date()
      date.setTime(date.getTime() + 3600 * 1000 * 24)
      return date
    },
  },
  {
    text: '一周后',
    value: () => {
      const date = new Date()
      date.setTime(date.getTime() + 3600 * 1000 * 24 * 7)
      return date
    },
  },
  {
    text: '一个月后',
    value: () => {
      const date = new Date()
      date.setMonth(date.getMonth() + 1)
      return date
    },
  },
  {
    text: '一年后',
    value: () => {
      const date = new Date()
      date.setFullYear(date.getFullYear() + 1)
      return date
    },
  },
]

const rules = reactive<FormRules>({
  name: [
    { required: true, message: '请输入令牌名称', trigger: 'blur' },
    { min: 2, max: 20, message: '长度在 2 到 20 个字符', trigger: 'blur' }
  ],
  expires_at: [
    { required: true, message: '请选择过期时间', trigger: 'change' }
  ],
  password: [
    { required: true, message: '请输入密码验证身份', trigger: 'blur' }
  ],
  scopes: [
    { type: 'array', required: true, min: 1, message: '至少选择一个权限', trigger: 'change' }
  ]
})

const fetchTokens = async () => {
  loading.value = true
  try {
    const res = await getTokens()
    tokens.value = res.data
  } catch (error: any) {
    ElMessage.error(error.message || '获取令牌列表失败')
  } finally {
    loading.value = false
  }
}

const handleCreate = async () => {
  if (!formRef.value) return

  await formRef.value.validate(async (valid) => {
    if (valid) {
      creating.value = true
      try {
        const payload = {
          ...formData,
          expires_at: new Date(formData.expires_at).toISOString()
        }
        await createToken(payload)
        ElMessage.success('令牌创建成功')
        showCreateDialog.value = false
        fetchTokens()
      } catch (error: any) {
        ElMessage.error(error.message || '创建令牌失败，可能是密码错误')
      } finally {
        creating.value = false
      }
    }
  })
}

const handleDelete = async (id: string) => {
  try {
    await deleteToken(id)
    ElMessage.success('令牌已删除')
    fetchTokens()
  } catch (error: any) {
    ElMessage.error(error.message || '删除令牌失败')
  }
}

const disabledDate = (time: Date) => {
  return time.getTime() < Date.now()
}

const maskToken = (token: string) => {
  if (!token) return ''
  if (token.length <= 10) return '*'.repeat(token.length)
  return token.substring(0, 4) + '...'.padEnd(10, '*') + '...' + token.substring(token.length - 4)
}

const copyText = async (value: string, label = '内容') => {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(value)
    } else {
      const textArea = document.createElement('textarea')
      textArea.value = value
      textArea.style.position = 'fixed'
      textArea.style.left = '-999999px'
      textArea.style.top = '-999999px'
      document.body.appendChild(textArea)
      textArea.focus()
      textArea.select()

      const successful = document.execCommand('copy')
      document.body.removeChild(textArea)

      if (!successful) {
        throw new Error('Fallback copy command failed')
      }
    }
    ElMessage.success(`${label}已复制到剪贴板`)
  } catch (err) {
    console.error('Copy failed:', err)
    ElMessage.error('复制失败，请手动选择复制')
  }
}

const copyToken = (token: string) => copyText(token, '令牌')

const isExpired = (dateStr: string) => {
  return new Date(dateStr).getTime() < Date.now()
}

const formatDate = (dateStr: string) => {
  if (!dateStr) return ''
  const date = new Date(dateStr)
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
}

onMounted(() => {
  fetchTokens()
})
</script>
