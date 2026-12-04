export const assetRoot = "/preview/f1/assets";
export const buildingExportSpacing = 30;
export type PreviewExportMode = "building" | "floors";

export type Point = [number, number];
export type Vector3Tuple = [number, number, number];

export type Anchor = {
  label: string;
  point: Point;
  height: number;
  kind: "extent" | "model";
  sourceId: number;
};

export type PreviewFloor = {
  id: number;
  name: string;
  elevation: number;
  bounds: [minX: number, minZ: number, maxX: number, maxZ: number];
  anchors: Anchor[];
};

export type PreviewSample = {
  family?: "mall" | "civic";
  mapId: string;
  themeId: string;
  defaultFloorId: number;
  floorSpacing: number;
  origin: Point;
  model: string;
  floors: PreviewFloor[];
  templates: PreviewTemplate[];
};

export type FengMapCredentials = { appName: string; key: string };

export type PreviewRecord = { sample: PreviewSample; assets: string };

export type PreviewTemplate = {
  id: string;
  label: string;
  file: string;
  background: string;
  fill: number;
  swatches: string[];
  indexes: Record<string, number>;
  fidIndexes?: Record<string, number>;
  materials: {
    name: string;
    color: Vector3Tuple;
    roughness: number;
    emission?: Vector3Tuple;
    emissionStrength?: number;
    unlit?: boolean;
  }[];
  lights?: {
    color: Vector3Tuple;
    intensity: number;
    range: number;
    positions: Record<number, Vector3Tuple[]>;
  };
  detailEmissionStrengths?: Record<string, number>;
  entranceBloom?: boolean;
  bloom?: { strength: number; radius: number; threshold: number };
};

export type MapFrame = {
  floorId: number;
  size: Point;
  perspective: boolean;
  world: number[];
  projection: number[];
  points: (Point | null)[];
};

export type ViewCommand =
  | { type: "zoom"; delta: number }
  | { type: "rotate" | "pan"; dx: number; dy: number }
  | { type: "reset" };
