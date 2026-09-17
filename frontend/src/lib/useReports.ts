/**
 * Cloud Radio ALOM - Reports API Hook
 *
 * Provides functions to generate playback history reports and fetch stats.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

/** Report generation parameters */
export interface ReportParams {
  start_date: string;   // YYYY-MM-DD
  end_date: string;     // YYYY-MM-DD
  file_type?: string;   // Music, Commercial, Jingle, etc.
  search_query?: string;
  format: 'csv' | 'html' | 'txt';
}

/** Report statistics response */
export interface ReportStats {
  start_date: string;
  end_date: string;
  total_tracks: number;
  total_play_time_seconds: number;
  total_play_time_formatted: string;
  breakdown: ReportBreakdownItem[];
}

export interface ReportBreakdownItem {
  file_type: string;
  count: number;
  total_seconds: number;
}

/**
 * Generate a report and trigger a file download.
 * Uses fetch + Blob to avoid browser popup blockers.
 */
export async function downloadReport(params: ReportParams): Promise<void> {
  const query = new URLSearchParams();
  query.set('start_date', params.start_date);
  query.set('end_date', params.end_date);
  query.set('format', params.format);

  if (params.file_type) {
    query.set('file_type', params.file_type);
  }
  if (params.search_query) {
    query.set('search_query', params.search_query);
  }

  const url = `${API_BASE}/api/reports/generate?${query.toString()}`;

  try {
    const response = await fetch(url, { credentials: 'include' });

    if (!response.ok) {
      const errorText = await response.text().catch(() => 'Unknown error');
      throw new Error(`Error ${response.status}: ${errorText}`);
    }

    // Determine filename from Content-Disposition header or generate one
    const disposition = response.headers.get('Content-Disposition');
    let filename = `radio_report_${params.start_date}_to_${params.end_date}.${params.format}`;
    if (disposition) {
      const match = disposition.match(/filename="?(.+?)"?$/);
      if (match) {
        filename = match[1];
      }
    }

    // Get content type
    const contentType = response.headers.get('Content-Type') || 'application/octet-stream';

    // Read as blob and trigger download
    const blob = await response.blob();
    const blobUrl = URL.createObjectURL(blob);

    const anchor = document.createElement('a');
    anchor.href = blobUrl;
    anchor.download = filename;
    anchor.style.display = 'none';
    document.body.appendChild(anchor);
    anchor.click();

    // Cleanup
    setTimeout(() => {
      document.body.removeChild(anchor);
      URL.revokeObjectURL(blobUrl);
    }, 100);
  } catch (err) {
    console.error('Report download failed:', err);
    throw err;
  }
}

/**
 * Fetch report statistics for a date range.
 */
export async function fetchReportStats(
  start_date: string,
  end_date: string
): Promise<ReportStats> {
  const query = new URLSearchParams();
  query.set('start_date', start_date);
  query.set('end_date', end_date);

  const response = await fetch(
    `${API_BASE}/api/reports/stats?${query.toString()}`,
    { credentials: 'include' }
  );

  if (!response.ok) {
    throw new Error(`Failed to fetch report stats: ${response.statusText}`);
  }

  return response.json();
}

/**
 * Get today's date as YYYY-MM-DD string.
 */
export function todayISO(): string {
  const d = new Date();
  return d.toISOString().split('T')[0];
}

/**
 * Get a date N days ago as YYYY-MM-DD string.
 */
export function daysAgoISO(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().split('T')[0];
}
