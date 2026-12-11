<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import type { DisplayWindow, ViewerLayer } from "../viewer";
import AppIcon from "./AppIcon.vue";
import VolumeScene from "./VolumeScene.vue";

const props = defineProps<{
  sourceId: string; title: string; phase: string; volumeUrl: string;
  sliceUrl: (index: number, window: DisplayWindow) => string; sliceCount: number; slice: number;
  windowLow: number; windowHigh: number;
  width: number; height: number; layers: ViewerLayer[]; opacity: number;
}>();
const emit = defineEmits<{ 'update:slice': [value: number] }>();
const stage = ref<HTMLDivElement | null>(null);
const zoom = ref(1);
const pan = ref({ x: 0, y: 0 });
const loading = ref(false);
const error = ref("");
const brightness = ref(0);
const contrast = ref(0);
const displayWindow = computed<DisplayWindow>(() => {
  const width = props.windowHigh - props.windowLow;
  return { level: (props.windowLow + props.windowHigh) / 2 - brightness.value / 100 * width,
    width: Math.max(.01, width * 2 ** (-contrast.value / 25)) };
});
const frame = ref<{ id: string; slice: number; ct: string; window: DisplayWindow; overlays: { id: string; url: string }[] } | null>(null);
const visibleFrame = computed(() => frame.value?.id === props.sourceId ? frame.value : null);
const safeOverlays = computed(() => visibleFrame.value?.overlays.filter(overlay => props.layers.some(layer => layer.id === overlay.id && layer.visible && layer.sliceUrl(visibleFrame.value!.slice) === overlay.url)) || []);
let version = 0;
let frameTimer: number | undefined;
let pointer: { x: number; y: number } | null = null;

watch(() => props.sourceId, resetView);
watch(() => [props.sourceId, props.windowLow, props.windowHigh], resetWindow);
watch(() => [props.sourceId, props.slice, displayWindow.value.level, displayWindow.value.width, props.layers.filter(layer => layer.visible).map(layer => layer.sliceUrl(props.slice)).join("|")], () => {
  ++version;
  window.clearTimeout(frameTimer);
  frameTimer = window.setTimeout(() => { void loadFrame(); }, 80);
}, { immediate: true });
onMounted(() => window.addEventListener("resize", clampPan));
onUnmounted(() => { ++version; window.clearTimeout(frameTimer); window.removeEventListener("resize", clampPan); });

