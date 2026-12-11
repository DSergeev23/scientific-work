<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import { api, type Phase, type Run, type StudySummary } from "../api";

const items = ref<StudySummary[]>([]);
const loading = ref(true);
const error = ref("");
const phases: Record<Phase, string> = {
  venous: "Венозная", arterial: "Артериальная", noncontrast: "Бесконтрастная", unknown: "Фаза неизвестна",
};
function status(run: Run | null): string {
  if (!run) return "Готово к анализу";
  return { waiting: "Ожидает результат", processing: "Выполняется обработка", complete: "Результат готов", error: "Ошибка анализа" }[run.status];
}
onMounted(async () => {
  try { items.value = await api.studies(); }
  catch (cause) { error.value = cause instanceof Error ? cause.message : "Не удалось загрузить историю."; }
  finally { loading.value = false; }
});
</script>

<template>
  <section class="page secondary-page" aria-labelledby="history-title">
    <div class="page-intro">
      <div class="eyebrow">АРХИВ <span aria-hidden="true">/</span> ИССЛЕДОВАНИЯ</div>
      <h1 id="history-title"><span>История</span> исследований</h1>
      <p>В списке используются ID вместо исходных имён файлов. Откройте КТ и доступный результат без повторной загрузки.</p>
    </div>
    <p v-if="loading" class="notice" role="status">Загрузка истории исследований…</p>
    <p v-else-if="error" class="error-banner" role="alert">{{ error }} Обновите страницу и повторите попытку.</p>
    <div v-else-if="!items.length" class="empty-panel glass-panel">
      <span class="empty-panel__index">01 / ARCHIVE</span>
      <h2>Сохранённых исследований пока нет</h2>
      <p>Загрузите первый трёхмерный том КТ в рабочей панели.</p>
      <RouterLink class="text-link" to="/">Вернуться к рабочей панели <span aria-hidden="true">↗</span></RouterLink>
    </div>
    <div v-else class="history-list">
      <RouterLink v-for="item in items" :key="item.id" class="history-item glass-panel" :to="{ path: '/', query: { study: item.id, from: 'history' } }">
        <div class="history-item__main">
          <span class="history-item__id">ИССЛЕДОВАНИЕ / {{ item.id.slice(0, 8) }}</span>
          <h2>Исследование {{ item.id.slice(0, 8) }}</h2>
          <p>Загружено {{ new Date(item.created_at).toLocaleString('ru-RU') }}</p>
          <p v-if="item.latest_run">{{ item.latest_run.completed_at ? 'Анализ завершён' : 'Анализ запущен' }} {{ new Date(item.latest_run.completed_at || item.latest_run.created_at).toLocaleString('ru-RU') }}</p>
        </div>
        <div class="history-item__meta">
          <span>{{ item.latest_run ? phases[item.latest_run.phase] : 'Фаза не выбрана' }}</span>
          <strong :class="{ 'history-item__status--error': item.latest_run?.status === 'error' }">{{ status(item.latest_run) }}</strong>
          <span v-if="item.latest_run?.status === 'error'" class="history-item__error">Причина: {{ item.latest_run.error || 'Причина не указана. Повторите анализ или обратитесь к разработчику.' }}</span>
        </div>
        <span class="history-item__arrow" aria-hidden="true">↗</span>
      </RouterLink>
    </div>
  </section>
</template>
