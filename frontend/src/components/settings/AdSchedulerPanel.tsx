'use client';

import React, { useState, useEffect, useCallback } from 'react';
import { useI18n } from '../../lib/I18nContext';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface AdSpot {
  id: string;
  title: string;
  filepath: string;
  duration: number;
  enabled: boolean;
}

interface AdCampaign {
  id: string;
  client_name: string;
  campaign_name: string;
  advertiser_category: string;
  max_plays: number | null;
  plays_count: number;
  priority: number;
  enabled: boolean;
  spots: AdSpot[];
}

interface AdSlot {
  id: string;
  name: string;
  hour: number;
  minute: number;
  days_of_week: string;
  intro_sweeper: string | null;
  outro_sweeper: string | null;
  enabled: boolean;
}

export default function AdSchedulerPanel({ onClose }: { onClose?: () => void }) {
  const { dict, t } = useI18n();
  const [tab, setTab] = useState<'campaigns' | 'grid' | 'reports'>('campaigns');
  const [campaigns, setCampaigns] = useState<AdCampaign[]>([]);
  const [slots, setSlots] = useState<AdSlot[]>([]);
  const [clientName, setClientName] = useState('');
  const [campaignName, setCampaignName] = useState('');
  const [category, setCategory] = useState('General');
  const [slotName, setSlotName] = useState('');
  const [slotHour, setSlotHour] = useState(12);
  const [slotMinute, setSlotMinute] = useState(0);
  const [proofClient, setProofClient] = useState('');
  const [proofCount, setProofCount] = useState<number | null>(null);

  const loadData = useCallback(async () => {
    const [cRes, sRes] = await Promise.all([
      fetch(`${API_BASE}/api/ads/campaigns`),
      fetch(`${API_BASE}/api/ads/slots`),
    ]);
    if (cRes.ok) {
      const d = await cRes.json();
      setCampaigns(d.campaigns || []);
    }
    if (sRes.ok) {
      const d = await sRes.json();
      setSlots(d.slots || []);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreateCampaign = async () => {
    if (!clientName.trim() || !campaignName.trim()) return;
    const res = await fetch(`${API_BASE}/api/ads/campaigns`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        client_name: clientName.trim(),
        campaign_name: campaignName.trim(),
        advertiser_category: category.trim() || 'General',
      }),
    });
    if (res.ok) {
      setClientName('');
      setCampaignName('');
      await loadData();
    }
  };

  const handleCreateSlot = async () => {
    if (!slotName.trim()) return;
    const res = await fetch(`${API_BASE}/api/ads/slots`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: slotName.trim(),
        hour: slotHour,
        minute: slotMinute,
      }),
    });
    if (res.ok) {
      setSlotName('');
      await loadData();
    }
  };

  const handleFetchProof = async () => {
    const qs = proofClient.trim() ? `?client=${encodeURIComponent(proofClient.trim())}` : '';
    const res = await fetch(`${API_BASE}/api/ads/reports/proof-of-performance${qs}`);
    if (res.ok) {
      const data = await res.json();
      setProofCount(data.total ?? 0);
    }
  };

  return (
    <div className="flex flex-col h-full bg-studio-bg text-studio-text p-4 space-y-4 overflow-y-auto">
      <div className="flex gap-2 border-b border-studio-border pb-2">
        <button
          onClick={() => setTab('campaigns')}
          className={`px-3 py-1.5 text-xs rounded ${tab === 'campaigns' ? 'bg-studio-accent text-white' : 'bg-studio-surface-2 text-studio-text-dim'}`}
        >
          {t(dict.settingsAds.campaignsTab, { count: campaigns.length })}
        </button>
        <button
          onClick={() => setTab('grid')}
          className={`px-3 py-1.5 text-xs rounded ${tab === 'grid' ? 'bg-studio-accent text-white' : 'bg-studio-surface-2 text-studio-text-dim'}`}
        >
          {t(dict.settingsAds.timeSlotsTab, { count: slots.length })}
        </button>
        <button
          onClick={() => setTab('reports')}
          className={`px-3 py-1.5 text-xs rounded ${tab === 'reports' ? 'bg-studio-accent text-white' : 'bg-studio-surface-2 text-studio-text-dim'}`}
        >
          {dict.settingsAds.proofTab}
        </button>
      </div>

      {tab === 'campaigns' && (
        <div className="space-y-3">
          <div className="bg-studio-surface p-3 rounded border border-studio-border space-y-2">
            <div className="text-xs font-semibold text-studio-text">{dict.settingsAds.newCampaign}</div>
            <input
              type="text"
              placeholder={dict.settingsAds.clientPlaceholder}
              value={clientName}
              onChange={(e) => setClientName(e.target.value)}
              className="w-full bg-studio-surface-2 border border-studio-border rounded px-2.5 py-1.5 text-xs text-studio-text"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                placeholder={dict.settingsAds.campaignPlaceholder}
                value={campaignName}
                onChange={(e) => setCampaignName(e.target.value)}
                className="bg-studio-surface-2 border border-studio-border rounded px-2.5 py-1.5 text-xs text-studio-text"
              />
              <input
                type="text"
                placeholder={dict.settingsAds.categoryPlaceholder}
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="bg-studio-surface-2 border border-studio-border rounded px-2.5 py-1.5 text-xs text-studio-text"
              />
            </div>
            <button
              onClick={handleCreateCampaign}
              className="w-full py-1.5 text-xs rounded bg-studio-accent text-white hover:bg-studio-accent/80"
            >
              {dict.settingsAds.createCampaign}
            </button>
          </div>
          <div className="space-y-1.5">
            {campaigns.map((c) => (
              <div key={c.id} className="bg-studio-surface p-2.5 rounded border border-studio-border flex justify-between text-xs">
                <div>
                  <div className="font-semibold text-studio-text">{c.client_name} — {c.campaign_name}</div>
                  <div className="text-[10px] text-studio-text-dim">{dict.settingsAds.categoryLabel} {c.advertiser_category} • {dict.settingsAds.playsLabel} {c.plays_count}</div>
                </div>
                <button
                  onClick={async () => {
                    await fetch(`${API_BASE}/api/ads/campaigns/${c.id}`, { method: 'DELETE' });
                    await loadData();
                  }}
                  className="text-red-600 dark:text-red-400 hover:text-red-700 dark:hover:text-red-300"
                >
                  {dict.common.delete}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'grid' && (
        <div className="space-y-3">
          <div className="bg-studio-surface p-3 rounded border border-studio-border space-y-2">
            <div className="text-xs font-semibold text-studio-text">{dict.settingsAds.newBlock}</div>
            <input
              type="text"
              placeholder={dict.settingsAds.blockPlaceholder}
              value={slotName}
              onChange={(e) => setSlotName(e.target.value)}
              className="w-full bg-studio-surface-2 border border-studio-border rounded px-2.5 py-1.5 text-xs text-studio-text"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                type="number"
                min={0}
                max={23}
                value={slotHour}
                onChange={(e) => setSlotHour(parseInt(e.target.value) || 0)}
                className="bg-studio-surface-2 border border-studio-border rounded px-2.5 py-1.5 text-xs text-studio-text"
              />
              <input
                type="number"
                min={0}
                max={59}
                value={slotMinute}
                onChange={(e) => setSlotMinute(parseInt(e.target.value) || 0)}
                className="bg-studio-surface-2 border border-studio-border rounded px-2.5 py-1.5 text-xs text-studio-text"
              />
            </div>
            <button
              onClick={handleCreateSlot}
              className="w-full py-1.5 text-xs rounded bg-studio-accent text-white hover:bg-studio-accent/80"
            >
              {dict.settingsAds.addSlot}
            </button>
          </div>
          <div className="space-y-1.5">
            {slots.map((s) => (
              <div key={s.id} className="bg-studio-surface p-2.5 rounded border border-studio-border flex justify-between text-xs">
                <div>
                  <span className="font-mono text-studio-accent mr-2">
                    {String(s.hour).padStart(2, '0')}:{String(s.minute).padStart(2, '0')}
                  </span>
                  <span className="text-studio-text font-medium">{s.name}</span>
                </div>
                <button
                  onClick={async () => {
                    await fetch(`${API_BASE}/api/ads/slots/${s.id}`, { method: 'DELETE' });
                    await loadData();
                  }}
                  className="text-red-600 dark:text-red-400 hover:text-red-700 dark:hover:text-red-300"
                >
                  {dict.common.delete}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'reports' && (
        <div className="bg-studio-surface p-3 rounded border border-studio-border space-y-3">
          <div className="text-xs font-semibold text-studio-text">{dict.settingsAds.proofTitle}</div>
          <input
            type="text"
            placeholder={dict.settingsAds.filterClientPlaceholder}
            value={proofClient}
            onChange={(e) => setProofClient(e.target.value)}
            className="w-full bg-studio-surface-2 border border-studio-border rounded px-2.5 py-1.5 text-xs text-studio-text"
          />
          <div className="flex gap-2">
            <button
              onClick={handleFetchProof}
              className="flex-1 py-1.5 text-xs rounded bg-studio-accent text-white hover:bg-studio-accent/80"
            >
              {dict.settingsAds.queryRecords}
            </button>
            <a
              href={`${API_BASE}/api/ads/reports/proof-of-performance?format=csv${proofClient ? `&client=${encodeURIComponent(proofClient)}` : ''}`}
              target="_blank"
              rel="noreferrer"
              className="px-3 py-1.5 text-xs rounded bg-studio-surface-2 text-studio-text border border-studio-border hover:text-studio-text"
            >
              CSV
            </a>
          </div>
          {proofCount !== null && (
            <div className="text-xs text-studio-text-dim">
              {dict.settingsAds.matchingRecords} <span className="text-studio-text font-bold">{proofCount}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
