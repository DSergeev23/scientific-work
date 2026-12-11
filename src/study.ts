import { reactive } from "vue";
import type { Phase, Run, Study } from "./api";

type Activity = "" | "uploading" | "loading" | "starting" | "importing";

export const session = reactive({
  study: null as Study | null,
  viewPhase: "" as Phase | "",
  viewRunId: "",
  activity: "" as Activity,
  error: "",
});

export function statusText(selectedRun?: Run | null, selectedPhase?: Phase | ""): string {
  if (session.activity === "uploading") return "Загрузка файла";
  if (session.activity === "loading") return "Проверка исследования";
  if (session.activity === "starting") return "Запуск анализа";
  if (session.activity === "importing") return "Загрузка результата";
  if (session.error) return "Ошибка";
  if (!session.study) return "Файл не загружен";
  const run = selectedRun === undefined
    ? session.study.runs?.find((item) => item.id === session.viewRunId) || session.study.latest_run
    : selectedRun;
  if (!run) return "Готово к анализу";
  const phase = selectedPhase === undefined ? session.viewPhase : selectedPhase;
  if (phase && run.phase !== phase) return "Требуется новый анализ";
  return {
    waiting: "Ожидает результат модуля",
    processing: "Выполняется обработка",
    complete: "Результат готов",
    error: "Ошибка анализа",
  }[run.status];
}
