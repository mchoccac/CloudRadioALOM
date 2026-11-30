/**
 * Cloud Radio ALOM - Stream Archive API Hook
 *
 * Provides functions to list and download archived stream recordings.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

/** An archived stream recording file */
export interface ArchiveFile {
  filename: string;
  date: string;       // YYYY-MM-DD
  time: string;       // HH:MM:SS
  size_bytes: number;
  size_mb: string;    // Formatted MB string
  url: string;        // Download URL
}

/** Response from /api/archive/files */
export interface ArchiveFilesResponse {
  files: ArchiveFile[];
  total: number;
  total_size_mb: string;
  retention_days: number;
  archive_enabled: boolean;
  archive_format: string;
  archive_bitrate: number;
}

/**
 * Fetch the list of archived stream recordings.
 */
export async function fetchArchiveFiles(): Promise<ArchiveFilesResponse> {
  const response = await fetch(`${API_BASE}/api/archive/files`, {
    credentials: 'include',
  });

  if (!response.ok) {
    const errBody = await response.json().catch(() => ({}));
    throw new Error(errBody.detail || `Failed to fetch archive files (${response.status} ${response.statusText})`);
  }

  return response.json();
}

/**
 * Get the download URL for an archive file.
 */
export function getArchiveDownloadUrl(filename: string): string {
  return `${API_BASE}/api/archive/download/${encodeURIComponent(filename)}`;
}

/**
 * Update the archive retention days.
 */
export async function updateRetentionDays(days: number): Promise<{ retention_days: number }> {
  const response = await fetch(`${API_BASE}/api/settings/archive-retention`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ retention_days: days }),
  });

  if (!response.ok) {
    throw new Error(`Failed to update retention days: ${response.statusText}`);
  }

  return response.json();
}

/**
 * Toggle the stream archiver on/off.
 */
export async function toggleArchive(enabled: boolean): Promise<{ enabled: boolean; message: string }> {
  const response = await fetch(`${API_BASE}/api/archive/toggle`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ enabled }),
  });

  if (!response.ok) {
    throw new Error(`Failed to toggle archive: ${response.statusText}`);
  }

  return response.json();
}

/**
 * Get the current archive encoding format.
 */
export async function getArchiveFormat(): Promise<{ format: string }> {
  const response = await fetch(`${API_BASE}/api/settings/archive-format`, {
    credentials: 'include',
  });
  if (!response.ok) {
    throw new Error(`Failed to get archive format: ${response.statusText}`);
  }
  return response.json();
}

/**
 * Update the archive encoding format and restart immediately.
 */
export async function updateArchiveFormat(format: string): Promise<{ format: string }> {
  const response = await fetch(`${API_BASE}/api/settings/archive-format`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ format }),
  });
  if (!response.ok) {
    throw new Error(`Failed to update archive format: ${response.statusText}`);
  }
  return response.json();
}

/**
 * Get the current archive encoding bitrate.
 */
export async function getArchiveBitrate(): Promise<{ bitrate: number }> {
  const response = await fetch(`${API_BASE}/api/settings/archive-bitrate`, {
    credentials: 'include',
  });
  if (!response.ok) {
    throw new Error(`Failed to get archive bitrate: ${response.statusText}`);
  }
  return response.json();
}

/**
 * Update the archive encoding bitrate and restart immediately.
 */
export async function updateArchiveBitrate(bitrate: number): Promise<{ bitrate: number }> {
  const response = await fetch(`${API_BASE}/api/settings/archive-bitrate`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ bitrate }),
  });
  if (!response.ok) {
    throw new Error(`Failed to update archive bitrate: ${response.statusText}`);
  }
  return response.json();
}
