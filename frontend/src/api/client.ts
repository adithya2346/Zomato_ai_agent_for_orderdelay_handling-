import axios from "axios";
import { clearToken, getToken } from "../auth/tokenStore";
import type {
  AuthUser,
  DashboardSummary,
  EscalationItem,
  InvestigationItem,
  LoginResponse,
  ModelMetricsResponse,
  OrderDetailResponse,
  OrderListResponse,
  PolicyRuleItem,
  ResolutionItem,
} from "../types/api";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

/** Emitted when a protected request is rejected with 401 so auth state can reset. */
export const AUTH_EXPIRED_EVENT = "op:auth-expired";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
  headers: {
    "Content-Type": "application/json",
  },
});

// Attach the bearer token to every outgoing request (never logged).
apiClient.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.set("Authorization", `Bearer ${token}`);
  }
  return config;
});

// A 401 on a protected request means the token is missing, expired, or revoked:
// drop the client-side copy and let the auth layer redirect to the login page.
// The login request itself is exempt so bad credentials surface as a form error.
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (axios.isAxiosError(error)) {
      const url = error.config?.url ?? "";
      const isLoginRequest = url.includes("/auth/login");
      if (error.response?.status === 401 && !isLoginRequest) {
        clearToken();
        window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
      }
    }
    return Promise.reject(error);
  }
);

export function extractApiError(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
    return err.message || "Network request failed";
  }
  return err instanceof Error ? err.message : "Unexpected error occurred";
}

export const orderPulseApi = {
  login: async (email: string, password: string) => {
    const { data } = await apiClient.post<LoginResponse>("/auth/login", {
      email,
      password,
    });
    return data;
  },

  getCurrentUser: async () => {
    const { data } = await apiClient.get<AuthUser>("/auth/me");
    return data;
  },

  updatePolicy: async (
    policyId: number,
    payload: Partial<
      Pick<
        PolicyRuleItem,
        | "description"
        | "complaint_category"
        | "min_delay_mins"
        | "refund_percent"
        | "gold_bonus_percent"
        | "max_refund_amount"
        | "auto_approve_limit"
        | "require_escalation_above"
        | "max_customer_refunds_30d"
        | "is_active"
      >
    >
  ) => {
    const { data } = await apiClient.put<PolicyRuleItem>(`/policies/${policyId}`, payload);
    return data;
  },

  getHealth: async () => {
    const { data } = await apiClient.get<{ status: string; database: string }>("/health");
    return data;
  },

  getDashboardSummary: async () => {
    const { data } = await apiClient.get<DashboardSummary>("/dashboard/summary");
    return data;
  },

  getOrders: async (params: {
    search?: string;
    status?: string;
    risk_tier?: string;
    sort_by?: string;
    sort_dir?: string;
    page?: number;
    page_size?: number;
  }) => {
    const { data } = await apiClient.get<OrderListResponse>("/orders", { params });
    return data;
  },

  getOrderDetail: async (orderId: number) => {
    const { data } = await apiClient.get<OrderDetailResponse>(`/orders/${orderId}`);
    return data;
  },

  simulateOrders: async (count = 5, highRiskBias = false) => {
    const { data } = await apiClient.post("/orders/simulate", {
      count,
      high_risk_bias: highRiskBias,
    });
    return data;
  },

  investigateOrder: async (payload: {
    order_id: number;
    complaint_category?: string;
    complaint_description?: string;
    complaint_severity?: "low" | "medium" | "high" | "critical";
  }) => {
    const { data } = await apiClient.post<InvestigationItem>("/agent/investigate", payload);
    return data;
  },

  getInvestigations: async (orderId?: number) => {
    const { data } = await apiClient.get<InvestigationItem[]>("/agent/investigations", {
      params: orderId ? { order_id: orderId } : undefined,
    });
    return data;
  },

  executeResolution: async (payload: {
    order_id: number;
    idempotency_key: string;
    predicted_delay_mins?: number;
    actual_delay_mins?: number;
    complaint_category?: string;
    proposed_action: string;
    requested_refund_amount?: number;
    notify_channel?: "push" | "sms" | "email" | "in_app";
    send_rider_alert?: boolean;
  }) => {
    const { data } = await apiClient.post<ResolutionItem>("/resolutions/execute", payload);
    return data;
  },

  getResolutionHistory: async () => {
    const { data } = await apiClient.get<ResolutionItem[]>("/resolutions/history");
    return data;
  },

  getEscalations: async (decision?: string) => {
    const { data } = await apiClient.get<EscalationItem[]>("/escalations", {
      params: decision ? { decision } : undefined,
    });
    return data;
  },

  decideEscalation: async (
    escalationId: number,
    decision: "approved" | "rejected",
    reviewerNotes: string
  ) => {
    const { data } = await apiClient.post(`/escalations/${escalationId}/decide`, {
      decision,
      reviewer_notes: reviewerNotes,
      assigned_to: "ops_lead",
    });
    return data;
  },

  getPolicies: async () => {
    const { data } = await apiClient.get<PolicyRuleItem[]>("/policies");
    return data;
  },

  getModelMetrics: async () => {
    const { data } = await apiClient.get<ModelMetricsResponse>("/predictions/metrics");
    return data;
  },
};
