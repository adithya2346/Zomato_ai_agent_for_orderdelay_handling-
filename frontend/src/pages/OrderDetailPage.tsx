import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bot, ShieldCheck } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { extractApiError, orderPulseApi } from "../api/client";
import { RiskBadge, StatusBadge } from "../components/ui/Badges";
import { ErrorState, LoadingState } from "../components/ui/StateViews";

export function OrderDetailPage() {
  const { orderId } = useParams();
  const id = Number(orderId);
  const queryClient = useQueryClient();

  const detailQuery = useQuery({
    queryKey: ["order-detail", id],
    queryFn: () => orderPulseApi.getOrderDetail(id),
    enabled: Number.isFinite(id),
  });

  const investigateMutation = useMutation({
    mutationFn: () => orderPulseApi.investigateOrder({ order_id: id }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["order-detail", id] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
  });

  const executeMutation = useMutation({
    mutationFn: (proposedAction: string) =>
      orderPulseApi.executeResolution({
        order_id: id,
        idempotency_key: `ui-exec-${id}-${Date.now()}`,
        predicted_delay_mins: detailQuery.data?.prediction?.predicted_delay_mins ?? 0,
        proposed_action: proposedAction,
        notify_channel: "push",
        send_rider_alert: true,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["order-detail", id] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
  });

  if (detailQuery.isLoading) return <LoadingState label="Loading order telemetry..." />;
  if (detailQuery.isError) {
    return (
      <ErrorState
        message={extractApiError(detailQuery.error)}
        onRetry={() => detailQuery.refetch()}
      />
    );
  }

  const { order, restaurant, rider, prediction, resolution, notifications, rider_alerts, investigations } =
    detailQuery.data!;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link
            to="/orders"
            className="rounded-xl border border-slate-200 p-2 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-2xl font-bold">{order.order_code}</h2>
              <StatusBadge status={order.status} />
              {prediction && <RiskBadge tier={prediction.risk_tier} />}
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Customer: {order.customer_id} ({order.customer_membership_tier.toUpperCase()}) • Total: ₹
              {order.order_total.toFixed(2)}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => investigateMutation.mutate()}
            disabled={investigateMutation.isPending}
            className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-700 dark:hover:bg-slate-600"
          >
            <Bot className="h-4 w-4" />
            {investigateMutation.isPending ? "Investigating..." : "Run AI Investigation"}
          </button>

          {!resolution && (
            <button
              onClick={() =>
                executeMutation.mutate(
                  investigations[0]?.recommended_action ?? "partial_refund"
                )
              }
              disabled={executeMutation.isPending}
              className="inline-flex items-center gap-2 rounded-xl bg-brand-500 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-600 disabled:opacity-60"
            >
              <ShieldCheck className="h-4 w-4" />
              {executeMutation.isPending ? "Executing..." : "Execute Policy Resolution"}
            </button>
          )}
        </div>
      </div>

      {/* Telemetry Cards */}
      <div className="grid gap-4 md:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            PyTorch Risk Prediction
          </h3>
          {prediction ? (
            <div className="mt-3 space-y-2 text-sm">
              <div className="flex justify-between">
                <span>Predicted Delay</span>
                <span className="font-bold">{prediction.predicted_delay_mins.toFixed(1)} mins</span>
              </div>
              <div className="flex justify-between">
                <span>SLA Breach Probability</span>
                <span className="font-bold">{(prediction.sla_breach_prob * 100).toFixed(1)}%</span>
              </div>
              <div className="flex justify-between">
                <span>Promised vs Elapsed</span>
                <span>
                  {order.promised_time_mins}m / {order.elapsed_mins}m
                </span>
              </div>
            </div>
          ) : (
            <p className="mt-3 text-xs text-slate-500">No prediction recorded yet.</p>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Restaurant & Kitchen
          </h3>
          {restaurant ? (
            <div className="mt-3 space-y-2 text-sm">
              <div className="font-semibold">{restaurant.name}</div>
              <div className="flex justify-between">
                <span>Kitchen Load</span>
                <span>{(restaurant.current_kitchen_load * 100).toFixed(0)}%</span>
              </div>
              <div className="flex justify-between">
                <span>Active Kitchen Orders</span>
                <span>{restaurant.active_orders_count}</span>
              </div>
            </div>
          ) : (
            <p className="mt-3 text-xs text-slate-500">Unavailable</p>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Rider & Transit
          </h3>
          <div className="mt-3 space-y-2 text-sm">
            <div className="font-semibold">{rider ? rider.name : "Unassigned"}</div>
            <div className="flex justify-between">
              <span>Distance / Traffic</span>
              <span>
                {order.distance_km} km • Lvl {order.traffic_level}/5
              </span>
            </div>
            <div className="flex justify-between">
              <span>Weather</span>
              <span className="capitalize">{order.weather_condition.replaceAll("_", " ")}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Resolution & Investigations */}
      {resolution && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/50 p-5 dark:border-emerald-900/50 dark:bg-emerald-950/20">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold">Policy-Validated Resolution</h3>
            <StatusBadge status={resolution.status} />
          </div>
          <div className="mt-3 grid gap-3 text-sm sm:grid-cols-4">
            <div>
              <span className="text-xs text-slate-500">Approved Action</span>
              <div className="font-semibold capitalize">
                {resolution.approved_action.replaceAll("_", " ")}
              </div>
            </div>
            <div>
              <span className="text-xs text-slate-500">Refund Amount</span>
              <div className="font-semibold">₹{Number(resolution.refund_amount).toFixed(2)}</div>
            </div>
            <div>
              <span className="text-xs text-slate-500">Gold Credit</span>
              <div className="font-semibold">₹{Number(resolution.credit_amount).toFixed(2)}</div>
            </div>
            <div>
              <span className="text-xs text-slate-500">Transaction Ref</span>
              <div className="font-mono text-xs">{resolution.transaction_ref || "N/A"}</div>
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h3 className="mb-3 text-sm font-semibold">AI Investigations ({investigations.length})</h3>
          <div className="space-y-3">
            {investigations.length === 0 ? (
              <p className="text-xs text-slate-500">No investigations run for this order yet.</p>
            ) : (
              investigations.map((inv) => (
                <div
                  key={inv.id}
                  className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs dark:border-slate-800 dark:bg-slate-800/50"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">{inv.identified_issue}</span>
                    <StatusBadge status={inv.status} />
                  </div>
                  <p className="mt-1.5 text-slate-600 dark:text-slate-300">
                    {inv.investigation_summary}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h3 className="mb-3 text-sm font-semibold">
            Notifications ({notifications.length}) & Rider Alerts ({rider_alerts.length})
          </h3>
          <div className="space-y-2.5 text-xs">
            {notifications.map((n) => (
              <div
                key={`n-${n.id}`}
                className="rounded-xl border border-slate-100 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-800/50"
              >
                <div className="flex justify-between font-semibold">
                  <span>Customer ({n.channel.toUpperCase()})</span>
                  <StatusBadge status={n.status} />
                </div>
                <p className="mt-1 text-slate-600 dark:text-slate-300">{n.message}</p>
              </div>
            ))}
            {rider_alerts.map((a) => (
              <div
                key={`a-${a.id}`}
                className="rounded-xl border border-amber-200/70 bg-amber-50/50 p-3 dark:border-amber-900/40 dark:bg-amber-950/20"
              >
                <div className="flex justify-between font-semibold">
                  <span>Rider Alert ({a.urgency.toUpperCase()})</span>
                  <StatusBadge status={a.status} />
                </div>
                <p className="mt-1 text-slate-600 dark:text-slate-300">{a.suggested_action}</p>
              </div>
            ))}
            {notifications.length === 0 && rider_alerts.length === 0 && (
              <p className="text-slate-500">No notifications or rider alerts dispatched yet.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
