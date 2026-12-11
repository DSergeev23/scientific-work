<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import type { Niivue, NVImage, NVMesh } from "@niivue/niivue";
import { fetchSurface, type DisplayWindow, type ViewerLayer } from "../viewer";
import AppIcon from "./AppIcon.vue";

const props = defineProps<{ volumeUrl: string; layers: ViewerLayer[]; slice: number; sliceCount: number; opacity: number; displayWindow: DisplayWindow }>();
const emit = defineEmits<{ 'update:slice': [value: number] }>();
const canvas = ref<HTMLCanvasElement | null>(null);
const canvasKey = ref(0);
const loading = ref(false);
const surfacesLoading = ref(false);
const error = ref("");
const surfaceError = ref("");
const showSlices = ref(false);
const emptyLayers = ref<string[]>([]);
const ready = ref(false);
const rotation = ref("0° / 0°");
const scale = ref(1);
const hasVisibleSurface = computed(() => props.layers.some(layer => layer.surfaceUrl && layer.visible && !emptyLayers.value.includes(layer.label)));
let engine: Niivue | null = null;
let ctImage: NVImage | null = null;
let meshes = new Map<string, NVMesh>();
let version = 0;
let surfaceVersion = 0;
let volumeAbort: AbortController | null = null;
let surfaceAbort: AbortController | null = null;
let mounted = false;

onMounted(() => { mounted = true; void initialize(); });
onUnmounted(() => { mounted = false; ++version; release(); });
watch(() => props.volumeUrl, () => { if (mounted) void initialize(); });
watch(() => props.layers.map(layer => `${layer.id}:${layer.surfaceUrl || ""}`).join("|"), () => {
  clearMeshes();
  if (ready.value) void loadSurfaces();
}, { flush: "sync" });
watch(() => [props.layers.map(layer => `${layer.id}:${layer.visible}:${layer.color}`).join("|"), props.opacity], applyVisibility);
watch(() => props.slice, syncSlice);
watch(() => [props.displayWindow.level, props.displayWindow.width], applyWindow);
watch(showSlices, updateCTPlanes);

