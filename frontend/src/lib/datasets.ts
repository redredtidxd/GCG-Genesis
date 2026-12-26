import type { DatasetFormat, RecordSplit } from '@/lib/types';

export type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

export const FORMAT_LABELS: Record<DatasetFormat, string> = {
  txt: 'TXT',
  jsonl: 'JSONL',
  csv: 'CSV',
  json: 'JSON',
};

export const FORMAT_EXTENSIONS: Record<DatasetFormat, string> = {
  txt: '.txt',
  jsonl: '.jsonl · .ndjson',
  csv: '.csv',
  json: '.json',
};

export const SPLIT_LABELS: Record<RecordSplit, string> = {
  train: 'Train',
  validation: 'Validation',
  test: 'Test',
};

export const SPLIT_TONES: Record<RecordSplit, BadgeTone> = {
  train: 'success',
  validation: 'accent',
  test: 'warning',
};

export function suggestNextDatasetVersion(versions: Array<{ version: string }>): string {
  if (versions.length === 0) {
    return 'v0.1';
  }
  const latest = versions[0].version.trim();
  const match = latest.match(/^v?(\d+)\.(\d+)$/);
  if (match) {
    return `v${match[1]}.${Number(match[2]) + 1}`;
  }
  const patch = latest.match(/^v?(\d+)\.(\d+)\.(\d+)$/);
  if (patch) {
    return `v${patch[1]}.${patch[2]}.${Number(patch[3]) + 1}`;
  }
  return '';
}

export function isTextFormat(filename: string): boolean {
  return filename.toLowerCase().endsWith('.txt');
}
