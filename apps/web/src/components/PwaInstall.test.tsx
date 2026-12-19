import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PwaInstall } from './PwaInstall';

function fireBeforeInstallPrompt(outcome: 'accepted' | 'dismissed') {
  const event = new Event('beforeinstallprompt') as Event & {
    prompt: () => Promise<void>;
    userChoice: Promise<{ outcome: string; platform: string }>;
  };
  event.prompt = vi.fn(() => Promise.resolve());
  event.userChoice = Promise.resolve({ outcome, platform: 'web' });
  act(() => {
    window.dispatchEvent(event);
  });
  return event;
}

describe('PwaInstall', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows the install button when beforeinstallprompt fires and prompts once', async () => {
    render(<PwaInstall />);
    expect(screen.queryByRole('button', { name: 'Install Omnexa' })).not.toBeInTheDocument();

    const event = fireBeforeInstallPrompt('accepted');
    const button = await screen.findByRole('button', { name: 'Install Omnexa' });
    fireEvent.click(button);

    await waitFor(() => expect(event.prompt).toHaveBeenCalledTimes(1));
    // Accepted: button goes away.
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Install Omnexa' })).not.toBeInTheDocument()
    );
  });

  it('clears a dismissed prompt so the dead event is never reused', async () => {
    render(<PwaInstall />);
    const event = fireBeforeInstallPrompt('dismissed');
    fireEvent.click(await screen.findByRole('button', { name: 'Install Omnexa' }));
    await waitFor(() => expect(event.prompt).toHaveBeenCalledTimes(1));
    // Dismissed: button hides instead of offering the spent event again.
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Install Omnexa' })).not.toBeInTheDocument()
    );

    // A fresh event from the browser brings the button back.
    fireBeforeInstallPrompt('accepted');
    expect(await screen.findByRole('button', { name: 'Install Omnexa' })).toBeInTheDocument();
  });

  it('hides after appinstalled', async () => {
    render(<PwaInstall />);
    fireBeforeInstallPrompt('accepted');
    expect(await screen.findByRole('button', { name: 'Install Omnexa' })).toBeInTheDocument();
    act(() => {
      window.dispatchEvent(new Event('appinstalled'));
    });
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Install Omnexa' })).not.toBeInTheDocument()
    );
  });
});
