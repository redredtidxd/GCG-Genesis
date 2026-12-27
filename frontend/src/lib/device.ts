export interface BrowserDeviceInfo {
  platform: string | null;
  logicalCores: number | null;
  memoryGb: number | null;
}

interface NavigatorWithHardwareHints extends Navigator {
  deviceMemory?: number;
  userAgentData?: {
    platform?: string;
  };
}

/**
 * Read only the device hints that a web browser actually exposes.
 *
 * Browsers do not reliably expose GPU, VRAM, disk, PyTorch, or CUDA details.
 * Those values must come from an official agent paired to the user's account.
 */
export function detectBrowserDevice(): BrowserDeviceInfo {
  if (typeof navigator === 'undefined') {
    return { platform: null, logicalCores: null, memoryGb: null };
  }
  const nav = navigator as NavigatorWithHardwareHints;
  const platform =
    nav.userAgentData?.platform?.trim() || nav.platform?.trim() || null;
  const logicalCores =
    typeof nav.hardwareConcurrency === 'number' && nav.hardwareConcurrency > 0
      ? Math.round(nav.hardwareConcurrency)
      : null;
  const memoryGb =
    typeof nav.deviceMemory === 'number' && nav.deviceMemory > 0
      ? nav.deviceMemory
      : null;
  return { platform, logicalCores, memoryGb };
}

export type VisitorOs = 'windows' | 'linux' | 'macos' | 'other';

/**
 * Best-effort visitor OS detection for choosing the right download package.
 * Never invents installer availability: unsupported platforms are reported as
 * such and the user can still browse the published packages.
 */
export function detectVisitorOs(): VisitorOs {
  if (typeof navigator === 'undefined') return 'other';
  const nav = navigator as NavigatorWithHardwareHints & { userAgent?: string };
  const raw = (nav.userAgentData?.platform || nav.platform || nav.userAgent || '').toLowerCase();
  if (raw.includes('win')) return 'windows';
  if (raw.includes('mac') || raw.includes('darwin') || raw.includes('iphone') || raw.includes('ipad')) {
    return 'macos';
  }
  if (raw.includes('linux') || raw.includes('x11') || raw.includes('cros')) return 'linux';
  return 'other';
}

export function describeBrowserDevice(info: BrowserDeviceInfo): string {
  const parts: string[] = [];
  if (info.platform) parts.push(info.platform);
  if (info.logicalCores !== null) parts.push(`${info.logicalCores} logical CPU threads`);
  if (info.memoryGb !== null) parts.push(`about ${info.memoryGb} GB memory`);
  if (parts.length === 0) {
    return 'This browser did not expose CPU or memory details. Pair an official agent to report your real hardware.';
  }
  return `Reported by this browser: ${parts.join('; ')}.`;
}
