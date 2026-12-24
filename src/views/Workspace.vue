<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, maskFileUrl, maskUrl, sliceUrl, studyVolumeUrl, resultSurfaceUrl, type Phase, type Run } from "../api";
import { session, statusText } from "../study";
import AppIcon from "../components/AppIcon.vue";
import LayerToggle from "../components/LayerToggle.vue";
import StudyViewer from "../components/StudyViewer.vue";
import type { ViewerLayer } from "../viewer";

const route = useRoute();
const router = useRouter();
const fileInput = ref<HTMLInputElement | null>(null);
const highInput = ref<HTMLInputElement | null>(null);
const reviewInput = ref<HTMLInputElement | null>(null);
const mode = ref("");
const phase = ref<Phase | "">("");
const slice = ref(0);
const highVisible = ref(true);
const reviewVisible = ref(true);
const transparency = ref(45);
const notice = ref("");
const selectedRunId = ref("");
const steps = ["Загрузка", "Просмотр", "Анализ", "Результат"];
const phaseOptions: { value: Phase; label: string }[] = [
  { value: "venous", label: "Венозная" },
  { value: "arterial", label: "Артериальная" },
  { value: "noncontrast", label: "Бесконтрастная" },
  { value: "unknown", label: "Фаза неизвестна" },
];
const phaseLabel = computed(() => phaseOptions.find((item) => item.value === phase.value)?.label || "Фаза не выбрана");

const study = computed(() => session.study);
const currentRun = computed<Run | null>(() =>
  study.value?.runs?.find((run) => run.id === selectedRunId.value) || study.value?.latest_run || null,
);
const activeRun = computed<Run | null>(() => study.value?.runs?.find((run) => run.status === "waiting" || run.status === "processing") || null);
const resultVisible = computed(() => currentRun.value?.status === "complete" && currentRun.value.phase === phase.value);
const markupVisible = computed(() => highVisible.value || reviewVisible.value);
const currentStep = computed(() => {
  if (!study.value) return 0;
  if (!currentRun.value) return 1;
  if (resultVisible.value) return 3;
  return 2;
});
const active = computed(() => Boolean(session.activity));
const showActivity = computed(() => active.value || currentRun.value?.status === "waiting" || currentRun.value?.status === "processing");
const viewerLayers = computed<ViewerLayer[]>(() => {
  const run = currentRun.value;
  if (!resultVisible.value || !run) return [];
  return [
    { id: "high", label: "Высокая уверенность модели", color: "#eb4337", visible: highVisible.value, sliceUrl: index => maskUrl(run.id, "high", index), surfaceUrl: resultSurfaceUrl(run.id, "high") },
    { id: "review", label: "Требует экспертной проверки", color: "#f9bf37", visible: reviewVisible.value, sliceUrl: index => maskUrl(run.id, "review", index), surfaceUrl: resultSurfaceUrl(run.id, "review") },
  ];
});
let loadVersion = 0;
let pollTimer: number | undefined;
let refreshFailed = false;

function showError(error: unknown): void {
  session.error = error instanceof Error ? error.message : "Не удалось выполнить действие. Повторите попытку.";
  notice.value = "";
}

async function loadStudy(id: string): Promise<void> {
  const version = ++loadVersion;
  refreshFailed = false;
  session.activity = "loading";
  session.error = "";
  try {
    const item = await api.study(id);
    if (version !== loadVersion) return;
    session.study = item;
    const historyResult = route.query.from === "history" ? item.runs?.find((run) => run.status === "complete") : null;
    const initialRun = historyResult || item.latest_run;
    selectedRunId.value = initialRun?.id || "";
    phase.value = initialRun?.phase || "";
    slice.value = 0;
    highVisible.value = true;
    reviewVisible.value = true;
  } catch (error) {
    if (version === loadVersion) {
      session.study = null;
      showError(error);
    }
  } finally {
    if (version === loadVersion) session.activity = "";
  }
}

async function refreshStudy(): Promise<void> {
  if (!study.value) return;
  const selectedId = selectedRunId.value;
  const pendingRun = activeRun.value;
  try {
    const item = await api.study(study.value.id);
    if (study.value?.id === item.id) {
      session.study = item;
      if (!selectedRunId.value) selectedRunId.value = item.latest_run?.id || "";
      if (refreshFailed) {
        session.error = "";
        refreshFailed = false;
      }
      const updatedRun = item.runs?.find((run) => run.id === pendingRun?.id);
      if (pendingRun?.status === "waiting" && updatedRun?.status === "processing") {
        notice.value = "Модуль начал обработку КТ. Исходный снимок остаётся доступным.";
      }
      if (pendingRun && updatedRun && (updatedRun.status === "complete" || updatedRun.status === "error")) {
        if (updatedRun.status === "complete") notice.value = selectedRunId.value === selectedId && selectedId === pendingRun.id
          ? "Анализ завершён. Разметка доступна на срезах КТ."
          : "Анализ завершён. Откройте новый результат в списке запусков.";
        else notice.value = "Анализ не завершён. Проверьте причину ошибки и повторите запуск.";
      }
    }
  } catch (error) {
    refreshFailed = true;
    showError(error);
  }
}

