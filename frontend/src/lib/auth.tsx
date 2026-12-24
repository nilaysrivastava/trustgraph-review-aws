"use client";

import { Amplify } from "aws-amplify";
import {
  confirmResetPassword,
  fetchAuthSession,
  getCurrentUser,
  resetPassword,
  signIn as amplifySignIn,
  signOut as amplifySignOut,
} from "aws-amplify/auth";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { ApiClient } from "@/lib/api";
import { getPublicConfig, isTestAuthMode } from "@/lib/env";

type AuthStatus = "loading" | "authenticated" | "anonymous" | "configuration_error";

type AuthContextValue = {
  status: AuthStatus;
  username?: string;
  /** The identity the API records as reviewer. */
  userId?: string;
  error?: string;
  signIn: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  requestPasswordReset: (username: string) => Promise<void>;
  confirmPasswordReset: (username: string, code: string, password: string) => Promise<void>;
  getAccessToken: () => Promise<string | undefined>;
};

const AuthContext = createContext<AuthContextValue | null>(null);
let configured = false;

function configureAmplify(): void {
  if (configured || isTestAuthMode()) return;
  const config = getPublicConfig();
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
      },
    },
  });
  configured = true;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [username, setUsername] = useState<string>();
  const [userId, setUserId] = useState<string>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    let current = true;
    async function restore() {
      try {
        if (isTestAuthMode()) {
          const saved = window.localStorage.getItem("trustgraph-test-session");
          if (current) {
            setUsername(saved ?? undefined);
            setUserId(saved ?? undefined);
            setStatus(saved ? "authenticated" : "anonymous");
          }
          return;
        }
        configureAmplify();
        const user = await getCurrentUser();
        await fetchAuthSession({ forceRefresh: false });
        if (current) {
          setUsername(user.username);
          setUserId(user.userId);
          setStatus("authenticated");
        }
      } catch (cause) {
        if (!current) return;
        if (cause instanceof Error && cause.message.startsWith("Frontend configuration")) {
          setError(cause.message);
          setStatus("configuration_error");
        } else {
          setStatus("anonymous");
        }
      }
    }
    void restore();
    return () => {
      current = false;
    };
  }, []);

  const signIn = useCallback(async (user: string, password: string) => {
    setError(undefined);
    if (isTestAuthMode()) {
      if (!user || !password) throw new Error("Enter an email and password.");
      window.localStorage.setItem("trustgraph-test-session", user);
      setUsername(user);
      setUserId(user);
      setStatus("authenticated");
      return;
    }
    configureAmplify();
    const result = await amplifySignIn({ username: user, password });
    if (!result.isSignedIn) throw new Error(`Additional sign-in step required: ${result.nextStep.signInStep}.`);
    setUsername(user);
    setUserId((await getCurrentUser()).userId);
    setStatus("authenticated");
  }, []);

  const signOut = useCallback(async () => {
    if (isTestAuthMode()) window.localStorage.removeItem("trustgraph-test-session");
    else await amplifySignOut();
    setUsername(undefined);
    setUserId(undefined);
    setStatus("anonymous");
  }, []);

  const requestPasswordReset = useCallback(async (user: string) => {
    if (isTestAuthMode()) return;
    configureAmplify();
    await resetPassword({ username: user });
  }, []);

  const confirmPasswordReset = useCallback(async (user: string, code: string, password: string) => {
    if (isTestAuthMode()) return;
    configureAmplify();
    await confirmResetPassword({ username: user, confirmationCode: code, newPassword: password });
  }, []);

  const getAccessToken = useCallback(async () => {
    if (isTestAuthMode()) return status === "authenticated" ? `test-access-token:${username}` : undefined;
    if (status !== "authenticated") return undefined;
    const session = await fetchAuthSession();
    return session.tokens?.accessToken.toString();
  }, [status, username]);

  const value = useMemo(
    () => ({ status, username, userId, error, signIn, signOut, requestPasswordReset, confirmPasswordReset, getAccessToken }),
    [status, username, userId, error, signIn, signOut, requestPasswordReset, confirmPasswordReset, getAccessToken],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}

export function useApi(): ApiClient {
  const { getAccessToken } = useAuth();
  return useMemo(() => new ApiClient(getAccessToken), [getAccessToken]);
}
