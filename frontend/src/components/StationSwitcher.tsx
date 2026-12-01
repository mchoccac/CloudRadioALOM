'use client';

import React from 'react';
import { Radio } from 'lucide-react';
import { useStation } from '@/lib/StationContext';
import { useI18n } from '@/lib/I18nContext';

export function StationSwitcher() {
  const { stations, activeStationId, setActiveStationId } = useStation();
  const { dict } = useI18n();

  if (!stations || stations.length === 0) {
    return null;
  }

  return (
    <div className="flex items-center gap-1.5 ml-3 pl-3 border-l border-studio-border">
      <Radio className="w-3.5 h-3.5 text-studio-accent shrink-0" />
      <select
        data-testid="station-switcher"
        aria-label={dict.header.selectStation || 'Select Station'}
        value={activeStationId}
        onChange={(e) => setActiveStationId(Number(e.target.value))}
        className="bg-studio-surface-2 text-studio-text text-xs font-semibold px-2 py-1 rounded border border-studio-border focus:outline-none focus:border-studio-accent cursor-pointer max-w-[170px] truncate"
      >
        {stations.map((st) => (
          <option key={st.id} value={st.id}>
            {st.name} ({st.slug})
          </option>
        ))}
      </select>
    </div>
  );
}
