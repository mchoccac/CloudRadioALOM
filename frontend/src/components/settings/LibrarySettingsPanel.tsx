'use client';

import { useState, useEffect } from 'react';
import { Database, FolderSync, Save, Activity } from 'lucide-react';

interface Props {
  onClose: () => void;
}

export function LibrarySettingsPanel({ onClose }: Props) {
  const [isScanning, setIsScanning] = useState(false);
  const [scanPaths, setScanPaths] = useState('');

  // ─── LUFS state ─────────────────────────────────────────────────────
  const [isLufsScanning, setIsLufsScanning] = useState(false);
  const [targetLufs, setTargetLufs] = useState(-16.0);
  const [lufsStatusMessage, setLufsStatusMessage] = useState<string | null>(null);
  const [lufsProgress, setLufsProgress] = useState<{ total: number; analyzed: number } | null>(null);
  const [maxWorkers, setMaxWorkers] = useState(4);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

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
          setIsScanning(data.is_scanning);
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
          setIsLufsScanning(data.is_scanning);
          if (data.total > 0) {
            setLufsProgress({ total: data.total, analyzed: data.analyzed });
          }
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
    
    fetchStatus();
    fetchLufsStatus();
    fetchNormalization();
    
    // Poll status while scanning
    const interval = setInterval(() => {
      fetchStatus();
      fetchLufsStatus();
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

      let totalAdded = 0;
      let totalUpdated = 0;

      for (const path of pathsToScan) {
        const res = await fetch(`${apiBase}/api/library/scan`, { 
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            path: path,
            recursive: true,
            file_types: ['.mp3', '.flac', '.ogg', '.wav', '.m4a', '.aac', '.opus'],
          }),
        });
        if (!res.ok) throw new Error(`Scan failed for path: ${path}`);
        const data = await res.json();
        totalAdded += (data.added || 0);
        totalUpdated += (data.updated || 0);
      }
      showToast(`Scan complete! ${totalAdded} added, ${totalUpdated} updated.`);
    } catch (err) {
      console.error('Scan error:', err);
      showToast('Failed to start library scan.');
    } finally {
      setIsScanning(false);
      onClose();
    }
  };

  // ─── LUFS Handlers ─────────────────────────────────────────────────

  const handleLufsScan = async () => {
    setIsLufsScanning(true);
    setLufsStatusMessage(null);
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
      showToast('Error starting LUFS analysis.');
    } finally {
      setIsLufsScanning(false);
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
            <h3 className="font-semibold text-white">Database Operations</h3>
            <p className="text-xs text-studio-text-dim">Manage the music library index</p>
          </div>
        </div>

        <div className="space-y-4">
          <div className="flex flex-col gap-4 p-3 bg-[#0B0D11] border border-studio-border rounded-lg">
            <div className="flex flex-col gap-1">
              <h4 className="text-sm font-medium text-white">Full Library Scan</h4>
              <p className="text-xs text-studio-text-dim leading-relaxed">
                Scan your configured directories for new or removed files. This also generates waveforms for all tracks.
              </p>
            </div>
            
            <div className="flex flex-col gap-2">
              <label className="text-xs font-semibold text-studio-text-dim uppercase tracking-wider">
                Directories to scan (comma separated)
              </label>
              <input
                type="text"
                value={scanPaths}
                onChange={(e) => setScanPaths(e.target.value)}
                className="w-full bg-studio-surface-2 border border-studio-border rounded-md px-3 py-2 text-sm text-white focus:outline-none focus:border-studio-accent focus:ring-1 focus:ring-studio-accent/30"
              />
            </div>

            <div className="flex justify-end mt-2 gap-2">
            <button
              onClick={handleSavePaths}
              disabled={isScanning}
              className={`shrink-0 px-4 py-2 rounded-lg font-medium text-sm transition-all shadow-md flex items-center gap-2
                ${isScanning 
                  ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed' 
                  : 'bg-studio-surface-2 text-white border border-studio-border hover:bg-studio-surface'
                }`}
            >
              <Save className="w-4 h-4" />
              Save Paths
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
              {isScanning ? 'Scanning...' : 'Scan Now'}
            </button>
            </div>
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
            <h3 className="font-semibold text-white">EBU R128 Normalization</h3>
            <p className="text-xs text-studio-text-dim">Adjust volume levels for the entire library</p>
          </div>
        </div>

        <div className="space-y-4">
          <div className="flex flex-col gap-4 p-3 bg-[#0B0D11] border border-studio-border rounded-lg">
            <div className="flex flex-col gap-1">
              <h4 className="text-sm font-medium text-white">Scan LUFS (Normalization)</h4>
              <p className="text-xs text-studio-text-dim leading-relaxed">
                Analyzes the integrated volume (LUFS) of each track according to the EBU R128 standard.
                This process DOES NOT modify the audio files, it only calculates the levels so that
                the playback engine normalizes the volume automatically.
              </p>
            </div>

            {/* ─── Parallel Workers Control ─────────────────────────────── */}
            <div className="flex items-center justify-between gap-4">
              <label className="text-xs font-semibold text-studio-text-dim uppercase tracking-wider">
                Parallel Workers
              </label>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setMaxWorkers(Math.max(1, maxWorkers - 1))}
                  disabled={isLufsScanning}
                  className={`w-7 h-7 rounded-md flex items-center justify-center text-sm font-bold transition-all
                    ${isLufsScanning
                      ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed'
                      : 'bg-studio-surface-2 text-white border border-studio-border hover:bg-studio-surface'
                    }`}
                >
                  −
                </button>
                <span className="text-sm font-mono text-white tabular-nums w-8 text-center">{maxWorkers}</span>
                <button
                  onClick={() => setMaxWorkers(Math.min(16, maxWorkers + 1))}
                  disabled={isLufsScanning}
                  className={`w-7 h-7 rounded-md flex items-center justify-center text-sm font-bold transition-all
                    ${isLufsScanning
                      ? 'bg-studio-surface-2 text-studio-text cursor-not-allowed'
                      : 'bg-studio-surface-2 text-white border border-studio-border hover:bg-studio-surface'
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
              {isLufsScanning ? 'Scanning...' : 'Scan LUFS (Normalization)'}
            </button>

            {lufsStatusMessage && (
              <div className="text-xs text-studio-accent bg-studio-accent/10 border border-studio-accent/20 rounded-md px-3 py-2">
                {lufsStatusMessage}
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
                  Target LUFS
                </label>
                <span className="text-sm font-mono text-white tabular-nums">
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
                Set the target volume level. The engine will automatically adjust each track to play
                at this level. The EBU R128 standard recommends -16.0 dB for radio.
              </p>
              <div className="flex justify-end mt-2">
                <button
                  onClick={handleTargetLufsSave}
                  className="shrink-0 px-4 py-2 rounded-lg font-medium text-sm transition-all shadow-md flex items-center gap-2
                    bg-studio-surface-2 text-white border border-studio-border hover:bg-studio-surface"
                >
                  <Save className="w-4 h-4" />
                  Save LUFS Settings
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
      
      {/* ─── Toast Notification ────────────────────────────────────────── */}
      {toastMessage && (
        <div className="fixed bottom-4 right-4 z-50 bg-studio-surface border border-studio-border text-white px-4 py-3 rounded-lg shadow-xl flex items-center gap-2 animate-in slide-in-from-bottom-5 fade-in duration-300">
          <div className="w-2 h-2 rounded-full bg-studio-accent animate-pulse" />
          <span className="text-sm font-medium">{toastMessage}</span>
        </div>
      )}
    </div>
  );
}
