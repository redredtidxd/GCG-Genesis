const relativeTime = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });

const dateTimeFormat = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
});

export function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return 'Unknown';
  }
  return dateTimeFormat.format(date);
}

export function formatRelativeDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return 'Unknown';
  }

  const diffMs = date.getTime() - Date.now();
  const absSeconds = Math.abs(diffMs) / 1000;

  if (absSeconds < 45) {
    return 'just now';
  }
  if (absSeconds < 3600) {
    return relativeTime.format(Math.round(diffMs / 60_000), 'minute');
  }
  if (absSeconds < 86_400) {
    return relativeTime.format(Math.round(diffMs / 3_600_000), 'hour');
  }
  if (absSeconds < 604_800) {
    return relativeTime.format(Math.round(diffMs / 86_400_000), 'day');
  }
  return dateTimeFormat.format(date);
}

export function pluralize(count: number, singular: string, plural?: string): string {
  return count === 1 ? singular : (plural ?? `${singular}s`);
}

export function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) {
    return '?';
  }
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function projectInitial(name: string): string {
  const match = name.trim().match(/[a-z0-9]/i);
  return match ? match[0].toUpperCase() : '#';
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat('en-US').format(value);
}

export function formatCompactNumber(value: number): string {
  if (!Number.isFinite(value)) {
    return 'Unavailable';
  }
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) {
    return `${(value / 1_000_000_000).toFixed(2)}B`;
  }
  if (abs >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1)}M`;
  }
  if (abs >= 1_000) {
    return `${(value / 1_000).toFixed(1)}K`;
  }
  return String(value);
}

export function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value < 0) {
    return 'Unavailable';
  }
  if (value < 1000) {
    return `${value} B`;
  }
  const units = ['KB', 'MB', 'GB', 'TB'];
  let amount = value;
  let unitIndex = -1;
  do {
    amount /= 1000;
    unitIndex += 1;
  } while (amount >= 1000 && unitIndex < units.length - 1);
  const digits = amount >= 100 ? 0 : amount >= 10 ? 1 : 2;
  return `${amount.toFixed(digits)} ${units[unitIndex]}`;
}
