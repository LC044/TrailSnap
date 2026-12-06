<template>
  <ResponsiveDialog
    history
    :model-value="modelValue"
    :title="`${ticketLabel(ticket?.type || reference?.type || '')}详情`"
    mobile-mode="fullscreen"
    mobile-back
    placement="right"
    max-width="40rem"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <!-- Loading Skeleton -->
    <div v-if="loading" class="space-y-4 py-4">
      <div class="aspect-[856/540] w-full animate-pulse rounded-2xl bg-gray-100 dark:bg-white/[0.05]" />
      <div class="grid grid-cols-2 gap-3">
        <div class="h-16 animate-pulse rounded-2xl bg-gray-100 dark:bg-white/[0.05]" />
        <div class="h-16 animate-pulse rounded-2xl bg-gray-100 dark:bg-white/[0.05]" />
      </div>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="py-12 text-center">
      <p class="text-sm text-gray-600 dark:text-gray-300">{{ error }}</p>
      <button class="ts-button ts-button-secondary mt-4" @click="load">
        重试加载
      </button>
    </div>

    <!-- Detail Studio Content -->
    <template v-else-if="ticket">
      <!-- Summary Header -->
      <div class="mb-3 flex items-baseline justify-between gap-2">
        <h3 class="truncate text-base font-bold text-gray-900 dark:text-white">
          {{ ticket.title }}
        </h3>
        <span class="shrink-0 text-xs font-medium text-gray-500 dark:text-gray-400">
          {{ ticketLabel(ticket.type) }}{{ ticket.code ? ` · ${ticket.code}` : '' }}
        </span>
      </div>

      <!-- 1. Interactive 3D Flippable Commemorative Pass Stage -->
      <CommemorativePassCard
        :ticket="ticket"
        @photo="(id) => emit('photo', id)"
        @edit="emit('edit', ticket)"
      />

      <!-- 2. Original Ticket Scan Strip (if photo exists) -->
      <button
        v-if="ticket.photo_id"
        type="button"
        class="group mt-4 flex w-full items-center gap-3.5 rounded-2xl border border-gray-200/80 bg-gray-50/80 p-2.5 text-left transition-all hover:border-primary-500/40 hover:bg-white dark:border-white/[0.08] dark:bg-white/[0.04] dark:hover:bg-white/[0.07]"
        aria-label="查看原票实拍大图"
        @click="emit('photo', ticket.photo_id)"
      >
        <div class="h-12 w-16 shrink-0 overflow-hidden rounded-xl bg-gray-200 dark:bg-gray-800">
          <img
            :src="thumbnailUrl(ticket.photo_id, 'small')"
            alt="原票实拍"
            class="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
          />
        </div>
        <div class="min-w-0 flex-1">
          <div class="text-xs font-semibold text-gray-900 dark:text-white">
            原票实拍影像
          </div>
          <div class="mt-0.5 text-[11px] text-gray-500 dark:text-gray-400">
            点击全屏检视原始纸质票据细节
          </div>
        </div>
        <ChevronRight class="mr-1 h-4 w-4 shrink-0 text-gray-400 transition-transform group-hover:translate-x-0.5 dark:text-gray-500" />
      </button>

      <!-- 3. Journey Telemetry Bento -->
      <section class="mt-5" aria-label="行程参数">
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          <div class="rounded-2xl border border-gray-100 bg-gray-50/70 p-3 dark:border-white/[0.06] dark:bg-white/[0.03]">
            <div class="flex items-center gap-1 text-[11px] text-gray-500 dark:text-gray-400">
              <User class="h-3 w-3" />
              <span>{{ ticket.type === 'train' ? '乘车人' : '乘机人' }}</span>
            </div>
            <div class="mt-1 truncate text-sm font-semibold text-gray-900 dark:text-white">
              {{ ticket.name || '未填写' }}
            </div>
          </div>

          <div class="rounded-2xl border border-gray-100 bg-gray-50/70 p-3 dark:border-white/[0.06] dark:bg-white/[0.03]">
            <div class="flex items-center gap-1 text-[11px] text-gray-500 dark:text-gray-400">
              <Armchair class="h-3 w-3" />
              <span>{{ ticket.type === 'train' ? '车厢席位' : '航班号' }}</span>
            </div>
            <div class="mt-1 truncate text-sm font-semibold text-gray-900 dark:text-white">
              {{ seatOrFlightInfo }}
            </div>
          </div>

          <div class="rounded-2xl border border-gray-100 bg-gray-50/70 p-3 dark:border-white/[0.06] dark:bg-white/[0.03]">
            <div class="flex items-center gap-1 text-[11px] text-gray-500 dark:text-gray-400">
              <Route class="h-3 w-3" />
              <span>行程里程</span>
            </div>
            <div class="mt-1 font-mono text-sm font-semibold text-gray-900 dark:text-white">
              {{ effectiveDistance ? `${effectiveDistance.toLocaleString('zh-CN')} km` : '待测算' }}
            </div>
          </div>

          <div class="rounded-2xl border border-gray-100 bg-gray-50/70 p-3 dark:border-white/[0.06] dark:bg-white/[0.03]">
            <div class="flex items-center gap-1 text-[11px] text-gray-500 dark:text-gray-400">
              <Clock class="h-3 w-3" />
              <span>历时 · 票面</span>
            </div>
            <div class="mt-1 truncate font-mono text-sm font-semibold text-gray-900 dark:text-white">
              {{ [formattedDuration, ticket.price !== null ? `¥${ticket.price}` : ''].filter(Boolean).join(' · ') || '未填写' }}
            </div>
          </div>
        </div>

        <!-- Travel Notes Quote -->
        <div
          v-if="ticket.comments"
          class="mt-3 rounded-2xl border border-amber-200/60 bg-amber-50/50 p-3.5 dark:border-amber-400/15 dark:bg-amber-500/[0.06]"
        >
          <div class="text-[11px] font-semibold text-amber-700 dark:text-amber-300">
            旅途手记
          </div>
          <p class="mt-1 whitespace-pre-wrap break-words text-sm leading-relaxed text-gray-700 dark:text-gray-200">
            {{ ticket.comments }}
          </p>
        </div>
      </section>

      <!-- 4. Linked Albums & Memories -->
      <section class="mt-6">
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-bold tracking-tight text-gray-900 dark:text-white">
            串联的旅途记忆
          </h3>
          <button
            type="button"
            class="text-xs font-medium text-primary-600 hover:underline dark:text-primary-400"
            @click="associate = true"
          >
            + 添加关联
          </button>
        </div>

        <div
          v-if="ticket.albums.length || ticket.memories.length"
          class="mt-3 space-y-2"
        >
          <template v-for="kind in ['album', 'memory'] as const" :key="kind">
            <div
              v-for="context in kind === 'album' ? ticket.albums : ticket.memories"
              :key="`${kind}:${context.id}`"
              class="flex items-center gap-2 rounded-2xl border border-gray-200/80 bg-white/80 p-2.5 pl-3 transition-colors hover:border-primary-500/40 dark:border-white/[0.07] dark:bg-white/[0.03]"
            >
              <button
                type="button"
                class="flex min-w-0 flex-1 items-center gap-3 text-left"
                @click="navigate(context)"
              >
                <span
                  class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600 dark:bg-primary-900/20 dark:text-primary-400"
                >
                  <component
                    :is="kind === 'album' ? Images : BookHeart"
                    class="h-4 w-4"
                  />
                </span>
                <span class="min-w-0 flex-1">
                  <span class="block text-[10px] font-medium text-gray-400 dark:text-gray-500">
                    {{ kind === 'album' ? '关联相册' : '关联回忆' }}
                  </span>
                  <span class="block truncate text-sm font-semibold text-gray-900 dark:text-white">
                    {{ context.title }}
                  </span>
                </span>
                <ChevronRight class="h-4 w-4 shrink-0 text-gray-400 dark:text-gray-500" />
              </button>
              <button
                type="button"
                class="ts-icon-button ts-button-ghost shrink-0 text-gray-400 hover:text-red-500"
                :disabled="unlinking"
                :aria-label="`解除与${context.title}的关联`"
                @click="unlink(context)"
              >
                <Unlink class="h-4 w-4" />
              </button>
            </div>
          </template>
        </div>

        <div
          v-else
          class="mt-3 rounded-2xl border border-dashed border-gray-200 bg-gray-50/60 p-4 text-center dark:border-white/10 dark:bg-white/[0.02]"
        >
          <p class="text-xs leading-relaxed text-gray-500 dark:text-gray-400">
            把这张票根与当时的相册或回忆串联起来，重温那段在路上的时光。
          </p>
        </div>
      </section>

      <!-- 5. Candidate Suggestions -->
      <section v-if="ticket.candidates.length" class="mt-6">
        <h3 class="text-sm font-bold tracking-tight text-gray-900 dark:text-white">
          时空相近 · 可能同行
        </h3>
        <div class="mt-2.5 space-y-2.5">
          <div
            v-for="candidate in ticket.candidates"
            :key="candidate.id"
            class="rounded-2xl border border-primary-500/25 bg-primary-50/40 p-3.5 dark:bg-primary-900/10"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <p class="break-words text-sm font-semibold text-gray-900 dark:text-white">
                  {{ candidate.title }}
                </p>
                <p class="mt-0.5 text-xs text-gray-500 dark:text-gray-400">
                  {{ candidate.reason || '出行时间与该回忆高度重合' }}
                </p>
              </div>
              <div class="flex shrink-0 gap-1.5">
                <button
                  class="ts-button ts-button-sm ts-button-primary"
                  :disabled="unlinking"
                  @click="confirm(candidate)"
                >
                  确认串联
                </button>
                <button
                  class="ts-button ts-button-sm ts-button-ghost"
                  :disabled="unlinking"
                  @click="unlink(candidate)"
                >
                  忽略
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- 6. 35mm Filmstrip Related Photos -->
      <section v-if="ticket.photos?.length" class="mt-6">
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-bold tracking-tight text-gray-900 dark:text-white">
            关联照片
          </h3>
          <span class="font-mono text-[11px] text-gray-400 dark:text-gray-500">
            {{ ticket.photos.length }} 张
          </span>
        </div>

        <div
          class="mt-3 rounded-2xl bg-slate-900 p-2.5 shadow-inner dark:bg-black/60"
        >
          <!-- Top Film Sprocket Holes -->
          <div class="mb-2 flex justify-between px-1 opacity-35" aria-hidden="true">
            <span
              v-for="n in 12"
              :key="`t-${n}`"
              class="h-1.5 w-2.5 rounded-[2px] bg-white"
            />
          </div>
          <div class="grid grid-cols-3 sm:grid-cols-4 gap-2">
            <button
              v-for="photo in ticket.photos"
              :key="photo.id"
              type="button"
              class="group/frame relative aspect-square overflow-hidden rounded-lg bg-slate-800"
              :aria-label="`查看${photo.filename}`"
              @click="emit('photo', photo.id)"
            >
              <img
                :src="thumbnailUrl(photo.id, 'small')"
                :alt="photo.filename"
                loading="lazy"
                class="h-full w-full object-cover transition-transform duration-300 group-hover/frame:scale-105"
              />
            </button>
          </div>
          <!-- Bottom Film Sprocket Holes -->
          <div class="mt-2 flex justify-between px-1 opacity-35" aria-hidden="true">
            <span
              v-for="n in 12"
              :key="`b-${n}`"
              class="h-1.5 w-2.5 rounded-[2px] bg-white"
            />
          </div>
        </div>
      </section>
    </template>

    <template v-if="ticket" #footer>
      <div class="flex items-center gap-2.5">
        <button
          class="ts-button ts-button-primary flex-1"
          @click="associate = true"
        >
          <Link class="h-4 w-4" />关联相册或回忆
        </button>
        <button
          class="ts-button ts-button-secondary"
          @click="emit('edit', ticket)"
        >
          <Pencil class="h-4 w-4" />编辑
        </button>
        <div class="relative">
          <button
            class="ts-icon-button ts-button-secondary"
            aria-label="更多票据操作"
            :aria-expanded="actions"
            @click="actions = !actions"
          >
            <MoreHorizontal class="h-5 w-5" />
          </button>
          <AdaptiveMenu
            v-model="actions"
            title="票据操作"
            mobile-presentation="popover"
            glass
          >
            <button
              class="ts-action-row"
              @click="
                actions = false;
                emit('paper', ticket);
              "
            >
              <Ticket />纪念票面
            </button>
            <button
              class="ts-action-row"
              @click="
                actions = false;
                emit('export', ticket);
              "
            >
              <Download />导出票据数据
            </button>
            <button
              class="ts-action-row text-red-600 dark:text-red-400"
              @click="
                actions = false;
                emit('delete', ticket);
              "
            >
              <Trash2 />删除票据
            </button>
          </AdaptiveMenu>
        </div>
      </div>
    </template>
  </ResponsiveDialog>

  <TicketAssociationDialog
    v-model="associate"
    :tickets="reference ? [reference] : []"
    :existing="ticket || undefined"
    @saved="load"
  />
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  Link,
  Unlink,
  Pencil,
  Trash2,
  Images,
  BookHeart,
  ChevronRight,
  MoreHorizontal,
  Download,
  Ticket,
  User,
  Armchair,
  Route,
  Clock,
} from "lucide-vue-next";
import AdaptiveMenu from "@/components/ui/AdaptiveMenu.vue";
import ResponsiveDialog from "@/components/ui/ResponsiveDialog.vue";
import TicketAssociationDialog from "./TicketAssociationDialog.vue";
import CommemorativePassCard from "./CommemorativePassCard.vue";
import { ticketWalletApi } from "@/api/ticketWallet";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";
import {
  ticketLabel,
  contextLink,
  type TicketRef,
  type TicketContext,
  type WalletTicket,
} from "@/types/ticketWallet";
import { formatTravelDuration } from "@/utils/ticketStatistics";
import { thumbnailUrl } from "@/utils/mediaUrl";

