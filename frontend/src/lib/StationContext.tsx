'use client';

import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';

export interface StationInfo {
  id: number;
  slug: string;
  name: string;
  description: string;
  genre: string;
  logo_url: string;
  icecast_mount: string;
  hls_enabled: boolean;
  is_active: boolean;
  runtime?: {
    state: string;
    is_playing: boolean;
    current_track: string;
    hls_active: boolean;
    running: boolean;
  };
}

interface StationContextValue {
  stations: StationInfo[];
  activeStationId: number;
  activeStation: StationInfo | null;
  setActiveStationId: (id: number) => void;
  refreshStations: () => Promise<void>;
  loading: boolean;
}

const StationContext = createContext<StationContextValue | undefined>(undefined);

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const STORAGE_KEY_STATION = 'alom_station_id';

export function StationProvider({ children }: { children: React.ReactNode }) {
  const [stations, setStations] = useState<StationInfo[]>([]);
  const [activeStationId, setActiveStationIdState] = useState<number>(() => {
    if (typeof window !== 'undefined') {
      const saved = localStorage.getItem(STORAGE_KEY_STATION);
      const parsed = saved ? parseInt(saved, 10) : 1;
      return Number.isFinite(parsed) && parsed > 0 ? parsed : 1;
    }
    return 1;
  });
  const [loading, setLoading] = useState(true);

  const refreshStations = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/stations`);
      if (res.ok) {
        const list: StationInfo[] = await res.json();
        setStations(list);
        if (list.length > 0 && !list.some((s) => s.id === activeStationId)) {
          const fallbackId = list[0].id;
          setActiveStationIdState(fallbackId);
          if (typeof window !== 'undefined') {
            localStorage.setItem(STORAGE_KEY_STATION, String(fallbackId));
          }
        }
      }
    } catch {
      // ignore on transient network error
    } finally {
      setLoading(false);
    }
  }, [activeStationId]);

  useEffect(() => {
    refreshStations();
  }, [refreshStations]);

  const setActiveStationId = useCallback((id: number) => {
    setActiveStationIdState(id);
    if (typeof window !== 'undefined') {
      localStorage.setItem(STORAGE_KEY_STATION, String(id));
      window.dispatchEvent(new CustomEvent('alom-station-changed', { detail: { stationId: id } }));
    }
  }, []);

  const activeStation = stations.find((s) => s.id === activeStationId) || stations[0] || null;

  return (
    <StationContext.Provider
      value={{
        stations,
        activeStationId,
        activeStation,
        setActiveStationId,
        refreshStations,
        loading,
      }}
    >
      {children}
    </StationContext.Provider>
  );
}

export function useStation() {
  const ctx = useContext(StationContext);
  if (!ctx) {
    throw new Error('useStation must be used within a StationProvider');
  }
  return ctx;
}
