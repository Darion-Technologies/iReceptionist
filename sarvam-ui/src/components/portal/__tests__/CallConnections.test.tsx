import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import * as api from '../../../lib/api';
import { CallConnections } from '../CallConnections';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it('saves retention without CRM credentials, preserves pending counts and shows archive issues', async () => {
  const config = { provider: 'webhook', destination: 'https://example.org', mapping: {}, archive: true, retention: 30, downloads: false };
  const fetch = vi.spyOn(api, 'apiFetch').mockImplementation(async (_url, init) => {
    if (init?.method === 'PATCH') {
      config.retention = 14;
      return { saved: true };
    }
    return { config, inbound: true, counts: { queued: 3 }, previous_counts: { queued: 1, skipped: 2 }, recording_failures: 4, low_disk: true };
  });
  render(<CallConnections clientId="alpha" />);
  fireEvent.change(await screen.findByRole('spinbutton'), { target: { value: '14' } });
  fireEvent.click(screen.getByText('Save recording settings'));
  await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/v1/clients/alpha/call-connections/recording', {
    method: 'PATCH', body: JSON.stringify({ archive: true, downloads: false, retention: 14 }),
  }));
  expect(screen.getByRole('spinbutton')).toHaveValue(14);
  expect(screen.getByText(/1 queued.*2 skipped/)).toBeInTheDocument();
  expect(screen.getByText(/4 recordings could not be saved/)).toBeInTheDocument();
  expect(screen.getByText(/low disk space/i)).toBeInTheDocument();
});
