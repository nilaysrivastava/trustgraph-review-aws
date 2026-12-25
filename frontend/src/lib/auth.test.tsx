import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import LoginPage from "@/app/login/page";
import { AuthProvider } from "@/lib/auth";

const cognito = vi.hoisted(() => ({
  signIn: vi.fn(), confirmSignIn: vi.fn(), getCurrentUser: vi.fn(), fetchAuthSession: vi.fn(), signOut: vi.fn(), resetPassword: vi.fn(),
  confirmResetPassword: vi.fn(),
}));
const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("aws-amplify/auth", () => cognito);
vi.mock("next/navigation", () => ({ useRouter: () => router, useSearchParams: () => new URLSearchParams() }));

beforeEach(() => window.localStorage.clear());

it("replaces a temporary password on the first sign-in", async () => {
  cognito.getCurrentUser.mockRejectedValueOnce(new Error("signed out")).mockResolvedValue({ username: "a@example.test", userId: "user-1" });
  cognito.signIn.mockResolvedValue({ isSignedIn: false, nextStep: { signInStep: "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED" } });
  cognito.confirmSignIn.mockResolvedValue({ isSignedIn: true, nextStep: { signInStep: "DONE" } });
  render(<AuthProvider><LoginPage /></AuthProvider>);

  await userEvent.type(screen.getByLabelText("Email address"), "a@example.test");
  await userEvent.type(screen.getByLabelText("Password"), "temporary");
  await userEvent.click(screen.getByRole("button", { name: /^sign in/i }));
  await userEvent.type(await screen.findByLabelText("New password"), "a-new-long-password");
  await userEvent.click(screen.getByRole("button", { name: /save and sign in/i }));

  expect(cognito.confirmSignIn).toHaveBeenCalledWith({ challengeResponse: "a-new-long-password" });
  await vi.waitFor(() => expect(router.replace).toHaveBeenCalledWith("/dashboard"));
});
