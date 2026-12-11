export interface DisplayWindow { level: number; width: number }

export interface ViewerLayer {
  id: string;
  label: string;
  color: string;
  visible: boolean;
  sliceUrl: (index: number) => string;
  surfaceUrl?: string;
}

export interface SurfaceData {
  vertices: number[];
  faces: number[];
  empty: boolean;
  space: "RAS";
  units: "mm";
}

export async function fetchSurface(url: string, signal: AbortSignal): Promise<SurfaceData> {
  const response = await fetch(url, { signal });
  const data = await response.json();
  if (!response.ok) throw new Error(data?.detail || "Не удалось загрузить 3D-поверхность.");
  if (data.space !== "RAS" || data.units !== "mm" || !Array.isArray(data.vertices) || !Array.isArray(data.faces)
    || data.vertices.length % 3 || data.faces.length % 3
    || !data.vertices.every((v: unknown) => typeof v === "number" && Number.isFinite(v))
    || !data.faces.every((v: unknown) => typeof v === "number" && Number.isInteger(v) && v >= 0 && v < data.vertices.length / 3)
    || (data.empty !== (data.vertices.length === 0 && data.faces.length === 0))) {
    throw new Error("3D-поверхность содержит некорректные данные. Обратитесь к разработчику.");
  }
  return data as SurfaceData;
}
