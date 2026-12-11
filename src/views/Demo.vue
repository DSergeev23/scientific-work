<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { api, demoFileUrl, demoSliceUrl, demoSurfaceUrl, type DemoCase, type Phase } from "../api";
import LayerToggle from "../components/LayerToggle.vue";
import StudyViewer from "../components/StudyViewer.vue";
import type { ViewerLayer } from "../viewer";

const route = useRoute();
const cases = ref<DemoCase[]>([]);
const fetching = ref(true);
const error = ref("");
const current = computed(() => cases.value.find(item => item.id === route.query.case) || (!route.query.case ? cases.value[0] : undefined));
const phases: Record<Phase, string> = { venous: "Венозная", arterial: "Артериальная", noncontrast: "Бесконтрастная", unknown: "Фаза неизвестна" };
const slice = ref(0);
const pancreas = ref(true);
const lesion = ref(true);
const probability = ref(false);
const transparency = ref(45);
const viewerLayers = computed<ViewerLayer[]>(() => {
  const item = current.value;
  if (!item) return [];
  return [
    { id: "pancreas", label: "Поджелудочная · модель", color: "#3cc8a0", visible: pancreas.value, sliceUrl: index => demoSliceUrl(item.id, index, "pancreas"), surfaceUrl: demoSurfaceUrl(item.id, "pancreas") },
    { id: "lesion", label: "Область поражения · модель", color: "#e164dc", visible: lesion.value, sliceUrl: index => demoSliceUrl(item.id, index, "lesion"), surfaceUrl: demoSurfaceUrl(item.id, "lesion") },
    { id: "probability", label: "Карта вероятности модели", color: "#8ba7ff", visible: probability.value, sliceUrl: index => demoSliceUrl(item.id, index, "probability") },
  ];
});
onMounted(async () => {
  try { cases.value = await api.demoCases(); }
  catch (cause) { error.value = cause instanceof Error ? cause.message : "Не удалось загрузить демо-исследования."; }
  finally { fetching.value = false; }
});
watch(current, item => {
  slice.value = item?.initial_slice || 0;
  pancreas.value = true; lesion.value = true; probability.value = false;
});
function toggleMarkup(): void {
  const show = !(pancreas.value || lesion.value || probability.value);
  pancreas.value = show; lesion.value = show; probability.value = false;
}
</script>

