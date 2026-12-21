import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AUTH_EXPIRED_EVENT, orderPulseApi } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { clearToken, getToken, setToken } from "../auth/tokenStore";
import type { AuthUser, DashboardSummary } from "../types/api";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    orderPulseApi: {
      ...actual.orderPulseApi,
      login: vi.fn(),
      getCurrentUser: vi.fn(),
      getHealth: vi.fn().mockResolvedValue({ status: "healthy", database: "connected" }),
      getDashboardSummary: vi.fn(),
      getPolicies: vi.fn(),
      updatePolicy: vi.fn(),
    },
  };
});

const loginMock = vi.mocked(orderPulseApi.login);
const currentUserMock = vi.mocked(orderPulseApi.getCurrentUser);
const summaryMock = vi.mocked(orderPulseApi.getDashboardSummary);
const policiesMock = vi.mocked(orderPulseApi.getPolicies);

const SUMMARY: DashboardSummary = {
  kpis: {
    total_orders: 4,
    active_orders: 2,
    delayed_orders: 1,
    high_risk_orders: 1,
    total_refunds: 100,
    total_credits: 0,
    total_investigations: 0,
    pending_escalations: 0,
  },
  charts: {
    risk_distribution: [],
    delay_distribution: [],
    resolution_categories: [],
    restaurant_performance: [],
    rider_performance: [],
  },
  recent_orders: [],
  recent_notifications: [],
  recent_rider_alerts: [],
};

const ADMIN_USER: AuthUser = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "admin@example.com",
  role: "admin",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

const OPS_USER: AuthUser = {
  id: "22222222-2222-2222-2222-222222222222",
  email: "ops@example.com",
  role: "operations",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

function apiError(status: number, detail: string) {
  return {
    isAxiosError: true,
    message: `Request failed with status code ${status}`,
    response: { status, data: { detail } },
  };
}

function renderApp(initialPath = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

function fillLoginForm(email: string, password: string) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
}

beforeEach(() => {
  clearToken();
  vi.clearAllMocks();
});

describe("Login flow", () => {
  it("stores the token and navigates to the dashboard on success", async () => {
    loginMock.mockResolvedValue({
      access_token: "jwt-access-token",
      token_type: "bearer",
      expires_in: 3600,
    });
    currentUserMock.mockResolvedValue(ADMIN_USER);
    summaryMock.mockResolvedValue(SUMMARY);

    renderApp("/login");
    fillLoginForm("admin@example.com", "correct-horse");

    await waitFor(() => {
      expect(screen.getByText("Operations Overview")).toBeInTheDocument();
    });
    expect(loginMock).toHaveBeenCalledWith("admin@example.com", "correct-horse");
    expect(getToken()).toBe("jwt-access-token");
  });

  it("surfaces a 401 login error and keeps the user on the login page", async () => {
    loginMock.mockRejectedValue(apiError(401, "Invalid email or password"));

    renderApp("/login");
    fillLoginForm("admin@example.com", "wrong-password");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Invalid email or password");
    });
    expect(getToken()).toBeNull();
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("surfaces a 403 inactive-account error", async () => {
    loginMock.mockRejectedValue(apiError(403, "User account is inactive"));

    renderApp("/login");
    fillLoginForm("disabled@example.com", "secret");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("User account is inactive");
    });
    expect(getToken()).toBeNull();
  });

  it("does not persist a token when the profile fetch fails after login", async () => {
    loginMock.mockResolvedValue({
      access_token: "orphan-token",
      token_type: "bearer",
      expires_in: 3600,
    });
    currentUserMock.mockRejectedValue(apiError(500, "Internal server error"));

    renderApp("/login");
    fillLoginForm("admin@example.com", "secret");

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Internal server error");
    });
    expect(getToken()).toBeNull();
  });
});

describe("Session lifecycle", () => {
  it("redirects unauthenticated visitors to the login page", async () => {
    renderApp("/orders");

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    });
    expect(currentUserMock).not.toHaveBeenCalled();
  });

  it("discards an expired stored token and returns to login", async () => {
    setToken("expired-token");
    currentUserMock.mockRejectedValue(apiError(401, "Token has expired"));

    renderApp("/");

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    });
    expect(getToken()).toBeNull();
  });

  it("resets the session when a protected request emits the auth-expired event", async () => {
    setToken("valid-token");
    currentUserMock.mockResolvedValue(ADMIN_USER);
    summaryMock.mockResolvedValue(SUMMARY);

    renderApp("/");
    await waitFor(() => {
      expect(screen.getByText("Operations Overview")).toBeInTheDocument();
    });

    act(() => {
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
    });

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    });
    expect(getToken()).toBeNull();
  });

  it("clears the token and returns to login on logout", async () => {
    setToken("valid-token");
    currentUserMock.mockResolvedValue(ADMIN_USER);
    summaryMock.mockResolvedValue(SUMMARY);

    renderApp("/");
    await waitFor(() => {
      expect(screen.getByText("Operations Overview")).toBeInTheDocument();
    });

    fireEvent.click(screen.getAllByLabelText("Sign out")[0]);

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    });
    expect(getToken()).toBeNull();
  });
});

describe("Role-based access", () => {
  it("shows the Administration nav item to admins", async () => {
    setToken("valid-token");
    currentUserMock.mockResolvedValue(ADMIN_USER);
    summaryMock.mockResolvedValue(SUMMARY);

    renderApp("/");
    await waitFor(() => {
      expect(screen.getByText("Operations Overview")).toBeInTheDocument();
    });

    expect(screen.getByRole("link", { name: /Administration/i })).toBeInTheDocument();
  });

  it("hides the Administration nav item from operations users", async () => {
    setToken("valid-token");
    currentUserMock.mockResolvedValue(OPS_USER);
    summaryMock.mockResolvedValue(SUMMARY);

    renderApp("/");
    await waitFor(() => {
      expect(screen.getByText("Operations Overview")).toBeInTheDocument();
    });

    expect(screen.queryByRole("link", { name: /Administration/i })).toBeNull();
    expect(screen.getByRole("link", { name: /Live Orders/i })).toBeInTheDocument();
  });

  it("renders the admin page for admins", async () => {
    setToken("valid-token");
    currentUserMock.mockResolvedValue(ADMIN_USER);
    summaryMock.mockResolvedValue(SUMMARY);
    policiesMock.mockResolvedValue([]);

    renderApp("/admin");

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Administration" })).toBeInTheDocument();
    });
    expect(policiesMock).toHaveBeenCalled();
  });

  it("denies the admin page to operations users", async () => {
    setToken("valid-token");
    currentUserMock.mockResolvedValue(OPS_USER);
    summaryMock.mockResolvedValue(SUMMARY);

    renderApp("/admin");

    await waitFor(() => {
      expect(screen.getByText("Access denied")).toBeInTheDocument();
    });
    expect(policiesMock).not.toHaveBeenCalled();
  });
});
