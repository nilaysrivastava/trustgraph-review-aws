import { z } from "zod";

const publicEnvSchema = z.object({
  apiUrl: z.string().url(),
  region: z.string().min(1),
  userPoolId: z.string().min(1),
  userPoolClientId: z.string().min(1),
});

export type PublicConfig = z.infer<typeof publicEnvSchema>;

export function getPublicConfig(): PublicConfig {
  const result = publicEnvSchema.safeParse({
    apiUrl: process.env.NEXT_PUBLIC_API_URL,
    region: process.env.NEXT_PUBLIC_AWS_REGION,
    userPoolId: process.env.NEXT_PUBLIC_COGNITO_USER_POOL_ID,
    userPoolClientId: process.env.NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID,
  });
  if (!result.success) {
    throw new Error(
      "Frontend configuration is incomplete. Set the public API URL, AWS region, Cognito user pool, and client ID.",
    );
  }
  return result.data;
}

export function isTestAuthMode(): boolean {
  return process.env.NODE_ENV !== "production" && process.env.NEXT_PUBLIC_TEST_AUTH_MODE === "true";
}
