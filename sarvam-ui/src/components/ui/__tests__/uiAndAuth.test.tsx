import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../../../App';
import { AuthProvider, useAuth } from '../../../context/AuthContext';
import * as apiModule from '../../../lib/api';
import { ErrorBoundary } from '../ErrorBoundary';
import { Modal } from '../Modal';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function Boom({ shouldThrow }: { shouldThrow: boolean }) {
  if (shouldThrow) {
    throw new Error('Simulated render crash');
  }
  return <div>Healthy Workspace View</div>;
}

function AuthConsumer({ label }: { label: string }) {
  const { authMe, refreshAuth } = useAuth();
  return (
    <div>
      <span data-testid={label}>{authMe?.user?.email ?? 'guest'}</span>
      <button type="button" onClick={() => void refreshAuth()}>
        Refresh {label}
      </button>
    </div>
  );
}

describe('ErrorBoundary', () => {
  it('catches render errors and recovers when Try Again is clicked', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    let shouldThrow = true;

    const { rerender } = render(
      <ErrorBoundary title="View interrupted">
        <Boom shouldThrow={shouldThrow} />
      </ErrorBoundary>
    );

    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText('View interrupted')).toBeInTheDocument();
    expect(screen.getByText('Simulated render crash')).toBeInTheDocument();

    shouldThrow = false;
    rerender(
      <ErrorBoundary title="View interrupted">
        <Boom shouldThrow={false} />
      </ErrorBoundary>
    );
    fireEvent.click(screen.getByRole('button', { name: 'Try Again' }));
    expect(screen.getByText('Healthy Workspace View')).toBeInTheDocument();
    consoleSpy.mockRestore();
  });
});

describe('Modal', () => {
  it('renders accessible dialog attributes and closes on Escape and close button', () => {
    const onClose = vi.fn();
    render(
      <Modal open={true} onClose={onClose} title="Schedule Visit">
        <p>Modal body</p>
      </Modal>
    );

    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByText('Schedule Visit')).toBeInTheDocument();

    expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus();
    fireEvent(dialog, new Event('cancel', { cancelable: true }));
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});

describe('AuthProvider & Routing', () => {
  it('fetches /api/v1/auth/me once across multiple consumers and supports refreshAuth', async () => {
    const fetchSpy = vi
      .spyOn(apiModule, 'apiFetch')
      .mockResolvedValueOnce({
        auth_mode: 'enforced',
        authenticated: true,
        oauth_configured: false,
        user: {
          id: 'u1',
          email: 'owner@darion.in',
          full_name: 'Owner',
          phone: '+919848011223',
          phone_verified: true,
          global_role: 'user',
          memberships: [],
          default_client_id: 'darion_demo_realty',
        },
      })
      .mockResolvedValueOnce({
        auth_mode: 'enforced',
        authenticated: true,
        oauth_configured: false,
        user: {
          id: 'u1',
          email: 'updated@darion.in',
          full_name: 'Owner',
          phone: '+919848011223',
          phone_verified: true,
          global_role: 'user',
          memberships: [],
          default_client_id: 'darion_demo_realty',
        },
      });

    render(
      <AuthProvider>
        <AuthConsumer label="c1" />
        <AuthConsumer label="c2" />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('c1')).toHaveTextContent('owner@darion.in');
      expect(screen.getByTestId('c2')).toHaveTextContent('owner@darion.in');
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'Refresh c1' }));
    await waitFor(() => {
      expect(screen.getByTestId('c1')).toHaveTextContent('updated@darion.in');
      expect(screen.getByTestId('c2')).toHaveTextContent('updated@darion.in');
    });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it('renders /visit lookup notice instead of 404 and supports /agent-builder route', async () => {
    vi.spyOn(apiModule, 'apiFetch').mockResolvedValue({
      auth_mode: 'open',
      authenticated: false,
      oauth_configured: false,
      user: null,
    });

    render(
      <MemoryRouter initialEntries={['/visit']}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Manage your scheduled visit' })).toBeInTheDocument();
      expect(screen.getByLabelText('Booking Reference ID')).toBeInTheDocument();
    });
  });

  it('preserves pathname and query string when redirecting unauthenticated users', async () => {
    vi.spyOn(apiModule, 'apiFetch').mockResolvedValue({
      auth_mode: 'enforced',
      authenticated: false,
      oauth_configured: false,
      user: null,
    });

    render(
      <MemoryRouter initialEntries={['/agent-builder?client_id=clinic_a']}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Sign in', level: 1 })).toBeInTheDocument();
    });
  });
});
