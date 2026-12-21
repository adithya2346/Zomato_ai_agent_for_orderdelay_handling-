export type RiskTier = "low" | "medium" | "high" | "critical";

export type UserRole = "admin" | "operations";

export interface AuthUser {
  id: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface DashboardSummary {
  kpis: {
    total_orders: number;
    active_orders: number;
    delayed_orders: number;
    high_risk_orders: number;
    total_refunds: number;
    total_credits: number;
    total_investigations: number;
    pending_escalations: number;
  };
  charts: {
    risk_distribution: Array<{ name: string; value: number }>;
    delay_distribution: Array<{ bucket: string; count: number }>;
    resolution_categories: Array<{ action: string; count: number }>;
    restaurant_performance: Array<{
      name: string;
      full_name: string;
      avg_prep_mins: number;
      kitchen_load_pct: number;
      active_orders: number;
    }>;
    rider_performance: Array<{
      name: string;
      full_name: string;
      avg_speed_kmh: number;
      active_deliveries: number;
      status: string;
    }>;
  };
  recent_orders: Array<{
    id: number;
    order_code: string;
    restaurant_name: string;
    status: string;
    predicted_delay_mins: number;
    sla_breach_prob: number;
    risk_tier: RiskTier;
    created_at: string;
  }>;
  recent_notifications: NotificationItem[];
  recent_rider_alerts: RiderAlertItem[];
}

export interface OrderListItem {
  id: number;
  order_code: string;
  customer_id: string;
  customer_membership_tier: string;
  is_gold_member: boolean;
  restaurant_id: number;
  restaurant_name: string;
  rider_id: number | null;
  rider_name: string;
  order_total: number;
  item_count: number;
  distance_km: number;
  traffic_level: number;
  weather_condition: string;
  promised_time_mins: number;
  elapsed_mins: number;
  status: string;
  predicted_delay_mins: number;
  sla_breach_prob: number;
  risk_tier: RiskTier;
  resolution_status: string | null;
  created_at: string;
}

export interface OrderListResponse {
  items: OrderListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface OrderDetailResponse {
  order: {
    id: number;
    order_code: string;
    customer_id: string;
    customer_membership_tier: string;
    is_gold_member: boolean;
    order_total: number;
    item_count: number;
    distance_km: number;
    traffic_level: number;
    weather_condition: string;
    promised_time_mins: number;
    elapsed_mins: number;
    status: string;
    created_at: string;
  };
  restaurant: {
    id: number;
    name: string;
    cuisine_type: string;
    city_zone: string;
    avg_prep_time_mins: number;
    current_kitchen_load: number;
    active_orders_count: number;
    rating: number;
  } | null;
  rider: {
    id: number;
    name: string;
    vehicle_type: string;
    status: string;
    avg_speed_kmh: number;
    active_deliveries: number;
  } | null;
  prediction: {
    predicted_delay_mins: number;
    sla_breach_prob: number;
    risk_tier: RiskTier;
    top_factors: { factors?: Array<{ factor: string; impact: string; detail: string }> };
    model_version: string;
  } | null;
  complaints: Array<{
    id: number;
    category: string;
    description: string;
    severity: string;
    status: string;
    created_at: string;
  }>;
  resolution: ResolutionItem | null;
  notifications: NotificationItem[];
  rider_alerts: RiderAlertItem[];
  investigations: InvestigationItem[];
}

export interface InvestigationItem {
  id: number;
  order_id: number;
  complaint_id: number | null;
  status: "completed" | "escalated" | "failed";
  investigation_summary: string;
  identified_issue: string;
  supporting_evidence: string[];
  risk_level: RiskTier;
  recommended_action: string;
  recommended_refund_amount: number | string;
  recommended_credit_amount: number | string;
  confidence_score: number;
  requires_human_escalation: boolean;
  policy_validated: boolean;
  policy_outcome: string;
  policy_reason: string;
  llm_provider_used: string;
  used_fallback: boolean;
  created_at: string;
}

export interface ResolutionItem {
  id: number;
  order_id: number;
  proposed_action: string;
  approved_action: string;
  refund_amount: number | string;
  credit_amount: number | string;
  idempotency_key: string | null;
  transaction_ref: string | null;
  policy_passed: boolean;
  rejection_reason: string | null;
  status: string;
  executed_at: string | null;
  created_at: string;
}

export interface EscalationItem {
  id: number;
  order_id: number;
  order_code: string;
  order_total: number;
  resolution_id: number;
  proposed_action: string | null;
  refund_amount: number;
  reason: string;
  assigned_to: string | null;
  decision: "pending" | "approved" | "modified" | "rejected";
  reviewer_notes: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface NotificationItem {
  id: number;
  order_id: number;
  channel: string;
  recipient_id: string;
  message: string;
  status: string;
  sent_at: string;
}

export interface RiderAlertItem {
  id: number;
  rider_id: number;
  order_id: number;
  alert_type: string;
  urgency: string;
  reason: string;
  suggested_action: string;
  status: string;
  created_at: string;
}

export interface PolicyRuleItem {
  id: number;
  name: string;
  description: string;
  complaint_category: string;
  min_delay_mins: number;
  refund_percent: number;
  gold_bonus_percent: number;
  max_refund_amount: number | string;
  auto_approve_limit: number | string;
  require_escalation_above: number | string;
  max_customer_refunds_30d: number;
  is_active: boolean;
}

export interface ModelMetricsResponse {
  model_version: string;
  prototype_disclaimer: string;
  dataset: {
    total_samples: number;
    sla_breach_rate: number;
    mean_delay_minutes: number;
  };
  pytorch_model: {
    regression: { mae: number; rmse: number; r2: number };
    classification: {
      accuracy: number;
      precision: number;
      recall: number;
      f1_score: number;
      roc_auc: number;
      pr_auc: number;
      brier_score: number;
    };
  };
}
