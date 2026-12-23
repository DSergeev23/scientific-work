<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { openDicom } from "../dicom";

type Item = { name: string; url: string; dicom?: Awaited<ReturnType<typeof openDicom>> };
const items = shallowRef<Item[]>([]);
const selected = ref(0);
const frame = ref(1);
const frameUrl = ref("");
const error = ref("");
const batchError = ref("");
const loading = ref(false);
const input = ref<HTMLInputElement>();
const active = computed(() => items.value[selected.value]);
const imageUrl = computed(() => frame.value === 1 ? active.value?.url : frameUrl.value);
let disposed = false;

async function isDicom(file: File): Promise<boolean> {
  if (/\.(dcm|dicom)$/i.test(file.name) || file.type === "application/dicom") return true;
  return await file.slice(128, 132).text() === "DICM";
}
async function load(files: File[]): Promise<void> {
  if (loading.value || !files.length) return;
  loading.value = true;
  batchError.value = "";
  const failed: string[] = [];
  try {
    for (const file of files) {
      let url = "";
      try {
        let dicom: Item["dicom"];
        if (await isDicom(file)) {
          dicom = await openDicom(file);
          if (!Number.isInteger(dicom.frameCount) || dicom.frameCount < 1) throw new Error("No frames");
          url = URL.createObjectURL(await dicom.renderFrame(0));
        } else {
          if (!/\.(png|jpe?g)$/i.test(file.name) && !["image/png", "image/jpeg"].includes(file.type)) throw new Error("Unsupported format");
          url = URL.createObjectURL(file);
          const image = new Image();
          image.src = url;
          await image.decode();
        }
        if (disposed) { URL.revokeObjectURL(url); return; }
        items.value = [...items.value, { name: file.name, url, dicom }];
      } catch {
        if (url) URL.revokeObjectURL(url);
        failed.push(file.name);
      }
      if (disposed) return;
    }
    if (failed.length) batchError.value = `Не удалось прочитать: ${failed.join(", ")}`;
  } finally {
    loading.value = false;
    if (input.value) input.value.value = "";
  }
}
function pick(event: Event): void {
  void load(Array.from((event.target as HTMLInputElement).files || []));
}
function drop(event: DragEvent): void {
  void load(Array.from(event.dataTransfer?.files || []));
}
watch(selected, () => { frame.value = 1; });
watch([selected, frame], async (_, __, onCleanup) => {
  error.value = "";
  frameUrl.value = "";
  let stale = false;
  let url = "";
  onCleanup(() => { stale = true; if (url) URL.revokeObjectURL(url); });
  if (frame.value === 1 || !active.value?.dicom) return;
  try {
    const blob = await active.value.dicom.renderFrame(frame.value - 1);
    if (!stale && !disposed) {
      url = URL.createObjectURL(blob);
      frameUrl.value = url;
    }
  } catch {
    if (!stale && !disposed) error.value = `Не удалось прочитать кадр ${frame.value}.`;
  }
});
onBeforeUnmount(() => {
  disposed = true;
  for (const item of items.value) URL.revokeObjectURL(item.url);
});
</script>

<template>
  <section class="page secondary-page" aria-labelledby="dicom-title">
    <div class="page-intro">
      <div class="eyebrow">ПРОСМОТР ИЗОБРАЖЕНИЙ</div>
      <h1 id="dicom-title">Просмотр DICOM</h1>
      <p>Откройте DICOM, PNG или JPEG. Для многокадрового DICOM можно переключать кадры.</p>
      <p>Файлы открываются на этом устройстве и доступны до закрытия раздела. Для 3D-просмотра и анализа загрузите .nii.gz на рабочей панели.</p>
    </div>
    <div class="dicom-upload glass-panel" @dragover.prevent @drop.prevent="drop">
      <label for="dicom-files">Выберите файлы или перетащите их сюда</label>
      <input id="dicom-files" ref="input" type="file" multiple accept=".dcm,.dicom,.png,.jpg,.jpeg,application/dicom,image/png,image/jpeg" :disabled="loading" @change="pick" />
      <p v-if="loading" role="status">Чтение изображений…</p>
      <p v-if="batchError" role="alert">{{ batchError }}</p>
      <p v-if="items.length" role="status">Загружено изображений: {{ items.length }}</p>
    </div>
    <div v-if="active" class="dicom-layout">
      <aside class="glass-panel dicom-files" aria-label="Загруженные файлы">
        <button v-for="(item, index) in items" :key="index" type="button" :aria-pressed="index === selected" @click="selected = index">{{ item.name }}</button>
      </aside>
      <section class="glass-panel dicom-viewer" aria-label="Просмотр изображения">
        <h2>{{ active.name }}</h2>
        <label v-if="active.dicom" class="dicom-frames">
          Кадр {{ frame }} из {{ active.dicom.frameCount }}
          <input v-model.number="frame" aria-label="Кадр" type="range" min="1" :max="active.dicom.frameCount" />
        </label>
        <p v-if="error" role="alert">{{ error }}</p>
        <img v-else-if="imageUrl" :src="imageUrl" :alt="active.name" />
        <p v-else role="status">Загрузка кадра…</p>
      </section>
    </div>
  </section>
</template>

<style scoped>
.dicom-upload, .dicom-viewer, .dicom-files { padding: 1.5rem; }
.dicom-upload { display: grid; gap: 1rem; }
.dicom-layout { display: grid; grid-template-columns: minmax(180px, 1fr) minmax(0, 3fr); gap: 1rem; margin-top: 1rem; }
.dicom-files { display: flex; flex-direction: column; gap: .75rem; align-self: start; }
.dicom-files button { text-align: left; overflow-wrap: anywhere; padding: .75rem; color: inherit; background: transparent; border: 1px solid currentColor; border-radius: .5rem; cursor: pointer; }
.dicom-files button[aria-pressed="true"] { background: #dceee4; color: #173c2e; }
.dicom-viewer h2 { overflow-wrap: anywhere; }
.dicom-viewer img { display: block; max-width: 100%; max-height: 65vh; margin: 1rem auto; object-fit: contain; background: #000; }
.dicom-frames { display: grid; gap: .5rem; }
@media (max-width: 700px) { .dicom-layout { grid-template-columns: 1fr; } }
</style>