watch(() => route.query.study, (id) => {
  if (typeof id === "string" && id) void loadStudy(id);
  else {
    ++loadVersion;
    session.study = null;
    session.error = "";
    session.activity = "";
    selectedRunId.value = "";
    phase.value = "";
    slice.value = 0;
  }
}, { immediate: true });
watch(phase, (value) => {
  session.viewPhase = value;
  if (currentRun.value && value !== currentRun.value.phase) notice.value = "";
}, { immediate: true });
watch(selectedRunId, (value) => { session.viewRunId = value; }, { immediate: true });

onMounted(() => {
  pollTimer = window.setInterval(() => {
    if (activeRun.value) void refreshStudy();
  }, 2500);
});
onUnmounted(() => {
  window.clearInterval(pollTimer);
});

function openPicker(): void { fileInput.value?.click(); }
async function chooseFiles(files: File[]): Promise<void> {
  if (!files.length || active.value) return;
  const nifti = files.filter(file => file.name.toLowerCase().endsWith(".nii.gz"));
  if (nifti.length && files.length !== 1) {
    session.error = "Выберите один файл .nii.gz или файлы одной DICOM-серии.";
    return;
  }
  session.error = "";
  notice.value = "";
  const replacingStudy = Boolean(study.value);
  if (replacingStudy) {
    await router.replace({ path: "/", query: {} });
  }
  session.activity = "uploading";
  try {
    const item = await api.upload(files);
    await router.replace({ path: "/", query: { study: item.id } });
    notice.value = replacingStudy
      ? "Загружено другое КТ. Для него требуется новый анализ; результат прежнего файла доступен в истории."
      : "Файл загружен и проверен. Просмотрите срезы и выберите фазу.";
  } catch (error) {
    showError(error);
  } finally {
    session.activity = "";
  }
}
function onFileChange(event: Event): void {
  const input = event.target as HTMLInputElement;
  void chooseFiles(Array.from(input.files || []));
  input.value = "";
}
function onDrop(event: DragEvent): void { void chooseFiles(Array.from(event.dataTransfer?.files || [])); }

async function analyze(): Promise<void> {
  if (!study.value || !phase.value || active.value || activeRun.value) return;
  session.error = "";
  session.activity = "starting";
  try {
    const run = await api.startRun(study.value.id, phase.value);
    selectedRunId.value = run.id;
    await refreshStudy();
    notice.value = run.status === "waiting" ? "Запрос создан. Результат ожидается от внешнего модуля." : "Запрос принят.";
  } catch (error) {
    showError(error);
  } finally {
    session.activity = "";
  }
}

async function importMasks(): Promise<void> {
  const high = highInput.value?.files?.[0];
  const review = reviewInput.value?.files?.[0];
  if (!currentRun.value || !high || !review || !mode.value.trim()) {
    session.error = "Укажите режим обработки и выберите обе трёхмерные маски .nii.gz.";
    return;
  }
  session.error = "";
  session.activity = "importing";
  try {
    await api.importResult(currentRun.value.id, high, review, mode.value.trim());
    await refreshStudy();
    notice.value = "Результат загружен. Разметка доступна на срезах КТ.";
  } catch (error) {
    showError(error);
  } finally {
    session.activity = "";
  }
}

function selectRun(event: Event): void {
  selectedRunId.value = (event.target as HTMLSelectElement).value;
  if (currentRun.value) phase.value = currentRun.value.phase;
}
</script>

