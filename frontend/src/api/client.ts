import axios from "axios";
import type {
  DashboardSummary,
  EscalationItem,
  InvestigationItem,
  ModelMetricsResponse,
  OrderDetailResponse,
  OrderListResponse,
  PolicyRuleItem,
  ResolutionItem,
} from "../types/api";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
  headers: {
    "Content-Type": "application/json",
  },
});

export function extractApiError(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
    return err.message || "Network request failed";
  }
  return err instanceof Error ? err.message : "Unexpected error occurred";
}

export const orderPulseApi = {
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
