import type { AxiosHeaders, InternalAxiosRequestConfig } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AUTH_EXPIRED_EVENT, apiClient } from "../api/client";
import { clearToken, getToken, setToken } from "../auth/tokenStore";

const originalAdapter = apiClient.defaults.adapter;

function okResponse(config: InternalAxiosRequestConfig) {
  return { data: {}, status: 200, statusText: "OK", headers: config.headers, config };
}

function unauthorized(config: InternalAxiosRequestConfig, detail = "Not authenticated") {
  return Object.assign(new Error("Request failed with status code 401"), {
    isAxiosError: true,
    config,
    response: {
      status: 401,
      statusText: "Unauthorized",
      data: { detail },
      headers: config.headers,
      config,
    },
  });
}

function headerValue(headers: AxiosHeaders | undefined, name: string): string | undefined {
  if (!headers) return undefined;
  const value = headers.get(name);
  return typeof value === "string" ? value : undefined;
}

beforeEach(() => {
  clearToken();
});

afterEach(() => {
  apiClient.defaults.adapter = originalAdapter;
});

describe("tokenStore", () => {
  it("round-trips the access token", () => {
    expect(getToken()).toBeNull();
    setToken("abc");
    expect(getToken()).toBe("abc");
    clearToken();
    expect(getToken()).toBeNull();
  });
});

describe("apiClient bearer interceptor", () => {
  it("attaches the stored token as a bearer Authorization header", async () => {
    setToken("token-abc");
    let captured: InternalAxiosRequestConfig | undefined;
    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      captured = config;
      return okResponse(config);
    };

    await apiClient.get("/orders");

    expect(headerValue(captured?.headers, "Authorization")).toBe("Bearer token-abc");
  });

  it("omits the Authorization header when no token is stored", async () => {
    let captured: InternalAxiosRequestConfig | undefined;
    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      captured = config;
      return okResponse(config);
    };

    await apiClient.get("/orders");

    expect(headerValue(captured?.headers, "Authorization")).toBeUndefined();
  });
});

describe("apiClient 401 interceptor", () => {
  it("clears the token and emits the auth-expired event on a protected 401", async () => {
    setToken("token-abc");
    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      throw unauthorized(config);
    };
    const listener = vi.fn();
    window.addEventListener(AUTH_EXPIRED_EVENT, listener);

    await expect(apiClient.get("/orders")).rejects.toBeTruthy();

    expect(getToken()).toBeNull();
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener(AUTH_EXPIRED_EVENT, listener);
  });

  it("does not clear the token on a 401 from the login endpoint", async () => {
    setToken("token-abc");
    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      throw unauthorized(config, "Invalid email or password");
    };
    const listener = vi.fn();
    window.addEventListener(AUTH_EXPIRED_EVENT, listener);

    await expect(
      apiClient.post("/auth/login", { email: "a@example.com", password: "b" })
    ).rejects.toBeTruthy();

    expect(getToken()).toBe("token-abc");
    expect(listener).not.toHaveBeenCalled();
    window.removeEventListener(AUTH_EXPIRED_EVENT, listener);
  });
});
