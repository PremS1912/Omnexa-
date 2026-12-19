/**
 * Pure helpers for PWA install detection, kept separate from the
 * components so they can be unit-tested without a DOM.
 */

export interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed'; platform: string }>;
}

/** True for iPhone/iPad/iPod, including iPadOS reporting as MacIntel. */
export function isIosDevice(userAgent: string, platform: string, maxTouchPoints: number): boolean {
  if (/iphone|ipad|ipod/i.test(userAgent)) return true;
  // iPadOS 13+ reports a desktop Mac user agent but has touch points.
  return platform === 'MacIntel' && maxTouchPoints > 1;
}

/** True when the app is already running installed (standalone display). */
export function isStandaloneDisplay(
  displayModeStandalone: boolean,
  navigatorStandalone: boolean | undefined
): boolean {
  return displayModeStandalone || navigatorStandalone === true;
}

/**
 * Decide which install affordance to show:
 * - 'prompt'   — browser fired beforeinstallprompt (Android/Chrome/Edge)
 * - 'ios-help' — iOS Safari: no prompt API, show Add to Home Screen steps
 * - 'hidden'   — already installed, or no install path available
 */
export type InstallAffordance = 'prompt' | 'ios-help' | 'hidden';

export function installAffordance(options: {
  hasPrompt: boolean;
  isIos: boolean;
  isStandalone: boolean;
}): InstallAffordance {
  if (options.isStandalone) return 'hidden';
  if (options.hasPrompt) return 'prompt';
  if (options.isIos) return 'ios-help';
  return 'hidden';
}
