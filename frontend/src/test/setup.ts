import "@testing-library/jest-dom/vitest";

process.env.NEXT_PUBLIC_API_URL = "https://api.example.test";
process.env.NEXT_PUBLIC_AWS_REGION = "ap-south-1";
process.env.NEXT_PUBLIC_COGNITO_USER_POOL_ID = "ap-south-1_test";
process.env.NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID = "client-test";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => cleanup());
