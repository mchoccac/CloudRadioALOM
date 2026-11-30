import React, { useState, useRef } from 'react';
import { Mic, Square, Play, Save, Trash2, X } from 'lucide-react';
import { useToast } from '../lib/ToastContext';
import { useI18n } from '../lib/I18nContext';

interface VoiceTrackerPanelProps {
  onClose?: () => void;
  onVoiceTrackSaved?: (vtId: string) => void;
}

export function VoiceTrackerPanel({ onClose, onVoiceTrackSaved }: VoiceTrackerPanelProps) {
  const { toast } = useToast();
  const { dict } = useI18n();
  const [isRecording, setIsRecording] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [audioBlob, setAudioBlob] = useState<Blob | null>(null);
  const [introOverlap, setIntroOverlap] = useState(2.0);
  const [outroOverlap, setOutroOverlap] = useState(1.0);
  const [isSaving, setIsSaving] = useState(false);
  
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);

  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mediaRecorder = new MediaRecorder(stream);
      mediaRecorderRef.current = mediaRecorder;
      chunksRef.current = [];

      mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) {
          chunksRef.current.push(e.data);
        }
      };

      mediaRecorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: 'audio/webm' });
        setAudioBlob(blob);
        const url = URL.createObjectURL(blob);
        setAudioUrl(url);
      };

      mediaRecorder.start();
      setIsRecording(true);
    } catch (err) {
      console.error("Error accessing microphone:", err);
      toast({ type: 'error', message: 'No se pudo acceder al micrófono.' });
    }
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current && isRecording) {
      mediaRecorderRef.current.stop();
      setIsRecording(false);
      // Stop all tracks to release mic
      mediaRecorderRef.current.stream.getTracks().forEach(t => t.stop());
    }
  };

  const saveVoiceTrack = async () => {
    if (!audioBlob) return;
    setIsSaving(true);
    try {
      const formData = new FormData();
      formData.append('file', audioBlob, 'voice_track.webm');
      formData.append('intro_overlap', introOverlap.toString());
      formData.append('outro_overlap', outroOverlap.toString());

      const res = await fetch('http://localhost:8000/api/voicetrack/upload', {
        method: 'POST',
        body: formData,
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('alom_access_token')}`
        }
      });
      if (!res.ok) throw new Error('Failed to upload');
      
      const vt = await res.json();
      if (onVoiceTrackSaved) {
        onVoiceTrackSaved(vt.id);
      }
      
      // Notify VoiceTrackManager to refresh
      window.dispatchEvent(new CustomEvent('voice-track-saved'));
      
      // Cleanup
      discardRecording();
      if (onClose) onClose();
      
    } catch (error) {
      console.error("Failed to save voice track:", error);
      toast({ type: 'error', message: 'Error al guardar el Voice Track' });
    } finally {
      setIsSaving(false);
    }
  };

  const discardRecording = () => {
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    setAudioUrl(null);
    setAudioBlob(null);
    chunksRef.current = [];
  };

  return (
    <div className="w-full bg-studio-surface border border-studio-border text-studio-text rounded-xl overflow-hidden shadow-2xl">
      <div className="flex flex-row items-center justify-between p-4 border-b border-studio-border">
        <h3 className="text-lg font-bold flex items-center gap-2">
          <Mic className="w-5 h-5 text-indigo-400" />
          {dict.voiceTracker.title}
        </h3>
        {onClose && (
          <button onClick={onClose} className="text-studio-text-dim hover:text-studio-text">
            <X className="w-5 h-5" />
          </button>
        )}
      </div>
      <div className="p-6 space-y-6">
        
        {/* Controls */}
        <div className="flex justify-center gap-4">
          {!isRecording && !audioBlob && (
            <button
              onClick={startRecording}
              className="flex items-center gap-2 px-6 py-3 bg-red-600 hover:bg-red-700 text-white rounded-full font-bold transition-all"
            >
              <Mic className="w-5 h-5" />
              {dict.voiceTracker.recordBtn}
            </button>
          )}

          {isRecording && (
            <button
              onClick={stopRecording}
              className="flex items-center gap-2 px-6 py-3 bg-studio-surface-2 hover:bg-studio-border text-studio-text rounded-full font-bold animate-pulse"
            >
              <Square className="w-5 h-5 text-red-500" />
              {dict.voiceTracker.stopBtn}
            </button>
          )}

          {audioBlob && !isRecording && (
            <div className="flex gap-2">
              <button
                onClick={discardRecording}
                className="flex items-center gap-2 px-4 py-2 bg-studio-surface-2 hover:bg-studio-border rounded-lg text-studio-text"
              >
                <Trash2 className="w-4 h-4" /> {dict.voiceTracker.discardBtn}
              </button>
            </div>
          )}
        </div>

        {/* Audio Preview */}
        {audioUrl && (
          <div className="bg-studio-bg p-4 rounded-xl border border-studio-border">
            <audio src={audioUrl} controls className="w-full" />
            
            <div className="mt-4 grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <label className="text-sm text-studio-text-dim">{dict.voiceTracker.introOverlapLabel}</label>
                <input 
                  type="number" 
                  step="0.1" 
                  min="0"
                  value={introOverlap}
                  onChange={(e) => setIntroOverlap(parseFloat(e.target.value))}
                  className="w-full bg-studio-surface border border-studio-border rounded p-2 text-studio-text"
                />
                <p className="text-xs text-studio-text-dim">{dict.voiceTracker.introOverlapHint}</p>
              </div>
              <div className="space-y-2">
                <label className="text-sm text-studio-text-dim">{dict.voiceTracker.outroOverlapLabel}</label>
                <input 
                  type="number" 
                  step="0.1" 
                  min="0"
                  value={outroOverlap}
                  onChange={(e) => setOutroOverlap(parseFloat(e.target.value))}
                  className="w-full bg-studio-surface border border-studio-border rounded p-2 text-studio-text"
                />
                <p className="text-xs text-studio-text-dim">{dict.voiceTracker.outroOverlapHint}</p>
              </div>
            </div>

            <button
              onClick={saveVoiceTrack}
              disabled={isSaving}
              className="mt-6 w-full flex justify-center items-center gap-2 px-4 py-3 bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50 rounded-lg font-bold"
            >
              <Save className="w-5 h-5" />
              {isSaving ? "Saving and Processing..." : "Save Voice Track"}
            </button>
          </div>
        )}

      </div>
    </div>
  );
}
