'use client';

import { useEffect, useState } from 'react';

import type { BeforeInstallPromptEvent } from '@/lib/pwa';
import { installAffordance, isIosDevice, isStandaloneDisplay } from '@/lib/pwa';

/**
 * Unobtrusive "Install Omnexa" button.
 * - Chrome/Android/Edge: uses the beforeinstallprompt event.
 * - iOS Safari: shows Share -> Add to Home Screen instructions.
 * - Hidden when already installed (standalone) or unsupported.
 */
export function PwaInstall() {
  const [promptEvent, setPromptEvent] = useState<BeforeInstallPromptEvent | null>(null);
  const [isIos, setIsIos] = useState(false);
  const [isStandalone, setIsStandalone] = useState(true); // assume installed until checked
  const [showIosHelp, setShowIosHelp] = useState(false);

  useEffect(() => {
    setIsIos(isIosDevice(navigator.userAgent, navigator.platform, navigator.maxTouchPoints));
    setIsStandalone(
      isStandaloneDisplay(
        typeof window.matchMedia === 'function' &&
          window.matchMedia('(display-mode: standalone)').matches,
        (navigator as Navigator & { standalone?: boolean }).standalone
      )
    );

    const onBeforeInstallPrompt = (event: Event) => {
      event.preventDefault();
      setPromptEvent(event as BeforeInstallPromptEvent);
    };
    const onAppInstalled = () => {
      setPromptEvent(null);
      setIsStandalone(true);
    };
    window.addEventListener('beforeinstallprompt', onBeforeInstallPrompt);
    window.addEventListener('appinstalled', onAppInstalled);
    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstallPrompt);
      window.removeEventListener('appinstalled', onAppInstalled);
    };
  }, []);

  const affordance = installAffordance({
    hasPrompt: promptEvent !== null,
    isIos,
    isStandalone,
  });
  if (affordance === 'hidden') return null;

  const handleInstall = async () => {
    if (affordance === 'ios-help') {
      setShowIosHelp((value) => !value);
      return;
    }
    if (!promptEvent) return;
    // A beforeinstallprompt event can be used exactly once: clear it
    // whatever the outcome, or a dismissed prompt leaves a dead
    // button that throws on the next click. The browser may fire a
    // fresh event later.
    const event = promptEvent;
    setPromptEvent(null);
    try {
      await event.prompt();
      await event.userChoice;
    } catch {
      // Prompt unavailable; the button is already hidden.
    }
  };

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => void handleInstall()}
        aria-expanded={affordance === 'ios-help' ? showIosHelp : undefined}
        className="inline-flex items-center min-h-[40px] px-3 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-lg transition-colors"
      >
        Install Omnexa
      </button>
      {affordance === 'ios-help' && showIosHelp && (
        <div
          role="note"
          className="absolute right-0 z-10 mt-2 w-64 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-3 text-sm text-slate-700 dark:text-slate-200 shadow-lg"
        >
          To install on iPhone: tap the <strong>Share</strong> button in Safari, then{' '}
          <strong>Add to Home Screen</strong>.
        </div>
      )}
    </div>
  );
}
