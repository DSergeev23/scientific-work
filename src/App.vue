<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, RouterView, useRoute } from "vue-router";
import { statusText } from "./study";
import AppIcon from "./components/AppIcon.vue";

const route = useRoute();
const navigation = [
  { name: "dicom", label: "Просмотр DICOM", to: "/dicom", icon: "scan" },
  { name: "workspace", label: "Рабочая панель", to: "/", icon: "scan" },
  { name: "history", label: "История", to: "/history", icon: "history" },
  { name: "demo", label: "Демо-исследования", to: "/demo", icon: "layers" },
  { name: "guide", label: "Справочник", to: "/guide", icon: "book" },
] as const;
const isWorkspace = computed(() => route.name === "workspace");
function focusContent(): void {
  document.getElementById("main-content")?.focus();
}
</script>

<template>
  <div class="app-shell">
    <a class="skip-link" href="#main-content" @click.prevent="focusContent">Перейти к содержимому</a>
    <header class="site-header">
      <div class="context-strip" aria-label="Программная система для анализа КТ">
        <div class="context-strip__index">КТ <span aria-hidden="true"></span></div>
        <span>// Исследования и разметка</span>
        <span class="context-strip__end">Локальная версия</span>
      </div>

      <div class="navigation-row">
        <RouterLink class="wordmark" to="/" aria-label="К рабочей панели">CT<span>/</span>WORKSPACE</RouterLink>
        <nav class="main-nav" aria-label="Главное меню">
          <RouterLink
            v-for="item in navigation"
            :key="item.name"
            :to="item.to"
            :class="['main-nav__link', { 'main-nav__link--active': route.name === item.name }]"
            :aria-current="route.name === item.name ? 'page' : undefined"
          ><AppIcon :name="item.icon" />{{ item.label }}</RouterLink>
        </nav>
        <div v-if="isWorkspace" class="header-status" role="status" aria-live="polite">
          <span class="header-status__dot" aria-hidden="true"></span>{{ statusText() }}
        </div>
        <span v-else-if="route.name === 'demo'" class="header-status header-status--demo">Демонстрационные данные</span>
      </div>
    </header>

    <main id="main-content" tabindex="-1"><RouterView /></main>
  </div>
</template>
