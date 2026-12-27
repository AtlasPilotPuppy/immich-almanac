"use client";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import { useTheme } from "next-themes";
import type { GeoJSONSource, Map as Mapped, StyleSpecification } from "maplibre-gl";
import { cn } from "@/lib/utils";

export type Box = [number, number, number, number];
export type Dot = { lat: number; lon: number; n: number; id?: string; name?: string; on?: boolean };
type Line = [number, number][];
const EMPTY = { type: "FeatureCollection" as const, features: [] };
const FONT = ["Noto Sans Regular"];

/** The look of the map: from the service our own server asks, or a plain ground without one. */
async function look(base: boolean, dark: boolean): Promise<StyleSpecification> {
  const plain: StyleSpecification = { version: 8, sources: {}, layers: [{ id: "ground", type: "background", paint: { "background-color": dark ? "#1d1f23" : "#eef0f2" } }] };
  if (!base) return plain;
  const r = await fetch(`/api/map/styles/${dark ? "dark" : "positron"}`).catch(() => null);
  if (!r?.ok) return plain;
  return JSON.parse((await r.text()).replaceAll("/api/map/", `${location.origin}/api/map/`));
}
const dots = (d: Dot[]) => ({ type: "FeatureCollection" as const, features: d.map((p) => ({ type: "Feature" as const, properties: { n: p.n, id: p.id ?? "", name: p.name ?? "", on: p.on ? 1 : 0 }, geometry: { type: "Point" as const, coordinates: [p.lon, p.lat] } })) });

/** Points on a map. join: points that are close become one, with their numbers added. line: drawn through a trip. view: called with what is in sight. */
export function MapView({ base, points, line, join = false, fit, view, pick, className }: { base: boolean; points: Dot[]; line?: Line; join?: boolean; fit?: Box | null; view?: (b: Box) => void; pick?: (id: string) => void; className?: string }) {
  const dark = useTheme().resolvedTheme === "dark";
  return <One key={`${dark}${base}${join}`} {...{ base, points, line, join, fit, view, pick, className, dark }} />;
}

