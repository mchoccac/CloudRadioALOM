'use client';

import { useState, useEffect } from 'react';
import { Database, FolderSync, Save, Activity } from 'lucide-react';
import { useI18n } from '../../lib/I18nContext';

interface Props {
  onClose: () => void;
}

export function LibrarySettingsPanel({ onClose: _onClose }: Props) {
  const { dict } = useI18n();
  const [isScanning, setIsScanning] = useState(false);
  const [scanPaths, setScanPaths] = useState('');
  const [scanProgress, setScanProgress] = useState<{ total: number; scanned: number } | null>(null);
  const [scanLastRun, setScanLastRun] = useState<{ startedAt?: string | null; completedAt?: string | null }>({});

  // ─── LUFS state ─────────────────────────────────────────────────────
  const [isLufsScanning, setIsLufsScanning] = useState(false);
  const [targetLufs, setTargetLufs] = useState(-16.0);
  const [lufsStatusMessage, setLufsStatusMessage] = useState<string | null>(null);
  const [lufsErrorMessage, setLufsErrorMessage] = useState<string | null>(null);
  const [lufsProgress, setLufsProgress] = useState<{ total: number; analyzed: number } | null>(null);
  const [lufsLastRun, setLufsLastRun] = useState<{ startedAt?: string | null; completedAt?: string | null }>({});
  const [maxWorkers, setMaxWorkers] = useState(4);
  const [isBpmScanning, setIsBpmScanning] = useState(false);
  const [bpmProgress, setBpmProgress] = useState<{ total: number; analyzed: number } | null>(null);
  const [bpmLastRun, setBpmLastRun] = useState<{ startedAt?: string | null; completedAt?: string | null }>({});
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const formatLastRun = (run: { startedAt?: string | null; completedAt?: string | null }) => {
    const iso = run.completedAt || run.startedAt;
    if (!iso) return dict.settingsLibrary.neverRun;
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? dict.settingsLibrary.neverRun : d.toLocaleString();
  };

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3000);
  };

  useEffect(() => {
    let initialLoadScan = true;
    let initialLoadLufs = true;
    
    const fetchStatus = async () => {
      try {
        const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
        const res = await fetch(`${apiBase}/api/library/scan/status`);
        if (res.ok) {
          const data = await res.json();
          setIsScanning(Boolean(data.is_scanning));
          if (data.total > 0) {
            setScanProgress({ total: data.total, scanned: data.scanned || 0 });
          } else if (!data.is_scanning) {
            setScanProgress(null);
          }
          setScanLastRun({
            startedAt: data.last_started_at ?? null,
            completedAt: data.last_completed_at ?? null,
          });
          if (initialLoadScan) {
            // Check strictly against undefined/null so empty string is preserved
            if (data.scan_paths !== undefined && data.scan_paths !== null) {
              setScanPaths(data.scan_paths);
            }
            initialLoadScan = false;
          }
        }
      } catch (err) {
        console.error('Failed to fetch scan status:', err);
      }
    };

    // ─── Fetch LUFS scan status (real state from backend) ──────────
    const fetchLufsStatus = async () => {
      try {
        const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
        const res = await fetch(`${apiBase}/api/library/scan-lufs/status`);
        if (res.ok) {
          const data = await res.json();
          const scanning = Boolean(data.is_scanning);
          setIsLufsScanning(scanning);
          if (!scanning) {
            setLufsStatusMessage(null);
          }
          setLufsErrorMessage(data.last_error || null);
          if (data.total > 0) {
            setLufsProgress({ total: data.total, analyzed: data.analyzed });
          }
          setLufsLastRun({
            startedAt: data.last_started_at ?? null,
            completedAt: data.last_completed_at ?? null,
          });
          // Sincronizar max_workers persistido desde la DB (solo en primera carga)
          if (initialLoadLufs && data.max_workers > 0) {
            setMaxWorkers(data.max_workers);
            initialLoadLufs = false;
          }
        }
      } catch (err) {
        console.error('Failed to fetch LUFS scan status:', err);
      }
    };

    // ─── Fetch LUFS normalization target ─────────────────────────────
    const fetchNormalization = async () => {
      try {
        const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
        const res = await fetch(`${apiBase}/api/settings/normalization`);
        if (res.ok) {
          const data = await res.json();
          setTargetLufs(data.target_lufs);
        }
      } catch (err) {
        console.error('Failed to fetch normalization settings:', err);
      }
    };
    
    const fetchBpmStatus = async () => {
      try {
        const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
        const res = await fetch(`${apiBase}/api/library/scan-bpm/status`);
        if (res.ok) {
          const data = await res.json();
          setIsBpmScanning(Boolean(data.is_scanning));
          if (data.total > 0) {
            setBpmProgress({ total: data.total, analyzed: data.analyzed });
          }
          setBpmLastRun({
            startedAt: data.last_started_at ?? null,
            completedAt: data.last_completed_at ?? null,
          });
        }
      } catch {}
    };

    fetchStatus();
    fetchLufsStatus();
    fetchBpmStatus();
    fetchNormalization();

    // Poll status while scanning
    const interval = setInterval(() => {
      fetchStatus();
      fetchLufsStatus();
      fetchBpmStatus();
    }, 3000);
    return () => clearInterval(interval);
  }, []);

  const handleSavePaths = async () => {
    const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
    try {
      const res = await fetch(`${apiBase}/api/library/scan/paths`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paths: scanPaths }),
      });
      if (!res.ok) throw new Error('Failed to save paths');
      showToast('Directories saved successfully!');
    } catch (err) {
      console.error(err);
      showToast('Failed to save directories.');
    }
  };

  const handleScan = async () => {
    setIsScanning(true);
    const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
    try {
      const pathsToScan = scanPaths.split(',').map(p => p.trim()).filter(Boolean);
      if (pathsToScan.length === 0) {
        console.log('Please specify at least one path to scan.');
        setIsScanning(false);
        return;
      }

      // First, save the paths to the database
      await fetch(`${apiBase}/api/library/scan/paths`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paths: scanPaths }),
      });

      const res = await fetch(`${apiBase}/api/library/scan`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          path: pathsToScan.join(', '),
          recursive: true,
          background: true,
          file_types: [
            '.mp3', '.flac', '.ogg', '.wav', '.m4a', '.aac', '.opus', '.wma',
            '.mp4', '.avi', '.webm', '.flv', '.mkv', '.mpg', '.mpeg',
            '.dat', '.wmv', '.divx', '.vob', '.m4v', '.mov',
          ],
        }),
      });
      if (!res.ok) throw new Error('Failed to start library scan');
      showToast(dict.settingsLibrary.scanning);
    } catch (err) {
      console.error('Scan error:', err);
      setIsScanning(false);
      showToast(dict.settingsLibrary.scanFailedToast);
    }
  };

  // ─── LUFS Handlers ─────────────────────────────────────────────────

  const handleLufsScan = async () => {
    setIsLufsScanning(true);
    setLufsStatusMessage(null);
    setLufsErrorMessage(null);
    const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
    try {
      const res = await fetch(`${apiBase}/api/library/scan-lufs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ max_workers: maxWorkers }),
      });
      if (!res.ok) throw new Error('Failed to start LUFS scan');
      setLufsStatusMessage(`LUFS analysis started with ${maxWorkers} parallel workers. This may take a few minutes.`);
      showToast(`Saved parallel workers: ${maxWorkers}`);
    } catch (err) {
      console.error('LUFS scan error:', err);
      setIsLufsScanning(false);
      showToast('Error starting LUFS analysis.');
    }
  };

  const handleTargetLufsChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setTargetLufs(parseFloat(e.target.value));
  };

  const handleTargetLufsSave = async () => {
    const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
    try {
      // Save target_lufs
      const res = await fetch(`${apiBase}/api/settings/normalization`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_lufs: targetLufs }),
      });
      if (!res.ok) throw new Error('Failed to save normalization target');

      // Save lufs_max_workers using the generic settings endpoint
      const res2 = await fetch(`${apiBase}/api/settings/lufs_max_workers`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ value: maxWorkers.toString() }),
      });
      if (!res2.ok) throw new Error('Failed to save max workers');

      showToast(`Saved LUFS settings (${targetLufs.toFixed(1)} dB, ${maxWorkers} workers)`);
    } catch (err) {
      console.error('Failed to save LUFS settings:', err);
      showToast('Error saving LUFS settings.');
    }
  };

  return (
    <div className="space-y-6">
      {/* ─── Database Operations ─────────────────────────────────────── */}
      <div className="bg-studio-surface border border-studio-border rounded-lg p-5">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-studio-surface-2 rounded-md border border-studio-border">
            <Database className="w-5 h-5 text-studio-info" />
          </div>
          <div>
            <h3 className="font-semibold text-studio-text">{dict.settingsLibrary.dbOpsTitle}</h3>
            <p className="text-xs text-studio-text-dim">{dict.settingsLibrary.dbOpsDesc}</p>
          </div>
        </div>

        <div className="space-y-4">
          <div className="flex flex-col gap-4 p-3 bg-studio-bg border border-studio-border rounded-lg">
            <div className="flex flex-col gap-1">
              <h4 className="text-sm font-medium text-studio-text">{dict.settingsLibrary.fullScanTitle}</h4>
              <p className="text-xs text-studio-text-dim leading-relaxed">
                {dict.settingsLibrary.fullScanDesc}
              </p>
              <p className="text-[11px] text-studio-text-dim">
                {dict.settingsLibrary.lastRun} <span className="text-studio-text">{formatLastRun(scanLastRun)}</span>
              </p>
            </div>
            
            <div className="flex flex-col gap-2">
              <label className="text-xs font-semibold text-studio-text-dim uppercase tracking-wider">
                {dict.settingsLibrary.dirsLabel}
              </label>
              <input
                type="text"
                value={scanPaths}
                onChange={(e) => setScanPaths(e.target.value)}
                className="w-full bg-studio-surface-2 border border-studio-border rounded-md px-3 py-2 text-sm text-studio-text focus:outline-none focus:border-studio-accent focus:ring-1 focus:ring-studio-accent/30"
              />
            </div>

            <div className="flex justify-end mt-2 gap-2">
            <button
              onClick={handleSavePaths}
              disabled={isScanning}
              className={`shrink-0 px-4 py-2 rounded-lg font-medium text-sm transition-all shadow-md flex items-center gap-2
                ${isScanning 
                  ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed' 
                  : 'bg-studio-surface-2 text-studio-text border border-studio-border hover:bg-studio-surface'
                }`}
            >
              <Save className="w-4 h-4" />
              {dict.settingsLibrary.savePaths}
            </button>
            <button
              onClick={handleScan}
              disabled={isScanning}
              className={`shrink-0 px-4 py-2 rounded-lg font-medium text-sm transition-all shadow-md flex items-center gap-2
                ${isScanning 
                  ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed' 
                  : 'bg-gradient-to-br from-studio-accent to-studio-info text-white hover:brightness-110'
                }`}
            >
              <FolderSync className={`w-4 h-4 ${isScanning ? 'animate-spin' : ''}`} />
              {isScanning ? dict.settingsLibrary.scanning : dict.settingsLibrary.scanNow}
            </button>
            </div>

            {isScanning && scanProgress && scanProgress.total > 0 && (
              <div className="flex flex-col gap-1.5">
                <div className="flex justify-between text-xs text-studio-text-dim">
                  <span>{scanProgress.scanned.toLocaleString()} / {scanProgress.total.toLocaleString()} tracks</span>
                  <span>{Math.round((scanProgress.scanned / scanProgress.total) * 100)}%</span>
                </div>
                <div className="w-full h-2 bg-studio-surface-2 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-studio-accent to-studio-info rounded-full transition-all duration-500 ease-out"
                    style={{ width: `${(scanProgress.scanned / scanProgress.total) * 100}%` }}
                  />
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ─── LUFS Normalization (EBU R128) ───────────────────────────── */}
      <div className="bg-studio-surface border border-studio-border rounded-lg p-5">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-studio-surface-2 rounded-md border border-studio-border">
            <Activity className="w-5 h-5 text-studio-accent" />
          </div>
          <div>
            <h3 className="font-semibold text-studio-text">{dict.settingsLibrary.lufsTitle}</h3>
            <p className="text-xs text-studio-text-dim">{dict.settingsLibrary.lufsDesc}</p>
          </div>
        </div>

        <div className="space-y-4">
          <div className="flex flex-col gap-4 p-3 bg-studio-bg border border-studio-border rounded-lg">
            <div className="flex flex-col gap-1">
              <h4 className="text-sm font-medium text-studio-text">{dict.settingsLibrary.scanLufsTitle}</h4>
              <p className="text-xs text-studio-text-dim leading-relaxed">
                {dict.settingsLibrary.scanLufsDesc}
              </p>
              <p className="text-[11px] text-studio-text-dim">
                {dict.settingsLibrary.lastRun} <span className="text-studio-text">{formatLastRun(lufsLastRun)}</span>
              </p>
            </div>

            {/* ─── Parallel Workers Control ─────────────────────────────── */}
            <div className="flex items-center justify-between gap-4">
              <label className="text-xs font-semibold text-studio-text-dim uppercase tracking-wider">
                {dict.settingsLibrary.parallelWorkers}
              </label>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setMaxWorkers(Math.max(1, maxWorkers - 1))}
                  disabled={isLufsScanning}
                  className={`w-7 h-7 rounded-md flex items-center justify-center text-sm font-bold transition-all
                    ${isLufsScanning
                      ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed'
                      : 'bg-studio-surface-2 text-studio-text border border-studio-border hover:bg-studio-surface'
                    }`}
                >
                  −
                </button>
                <span className="text-sm font-mono text-studio-text tabular-nums w-8 text-center">{maxWorkers}</span>
                <button
                  onClick={() => setMaxWorkers(Math.min(16, maxWorkers + 1))}
                  disabled={isLufsScanning}
                  className={`w-7 h-7 rounded-md flex items-center justify-center text-sm font-bold transition-all
                    ${isLufsScanning
                      ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed'
                      : 'bg-studio-surface-2 text-studio-text border border-studio-border hover:bg-studio-surface'
                    }`}
                >
                  +
                </button>
              </div>
            </div>

            <button
              onClick={handleLufsScan}
              disabled={isLufsScanning}
              className={`w-full px-4 py-3 rounded-lg font-medium text-sm transition-all shadow-md flex items-center justify-center gap-2
                ${isLufsScanning 
                  ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed' 
                  : 'bg-gradient-to-br from-studio-accent to-studio-info text-white hover:brightness-110'
                }`}
            >
              <Activity className={`w-4 h-4 ${isLufsScanning ? 'animate-pulse' : ''}`} />
              {isLufsScanning ? dict.settingsLibrary.scanning : dict.settingsLibrary.scanLufsTitle}
            </button>

            {lufsStatusMessage && (
              <div className="text-xs text-studio-accent bg-studio-accent/10 border border-studio-accent/20 rounded-md px-3 py-2">
                {lufsStatusMessage}
              </div>
            )}

            {lufsErrorMessage && (
              <div className="text-xs text-red-500 bg-red-500/10 border border-red-500/30 rounded-md px-3 py-2">
                {lufsErrorMessage}
              </div>
            )}

            {/* ─── LUFS Progress Bar ──────────────────────────────────── */}
            {isLufsScanning && lufsProgress && lufsProgress.total > 0 && (
              <div className="flex flex-col gap-1.5">
                <div className="flex justify-between text-xs text-studio-text-dim">
                  <span>{lufsProgress.analyzed.toLocaleString()} / {lufsProgress.total.toLocaleString()} tracks</span>
                  <span>{Math.round((lufsProgress.analyzed / lufsProgress.total) * 100)}%</span>
                </div>
                <div className="w-full h-2 bg-studio-surface-2 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-studio-accent to-studio-info rounded-full transition-all duration-500 ease-out"
                    style={{ width: `${(lufsProgress.analyzed / lufsProgress.total) * 100}%` }}
                  />
                </div>
              </div>
            )}

            <div className="flex flex-col gap-2 pt-2 border-t border-studio-border">
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold text-studio-text-dim uppercase tracking-wider">
                  {dict.settingsLibrary.targetLufs}
                </label>
                <span className="text-sm font-mono text-studio-text tabular-nums">
                  {targetLufs.toFixed(1)} dB
                </span>
              </div>
              <input
                type="range"
                min="-24.0"
                max="-10.0"
                step="0.5"
                value={targetLufs}
                onChange={handleTargetLufsChange}
                className="w-full h-2 bg-studio-surface-2 rounded-lg appearance-none cursor-pointer accent-studio-accent
                  [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:h-4 
                  [&::-webkit-slider-thumb]:bg-studio-accent [&::-webkit-slider-thumb]:rounded-full 
                  [&::-webkit-slider-thumb]:shadow-[0_0_8px_rgba(6,182,212,0.5)]
                  [&::-moz-range-thumb]:w-4 [&::-moz-range-thumb]:h-4 
                  [&::-moz-range-thumb]:bg-studio-accent [&::-moz-range-thumb]:rounded-full 
                  [&::-moz-range-thumb]:border-0"
              />
              <div className="flex justify-between text-xs text-studio-text-dim">
                <span>-24.0 dB</span>
                <span>-10.0 dB</span>
              </div>
              <p className="text-xs text-studio-text-dim leading-relaxed mt-1">
                {dict.settingsLibrary.targetLufsDesc}
              </p>
              <div className="flex justify-end mt-2">
                <button
                  onClick={handleTargetLufsSave}
                  className="shrink-0 px-4 py-2 rounded-lg font-medium text-sm transition-all shadow-md flex items-center gap-2
                    bg-studio-surface-2 text-studio-text border border-studio-border hover:bg-studio-surface"
                >
                  <Save className="w-4 h-4" />
                  {dict.settingsLibrary.saveLufs}
                </button>
              </div>
            </div>
            <div className="flex flex-col gap-2 pt-2 border-t border-studio-border">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <h4 className="font-medium text-studio-text text-sm">{dict.settingsLibrary.scanBpmTitle}</h4>
                  <p className="text-xs text-studio-text-dim mt-0.5">{dict.settingsLibrary.scanBpmDesc}</p>
                  <p className="text-[11px] text-studio-text-dim mt-1">
                    {dict.settingsLibrary.lastRun} <span className="text-studio-text">{formatLastRun(bpmLastRun)}</span>
                  </p>
                </div>
                <button
                  type="button"
                  data-testid="scan-bpm-btn"
                  disabled={isBpmScanning}
                  onClick={async () => {
                    const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
                    const res = await fetch(`${apiBase}/api/library/scan-bpm`, { method: 'POST' });
                    if (res.ok) setIsBpmScanning(true);
                  }}
                  className="shrink-0 px-4 py-2 rounded-lg font-medium text-xs bg-studio-accent text-white hover:bg-studio-accent/90 disabled:opacity-50"
                >
                  {isBpmScanning ? dict.settingsLibrary.scanningBpm : dict.settingsLibrary.scanBpmBtn}
                </button>
              </div>
              {bpmProgress && bpmProgress.total > 0 && (
                <div className="flex flex-col gap-1">
                  <div className="flex justify-between text-xs text-studio-text-dim">
                    <span>{bpmProgress.analyzed} / {bpmProgress.total}</span>
                    <span>{Math.round((bpmProgress.analyzed / bpmProgress.total) * 100)}%</span>
                  </div>
                  <div className="w-full h-1.5 bg-studio-surface-2 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-studio-accent rounded-full transition-all"
                      style={{ width: `${(bpmProgress.analyzed / bpmProgress.total) * 100}%` }}
                    />
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
      
      {/* ─── Toast Notification ────────────────────────────────────────── */}
      {toastMessage && (
        <div className="fixed bottom-4 right-4 z-50 bg-studio-surface border border-studio-border text-studio-text px-4 py-3 rounded-lg shadow-xl flex items-center gap-2 animate-in slide-in-from-bottom-5 fade-in duration-300">
          <div className="w-2 h-2 rounded-full bg-studio-accent animate-pulse" />
          <span className="text-sm font-medium">{toastMessage}</span>
        </div>
      )}
    </div>
  );
}
