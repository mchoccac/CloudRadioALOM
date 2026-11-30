import React, { useState, useEffect } from 'react';
import { Save, Radio, Power, Server, Key, Music, Eye, EyeOff, Info, Tag, Link, Globe } from 'lucide-react';
import { useI18n } from '../../lib/I18nContext';
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export default function BroadcastPanel() {
  const { dict } = useI18n();
  const [enabled, setEnabled] = useState(false);
  const [host, setHost] = useState('icecast');
  const [port, setPort] = useState(8000);
  const [mount, setMount] = useState('/live');
  const [password, setPassword] = useState('hackme');
  const [bitrate, setBitrate] = useState(128);
  const [format, setFormat] = useState('mp3');
  const [name, setName] = useState('Cloud Radio ALOM');
  const [description, setDescription] = useState('Automated Web Radio');
  const [genre, setGenre] = useState('Various');
  const [url, setUrl] = useState('http://localhost:3000');
  const [isPublic, setIsPublic] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState({ type: '', text: '' });
  const [webhookEnabled, setWebhookEnabled] = useState(false);
  const [webhookUrl, setWebhookUrl] = useState('');
  const [webhookFormat, setWebhookFormat] = useState('json');
  const [tuneinEnabled, setTuneinEnabled] = useState(false);
  const [tuneinPartnerId, setTuneinPartnerId] = useState('');
  const [tuneinPartnerKey, setTuneinPartnerKey] = useState('');
  const [tuneinStationId, setTuneinStationId] = useState('');
  const [rdsEnabled, setRdsEnabled] = useState(false);
  const [rdsHost, setRdsHost] = useState('');
  const [rdsPort, setRdsPort] = useState(5000);
  const [rdsProtocol, setRdsProtocol] = useState('tcp');

  useEffect(() => {
    loadSettings();
    fetch(`${API_BASE}/api/metadata/webhooks`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) {
          setWebhookEnabled(Boolean(d.enabled));
          setWebhookUrl(d.url || '');
          setWebhookFormat(d.format || 'json');
        }
      })
      .catch(() => {});
    fetch(`${API_BASE}/api/metadata/broadcast-outputs`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) {
          setTuneinEnabled(Boolean(d.tunein_enabled));
          setTuneinPartnerId(d.tunein_partner_id || '');
          setTuneinPartnerKey(d.tunein_partner_key || '');
          setTuneinStationId(d.tunein_station_id || '');
          setRdsEnabled(Boolean(d.rds_enabled));
          setRdsHost(d.rds_host || '');
          setRdsPort(d.rds_port || 5000);
          setRdsProtocol(d.rds_protocol || 'tcp');
        }
      })
      .catch(() => {});
  }, []);

  const loadSettings = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/settings/icecast`);
      const data = await res.json();
      setEnabled(data.broadcast_enabled);
      setHost(data.icecast_host);
      setPort(data.icecast_port);
      setMount(data.icecast_mount);
      setPassword(data.icecast_password);
      setBitrate(data.icecast_bitrate);
      setFormat(data.icecast_format || 'mp3');
      setName(data.icecast_name || 'Cloud Radio ALOM');
      setDescription(data.icecast_description || 'Automated Web Radio');
      setGenre(data.icecast_genre || 'Various');
      setUrl(data.icecast_url || 'http://localhost:3000');
      setIsPublic(data.icecast_public || false);
    } catch (err) {
      console.error('Failed to load icecast settings:', err);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setMessage({ type: '', text: '' });
    try {
      const res = await fetch(`${API_BASE}/api/settings/icecast`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          broadcast_enabled: enabled,
          icecast_host: host,
          icecast_port: Number(port),
          icecast_mount: mount,
          icecast_password: password,
          icecast_bitrate: Number(bitrate),
          icecast_format: format,
          icecast_name: name,
          icecast_description: description,
          icecast_genre: genre,
          icecast_url: url,
          icecast_public: isPublic
        })
      });
      if (!res.ok) throw new Error('Failed to save settings');
      setMessage({ type: 'success', text: dict.settingsBroadcast.savedMsg });
      setTimeout(() => setMessage({ type: '', text: '' }), 3000);
    } catch (err) {
      console.error('Failed to save icecast settings:', err);
      setMessage({ type: 'error', text: dict.settingsBroadcast.saveError });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="bg-studio-surface border border-studio-border rounded-xl shadow-xl overflow-hidden flex flex-col h-full">
      <div className="p-4 bg-studio-surface border-b border-studio-border flex justify-between items-center">
        <h2 className="text-xl font-bold flex items-center gap-2">
          <Radio className={enabled ? 'text-green-500 animate-pulse' : 'text-studio-text-dim'} size={24} />
          {dict.settingsBroadcast.icecastAboutTitle}
          {enabled && <span className="ml-2 text-xs bg-red-500/20 text-red-500 px-2 py-0.5 rounded-full font-bold tracking-wider">{dict.header.onAir}</span>}
        </h2>
        <button
          onClick={handleSave}
          disabled={saving}
          className="bg-studio-accent hover:bg-studio-accent/80 text-white px-4 py-2 rounded-lg font-medium transition-colors flex items-center gap-2 disabled:opacity-50"
        >
          <Save size={18} />
          {saving ? dict.settingsBroadcast.saving : dict.settingsBroadcast.saveBtn}
        </button>
      </div>

      <div className="p-6 flex-1 overflow-y-auto space-y-6">
        {message.text && (
          <div className={`p-4 rounded-lg flex items-center gap-2 ${
            message.type === 'success' ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
          }`}>
            <span>{message.text}</span>
          </div>
        )}

        <div className="bg-studio-surface-2/50 p-6 rounded-xl space-y-6 border border-studio-border">
          <div className="flex items-center justify-between border-b border-studio-border pb-6">
            <div>
              <h3 className="font-medium text-lg text-studio-text flex items-center gap-2">
                <Power className={enabled ? 'text-green-400' : 'text-studio-text-dim'} size={20} />
                {dict.settingsBroadcast.masterSwitch}
              </h3>
              <p className="text-sm text-studio-text-dim mt-1">
                {dict.settingsBroadcast.masterSwitchDesc}
              </p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input 
                type="checkbox" 
                className="sr-only peer"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
              />
              <div className="w-14 h-7 bg-studio-surface-2 border border-studio-border peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-studio-text-dim peer-checked:after:bg-white after:border-studio-border after:border after:rounded-full after:h-6 after:w-6 after:transition-all peer-checked:bg-green-500"></div>
            </label>
          </div>

          <div className="grid grid-cols-2 gap-6">
            <div className="space-y-2">
              <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                <Server size={16} /> {dict.settingsBroadcast.serverHost}
              </label>
              <input
                type="text"
                value={host}
                onChange={(e) => setHost(e.target.value)}
                className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
                placeholder="localhost"
              />
            </div>

            <div className="space-y-2">
              <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                <Server size={16} /> {dict.settingsBroadcast.port}
              </label>
              <input
                type="number"
                value={port}
                onChange={(e) => setPort(Number(e.target.value))}
                className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
              />
            </div>
          </div>

          <div className="space-y-2">
            <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
              <Radio size={16} /> {dict.settingsBroadcast.mountPoint}
            </label>
            <input
              type="text"
              value={mount}
              onChange={(e) => setMount(e.target.value)}
              className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
              placeholder="/live"
            />
          </div>

          <div className="grid grid-cols-3 gap-6">
            <div className="space-y-2">
              <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                <Key size={16} /> {dict.settingsBroadcast.sourcePassword}
              </label>
              <div className="relative">
                <input
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 pr-10 text-studio-text focus:border-studio-accent focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-studio-text-dim hover:text-studio-text transition-colors"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div className="space-y-2">
              <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                <Music size={16} /> {dict.settingsBroadcast.audioFormat}
              </label>
              <select
                value={format}
                onChange={(e) => setFormat(e.target.value)}
                className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
              >
                <option value="mp3">MP3</option>
                <option value="aac">AAC (ADTS)</option>
              </select>
            </div>

            <div className="space-y-2">
              <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                <Radio size={16} /> {dict.settingsBroadcast.bitrate}
              </label>
              <select
                value={bitrate}
                onChange={(e) => setBitrate(Number(e.target.value))}
                className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
              >
                <option value={64}>64 kbps (Low)</option>
                <option value={96}>96 kbps (Medium)</option>
                <option value={128}>128 kbps (Standard)</option>
                <option value={192}>192 kbps (High)</option>
                <option value={256}>256 kbps (Studio)</option>
                <option value={320}>320 kbps (Maximum)</option>
              </select>
            </div>
          </div>

          <div className="pt-6 border-t border-studio-border mt-6">
            <h3 className="text-lg font-bold text-studio-text mb-4 flex items-center gap-2">
              <Info size={20} className="text-studio-accent" />
              {dict.settingsBroadcast.streamMetadata}
            </h3>
            
            <div className="grid grid-cols-2 gap-6 mb-6">
              <div className="space-y-2">
                <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                  <Radio size={16} /> {dict.settingsBroadcast.stationName}
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
                  placeholder="Cloud Radio ALOM"
                />
              </div>

              <div className="space-y-2">
                <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                  <Tag size={16} /> {dict.settingsBroadcast.genre}
                </label>
                <input
                  type="text"
                  value={genre}
                  onChange={(e) => setGenre(e.target.value)}
                  className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
                  placeholder="Various"
                />
              </div>
            </div>

            <div className="space-y-2 mb-6">
              <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                <Info size={16} /> {dict.settingsBroadcast.description}
              </label>
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
                placeholder="Automated Web Radio"
              />
            </div>

            <div className="grid grid-cols-2 gap-6 mb-6">
              <div className="space-y-2">
                <label className="block text-sm font-medium text-studio-text-dim flex items-center gap-2">
                  <Link size={16} /> {dict.settingsBroadcast.websiteUrl}
                </label>
                <input
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="w-full bg-studio-bg border border-studio-border rounded-lg p-2.5 text-studio-text focus:border-studio-accent focus:outline-none"
                  placeholder="http://localhost:3000"
                />
              </div>

              <div className="flex items-center justify-between bg-studio-bg border border-studio-border rounded-lg p-3">
                <div className="flex items-center gap-3">
                  <Globe size={20} className={isPublic ? 'text-green-500' : 'text-studio-text-dim'} />
                  <div>
                    <div className="font-medium text-studio-text">{dict.settingsBroadcast.publicDir}</div>
                    <div className="text-xs text-studio-text-dim">{dict.settingsBroadcast.publicDirDesc}</div>
                  </div>
                </div>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input 
                    type="checkbox" 
                    className="sr-only peer" 
                    checked={isPublic}
                    onChange={() => setIsPublic(!isPublic)}
                  />
                  <div className="w-11 h-6 bg-studio-surface-2 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-studio-border after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-studio-accent"></div>
                </label>
              </div>
            </div>
          </div>
        </div>
        
        {/* External Metadata Webhooks */}
        <div className="bg-studio-surface-2/50 p-4 rounded-lg border border-studio-border space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="font-bold text-sm text-studio-text">{dict.settingsBroadcast.webhooksTitle}</h4>
            <label className="flex items-center gap-2 text-xs text-studio-text-dim cursor-pointer">
              <input
                type="checkbox"
                checked={webhookEnabled}
                onChange={(e) => setWebhookEnabled(e.target.checked)}
                className="accent-studio-accent"
              />
              {dict.common.enabled}
            </label>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <input
              type="url"
              placeholder="https://example.com/now-playing"
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              className="col-span-2 bg-studio-bg border border-studio-border rounded-lg px-2.5 py-2 text-xs text-studio-text"
            />
            <select
              value={webhookFormat}
              onChange={(e) => setWebhookFormat(e.target.value)}
              className="bg-studio-bg border border-studio-border rounded-lg px-2.5 py-2 text-xs text-studio-text"
            >
              <option value="json">JSON</option>
              <option value="xml">XML</option>
              <option value="txt">TXT</option>
            </select>
          </div>
          <button
            type="button"
            onClick={async () => {
              await fetch(`${API_BASE}/api/metadata/webhooks`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: webhookEnabled, url: webhookUrl, format: webhookFormat }),
              });
            }}
            className="px-3 py-1.5 text-xs rounded bg-studio-accent text-white hover:bg-studio-accent/80"
          >
            {dict.settingsBroadcast.saveWebhook}
          </button>
        </div>

        {/* TuneIn AIR & RDS/RBDS Output */}
        <div className="bg-studio-surface-2/50 p-4 rounded-lg border border-studio-border space-y-3">
          <h4 className="font-bold text-sm text-studio-text">{dict.settingsBroadcast.tuneinRdsTitle}</h4>
          <div className="grid grid-cols-3 gap-2 text-xs">
            <label className="col-span-3 flex items-center gap-2 text-studio-text-dim cursor-pointer">
              <input type="checkbox" checked={tuneinEnabled} onChange={(e) => setTuneinEnabled(e.target.checked)} className="accent-studio-accent" />
              {dict.settingsBroadcast.enableTunein}
            </label>
            <input type="text" placeholder="Partner ID" value={tuneinPartnerId} onChange={(e) => setTuneinPartnerId(e.target.value)} className="bg-studio-bg border border-studio-border rounded px-2 py-1.5 text-studio-text" />
            <input type="password" placeholder="Partner Key" value={tuneinPartnerKey} onChange={(e) => setTuneinPartnerKey(e.target.value)} className="bg-studio-bg border border-studio-border rounded px-2 py-1.5 text-studio-text" />
            <input type="text" placeholder="Station ID (s12345)" value={tuneinStationId} onChange={(e) => setTuneinStationId(e.target.value)} className="bg-studio-bg border border-studio-border rounded px-2 py-1.5 text-studio-text" />
          </div>
          <div className="grid grid-cols-3 gap-2 text-xs pt-2 border-t border-studio-border">
            <label className="col-span-3 flex items-center gap-2 text-studio-text-dim cursor-pointer">
              <input type="checkbox" checked={rdsEnabled} onChange={(e) => setRdsEnabled(e.target.checked)} className="accent-studio-accent" />
              {dict.settingsBroadcast.enableRds}
            </label>
            <input type="text" placeholder="RDS Host" value={rdsHost} onChange={(e) => setRdsHost(e.target.value)} className="bg-studio-bg border border-studio-border rounded px-2 py-1.5 text-studio-text" />
            <input type="number" placeholder="Port" value={rdsPort} onChange={(e) => setRdsPort(Number(e.target.value))} className="bg-studio-bg border border-studio-border rounded px-2 py-1.5 text-studio-text" />
            <select value={rdsProtocol} onChange={(e) => setRdsProtocol(e.target.value)} className="bg-studio-bg border border-studio-border rounded px-2 py-1.5 text-studio-text">
              <option value="tcp">TCP</option>
              <option value="udp">UDP</option>
            </select>
          </div>
          <button
            type="button"
            onClick={async () => {
              await fetch(`${API_BASE}/api/metadata/broadcast-outputs`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  tunein_enabled: tuneinEnabled,
                  tunein_partner_id: tuneinPartnerId,
                  tunein_partner_key: tuneinPartnerKey,
                  tunein_station_id: tuneinStationId,
                  rds_enabled: rdsEnabled,
                  rds_host: rdsHost,
                  rds_port: rdsPort,
                  rds_protocol: rdsProtocol,
                }),
              });
            }}
            className="px-3 py-1.5 text-xs rounded bg-studio-accent text-white hover:bg-studio-accent/80"
          >
            {dict.settingsBroadcast.saveOutputs}
          </button>
        </div>

        <div className="bg-studio-surface-2/50 p-4 rounded-lg border border-studio-accent/20 flex gap-4">
          <div className="bg-studio-accent/20 p-3 rounded-full h-fit">
            <Radio className="text-studio-accent" size={24} />
          </div>
          <div>
            <h4 className="font-bold text-studio-text mb-1">{dict.settingsBroadcast.icecastAboutTitle}</h4>
            <p className="text-sm text-studio-text-dim leading-relaxed">
              {dict.settingsBroadcast.icecastAboutDesc}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
