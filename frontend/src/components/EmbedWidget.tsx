'use client';

import React, { useState, useEffect, useRef, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import Hls from 'hls.js';
import { Play, Square, Radio, Send, Search } from 'lucide-react';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
const ICECAST_BASE = process.env.NEXT_PUBLIC_ICECAST_URL || 'http://localhost:8080';

const STRINGS = {
  en: {
    onAir: 'ON AIR',
    offAir: 'OFFLINE',
    listenLive: 'Listen Live',
    stopStream: 'Stop',
    requestTitle: 'Request a Song',
    searchPlaceholder: 'Search library (artist or title)...',
    artistPlaceholder: 'Artist',
    songPlaceholder: 'Song title',
    namePlaceholder: 'Your name',
    msgPlaceholder: 'Dedication / message (optional)',
    submit: 'Send Request',
    sentOk: 'Request sent! Waiting for DJ approval.',
    err409: 'Recently played (Auto-DJ separation rule). Try another track.',
    err429: 'Please wait a few seconds before sending another request.',
    errGeneric: 'Could not send request.',
  },
  es: {
    onAir: 'AL AIRE',
    offAir: 'FUERA DE LÍNEA',
    listenLive: 'Escuchar en Vivo',
    stopStream: 'Detener',
    requestTitle: 'Pedir una Canción',
    searchPlaceholder: 'Buscar en biblioteca (artista o título)...',
    artistPlaceholder: 'Artista',
    songPlaceholder: 'Título de la canción',
    namePlaceholder: 'Tu nombre',
    msgPlaceholder: 'Dedicatoria / mensaje (opcional)',
    submit: 'Enviar Petición',
    sentOk: '¡Petición enviada! Pendiente de aprobación del DJ.',
    err409: 'Reproducida recientemente (regla Auto-DJ). Prueba otra pista.',
    err429: 'Espera unos segundos antes de enviar otra petición.',
    errGeneric: 'No se pudo enviar la petición.',
  },
};

function EmbedWidgetInner({ stationSlugProp }: { stationSlugProp?: string }) {
  const params = useSearchParams();
  const theme = params.get('theme') === 'light' ? 'light' : 'dark';
  const lang = params.get('lang') === 'es' ? 'es' : 'en';
  const stationSlug = stationSlugProp || params.get('station') || '';
  const t = STRINGS[lang];

  const nowPlayingUrl = stationSlug
    ? `${API_BASE}/api/public/${encodeURIComponent(stationSlug)}/now-playing`
    : `${API_BASE}/api/public/now-playing`;
  const catalogBaseUrl = stationSlug
    ? `${API_BASE}/api/public/${encodeURIComponent(stationSlug)}/catalog`
    : `${API_BASE}/api/public/catalog`;
  const requestsUrl = stationSlug
    ? `${API_BASE}/api/public/${encodeURIComponent(stationSlug)}/requests`
    : `${API_BASE}/api/requests`;

  const [nowPlaying, setNowPlaying] = useState<any>(null);
  const [playing, setPlaying] = useState(false);
  const [streamMode, setStreamMode] = useState<'hls' | 'icecast'>('icecast');

  const [searchQ, setSearchQ] = useState('');
  const [catalog, setCatalog] = useState<any[]>([]);
  const [selectedTrackId, setSelectedTrackId] = useState<string | null>(null);
  const [artist, setArtist] = useState('');
  const [title, setTitle] = useState('');
  const [requesterName, setRequesterName] = useState('');
  const [message, setMessage] = useState('');
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const hlsRef = useRef<Hls | null>(null);

  useEffect(() => {
    const fetchNP = async () => {
      try {
        const res = await fetch(nowPlayingUrl);
        if (res.ok) setNowPlaying(await res.json());
      } catch {}
    };
    fetchNP();
    const id = setInterval(fetchNP, 5000);
    return () => clearInterval(id);
  }, [nowPlayingUrl]);

  useEffect(() => {
    const timer = setTimeout(async () => {
      if (!searchQ.trim()) {
        setCatalog([]);
        return;
      }
      try {
        const res = await fetch(`${catalogBaseUrl}?q=${encodeURIComponent(searchQ)}&page_size=6`);
        if (res.ok) {
          const d = await res.json();
          setCatalog(d.tracks || []);
        }
      } catch {}
    }, 250);
    return () => clearTimeout(timer);
  }, [searchQ, catalogBaseUrl]);

  const stopPlayer = () => {
    if (hlsRef.current) {
      hlsRef.current.destroy();
      hlsRef.current = null;
    }
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.src = '';
    }
    setPlaying(false);
  };

  const startIcecastFallback = () => {
    const audio = audioRef.current;
    if (!audio) return;
    const mount = nowPlaying?.stream_urls?.icecast || '/live';
    const url = mount.startsWith('http') ? mount : `${ICECAST_BASE}${mount}`;
    setStreamMode('icecast');
    audio.src = url;
    audio.play().catch(() => {});
  };

  const togglePlay = () => {
    if (playing) {
      stopPlayer();
      return;
    }
    const audio = audioRef.current;
    if (!audio) return;

    const hlsPath = nowPlaying?.stream_urls?.hls;
    const hlsUrl = hlsPath ? (hlsPath.startsWith('http') ? hlsPath : `${API_BASE}${hlsPath}`) : null;

    setPlaying(true);
    if (hlsUrl && Hls.isSupported()) {
      setStreamMode('hls');
      const hls = new Hls({ lowLatencyMode: true });
      hlsRef.current = hls;
      hls.loadSource(hlsUrl);
      hls.attachMedia(audio);
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        audio.play().catch(() => {});
      });
      hls.on(Hls.Events.ERROR, (_evt, data) => {
        if (data.fatal) {
          hls.destroy();
          hlsRef.current = null;
          startIcecastFallback();
        }
      });
    } else if (hlsUrl && audio.canPlayType('application/vnd.apple.mpegurl')) {
      setStreamMode('hls');
      audio.src = hlsUrl;
      audio.onerror = () => startIcecastFallback();
      audio.play().catch(() => startIcecastFallback());
    } else {
      startIcecastFallback();
    }
  };

  useEffect(() => {
    return () => stopPlayer();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);
    if (!title.trim()) return;
    try {
      const res = await fetch(requestsUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          track_id: selectedTrackId,
          artist: artist.trim(),
          title: title.trim(),
          requester_name: requesterName.trim() || 'Listener',
          message: message.trim(),
        }),
      });
      if (res.status === 201) {
        setFeedback({ type: 'ok', text: t.sentOk });
        setSelectedTrackId(null);
        setArtist('');
        setTitle('');
        setMessage('');
        setSearchQ('');
        setCatalog([]);
      } else if (res.status === 409) {
        setFeedback({ type: 'err', text: t.err409 });
      } else if (res.status === 429) {
        setFeedback({ type: 'err', text: t.err429 });
      } else {
        setFeedback({ type: 'err', text: t.errGeneric });
      }
    } catch {
      setFeedback({ type: 'err', text: t.errGeneric });
    }
  };

  const isLight = theme === 'light';
  const bg = isLight ? 'bg-slate-100 text-slate-900' : 'bg-[#0b0d11] text-slate-100';
  const card = isLight ? 'bg-white border-slate-200' : 'bg-[#141820] border-slate-800';
  const inputCls = isLight
    ? 'bg-slate-50 border-slate-300 text-slate-900'
    : 'bg-[#0b0d11] border-slate-700 text-slate-100';

  return (
    <div data-testid="embed-widget" className={`min-h-screen p-4 flex items-center justify-center ${bg}`}>
      <div className={`w-full max-w-md rounded-2xl border p-5 shadow-xl space-y-4 ${card}`}>
        <audio ref={audioRef} className="hidden" />

        {/* Now Playing Header */}
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-12 h-12 rounded-xl bg-cyan-500/20 text-cyan-400 flex items-center justify-center shrink-0">
              <Radio size={24} />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 mb-1">
                <span className="inline-block text-[10px] font-bold px-2 py-0.5 rounded-full bg-red-500/20 text-red-400">
                  {nowPlaying?.state === 'playing' ? t.onAir : t.offAir}
                </span>
                {stationSlug && (
                  <span data-testid="embed-station-slug" className="text-[10px] font-mono opacity-60">
                    /{stationSlug}
                  </span>
                )}
              </div>
              <div data-testid="embed-now-playing" className="text-sm font-bold truncate">
                {nowPlaying?.title || nowPlaying?.track_name || 'Cloud Radio ALOM'}
              </div>
              <div className="text-xs opacity-70 truncate">{nowPlaying?.artist || 'Live Stream'}</div>
            </div>
          </div>

          <button
            type="button"
            data-testid="embed-play-btn"
            onClick={togglePlay}
            className="px-3.5 py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center gap-1.5 shrink-0"
          >
            {playing ? <Square size={14} /> : <Play size={14} />}
            {playing ? t.stopStream : t.listenLive}
          </button>
        </div>

        {playing && (
          <div className="text-[11px] opacity-60 text-right">
            Stream: {streamMode.toUpperCase()}
          </div>
        )}

        {/* Song Request Form */}
        <form onSubmit={handleSubmit} className="pt-3 border-t border-slate-700/40 space-y-2.5">
          <div className="text-xs font-semibold">{t.requestTitle}</div>

          <div className="relative">
            <Search size={14} className="absolute left-2.5 top-2.5 opacity-50" />
            <input
              type="text"
              data-testid="embed-catalog-search"
              placeholder={t.searchPlaceholder}
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              className={`w-full pl-8 pr-2.5 py-1.5 rounded-lg border text-xs ${inputCls}`}
            />
          </div>

          {catalog.length > 0 && (
            <div className={`max-h-28 overflow-y-auto rounded-lg border divide-y divide-slate-700/30 text-xs ${inputCls}`}>
              {catalog.map((tr) => (
                <button
                  key={tr.id}
                  type="button"
                  onClick={() => {
                    setSelectedTrackId(tr.id);
                    setArtist(tr.artist || '');
                    setTitle(tr.title || '');
                    setCatalog([]);
                    setSearchQ('');
                  }}
                  className="w-full text-left px-2.5 py-1.5 hover:bg-cyan-500/10 truncate"
                >
                  {tr.artist} — {tr.title}
                </button>
              ))}
            </div>
          )}

          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              placeholder={t.artistPlaceholder}
              value={artist}
              onChange={(e) => { setArtist(e.target.value); setSelectedTrackId(null); }}
              className={`px-2.5 py-1.5 rounded-lg border text-xs ${inputCls}`}
            />
            <input
              type="text"
              required
              data-testid="embed-request-title"
              placeholder={t.songPlaceholder}
              value={title}
              onChange={(e) => { setTitle(e.target.value); setSelectedTrackId(null); }}
              className={`px-2.5 py-1.5 rounded-lg border text-xs ${inputCls}`}
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              placeholder={t.namePlaceholder}
              value={requesterName}
              onChange={(e) => setRequesterName(e.target.value)}
              className={`px-2.5 py-1.5 rounded-lg border text-xs ${inputCls}`}
            />
            <input
              type="text"
              placeholder={t.msgPlaceholder}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              className={`px-2.5 py-1.5 rounded-lg border text-xs ${inputCls}`}
            />
          </div>

          {feedback && (
            <div
              data-testid="embed-request-feedback"
              className={`text-xs px-2.5 py-1.5 rounded-lg ${
                feedback.type === 'ok' ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
              }`}
            >
              {feedback.text}
            </div>
          )}

          <button
            type="submit"
            data-testid="embed-request-submit"
            className="w-full py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <Send size={13} />
            {t.submit}
          </button>
        </form>
      </div>
    </div>
  );
}

export function EmbedWidget({ stationSlug }: { stationSlug?: string }) {
  return (
    <Suspense fallback={null}>
      <EmbedWidgetInner stationSlugProp={stationSlug} />
    </Suspense>
  );
}
