import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react';
import { apiFetch, AuthMeResponse } from '../lib/api';

export interface AuthContextValue {
  authMe: AuthMeResponse | null;
  loading: boolean;
  error: string | null;
  refreshAuth: () => Promise<AuthMeResponse | null>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [authMe, setAuthMe] = useState<AuthMeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const inflightRef = useRef<Promise<AuthMeResponse | null> | null>(null);

  const refreshAuth = useCallback(async (): Promise<AuthMeResponse | null> => {
    if (inflightRef.current) {
      return inflightRef.current;
    }
    const promise = (async () => {
      setError(null);
      try {
        const res = await apiFetch<AuthMeResponse>('/api/v1/auth/me');
        setAuthMe(res);
        return res;
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Unable to verify session.';
        setError(msg);
        return null;
      } finally {
        setLoading(false);
        inflightRef.current = null;
      }
    })();
    inflightRef.current = promise;
    return promise;
  }, []);

  useEffect(() => {
    void refreshAuth();
  }, [refreshAuth]);

  return (
    <AuthContext.Provider value={{ authMe, loading, error, refreshAuth }}>
      {children}
    </AuthContext.Provider>
  );
}

/**
 * Returns shared authentication state from AuthProvider.
 * When called outside AuthProvider (e.g. isolated unit tests), transparently
 * fetches /api/v1/auth/me once locally so components work standalone too.
 */
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  const [localAuthMe, setLocalAuthMe] = useState<AuthMeResponse | null>(null);
  const [localLoading, setLocalLoading] = useState(ctx === null);
  const [localError, setLocalError] = useState<string | null>(null);

  const localRefresh = useCallback(async (): Promise<AuthMeResponse | null> => {
    setLocalError(null);
    try {
      const res = await apiFetch<AuthMeResponse>('/api/v1/auth/me');
      setLocalAuthMe(res);
      return res;
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : 'Unable to verify session.');
      return null;
    } finally {
      setLocalLoading(false);
    }
  }, []);

  useEffect(() => {
    if (ctx !== null) return;
    void localRefresh();
  }, [ctx, localRefresh]);

  if (ctx !== null) {
    return ctx;
  }

  return {
    authMe: localAuthMe,
    loading: localLoading,
    error: localError,
    refreshAuth: localRefresh,
  };
}
