import React, { useState, useEffect } from 'react';
import { Save, Radio, Power, Server, Key, Music, Eye, EyeOff, Info, Tag, Link, Globe } from 'lucide-react';
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export default function BroadcastPanel() {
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
      setMessage({ type: 'success', text: 'Broadcast settings saved successfully' });
      setTimeout(() => setMessage({ type: '', text: '' }), 3000);
    } catch (err) {
      console.error('Failed to save icecast settings:', err);
      setMessage({ type: 'error', text: 'Failed to save settings' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="bg-studio-surface border border-studio-border rounded-xl shadow-xl overflow-hidden flex flex-col h-full">
      <div className="p-4 bg-studio-surface border-b border-studio-border flex justify-between items-center">
        <h2 className="text-xl font-bold flex items-center gap-2">
          <Radio className={enabled ? 'text-green-500 animate-pulse' : 'text-gray-400'} size={24} />
          Icecast Broadcast
          {enabled && <span className="ml-2 text-xs bg-red-500/20 text-red-500 px-2 py-0.5 rounded-full font-bold tracking-wider">ON AIR</span>}
        </h2>
        <button
          onClick={handleSave}
          disabled={saving}
          className="bg-studio-accent hover:bg-studio-accent/80 text-white px-4 py-2 rounded-lg font-medium transition-colors flex items-center gap-2 disabled:opacity-50"
        >
          <Save size={18} />
          {saving ? 'Saving...' : 'Save Settings'}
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

        <div className="bg-black/20 p-6 rounded-xl space-y-6">
          <div className="flex items-center justify-between border-b border-white/5 pb-6">
            <div>
              <h3 className="font-medium text-lg flex items-center gap-2">
                <Power className={enabled ? 'text-green-400' : 'text-gray-400'} size={20} />
                Master Switch
              </h3>
              <p className="text-sm text-gray-400 mt-1">
                Enable or disable live broadcasting to the Icecast server
              </p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input 
                type="checkbox" 
                className="sr-only peer"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
              />
              <div className="w-14 h-7 bg-black/40 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-gray-400 peer-checked:after:bg-white after:border-gray-300 after:border after:rounded-full after:h-6 after:w-6 after:transition-all peer-checked:bg-green-500"></div>
            </label>
          </div>

          <div className="grid grid-cols-2 gap-6">
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                <Server size={16} /> Server Host
              </label>
              <input
                type="text"
                value={host}
                onChange={(e) => setHost(e.target.value)}
                className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
                placeholder="localhost"
              />
            </div>

            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                <Server size={16} /> Port
              </label>
              <input
                type="number"
                value={port}
                onChange={(e) => setPort(Number(e.target.value))}
                className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
              />
            </div>
          </div>

          <div className="space-y-2">
            <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
              <Radio size={16} /> Mount Point
            </label>
            <input
              type="text"
              value={mount}
              onChange={(e) => setMount(e.target.value)}
              className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
              placeholder="/live"
            />
          </div>

          <div className="grid grid-cols-3 gap-6">
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                <Key size={16} /> Source Password
              </label>
              <div className="relative">
                <input
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 pr-10 text-white focus:border-studio-accent focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-white transition-colors"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                <Music size={16} /> Audio Format
              </label>
              <select
                value={format}
                onChange={(e) => setFormat(e.target.value)}
                className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
              >
                <option value="mp3">MP3</option>
                <option value="aac">AAC (ADTS)</option>
              </select>
            </div>

            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                <Radio size={16} /> Bitrate (kbps)
              </label>
              <select
                value={bitrate}
                onChange={(e) => setBitrate(Number(e.target.value))}
                className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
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

          <div className="pt-6 border-t border-white/10 mt-6">
            <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
              <Info size={20} className="text-studio-accent" />
              Stream Metadata
            </h3>
            
            <div className="grid grid-cols-2 gap-6 mb-6">
              <div className="space-y-2">
                <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                  <Radio size={16} /> Station Name
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
                  placeholder="Cloud Radio ALOM"
                />
              </div>

              <div className="space-y-2">
                <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                  <Tag size={16} /> Genre
                </label>
                <input
                  type="text"
                  value={genre}
                  onChange={(e) => setGenre(e.target.value)}
                  className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
                  placeholder="Various"
                />
              </div>
            </div>

            <div className="space-y-2 mb-6">
              <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                <Info size={16} /> Description
              </label>
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
                placeholder="Automated Web Radio"
              />
            </div>

            <div className="grid grid-cols-2 gap-6 mb-6">
              <div className="space-y-2">
                <label className="block text-sm font-medium text-gray-400 flex items-center gap-2">
                  <Link size={16} /> Website URL
                </label>
                <input
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="w-full bg-black/40 border border-white/10 rounded-lg p-2.5 text-white focus:border-studio-accent focus:outline-none"
                  placeholder="http://localhost:3000"
                />
              </div>

              <div className="flex items-center justify-between bg-black/40 border border-white/10 rounded-lg p-3">
                <div className="flex items-center gap-3">
                  <Globe size={20} className={isPublic ? 'text-green-500' : 'text-gray-400'} />
                  <div>
                    <div className="font-medium">Public Directory</div>
                    <div className="text-xs text-gray-400">List on Icecast YP</div>
                  </div>
                </div>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input 
                    type="checkbox" 
                    className="sr-only peer" 
                    checked={isPublic}
                    onChange={() => setIsPublic(!isPublic)}
                  />
                  <div className="w-11 h-6 bg-gray-700 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-studio-accent"></div>
                </label>
              </div>
            </div>
          </div>
        </div>
        
        {/* External Metadata Webhooks */}
        <div className="bg-black/30 p-4 rounded-lg border border-white/10 space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="font-bold text-sm text-white">External Metadata Webhooks</h4>
            <label className="flex items-center gap-2 text-xs text-gray-300 cursor-pointer">
              <input
                type="checkbox"
                checked={webhookEnabled}
                onChange={(e) => setWebhookEnabled(e.target.checked)}
                className="accent-studio-accent"
              />
              Enabled
            </label>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <input
              type="url"
              placeholder="https://example.com/now-playing"
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              className="col-span-2 bg-black/40 border border-white/10 rounded-lg px-2.5 py-2 text-xs text-white"
            />
            <select
              value={webhookFormat}
              onChange={(e) => setWebhookFormat(e.target.value)}
              className="bg-black/40 border border-white/10 rounded-lg px-2.5 py-2 text-xs text-white"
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
            Save Webhook
          </button>
        </div>

        <div className="bg-black/20 p-4 rounded-lg border border-studio-accent/20 flex gap-4">
          <div className="bg-studio-accent/20 p-3 rounded-full h-fit">
            <Radio className="text-studio-accent" size={24} />
          </div>
          <div>
            <h4 className="font-bold mb-1">Icecast Broadcasting</h4>
            <p className="text-sm text-gray-400 leading-relaxed">
              When enabled, the master audio output will be encoded to MP3 in real-time and broadcasted to the specified Icecast server. This is a separate feed from the local studio monitor. Ensure your server is running and the password is correct to avoid connection drops.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
