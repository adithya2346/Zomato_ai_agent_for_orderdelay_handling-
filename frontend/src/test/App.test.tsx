import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { orderPulseApi } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { clearToken, setToken } from "../auth/tokenStore";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    orderPulseApi: {
      ...actual.orderPulseApi,
      getHealth: vi.fn().mockResolvedValue({ status: "healthy", database: "connected" }),
      getCurrentUser: vi.fn().mockResolvedValue({
        id: "11111111-1111-1111-1111-111111111111",
        email: "admin@example.com",
        role: "admin",
        is_active: true,
        created_at: new Date().toISOString(),
      }),
      getDashboardSummary: vi.fn().mockResolvedValue({
        kpis: {
          total_orders: 12,
          active_orders: 5,
          delayed_orders: 3,
          high_risk_orders: 2,
          total_refunds: 250,
          total_credits: 50,
          total_investigations: 4,
          pending_escalations: 1,
        },
        charts: {
          risk_distribution: [{ name: "Low", value: 7 }, { name: "High", value: 2 }],
          delay_distribution: [{ bucket: "On Time", count: 7 }, { bucket: "20-35m", count: 3 }],
          resolution_categories: [],
          restaurant_performance: [],
          rider_performance: [],
        },
        recent_orders: [
          {
            id: 1,
            order_code: "ZOM-TEST-001",
            restaurant_name: "Truffles Koramangala",
            status: "delayed",
            predicted_delay_mins: 22.5,
            sla_breach_prob: 0.78,
            risk_tier: "high",
            created_at: new Date().toISOString(),
          },
        ],
        recent_notifications: [],
        recent_rider_alerts: [],
      }),
    },
  };
});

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

beforeEach(() => {
  clearToken();
  // Seed a token so the protected route subtree hydrates into a session.
  setToken("test-token");
});

describe("OrderPulse Frontend", () => {
  it("renders dashboard KPIs and recent order activity from API", async () => {
    renderApp("/");

    await waitFor(() => {
      expect(screen.getByText("Operations Overview")).toBeInTheDocument();
      expect(screen.getByText("ZOM-TEST-001")).toBeInTheDocument();
      expect(screen.getByText("₹300")).toBeInTheDocument();
    });
    expect(orderPulseApi.getDashboardSummary).toHaveBeenCalled();
    expect(orderPulseApi.getCurrentUser).toHaveBeenCalled();
  });
});
