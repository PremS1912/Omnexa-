import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { SelfHealingStatus } from '@/components/SelfHealingStatus';
import { apiClient } from '@/lib/api-client';
import type { SelfHealingStatus as SelfHealingStatusData } from '@/lib/api-client';

vi.mock('@/lib/api-client', () => ({
  isAbortError: (err: unknown) => err instanceof Error && err.name === 'AbortError',
  apiClient: { getSelfHealingStatus: vi.fn(), diagnoseSelfHealing: vi.fn() },
}));

const mockApiClient = vi.mocked(apiClient);

const healthy: SelfHealingStatusData = {
  status: 'healthy',
  provider: 'omniroute',
  error_class: null,
  detail: 'OmniRoute answered the probe.',
  owner_action: null,
  guidance_url: null,
  circuit_state: 'closed',
  last_checked_at: '2026-12-21T05:00:00Z',
  last_auto_fix: 'Restarted the gateway probe',
  last_incident: null,
};

const down: SelfHealingStatusData = {
  status: 'down',
  provider: 'omniroute',
  error_class: 'onboarding_incomplete',
  detail: 'OmniRoute is still on first-run onboarding.',
  owner_action: 'Finish OmniRoute onboarding and paste the gateway key in Render.',
  guidance_url: 'https://example.com/omniroute-onboarding',
  circuit_state: 'open',
  last_checked_at: '2026-12-21T05:00:00Z',
  last_auto_fix: null,
  last_incident: { error_class: 'onboarding_incomplete', created_at: '2026-12-21T04:00:00Z' },
};

describe('SelfHealingStatus', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApiClient.getSelfHealingStatus.mockResolvedValue(healthy);
    mockApiClient.diagnoseSelfHealing.mockResolvedValue({ ...healthy, incident: null });
  });

  it('fetches status on mount and shows a healthy provider with no owner banner', async () => {
    render(<SelfHealingStatus />);

    expect(screen.getByRole('status', { name: /loading self-healing/i })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('healthy')).toBeInTheDocument());

    expect(mockApiClient.getSelfHealingStatus).toHaveBeenCalledTimes(1);
    expect(screen.getByText('omniroute')).toBeInTheDocument();
    expect(screen.getByText('OmniRoute answered the probe.')).toBeInTheDocument();
    expect(screen.getByText('None')).toBeInTheDocument(); // error class
    expect(screen.getByText('closed')).toBeInTheDocument();
    expect(screen.getByText('Restarted the gateway probe')).toBeInTheDocument();
    expect(screen.queryByText(/action needed/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run diagnosis' })).toBeEnabled();
  });

  it('shows the owner-action banner with guidance link, error class and last incident when down', async () => {
    mockApiClient.getSelfHealingStatus.mockResolvedValue(down);
    render(<SelfHealingStatus />);

    await waitFor(() => expect(screen.getByText('down')).toBeInTheDocument());
    expect(screen.getByText(/action needed: finish omniroute onboarding/i)).toBeInTheDocument();
    const link = screen.getByRole('link', { name: 'Open guidance' });
    expect(link).toHaveAttribute('href', 'https://example.com/omniroute-onboarding');
    expect(link).toHaveAttribute('target', '_blank');
    // Error class row plus the incident summary both name the class.
    expect(screen.getAllByText(/onboarding_incomplete/)).toHaveLength(2);
    expect(screen.getByText('open')).toBeInTheDocument();
    expect(screen.getByText('None yet')).toBeInTheDocument(); // last auto-fix
  });

  it('does not render a guidance link for a non-http(s) URL', async () => {
    mockApiClient.getSelfHealingStatus.mockResolvedValue({
      ...down,
      guidance_url: 'javascript:alert(1)',
    });
    render(<SelfHealingStatus />);

    await waitFor(() => expect(screen.getByText(/action needed/i)).toBeInTheDocument());
    expect(screen.queryByRole('link', { name: 'Open guidance' })).not.toBeInTheDocument();
  });

  it('runs diagnosis on click and replaces the status with the result', async () => {
    mockApiClient.getSelfHealingStatus.mockResolvedValue(down);
    mockApiClient.diagnoseSelfHealing.mockResolvedValue({
      ...healthy,
      last_auto_fix: 'Re-probed OmniRoute after onboarding',
      incident: { summary: 'Onboarding completed', status: 'resolved' },
    });
    render(<SelfHealingStatus />);
    await waitFor(() => expect(screen.getByText('down')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'Run diagnosis' }));

    await waitFor(() => expect(screen.getByText('healthy')).toBeInTheDocument());
    expect(mockApiClient.diagnoseSelfHealing).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Re-probed OmniRoute after onboarding')).toBeInTheDocument();
    expect(screen.getByText(/onboarding completed/i)).toBeInTheDocument();
    expect(screen.queryByText(/action needed/i)).not.toBeInTheDocument();
  });

  it('keeps the last known status when diagnosis fails', async () => {
    mockApiClient.diagnoseSelfHealing.mockRejectedValue(new Error('diagnose exploded'));
    render(<SelfHealingStatus />);
    await waitFor(() => expect(screen.getByText('healthy')).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: 'Run diagnosis' }));

    await waitFor(() =>
      expect(screen.getByText(/showing last known status.*diagnose exploded/i)).toBeInTheDocument()
    );
    expect(screen.getByText('healthy')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run diagnosis' })).toBeEnabled();
  });

  it('shows an error with retry when the initial fetch fails, then recovers', async () => {
    mockApiClient.getSelfHealingStatus.mockRejectedValueOnce(new Error('Network error'));
    render(<SelfHealingStatus />);

    const retry = await screen.findByRole('button', { name: 'Retry self-healing status' });
    expect(
      screen.getByText(/failed to load self-healing status: network error/i)
    ).toBeInTheDocument();

    fireEvent.click(retry);
    await waitFor(() => expect(screen.getByText('healthy')).toBeInTheDocument());
    expect(mockApiClient.getSelfHealingStatus).toHaveBeenCalledTimes(2);
  });
});