const props = defineProps<{
  modelValue: boolean;
  reference: TicketRef | null;
}>();

const emit = defineEmits<{
  "update:modelValue": [boolean];
  edit: [WalletTicket];
  paper: [WalletTicket];
  photo: [string];
  delete: [WalletTicket];
  export: [WalletTicket];
}>();

const router = useRouter();
const store = useTicketWalletStore();

const ticket = ref<WalletTicket | null>(null);
const loading = ref(false);
const error = ref("");
const associate = ref(false);
const actions = ref(false);
const unlinking = ref(false);

const effectiveDistance = computed(() => {
  if (!ticket.value) return 0;
  return Math.round(
    ticket.value.distance ||
      store.stats[ticket.value.key]?.distance_km ||
      0,
  );
});

const formattedDuration = computed(() => {
  if (!ticket.value) return "";
  const mins =
    ticket.value.duration ||
    store.stats[ticket.value.key]?.duration_minutes ||
    0;
  return mins ? formatTravelDuration(mins) : "";
});

const seatOrFlightInfo = computed(() => {
  if (!ticket.value) return "未填写";
  if (ticket.value.type === "flight") {
    return ticket.value.code || "直飞航班";
  }
  return (
    [
      ticket.value.carriage && `${ticket.value.carriage}车`,
      ticket.value.seat_num,
      ticket.value.seat_type,
    ]
      .filter(Boolean)
      .join(" · ") || "未填写"
  );
});