<template>
  <section class="page workspace" aria-labelledby="workspace-title">
    <RouterLink v-if="route.query.from === 'history'" class="return-link" to="/history">← Вернуться к списку исследований</RouterLink>
    <div class="page-intro">
      <div class="eyebrow">РАБОЧАЯ ПАНЕЛЬ <span aria-hidden="true">/</span> ИССЛЕДОВАНИЕ</div>
      <h1 id="workspace-title"><span>Рабочая панель</span> исследования</h1>
      <p>Загрузите КТ, просмотрите срезы и изучите результат внешнего модуля.</p>
    </div>

    <ol class="steps" aria-label="Этапы исследования">
      <li v-for="(step, index) in steps" :key="step" :class="['step', { 'step--current': index === currentStep, 'step--done': index < currentStep }]" :aria-current="index === currentStep ? 'step' : undefined">
        <span class="step__number">0{{ index + 1 }}</span><span>{{ step }}</span>
      </li>
    </ol>

    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <p v-if="session.error" class="error-banner" role="alert">{{ session.error }}</p>

    <div class="workspace-grid">
      <section class="viewer glass-panel" aria-label="Просмотр исследования" @dragover.prevent @drop.prevent="onDrop">
        <div class="panel-kicker"><span>ОБЛАСТЬ ПРОСМОТРА</span><span>CT / VOLUME</span></div>
        <div v-if="!study" class="viewer__empty">
          <svg width="112" height="112" viewBox="0 0 112 112" fill="none" role="img" aria-label="Схематичное изображение срезов">
            <path d="M22 38 56 24l34 14-34 14-34-14Zm0 14 34 14 34-14M22 66l34 14 34-14M22 80l34 14 34-14" stroke="#b47328" stroke-width="1.3"/>
            <path d="m22 38 34 14 34-14" stroke="#f3bb64" stroke-width="1.3"/>
          </svg>
          <span class="upload-format">NIfTI / DICOM · 3D</span>
          <h2 id="viewer-title">Ваше исследование начинается здесь</h2>
          <p>Перетащите .nii.gz или все файлы одной КТ-серии DICOM. После проверки откроется объём для 2D/3D-просмотра.</p>
          <button type="button" class="upload-button" :disabled="active" @click="openPicker"><AppIcon name="upload" /> Загрузить КТ</button>
          <RouterLink class="empty-demo-link" to="/demo">Или откройте готовое демо <AppIcon name="arrow" /></RouterLink>
        </div>
        <StudyViewer v-else-if="study" v-model:slice="slice" :source-id="study.id" :title="study.filename" :phase="phaseLabel" :volume-url="studyVolumeUrl(study.id)" :slice-url="(index, window) => sliceUrl(study!.id, index, window)" :window-low="study.window_low" :window-high="study.window_high" :slice-count="study.slices" :width="study.width" :height="study.height" :layers="viewerLayers" :opacity="(100 - transparency) / 100" />
        <div v-if="!study" class="viewer__footer"><span>Срез — / —</span><span>Масштаб 100%</span></div>
      </section>

      <aside class="controls glass-panel" aria-labelledby="controls-title">
        <div class="panel-kicker"><span>0{{ currentStep + 1 }} / {{ steps[currentStep]?.toUpperCase() }}</span><span class="panel-kicker__accent">ТЕКУЩИЙ ЭТАП</span></div>
        <h2 id="controls-title">{{ study ? "Параметры исследования" : "Начать исследование" }}</h2>
        <p v-if="!study" class="controls__description">Выберите .nii.gz или несколько срезов одной DICOM-серии. Enhanced CT можно загрузить одним многокадровым файлом.</p>
        <p v-else class="controls__description">{{ study.width }} × {{ study.height }} × {{ study.slices }} вокселей · загружено {{ new Date(study.created_at).toLocaleString('ru-RU') }}</p>

        <div class="status-block" role="status" aria-live="polite">
          <span class="status-block__label">СОСТОЯНИЕ</span>
          <div class="status-block__state"><span v-if="showActivity" class="status-spinner" aria-hidden="true"></span><strong>{{ statusText(currentRun, phase) }}</strong></div>
          <p v-if="!study">Выберите исследование через кнопку или перетащите файл в область просмотра.</p>
          <p v-else-if="currentRun && phase && currentRun.phase !== phase">{{ activeRun ? 'Выбрана другая фаза. Дождитесь завершения текущей обработки, затем запустите новый анализ.' : 'Выбрана другая фаза. Для неё запустите новый анализ; прежняя разметка сохранена.' }}</p>
          <p v-else-if="currentRun?.status === 'waiting'">Запрос ожидает отдельный модуль обработки. Исходное КТ остаётся доступным.</p>
          <p v-else-if="currentRun?.status === 'processing'">Модуль обрабатывает КТ. Результат появится здесь после завершения.</p>
          <p v-else-if="currentRun?.status === 'error'">{{ currentRun.error || 'Повторите анализ или обратитесь к разработчику.' }}</p>
          <p v-else-if="resultVisible && currentRun?.has_areas === false">Области по заданным порогам не выделены. Это не исключает заболевание.</p>
          <p v-else-if="resultVisible">Результат внешнего модуля загружен. Просмотрите разметку по срезам.</p>
          <p v-else-if="study">Просмотрите срезы, укажите фазу и запустите анализ.</p>
        </div>

        <div v-if="study" class="control-group">
          <label for="phase">Фаза контрастирования</label>
          <select id="phase" v-model="phase" :disabled="active">
            <option value="" disabled>Выберите фазу</option>
            <option v-for="item in phaseOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
          <p v-if="phase === 'unknown' && !resultVisible" class="helper-text">Для неизвестной фазы требуется базовая модель без фазового адаптера. Если внешний модуль её не поддерживает, он сообщит об ошибке. Венозная фаза не подставляется.</p>
          <p v-else-if="phase && !resultVisible" class="helper-text">Для выбранной фазы внешний модуль должен использовать соответствующий адаптер.</p>
          <p v-if="activeRun && activeRun.id !== currentRun?.id" class="helper-text background-status"><span class="status-spinner" aria-hidden="true"></span>Для этого КТ уже выполняется другой анализ. Новый запуск станет доступен после его завершения.</p>
        </div>

        <div v-if="resultVisible && currentRun" class="result-controls">
          <div class="result-controls__header">РАЗМЕТКА <span>{{ currentRun.mode }}</span></div>
          <p v-if="currentRun.phase === 'unknown'" class="phase-warning">Фаза неизвестна. Для этого запуска был запрошен базовый режим без фазового адаптера; учитывайте это ограничение при интерпретации.</p>
          <p class="result-controls__meta">{{ phaseLabel }} · {{ currentRun.mode }} · результат получен {{ new Date(currentRun.completed_at || currentRun.created_at).toLocaleString('ru-RU') }}</p>
          <button type="button" class="quiet-button" @click="highVisible = !markupVisible; reviewVisible = highVisible">{{ markupVisible ? 'Скрыть разметку' : 'Показать разметку' }}</button>
          <LayerToggle v-model="highVisible" label="Высокая уверенность модели" description="Выше верхнего порога" color="#eb4337" />
          <LayerToggle v-model="reviewVisible" label="Требует экспертной проверки" description="Между нижним и верхним порогами" color="#f9bf37" />
          <label class="opacity-label" for="transparency">Прозрачность слоёв <span>{{ transparency }}%</span></label>
          <input id="transparency" v-model.number="transparency" type="range" min="0" max="90" />
          <p class="helper-text">Разметка описывает вывод модели и не является медицинским заключением.</p>
          <div class="result-export" aria-label="Экспорт масок">
            <span>ЭКСПОРТ 3D-МАСОК</span>
            <a :href="maskFileUrl(currentRun.id, 'high')">Скачать красную маску высокой уверенности (.nii.gz)</a>
            <a :href="maskFileUrl(currentRun.id, 'review')">Скачать жёлтую маску для проверки (.nii.gz)</a>
            <p>Скачивается только выбранная маска. Исходное КТ и отчёт в файл не входят.</p>
          </div>
        </div>

        <div v-if="study && (study.runs?.length || 0) > 1" class="control-group">
          <label for="run-select">Предыдущие запуски</label>
          <select id="run-select" :value="selectedRunId" @change="selectRun">
            <option v-for="run in study.runs" :key="run.id" :value="run.id">{{ new Date(run.created_at).toLocaleString('ru-RU') }} · {{ phaseOptions.find(item => item.value === run.phase)?.label }}</option>
          </select>
        </div>

        <div v-if="currentRun && ['waiting', 'processing'].includes(currentRun.status)" class="result-import">
          <details>
            <summary>Добавить результат внешнего модуля</summary>
            <p class="helper-text">Загрузите две бинарные маски .nii.gz в координатах исходного КТ.</p>
            <label for="mode">Идентификатор модели и калибровки</label>
            <input id="mode" v-model="mode" type="text" placeholder="Версия модели и калибровки" maxlength="100" />
            <label for="high-mask">Маска высокой уверенности</label>
            <input id="high-mask" ref="highInput" type="file" accept=".nii.gz" />
            <label for="review-mask">Маска для экспертной проверки</label>
            <input id="review-mask" ref="reviewInput" type="file" accept=".nii.gz" />
            <button type="button" class="secondary-button" :disabled="active" @click="importMasks">Загрузить результат</button>
          </details>
        </div>

        <div class="controls__bottom">
          <input ref="fileInput" class="visually-hidden" type="file" multiple aria-label="Выбрать КТ NIfTI или DICOM" @change="onFileChange" />
          <button v-if="!study" class="primary-button" type="button" :disabled="active" @click="openPicker">Загрузить КТ <span aria-hidden="true">↗</span></button>
          <button v-else class="primary-button" type="button" :disabled="!phase || active || !!activeRun" @click="analyze">Анализировать <span aria-hidden="true">↗</span></button>
          <button v-if="study" class="quiet-button" type="button" :disabled="active" @click="openPicker">Загрузить другое КТ</button>
          <p class="controls__hint">NIfTI (.nii.gz) или DICOM-серия · данные хранятся локально</p>
        </div>
      </aside>
    </div>
  </section>
</template>