function clearMeshes(): void {
  ++surfaceVersion;
  surfaceAbort?.abort();
  if (engine) for (const mesh of meshes.values()) engine.removeMesh(mesh);
  meshes.clear();
  emptyLayers.value = [];
}
function release(): void {
  volumeAbort?.abort();
  clearMeshes();
  if (engine) {
    engine.cleanup();
    engine._gl?.getExtension("WEBGL_lose_context")?.loseContext();
    engine.volumes = [];
    engine = null;
  }
  ready.value = false;
  ctImage = null;
}
async function initialize(): Promise<void> {
  const request = ++version;
  release();
  error.value = "";
  loading.value = true;
  surfacesLoading.value = false;
  showSlices.value = !props.layers.some(layer => layer.surfaceUrl);
  scale.value = 1;
  canvasKey.value++;
  await nextTick();
  const abort = new AbortController();
  volumeAbort = abort;
  let local: Niivue | null = null;
  try {
    const { Niivue, NVImage, SLICE_TYPE } = await import("@niivue/niivue");
    if (request !== version || !mounted || !canvas.value) return;
    if (!canvas.value.getContext("webgl2")) throw new Error("Браузер не поддерживает WebGL2. Включите аппаратное ускорение или откройте приложение в другом браузере. Срезы КТ доступны выше.");
    local = new Niivue({
      sliceType: SLICE_TYPE.RENDER, backColor: [0.02, 0.02, 0.02, 1],
      isOrientCube: true, isColorbar: false, showLegend: false, textHeight: .025,
      dragAndDropEnabled: false, logLevel: "error", isAntiAlias: false,
      loadingText: "", show3Dcrosshair: false,
    });
    engine = local;
    await local.attachToCanvas(canvas.value);
    if (request !== version || abort.signal.aborted) return;
    local.onAzimuthElevationChange = (azimuth, elevation) => { rotation.value = `${Math.round(azimuth)}° / ${Math.round(elevation)}°`; };
    local.onLocationChange = () => {
      if (request !== version || !engine) return;
      const z = Math.max(0, Math.min(props.sliceCount - 1, Math.floor(engine.scene.crosshairPos[2] * props.sliceCount)));
      if (z !== props.slice) emit("update:slice", z);
    };
    const response = await fetch(props.volumeUrl, { signal: abort.signal });
    if (!response.ok) throw new Error("Не удалось загрузить объём КТ для 3D. Повторите загрузку.");
    const image = await NVImage.loadFromUrl({ url: props.volumeUrl, buffer: await response.arrayBuffer(), name: "ct.nii.gz", cal_min: props.displayWindow.level - props.displayWindow.width / 2, cal_max: props.displayWindow.level + props.displayWindow.width / 2, colorbarVisible: false });
    if (request !== version || abort.signal.aborted) return;
    ctImage = image;
    if (showSlices.value) local.addVolume(image);
    local.setSliceType(SLICE_TYPE.RENDER);
    await local.setVolumeRenderIllumination(-1);
    if (request !== version || abort.signal.aborted) return;
    ready.value = true;
    applyWindow();
    syncSlice();
    resetCamera();
    await loadSurfaces();
  } catch (cause) {
    if (request === version && !abort.signal.aborted) {
      error.value = cause instanceof Error ? cause.message : "Не удалось открыть 3D. Срезы КТ доступны выше.";
      // A context that failed during setup must not retain listeners or GPU resources.
      release();
    }
  } finally { if (request === version) loading.value = false; }
}
async function loadSurfaces(): Promise<void> {
  clearMeshes();
  const request = surfaceVersion;
  const local = engine;
  if (!local || !ready.value) return;
  const abort = new AbortController();
  surfaceAbort = abort;
  surfaceError.value = "";
  surfacesLoading.value = true;
  const layers = props.layers.filter(layer => layer.surfaceUrl);
  if (!layers.length) showSlices.value = true;
  try {
    const { NVMesh } = await import("@niivue/niivue");
    const results = await Promise.all(layers.map(async layer => ({ layer, surface: await fetchSurface(layer.surfaceUrl!, abort.signal) })));
    if (request !== surfaceVersion || abort.signal.aborted || local !== engine) return;
    for (const { layer, surface } of results) {
      if (surface.empty) { emptyLayers.value.push(layer.label); continue; }
      const rgb = layer.color.match(/[a-f\d]{2}/gi)!.map(value => parseInt(value, 16));
      const mesh = new NVMesh(new Float32Array(surface.vertices), new Uint32Array(surface.faces), layer.label, new Uint8Array([...rgb, 255]), props.opacity, layer.visible, local.gl);
      meshes.set(layer.id, mesh);
      local.addMesh(mesh);
    }
    applyVisibility();
  } catch (cause) {
    if (request === surfaceVersion && !abort.signal.aborted) surfaceError.value = cause instanceof Error ? cause.message : "Не удалось загрузить поверхности масок.";
  } finally { if (request === surfaceVersion) surfacesLoading.value = false; }
}
function applyVisibility(): void {
  if (!engine || !ready.value) return;
  for (const layer of props.layers) {
    const mesh = meshes.get(layer.id);
    if (mesh) { mesh.visible = layer.visible; mesh.opacity = props.opacity; }
  }
  engine.drawScene();
}
function syncSlice(): void {
  if (!engine || !ready.value) return;
  engine.scene.crosshairPos[2] = (props.slice + .5) / props.sliceCount;
  engine.drawScene();
}
function applyWindow(): void {
  if (!ctImage || !engine) return;
  ctImage.cal_min = props.displayWindow.level - props.displayWindow.width / 2;
  ctImage.cal_max = props.displayWindow.level + props.displayWindow.width / 2;
  if (ready.value && engine.volumes.includes(ctImage)) engine.updateGLVolume();
}
function updateCTPlanes(): void {
  if (!ready.value || !engine || !ctImage) return;
  if (showSlices.value && !engine.volumes.includes(ctImage)) engine.addVolume(ctImage);
  if (!showSlices.value && engine.volumes.includes(ctImage)) engine.removeVolume(ctImage);
  syncSlice();
  resetCamera();
}
function resetCamera(): void {
  engine?.setRenderAzimuthElevation(120, 15);
  scale.value = 1;
  engine?.setScale(1);
}
function zoom(delta: number): void {
  if (!engine) return;
  scale.value = Math.max(.25, Math.min(5, engine.volScaleMultiplier + delta));
  engine.setScale(scale.value);
}
function rotate(delta: number): void {
  if (engine) engine.setRenderAzimuthElevation(engine.scene.renderAzimuth + delta, engine.scene.renderElevation);
}
function onContextLost(event: Event): void {
  event.preventDefault();
  if (mounted) { error.value = "Браузер потерял 3D-контекст. Повторите загрузку 3D; срезы остаются доступны выше."; ready.value = false; }
}
</script>