function One({ base, points, line, join, fit, view, pick, className, dark }: Parameters<typeof MapView>[0] & { dark: boolean }) {
  const box = useRef<HTMLDivElement>(null), says = useRef({ view, pick }), first = useRef(fit), [map, setMap] = useState<Mapped | null>(null), [bad, setBad] = useState(false);
  useEffect(() => { says.current = { view, pick }; });
  useEffect(() => {
    let gone = false, m: Mapped | undefined;
    (async () => {
      const [gl, style] = await Promise.all([import("maplibre-gl"), look(base, dark)]);
      if (gone || !box.current) return;
      gl.setWorkerUrl(`${location.origin}/map-worker.mjs`);
      m = new gl.Map({ container: box.current, style, center: [20, 25], zoom: 1.2, maxZoom: 16, dragRotate: false, pitchWithRotate: false, attributionControl: { compact: true }, ...(first.current && { bounds: first.current, fitBoundsOptions: { padding: 50, maxZoom: 12 } }) });
      m.touchZoomRotate.disableRotation();
      m.addControl(new gl.NavigationControl({ showCompass: false }), "top-right");
      const css = getComputedStyle(document.documentElement), blue = css.getPropertyValue("--chart-1").trim(), orange = css.getPropertyValue("--chart-2").trim(), ring = dark ? "#16181c" : "#ffffff";
      const tell = () => { const b = m!.getBounds(), wide = b.getEast() - b.getWest() >= 360, turn = (x: number) => ((((x + 180) % 360) + 360) % 360) - 180; says.current.view?.(wide ? [-180, b.getSouth(), 180, b.getNorth()] : [turn(b.getWest()), b.getSouth(), turn(b.getEast()), b.getNorth()]); };
      m.on("load", () => {
        m!.addSource("way", { type: "geojson", data: EMPTY });
        m!.addLayer({ id: "way", type: "line", source: "way", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": orange, "line-width": 2, "line-dasharray": [1, 2] } });
        m!.addSource("dots", { type: "geojson", data: EMPTY, ...(join && { cluster: true, clusterRadius: 44, clusterMaxZoom: 13, clusterProperties: { n: ["+", ["get", "n"]] } }) });
        m!.addLayer({ id: "dots", type: "circle", source: "dots", layout: { "circle-sort-key": ["coalesce", ["get", "on"], 0] }, paint: { "circle-color": ["case", ["==", ["get", "on"], 1], orange, blue], "circle-opacity": 0.88, "circle-stroke-color": ring, "circle-stroke-width": 2, "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "n"]], 1, 5, 10, 11, 50, 20, 200, 30] } });
        if (base && join) m!.addLayer({ id: "numbers", type: "symbol", source: "dots", filter: [">=", ["get", "n"], 30], layout: { "text-field": ["case", [">=", ["get", "n"], 1000], ["concat", ["to-string", ["round", ["/", ["get", "n"], 1000]]], "k"], ["to-string", ["get", "n"]]], "text-font": FONT, "text-size": 11, "text-allow-overlap": true }, paint: { "text-color": "#ffffff" } });
        setMap(m!); tell();
      });
      m.on("moveend", tell);
      m.on("mouseenter", "dots", () => { m!.getCanvas().style.cursor = "pointer"; });
      m.on("mouseleave", "dots", () => { m!.getCanvas().style.cursor = ""; });
      const tip = new gl.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "map-tip" });
      m.on("mousemove", "dots", (e) => { const p = e.features?.[0]; if (!p) return; const n = Number(p.properties.n); tip.setLngLat(e.lngLat).setText([p.properties.name, `${n.toLocaleString("en-US")} ${n === 1 ? "photo" : "photos"}`].filter(Boolean).join(": ")).addTo(m!); });
      m.on("mouseleave", "dots", () => { tip.remove(); });
      m.on("click", "dots", async (e) => {
        const p = e.features?.[0]; if (!p || p.geometry.type !== "Point") return;
        if (p.properties.id) return says.current.pick?.(p.properties.id);
        const at = p.geometry.coordinates as [number, number], z = p.properties.cluster_id === undefined ? Math.max(m!.getZoom(), 14) : await (m!.getSource("dots") as GeoJSONSource).getClusterExpansionZoom(p.properties.cluster_id);
        m!.easeTo({ center: at, zoom: z });
      });
    })().catch(() => { if (!gone) setBad(true); });
    return () => { gone = true; m?.remove(); setMap(null); };
  }, [base, dark, join]);
  useEffect(() => { (map?.getSource("dots") as GeoJSONSource | undefined)?.setData(dots(points)); }, [map, points]);
  useEffect(() => { (map?.getSource("way") as GeoJSONSource | undefined)?.setData(line && line.length > 1 ? { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: line } } : EMPTY); }, [map, line]);
  useEffect(() => { if (map && fit) map.fitBounds(fit, { padding: 50, maxZoom: 12, duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 700 }); }, [map, fit]);
  return <div className={cn("relative h-96 overflow-hidden rounded-xl border", className)}><div ref={box} className="size-full" role="region" aria-label="Map" />{bad && <p className="absolute inset-0 grid place-items-center p-6 text-center text-sm text-muted-foreground">The map cannot be drawn in this browser. Everything else on this page works without it.</p>}</div>;
}

/** The box around some points, or null for none. */
export function around(p: { lat: number; lon: number }[]): Box | null {
  if (!p.length) return null;
  const a = p.map((x) => x.lat), o = p.map((x) => x.lon), pad = 0.02;
  return [Math.min(...o) - pad, Math.max(-85, Math.min(...a) - pad), Math.max(...o) + pad, Math.min(85, Math.max(...a) + pad)];
}
