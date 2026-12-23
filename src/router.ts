import { createRouter, createWebHashHistory } from "vue-router";
import Workspace from "./views/Workspace.vue";
import History from "./views/History.vue";
import Guide from "./views/Guide.vue";
import Demo from "./views/Demo.vue";

export const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition;
    if (to.path !== from.path) return { top: 0 };
  },
  routes: [
    { path: "/dicom", name: "dicom", component: () => import("./views/Dicom.vue") },
    { path: "/", name: "workspace", component: Workspace },
    { path: "/history", name: "history", component: History },
    { path: "/guide", name: "guide", component: Guide },
    { path: "/demo", name: "demo", component: Demo },
  ],
});