<template>
  <section class="volume-scene" aria-label="Интерактивная 3D-сцена">
    <div class="volume-scene__heading"><div><strong>3D-модель и срезы в пространстве</strong><span>Те же маски и координаты, что на КТ выше</span></div><span class="volume-scene__badge">3D</span></div>
    <div class="volume-scene__toolbar">
      <label><input v-model="showSlices" type="checkbox" :disabled="!ready" /> Срезы КТ в 3D</label>
      <div class="volume-camera-controls">
        <button type="button" :disabled="!ready" aria-label="Повернуть 3D влево" @click="rotate(-30)">↶</button>
        <button type="button" :disabled="!ready" aria-label="Повернуть 3D вправо" @click="rotate(30)">↷</button>
        <button type="button" :disabled="!ready" aria-label="Уменьшить 3D" @click="zoom(-.2)"><AppIcon name="minus" /></button>
        <button type="button" :disabled="!ready" aria-label="Увеличить 3D" @click="zoom(.2)"><AppIcon name="plus" /></button>
        <button type="button" :disabled="!ready" @click="resetCamera">Сбросить ракурс</button>
      </div>
    </div>
    <div class="volume-scene__canvas" :aria-busy="loading || surfacesLoading">
      <canvas :key="canvasKey" ref="canvas" aria-label="3D-представление КТ и масок. Перетащите для вращения, используйте колесо для масштаба." @webglcontextlost="onContextLost"></canvas>
      <span v-if="loading || surfacesLoading" class="demo-loading" role="status"><i class="status-spinner" aria-hidden="true"></i>{{ loading ? 'Подготовка 3D…' : 'Загрузка поверхностей…' }}</span>
      <p v-if="ready && !loading && !surfacesLoading && !showSlices && !hasVisibleSurface" class="volume-scene__empty">Видимых поверхностей нет. Включите слой разметки или срезы КТ в 3D.</p>
    </div>
    <p v-if="error" class="error-banner" role="alert">{{ error }} <button class="quiet-button" type="button" @click="initialize">Повторить загрузку 3D</button></p>
    <p v-if="surfaceError" class="error-banner" role="alert">{{ surfaceError }} <button class="quiet-button" type="button" @click="loadSurfaces">Повторить загрузку поверхностей</button></p>
    <p v-if="emptyLayers.length" class="helper-text">Пустые маски: {{ emptyLayers.join(', ') }}. Для них нет поверхности.</p>
    <div class="volume-scene__help"><span>Перетаскивание — вращение · колесо / щипок — масштаб</span><output aria-label="Поворот 3D">{{ rotation }}</output></div>
    <p v-if="layers.some(layer => layer.visible && !layer.surfaceUrl)" class="helper-text">Карта вероятности доступна на срезах сверху. 3D-поверхности строятся только по готовым бинарным маскам.</p>
  </section>
</template>