<template>
  <section class="page demo-page" aria-labelledby="demo-title">
    <div class="page-intro">
      <div class="eyebrow">ДЕМОНСТРАЦИЯ <span aria-hidden="true">/</span> ГОТОВЫЕ РЕЗУЛЬТАТЫ</div>
      <h1 id="demo-title"><span>Демонстрационные</span> исследования</h1>
      <p>Четыре КТ. Готовая разметка MedFormerPanTS. Полный объём для просмотра.</p>
    </div>
    <details class="demo-disclaimer"><summary>Данные PanTS · возможности и ограничения демо</summary><p>По описанию набора, кейсы входят в обучающую выборку. Они показывают работу интерфейса и ошибки модели; по ним нельзя оценить качество на новых исследованиях.</p></details>
    <p v-if="fetching" class="notice" role="status">Загрузка демонстрационных исследований…</p>
    <p v-else-if="error" class="error-banner" role="alert">{{ error }} Обновите страницу и повторите попытку.</p>
    <div v-else-if="!cases.length" class="empty-panel glass-panel">
      <h2>Демо-набор пока не подключён</h2>
      <p>Подключите локальный набор демонстрационных исследований и обновите страницу.</p>
      <RouterLink class="text-link" to="/">Открыть рабочую панель ↗</RouterLink>
    </div>
    <template v-else>
      <nav class="demo-cases" aria-label="Выбор демо-исследования">
        <RouterLink v-for="item in cases" :key="item.id" :to="{ path: '/demo', query: { case: item.id } }" :class="['demo-case', 'glass-panel', { 'demo-case--selected': current?.id === item.id }]" :aria-current="current?.id === item.id ? 'page' : undefined">
          <img class="demo-case__thumbnail" :src="demoSliceUrl(item.id, item.initial_slice, 'ct')" alt="" loading="lazy" />
          <span class="demo-case__content"><span class="demo-case__index">{{ phases[item.phase] }}</span><strong>{{ item.scenario }}</strong><span class="demo-case__id">{{ item.id }}</span></span>
          <span v-if="current?.id === item.id" class="demo-case__selected" aria-hidden="true">Открыт</span>
        </RouterLink>
      </nav>
      <p v-if="!current" class="error-banner" role="alert">Демо-исследование не найдено. Выберите один из четырёх кейсов.</p>
      <div v-else class="workspace-grid demo-workspace">
        <section class="viewer glass-panel" aria-label="Просмотр демонстрационного исследования">
          <div class="panel-kicker"><span>КТ И 3D НА ОДНОМ ЭКРАНЕ</span><span>ДЕМО</span></div>
          <StudyViewer v-model:slice="slice" :source-id="current.id" :title="current.id" :phase="phases[current.phase]" :volume-url="demoFileUrl(current.id, 'ct')" :slice-url="(index, window) => demoSliceUrl(current!.id, index, 'ct', window)" :window-low="-200" :window-high="300" :slice-count="current.slices" :width="current.width" :height="current.height" :layers="viewerLayers" :opacity="(100 - transparency) / 100">
            <template #scale><div v-if="probability" class="demo-probability-scale"><span>Оценка модели</span><span>0</span><i aria-hidden="true"></i><span>1</span></div></template>
          </StudyViewer>
        </section>

        <aside class="controls glass-panel" aria-labelledby="demo-controls-title">
          <div class="panel-kicker"><span>РЕЗУЛЬТАТ ГОТОВ</span><span>ДЕМО</span></div>
          <h2 id="demo-controls-title">{{ current.scenario }}</h2>
          <p class="controls__description">{{ current.model }} · {{ phases[current.phase] }}<br />{{ current.mode }}</p>
          <div class="demo-metrics">
            <div><span>Объём маски поражения</span><strong>{{ current.lesion_volume_mm3.toLocaleString('ru-RU', { maximumFractionDigits: 1 }) }} мм³</strong></div>
            <div><span>Максимальная оценка модели</span><strong>{{ current.max_probability.toLocaleString('ru-RU', { maximumFractionDigits: 4 }) }}</strong></div>
          </div>
          <p v-if="current.lesion_voxels === 0" class="phase-warning">Маска поражения пустая при рабочем пороге модели 0,5. Это не исключает заболевание.</p>
          <div class="result-controls">
            <div class="result-controls__header">СЛОИ МОДЕЛИ</div>
            <button class="quiet-button" type="button" @click="toggleMarkup">{{ pancreas || lesion || probability ? 'Скрыть разметку' : 'Показать разметку' }}</button>
            <LayerToggle v-model="pancreas" label="Поджелудочная железа" description="Анатомическая маска модели" color="#3cc8a0" />
            <LayerToggle v-model="lesion" label="Область поражения" description="Маска выделенной области" color="#e164dc" />
            <LayerToggle v-model="probability" label="Карта вероятности модели" description="Непрерывная шкала от 0 до 1" color="#8ba7ff" />
            <label for="demo-transparency" class="opacity-label">Прозрачность слоёв <span>{{ transparency }}%</span></label>
            <input id="demo-transparency" v-model.number="transparency" type="range" min="0" max="90" />
            <p class="helper-text">Карта показывает оценку модели для вокселей. Максимум по объёму не является вероятностью заболевания. В этом наборе нет откалиброванных красного и жёлтого слоёв уверенности.</p>
          </div>
          <details class="demo-context">
            <summary>О демонстрационном кейсе</summary>
            <p v-if="current.id === 'PanTS_00000018'">По эталону набора область поражения отсутствует. Модель выделила область: это известное ложное срабатывание.</p>
            <p v-else-if="current.id === 'PanTS_00000224'">По эталону набора есть область около 217 мм³. Модель её не выделила: это известный пропуск.</p>
            <p v-else-if="current.id === 'PanTS_00000003'">Модель и эталон содержат область поражения. Совпадение неполное; наличие разметки не подтверждает её точность.</p>
            <p v-else>В этом кейсе маска модели и эталонная маска поражения пусты. Этот пример не доказывает отсутствие заболевания в других исследованиях.</p>
            <p>Сведения об эталоне используются только для разбора демо. Они не получены моделью при обработке.</p>
          </details>
          <div class="result-export" aria-label="Экспорт демо-данных">
            <span>ЭКСПОРТ ГОТОВЫХ СЛОЁВ</span>
            <a :href="demoFileUrl(current.id, 'pancreas')">Скачать маску поджелудочной (.nii.gz)</a>
            <a :href="demoFileUrl(current.id, 'lesion')">Скачать маску поражения (.nii.gz)</a>
            <a :href="demoFileUrl(current.id, 'probability')">Скачать карту вероятности (.nii.gz)</a>
          </div>
        </aside>
      </div>
    </template>
  </section>
</template>