let version = 0;
async function load() {
  if (!props.reference || !props.modelValue) return;
  const request = ++version;
  loading.value = true;
  error.value = "";
  ticket.value = null;
  try {
    const data = await ticketWalletApi.detail(props.reference);
    if (request === version) ticket.value = data;
  } catch {
    if (request === version) error.value = "票据不存在、已删除或加载失败";
  } finally {
    if (request === version) loading.value = false;
  }
}

watch(
  [
    () => props.modelValue,
    () => props.reference?.type,
    () => props.reference?.id,
  ],
  () => {
    if (props.modelValue) void load();
    else {
      version++;
      associate.value = false;
      actions.value = false;
      ticket.value = null;
    }
  },
);

watch(
  () => store.revision,
  () => {
    if (props.modelValue) void load();
  },
);

function navigate(context: TicketContext) {
  void router.push(contextLink(context));
}

async function unlink(context: TicketContext) {
  if (!props.reference) return;
  try {
    await ElMessageBox.confirm(
      context.reason
        ? "排除这项候选？以后不会自动重新加入此回忆。"
        : "解除关联？票据和相关经历均会保留。",
      "解除关联",
      { confirmButtonText: "解除", cancelButtonText: "取消" },
    );
  } catch {
    return;
  }
  unlinking.value = true;
  try {
    await ticketWalletApi.link([props.reference], context, false);
    await store.changed();
    await load();
  } catch {
    ElMessage.error("解除失败，请重试");
  } finally {
    unlinking.value = false;
  }
}

async function confirm(context: TicketContext) {
  if (!props.reference) return;
  unlinking.value = true;
  try {
    await ticketWalletApi.link([props.reference], context);
    await store.changed();
    await load();
  } catch {
    ElMessage.error("关联失败");
  } finally {
    unlinking.value = false;
  }
}
</script>