async function loadFrame(): Promise<void> {
  const request = ++version;
  const id = props.sourceId;
  const index = props.slice;
  const window = { ...displayWindow.value };
  const ct = props.sliceUrl(index, window);
  const overlays = props.layers.filter(layer => layer.visible).map(layer => ({ id: layer.id, url: layer.sliceUrl(index) }));
  loading.value = true; error.value = "";
  try {
    await Promise.all([ct, ...overlays.map(layer => layer.url)].map(url => new Promise<void>((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve();
      image.onerror = () => reject(new Error("Не удалось загрузить срез или слой. Повторите загрузку среза."));
      image.src = url;
    })));
    if (request === version) frame.value = { id, slice: index, ct, window, overlays };
  } catch (cause) {
    if (request === version) error.value = cause instanceof Error ? cause.message : "Не удалось загрузить срез.";
  } finally { if (request === version) loading.value = false; }
}
function resetView(): void { zoom.value = 1; pan.value = { x: 0, y: 0 }; }
function resetWindow(): void { brightness.value = 0; contrast.value = 0; }
function clampPan(): void {
  if (!stage.value) return;
  const { clientWidth: w, clientHeight: h } = stage.value;
  const fit = Math.min(w / props.width, h / props.height);
  const x = Math.max(0, (props.width * fit * zoom.value - w) / 2);
  const y = Math.max(0, (props.height * fit * zoom.value - h) / 2);
  pan.value = { x: Math.max(-x, Math.min(x, pan.value.x)), y: Math.max(-y, Math.min(y, pan.value.y)) };
}
function changeZoom(delta: number): void { zoom.value = Math.max(1, Math.min(4, +(zoom.value + delta).toFixed(2))); clampPan(); }
function startPan(event: PointerEvent): void {
  if (zoom.value === 1) return;
  pointer = { x: event.clientX, y: event.clientY };
  (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
}
function movePan(event: PointerEvent): void {
  if (!pointer) return;
  pan.value = { x: pan.value.x + event.clientX - pointer.x, y: pan.value.y + event.clientY - pointer.y };
  pointer = { x: event.clientX, y: event.clientY };
  clampPan();
}
</script>

<template>
  <div class="study-viewer" :data-source="sourceId">
    <section class="study-slices" aria-label="Просмотр срезов КТ">
      <div class="viewer__toolbar">
        <h2 :title="title">{{ title }}</h2><span class="viewer__phase">{{ phase }}</span>
        <div class="zoom-controls" aria-label="Масштаб изображения">
          <button type="button" aria-label="Уменьшить" @click="changeZoom(-.2)"><AppIcon name="minus" /></button>
          <button type="button" aria-label="Сбросить масштаб и перемещение" @click="resetView">{{ Math.round(zoom * 100) }}%</button>
          <button type="button" aria-label="Увеличить" @click="changeZoom(.2)"><AppIcon name="plus" /></button>
        </div>
      </div>
      <fieldset class="ct-window-controls">
        <legend>Отображение КТ</legend>
        <div class="ct-window-controls__sliders">
          <label><span>Яркость <output>{{ brightness > 0 ? '+' : '' }}{{ brightness }}%</output></span><input v-model.number="brightness" type="range" min="-100" max="100" step="1" aria-label="Яркость КТ" /></label>
          <label><span>Контраст <output>{{ contrast > 0 ? '+' : '' }}{{ contrast }}%</output></span><input v-model.number="contrast" type="range" min="-100" max="100" step="1" aria-label="Контраст КТ" /></label>
          <button type="button" class="quiet-button" :disabled="brightness === 0 && contrast === 0" @click="resetWindow">Сбросить</button>
        </div>
        <p>Уровень (WL) {{ displayWindow.level.toFixed(1) }} · ширина (WW) {{ displayWindow.width.toFixed(1) }}. Только отображение, исходные данные не меняются.</p>
      </fieldset>
      <div ref="stage" class="viewer__stage study-slices__stage" :class="{ 'viewer__stage--pannable': zoom > 1 }" :aria-busy="loading" @wheel.prevent="changeZoom($event.deltaY < 0 ? .2 : -.2)" @pointerdown="startPan" @pointermove="movePan" @pointerup="pointer = null" @pointercancel="pointer = null">
        <div v-if="visibleFrame" class="scan-stack" :style="{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }">
          <img :src="visibleFrame.ct" alt="Срез компьютерной томографии" draggable="false" />
          <img v-for="overlay in safeOverlays" :key="overlay.id" :data-layer="overlay.id" class="scan-overlay" :src="overlay.url" alt="" :style="{ opacity }" draggable="false" />
        </div>
        <span v-if="loading" class="demo-loading" role="status"><i class="status-spinner" aria-hidden="true"></i>Загрузка среза…</span>
      </div>
      <p v-if="error" class="error-banner" role="alert">{{ error }} <button type="button" class="quiet-button" @click="loadFrame">Повторить загрузку среза</button></p>
      <div v-if="layers.length" class="viewer__legend" aria-label="Обозначения разметки">
        <span v-for="layer in layers" :key="layer.id" :class="{ 'viewer__legend--hidden': !layer.visible }"><i class="legend-dot" :style="{ background: layer.color }" aria-hidden="true"></i>{{ layer.label }}</span>
      </div>
      <slot name="scale"></slot>
      <div class="slice-control">
        <button type="button" aria-label="Предыдущий срез" :disabled="slice === 0" @click="emit('update:slice', slice - 1)">‹</button>
        <input type="range" :value="slice" min="0" :max="sliceCount - 1" aria-label="Номер среза" @input="emit('update:slice', Number(($event.target as HTMLInputElement).value))" />
        <button type="button" aria-label="Следующий срез" :disabled="slice === sliceCount - 1" @click="emit('update:slice', slice + 1)">›</button>
        <span>Срез {{ (visibleFrame?.slice ?? slice) + 1 }} / {{ sliceCount }}</span>
      </div>
    </section>
    <VolumeScene :key="sourceId" :volume-url="volumeUrl" :layers="layers" :slice="visibleFrame?.slice ?? slice" :slice-count="sliceCount" :opacity="opacity" :display-window="visibleFrame?.window ?? displayWindow" @update:slice="emit('update:slice', $event)" />
  </div>
</template>
