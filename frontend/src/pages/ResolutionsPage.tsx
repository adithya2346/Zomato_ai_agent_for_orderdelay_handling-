import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Check, ShieldAlert, Truck, X } from "lucide-react";
import { extractApiError, orderPulseApi } from "../api/client";
import { StatusBadge } from "../components/ui/Badges";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/StateViews";

type TabKey = "resolutions" | "escalations" | "notifications" | "rider_alerts" | "policies";

export function ResolutionsPage() {
  const [tab, setTab] = useState<TabKey>("resolutions");
  const queryClient = useQueryClient();

  const resolutionsQuery = useQuery({
    queryKey: ["resolution-history"],
    queryFn: orderPulseApi.getResolutionHistory,
  });

  const escalationsQuery = useQuery({
    queryKey: ["escalations"],
    queryFn: () => orderPulseApi.getEscalations(),
  });

  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: orderPulseApi.getDashboardSummary,
  });

  const policiesQuery = useQuery({
    queryKey: ["policies"],
    queryFn: orderPulseApi.getPolicies,
  });

  const decideMutation = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: "approved" | "rejected" }) =>
      orderPulseApi.decideEscalation(id, decision, `Reviewed in console: ${decision}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["escalations"] });
      queryClient.invalidateQueries({ queryKey: ["resolution-history"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
  });

  const tabs: Array<{ key: TabKey; label: string }> = [
    { key: "resolutions", label: "Resolutions & Refunds" },
    { key: "escalations", label: "Pending Escalations" },
    { key: "notifications", label: "Customer Notifications" },
    { key: "rider_alerts", label: "Rider Alerts" },
    { key: "policies", label: "Policy Rules" },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">Resolution & Safety Management</h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Audit simulated refunds, Gold credits, human escalations, notifications, and deterministic policy rules.
        </p>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3 dark:border-slate-800">
        {tabs.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              tab === t.key
                ? "bg-brand-500 text-white"
                : "bg-white text-slate-600 hover:bg-slate-100 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "resolutions" && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          {resolutionsQuery.isLoading && <LoadingState />}
          {resolutionsQuery.isError && <ErrorState message={extractApiError(resolutionsQuery.error)} />}
          {resolutionsQuery.data && resolutionsQuery.data.length === 0 && (
            <EmptyState title="No resolutions executed" subtitle="Execute a resolution from an order detail page." />
          )}
          {resolutionsQuery.data && resolutionsQuery.data.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs text-slate-500 dark:border-slate-800">
                  <tr>
                    <th className="py-2 pr-4">Order</th>
                    <th className="py-2 pr-4">Approved Action</th>
                    <th className="py-2 pr-4">Refund</th>
                    <th className="py-2 pr-4">Credit</th>
                    <th className="py-2 pr-4">Transaction Ref</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {resolutionsQuery.data.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2.5 pr-4 font-semibold">Order #{r.order_id}</td>
                      <td className="py-2.5 pr-4 capitalize">{r.approved_action.replaceAll("_", " ")}</td>
                      <td className="py-2.5 pr-4">₹{Number(r.refund_amount).toFixed(2)}</td>
                      <td className="py-2.5 pr-4">₹{Number(r.credit_amount).toFixed(2)}</td>
                      <td className="py-2.5 pr-4 font-mono text-xs">{r.transaction_ref || "—"}</td>
                      <td className="py-2.5">
                        <StatusBadge status={r.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "escalations" && (
        <div className="space-y-3">
          {escalationsQuery.isLoading && <LoadingState />}
          {escalationsQuery.isError && <ErrorState message={extractApiError(escalationsQuery.error)} />}
          {escalationsQuery.data && escalationsQuery.data.length === 0 && (
            <EmptyState title="No escalations" subtitle="All orders are within automated policy limits." />
          )}
          {escalationsQuery.data?.map((e) => (
            <div
              key={e.id}
              className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 sm:flex-row sm:items-center"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-rose-500" />
                  <span className="font-bold">{e.order_code}</span>
                  <StatusBadge status={e.decision} />
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-300">{e.reason}</p>
              </div>
              {e.decision === "pending" && (
                <div className="flex gap-2">
                  <button
                    onClick={() => decideMutation.mutate({ id: e.id, decision: "approved" })}
                    disabled={decideMutation.isPending}
                    className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    <Check className="h-3.5 w-3.5" /> Approve
                  </button>
                  <button
                    onClick={() => decideMutation.mutate({ id: e.id, decision: "rejected" })}
                    disabled={decideMutation.isPending}
                    className="inline-flex items-center gap-1 rounded-xl bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                  >
                    <X className="h-3.5 w-3.5" /> Reject
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === "notifications" && (
        <div className="space-y-3">
          {summaryQuery.data?.recent_notifications.length === 0 ? (
            <EmptyState title="No notifications yet" subtitle="Customer notifications appear here when resolutions execute." />
          ) : (
            summaryQuery.data?.recent_notifications.map((n) => (
              <div
                key={n.id}
                className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm dark:border-slate-800 dark:bg-slate-900"
              >
                <Bell className="mt-0.5 h-4 w-4 text-brand-500" />
                <div className="flex-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold">
                      Order #{n.order_id} • {n.channel.toUpperCase()} → {n.recipient_id}
                    </span>
                    <StatusBadge status={n.status} />
                  </div>
                  <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">{n.message}</p>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "rider_alerts" && (
        <div className="space-y-3">
          {summaryQuery.data?.recent_rider_alerts.length === 0 ? (
            <EmptyState title="No rider alerts yet" subtitle="Rider re-routing alerts appear here." />
          ) : (
            summaryQuery.data?.recent_rider_alerts.map((a) => (
              <div
                key={a.id}
                className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm dark:border-slate-800 dark:bg-slate-900"
              >
                <Truck className="mt-0.5 h-4 w-4 text-amber-500" />
                <div className="flex-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold">
                      Order #{a.order_id} • Rider #{a.rider_id} • Urgency: {a.urgency.toUpperCase()}
                    </span>
                    <StatusBadge status={a.status} />
                  </div>
                  <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">{a.suggested_action}</p>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "policies" && (
        <div className="grid gap-4 md:grid-cols-2">
          {policiesQuery.data?.map((p) => (
            <div
              key={p.id}
              className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-bold">{p.name}</h4>
                <StatusBadge status={p.is_active ? "active" : "inactive"} />
              </div>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{p.description}</p>
              <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
                <div>
                  <span className="text-slate-400">Min Delay</span>
                  <div className="font-semibold">{p.min_delay_mins}m</div>
                </div>
                <div>
                  <span className="text-slate-400">Refund / Gold</span>
                  <div className="font-semibold">
                    {p.refund_percent}% / +{p.gold_bonus_percent}%
                  </div>
                </div>
                <div>
                  <span className="text-slate-400">Max Cap</span>
                  <div className="font-semibold">₹{Number(p.max_refund_amount).toFixed(0)}</div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
