import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';

import { useToast } from '@/context/ToastContext';
import {
  AUTH_EXPIRED_EVENT,
  ApiError,
  authApi,
  setCsrfToken,
  type LoginInput,
  type SetupInput,
} from '@/lib/api';
import type { AuthUser, PasswordResetResponse, RegisterResponse } from '@/lib/types';

type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated';

interface AuthContextValue {
  status: AuthStatus;
  user: AuthUser | null;
  setupRequired: boolean;
  registrationEnabled: boolean;
  emailVerificationRequired: boolean;
  bootError: string | null;
  retry: () => void;
  setup: (input: SetupInput) => Promise<void>;
  register: (input: SetupInput) => Promise<RegisterResponse>;
  login: (input: LoginInput) => Promise<void>;
  verifyEmail: (token: string) => Promise<void>;
  forgotPassword: (email: string) => Promise<PasswordResetResponse>;
  resetPassword: (token: string, newPassword: string) => Promise<void>;
  resendVerification: (email: string) => Promise<PasswordResetResponse>;
  logout: () => Promise<void>;
  updateProfile: (name: string) => Promise<AuthUser>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function messageFromError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return 'The workspace could not be loaded. Try again.';
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const { push } = useToast();
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [user, setUser] = useState<AuthUser | null>(null);
  const [setupRequired, setSetupRequired] = useState(false);
  const [registrationEnabled, setRegistrationEnabled] = useState(true);
  const [emailVerificationRequired, setEmailVerificationRequired] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);
  const statusRef = useRef<AuthStatus>('loading');

  useEffect(() => {
    statusRef.current = status;
  }, [status]);

  const applySession = useCallback((nextUser: AuthUser, csrf: string) => {
    setCsrfToken(csrf);
    setUser(nextUser);
    setSetupRequired(false);
    setBootError(null);
    setStatus('authenticated');
  }, []);

  const clearSession = useCallback(() => {
    setCsrfToken(null);
    setUser(null);
    setStatus('unauthenticated');
  }, []);

  const loadState = useCallback(async () => {
    setStatus('loading');
    setBootError(null);
    try {
      const state = await authApi.state();
      setRegistrationEnabled(state.registration_enabled);
      setEmailVerificationRequired(state.email_verification_required);
      if (state.authenticated && state.user && state.csrf_token) {
        applySession(state.user, state.csrf_token);
      } else {
        setCsrfToken(null);
        setUser(null);
        setSetupRequired(state.setup_required);
        setStatus('unauthenticated');
      }
    } catch (error) {
      setBootError(messageFromError(error));
      setStatus('unauthenticated');
    }
  }, [applySession]);

  useEffect(() => {
    void loadState();
  }, [loadState]);

  useEffect(() => {
    const handleExpired = () => {
      if (statusRef.current !== 'authenticated') {
        return;
      }
      push({
        kind: 'info',
        title: 'Session ended',
        description: 'Sign in again to continue where you left off.',
      });
      setCsrfToken(null);
      setUser(null);
      setSetupRequired(false);
      setStatus('unauthenticated');
    };
    window.addEventListener(AUTH_EXPIRED_EVENT, handleExpired);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handleExpired);
  }, [push]);

  const setup = useCallback(
    async (input: SetupInput) => {
      const response = await authApi.setup(input);
      applySession(response.user, response.csrf_token);
    },
    [applySession],
  );

  const register = useCallback(
    async (input: SetupInput) => {
      const response = await authApi.register(input);
      if (response.user && response.csrf_token) {
        applySession(response.user, response.csrf_token);
      }
      return response;
    },
    [applySession],
  );

  const login = useCallback(
    async (input: LoginInput) => {
      const response = await authApi.login(input);
      applySession(response.user, response.csrf_token);
    },
    [applySession],
  );

  const verifyEmail = useCallback(
    async (token: string) => {
      const response = await authApi.verifyEmail(token);
      applySession(response.user, response.csrf_token);
    },
    [applySession],
  );

  const forgotPassword = useCallback(async (email: string) => {
    return authApi.forgotPassword(email);
  }, []);

  const resetPassword = useCallback(async (token: string, newPassword: string) => {
    await authApi.resetPassword(token, newPassword);
  }, []);

  const resendVerification = useCallback(async (email: string) => {
    return authApi.resendVerification(email);
  }, []);

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) {
        throw error;
      }
    }
    clearSession();
    setSetupRequired(false);
  }, [clearSession]);

  const updateProfile = useCallback(async (name: string) => {
    const updated = await authApi.updateProfile(name);
    setUser(updated);
    return updated;
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      setupRequired,
      registrationEnabled,
      emailVerificationRequired,
      bootError,
      retry: () => void loadState(),
      setup,
      register,
      login,
      verifyEmail,
      forgotPassword,
      resetPassword,
      resendVerification,
      logout,
      updateProfile,
    }),
    [
      status,
      user,
      setupRequired,
      registrationEnabled,
      emailVerificationRequired,
      bootError,
      loadState,
      setup,
      register,
      login,
      verifyEmail,
      forgotPassword,
      resetPassword,
      resendVerification,
      logout,
      updateProfile,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used inside AuthProvider.');
  }
  return context;
}
