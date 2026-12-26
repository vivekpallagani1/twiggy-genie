"use client";

import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

interface LocationMapPickerProps {
  lat: number;
  lng: number;
  accuracyMeters?: number | null;
  onSelectCoordinates: (lat: number, lng: number) => void;
}

const PIN_ICON = L.divIcon({
  className: "twiggy-map-pin",
  html: `<div style="width:28px;height:28px;border-radius:50% 50% 50% 0;background:#C2410C;border:3px solid #FFFFFF;transform:rotate(-45deg);box-shadow:0 3px 10px rgba(0,0,0,0.35);"></div>`,
  iconSize: [28, 28],
  iconAnchor: [14, 28],
});

export default function LocationMapPicker({
  lat,
  lng,
  accuracyMeters,
  onSelectCoordinates,
}: LocationMapPickerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerRef = useRef<L.Marker | null>(null);
  const circleRef = useRef<L.Circle | null>(null);
  const onSelectRef = useRef(onSelectCoordinates);
  onSelectRef.current = onSelectCoordinates;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [lat, lng],
      zoom: 15,
      zoomControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    const marker = L.marker([lat, lng], {
      icon: PIN_ICON,
      draggable: true,
    }).addTo(map);

    marker.on("dragend", () => {
      const pos = marker.getLatLng();
      onSelectRef.current(Number(pos.lat.toFixed(6)), Number(pos.lng.toFixed(6)));
    });

    map.on("click", (e: L.LeafletMouseEvent) => {
      const nextLat = Number(e.latlng.lat.toFixed(6));
      const nextLng = Number(e.latlng.lng.toFixed(6));
      marker.setLatLng([nextLat, nextLng]);
      onSelectRef.current(nextLat, nextLng);
    });

    mapRef.current = map;
    markerRef.current = marker;

    return () => {
      map.remove();
      mapRef.current = null;
      markerRef.current = null;
      circleRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const marker = markerRef.current;
    if (!map || !marker) return;

    marker.setLatLng([lat, lng]);
    map.setView([lat, lng], map.getZoom(), { animate: true });

    if (circleRef.current) {
      circleRef.current.remove();
      circleRef.current = null;
    }
    if (accuracyMeters && Number.isFinite(accuracyMeters) && accuracyMeters > 0) {
      circleRef.current = L.circle([lat, lng], {
        radius: Math.min(accuracyMeters, 5000),
        color: "#F97316",
        fillColor: "#F97316",
        fillOpacity: 0.14,
        weight: 1.5,
      }).addTo(map);
    }
  }, [lat, lng, accuracyMeters]);

  return (
    <div
      ref={containerRef}
      data-testid="location-map-picker"
      className="w-full h-56 rounded-2xl border border-brand-border overflow-hidden z-0"
      aria-label="Interactive delivery location map"
    />
  );
}
