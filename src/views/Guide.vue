<script setup lang="ts">
import { RouterLink } from "vue-router";

const topics = [
  { id: "guide-upload", number: "01", label: "Загрузка и просмотр" },
  { id: "guide-phase", number: "02", label: "Фаза контрастирования" },
  { id: "guide-markup", number: "03", label: "Цвета разметки" },
  { id: "guide-purpose", number: "04", label: "Назначение системы" },
];

function scrollToTopic(id: string): void {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
}
</script>

<template>
  <section class="page secondary-page" aria-labelledby="guide-title">
    <div class="page-intro">
      <div class="eyebrow">СПРАВОЧНИК <span aria-hidden="true">/</span> РАБОТА С СИСТЕМОЙ</div>
      <h1 id="guide-title"><span>Справочник</span> пользователя</h1>
      <p>Краткая инструкция по работе с КТ и пояснение результата внешнего модуля.</p>
    </div>

    <div class="guide-layout">
      <nav class="guide-toc glass-panel" aria-label="Оглавление справочника">
        <span class="guide-toc__title">ОГЛАВЛЕНИЕ</span>
        <button v-for="topic in topics" :key="topic.id" type="button" @click="scrollToTopic(topic.id)">
          <span>{{ topic.number }}</span>{{ topic.label }}
        </button>
      </nav>

      <div class="guide-sections">
        <section id="guide-upload" class="guide-section glass-panel" aria-labelledby="guide-upload-title">
          <span class="guide-section__number">01 / CT VOLUME</span>
          <h2 id="guide-upload-title">Загрузка и просмотр КТ</h2>
          <p>Для DICOM, PNG и JPEG откройте <RouterLink to="/dicom">«Просмотр DICOM»</RouterLink>. Можно выбрать несколько файлов или перетащить их в окно. Для многокадрового DICOM доступно переключение кадров. Файлы открываются в браузере и доступны до закрытия раздела.</p>
          <ol>
            <li>На рабочей панели выберите трёхмерный файл КТ <code>.nii.gz</code>. После проверки откроется исходный снимок.</li>
            <li>Переключайте срезы ползунком или кнопками. Масштаб меняется кнопками и колёсиком мыши; увеличенное изображение можно перемещать.</li>
            <li>Укажите фазу и нажмите «Анализировать». Разметка появится после получения результата от отдельного модуля обработки.</li>
          </ol>
          <p>После анализа исходное КТ остаётся доступным: слои можно скрывать и показывать без повторной загрузки файла.</p>
        </section>

        <section id="guide-phase" class="guide-section glass-panel" aria-labelledby="guide-phase-title">
          <span class="guide-section__number">02 / CONTRAST PHASE</span>
          <h2 id="guide-phase-title">Фаза контрастирования</h2>
          <p>В интерфейсе доступны венозная, артериальная, бесконтрастная фаза и вариант «Фаза неизвестна». Указывайте фазу по сведениям об исследовании: приложение не определяет её автоматически.</p>
          <p>При известной фазе отдельный модуль должен использовать соответствующий адаптер. Для неизвестной фазы запрашивается базовый режим, если модуль его поддерживает. Венозная фаза не подставляется автоматически.</p>
          <p>Если изменить фазу после анализа, прежняя разметка сохранится для своего запуска. Для новой фазы потребуется новый анализ.</p>
        </section>

        <section id="guide-markup" class="guide-section glass-panel" aria-labelledby="guide-markup-title">
          <span class="guide-section__number">03 / RESULT LAYERS</span>
          <h2 id="guide-markup-title">Цвета разметки</h2>
          <div class="guide-legend"><span><i class="legend-dot legend-dot--high" aria-hidden="true"></i> Красный — высокая уверенность модели</span><span><i class="legend-dot legend-dot--review" aria-hidden="true"></i> Жёлтый — требует экспертной проверки</span></div>
          <p>Красным отмечаются области выше верхнего откалиброванного порога, жёлтым — между нижним и верхним. Области ниже нижнего порога не окрашиваются. Слои можно включать отдельно и менять их прозрачность.</p>
          <p>Цвет обозначает оценку модели, а не подтверждённый диагноз. Сообщение «Области по заданным порогам не выделены» не означает исключения заболевания.</p>
        </section>

        <section id="guide-purpose" class="guide-section glass-panel" aria-labelledby="guide-purpose-title">
          <span class="guide-section__number">04 / SCOPE</span>
          <h2 id="guide-purpose-title">Назначение системы</h2>
          <p>Приложение предназначено для просмотра объёма КТ и разметки, сформированной отдельным модулем. Оно сохраняет историю запусков, фазу и состояние обработки.</p>
          <p>Справочник описывает работу интерфейса и значение его обозначений. Он не содержит индивидуальных медицинских рекомендаций; результат разметки требует профессиональной интерпретации.</p>
          <RouterLink class="text-link" to="/">Открыть рабочую панель <span aria-hidden="true">↗</span></RouterLink>
        </section>
      </div>
    </div>
  </section>
</template>
