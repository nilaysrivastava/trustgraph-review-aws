"use client";

import { Amplify } from "aws-amplify";
import {
  confirmResetPassword,
  confirmSignIn,
  fetchAuthSession,
  getCurrentUser,
  resetPassword,
  signIn as amplifySignIn,
  signOut as amplifySignOut,
} from "aws-amplify/auth";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { ApiClient } from "@/lib/api";
import { getPublicConfig, isTestAuthMode } from "@/lib/env";
import { loadGuest, saveGuest, type StoredGuest } from "@/lib/guest";

type AuthStatus = "loading" | "authenticated" | "anonymous" | "configuration_error";

type AuthContextValue = {
  status: AuthStatus;
  username?: string;
  /** The identity the API records as reviewer. */
  userId?: string;
  /** Set while the visitor works in a private guest workspace instead of a staff account. */
  guest?: StoredGuest;
  error?: string;
  startGuest: () => Promise<void>;
  switchReviewer: () => void;
  /** Resolves to "new-password" when a temporary password must be replaced first. */
  signIn: (username: string, password: string) => Promise<"done" | "new-password">;
  setNewPassword: (password: string) => Promise<void>;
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
  const [guest, setGuest] = useState<StoredGuest>();
  const [error, setError] = useState<string>();

  const enter = useCallback((next: { username: string; userId: string; guest?: StoredGuest }) => {
    saveGuest(next.guest);
    setGuest(next.guest);
    setUsername(next.username);
    setUserId(next.userId);
    setStatus("authenticated");
  }, []);

  const enterAsGuest = useCallback(
    (next: StoredGuest) => {
      const { id } = next.reviewers[next.active];
      enter({ username: id, userId: id, guest: next });
    },
    [enter],
  );

  useEffect(() => {
    let current = true;
    async function restore() {
      try {
        const saved = loadGuest();
        if (saved) {
          enterAsGuest(saved);
          return;
        }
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
  }, [enterAsGuest]);

  const startGuest = useCallback(async () => {
    const session = await new ApiClient(async () => undefined, "/v1/guest").openGuestSession();
    enterAsGuest({ ...session, active: 0 });
  }, [enterAsGuest]);

  const switchReviewer = useCallback(() => {
    if (guest) enterAsGuest({ ...guest, active: guest.active ? 0 : 1 });
  }, [enterAsGuest, guest]);

  const signIn = useCallback(async (user: string, password: string) => {
    setError(undefined);
    if (isTestAuthMode()) {
      if (!user || !password) throw new Error("Enter an email and password.");
      window.localStorage.setItem("trustgraph-test-session", user);
      enter({ username: user, userId: user });
      return "done";
    }
    configureAmplify();
    const result = await amplifySignIn({ username: user, password });
    if (result.nextStep.signInStep === "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED") return "new-password";
    if (!result.isSignedIn) throw new Error(`Additional sign-in step required: ${result.nextStep.signInStep}.`);
    enter({ username: user, userId: (await getCurrentUser()).userId });
    return "done";
  }, [enter]);

  const setNewPassword = useCallback(async (password: string) => {
    const result = await confirmSignIn({ challengeResponse: password });
    if (!result.isSignedIn) throw new Error(`Additional sign-in step required: ${result.nextStep.signInStep}.`);
    const user = await getCurrentUser();
    enter({ username: user.username, userId: user.userId });
  }, [enter]);

  const signOut = useCallback(async () => {
    if (guest) saveGuest(undefined);
    else if (isTestAuthMode()) window.localStorage.removeItem("trustgraph-test-session");
    else await amplifySignOut();
    setGuest(undefined);
    setUsername(undefined);
    setUserId(undefined);
    setStatus("anonymous");
  }, [guest]);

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
    if (guest) return guest.reviewers[guest.active].token;
    if (isTestAuthMode()) return status === "authenticated" ? `test-access-token:${username}` : undefined;
    if (status !== "authenticated") return undefined;
    const session = await fetchAuthSession();
    return session.tokens?.accessToken.toString();
  }, [guest, status, username]);

  const value = useMemo(
    () => ({
      status, username, userId, guest, error, startGuest, switchReviewer, signIn, setNewPassword, signOut, requestPasswordReset,
      confirmPasswordReset, getAccessToken,
    }),
    [
      status, username, userId, guest, error, startGuest, switchReviewer, signIn, setNewPassword, signOut, requestPasswordReset,
      confirmPasswordReset, getAccessToken,
    ],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}

export function useApi(): ApiClient {
  const { getAccessToken, guest } = useAuth();
  return useMemo(() => new ApiClient(getAccessToken, guest ? "/v1/guest" : "/v1"), [getAccessToken, guest]);
}
