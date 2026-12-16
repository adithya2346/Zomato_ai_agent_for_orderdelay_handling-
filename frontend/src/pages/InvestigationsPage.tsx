import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCircle2, ShieldAlert, Sparkles } from "lucide-react";
import { extractApiError, orderPulseApi } from "../api/client";
import { RiskBadge, StatusBadge } from "../components/ui/Badges";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/StateViews";
import type { InvestigationItem } from "../types/api";

export function InvestigationsPage() {
  const queryClient = useQueryClient();
  const [selectedOrderId, setSelectedOrderId] = useState<string>("");
  const [category, setCategory] = useState<string>("delivery_delay");
  const [severity, setSeverity] = useState<"low" | "medium" | "high" | "critical">("medium");
  const [description, setDescription] = useState<string>("");
  const [activeResult, setActiveResult] = useState<InvestigationItem | null>(null);

  const ordersQuery = useQuery({
    queryKey: ["orders-for-agent"],
    queryFn: () => orderPulseApi.getOrders({ page: 1, page_size: 50 }),
  });

  const historyQuery = useQuery({
    queryKey: ["investigations-history"],
    queryFn: () => orderPulseApi.getInvestigations(),
  });

  const investigateMutation = useMutation({
    mutationFn: () =>
      orderPulseApi.investigateOrder({
        order_id: Number(selectedOrderId),
        complaint_category: category || undefined,
        complaint_description: description.trim() || undefined,
        complaint_severity: severity,
      }),
    onSuccess: (res) => {
      setActiveResult(res);
      queryClient.invalidateQueries({ queryKey: ["investigations-history"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
  });

  const displayed = activeResult || historyQuery.data?.[0] || null;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">AI Investigation Console</h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Investigate delayed orders and customer complaints using DB telemetry, ML risk, and deterministic policy validation.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        {/* Trigger Form */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (selectedOrderId) investigateMutation.mutate();
          }}
          className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900 lg:col-span-2"
        >
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Bot className="h-4 w-4 text-brand-500" />
            <span>New Investigation</span>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              Select Order
            </label>
            <select
              required
              value={selectedOrderId}
              onChange={(e) => setSelectedOrderId(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="">Choose an order...</option>
              {ordersQuery.data?.items.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.order_code} — {o.restaurant_name} ({o.status})
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Complaint Category
              </label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="delivery_delay">Delivery Delay</option>
                <option value="missing_items">Missing Items</option>
                <option value="incorrect_items">Incorrect Items</option>
                <option value="cancelled_order">Cancelled Order</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Severity
              </label>
              <select
                value={severity}
                onChange={(e) => setSeverity(e.target.value as typeof severity)}
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              Customer Complaint (Optional)
            </label>
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="e.g., Order is 25 minutes late and rider hasn't moved..."
              className="w-full rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-800"
            />
          </div>

          {investigateMutation.isError && (
            <p className="text-xs font-medium text-rose-500">
              {extractApiError(investigateMutation.error)}
            </p>
          )}

          <button
            type="submit"
            disabled={!selectedOrderId || investigateMutation.isPending}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-50"
          >
            <Sparkles className="h-4 w-4" />
            {investigateMutation.isPending ? "Running AI Investigation..." : "Investigate Order"}
          </button>
        </form>

        {/* Active Investigation Output */}
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900 lg:col-span-3">
          {!displayed ? (
            <EmptyState
              title="No investigation selected"
              subtitle="Select an order on the left and click 'Investigate Order' to view structured AI findings."
            />
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3 dark:border-slate-800">
                <div>
                  <div className="text-xs text-slate-500">Investigation #{displayed.id} • Order #{displayed.order_id}</div>
                  <h3 className="text-lg font-bold capitalize">
                    {displayed.identified_issue.replaceAll("_", " ")}
                  </h3>
                </div>
                <div className="flex items-center gap-2">
                  <RiskBadge tier={displayed.risk_level} />
                  <StatusBadge status={displayed.status} />
                </div>
              </div>

              <p className="text-sm text-slate-700 dark:text-slate-300">
                {displayed.investigation_summary}
              </p>

              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Supporting Evidence
                </h4>
                <ul className="space-y-1.5 text-xs text-slate-600 dark:text-slate-300">
                  {displayed.supporting_evidence.map((ev, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" />
                      <span>{ev}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="grid gap-3 rounded-xl bg-slate-50 p-4 text-xs dark:bg-slate-800/60 sm:grid-cols-4">
                <div>
                  <span className="text-slate-400">Recommended Action</span>
                  <div className="mt-0.5 font-bold capitalize">
                    {displayed.recommended_action.replaceAll("_", " ")}
                  </div>
                </div>
                <div>
                  <span className="text-slate-400">Refund / Credit</span>
                  <div className="mt-0.5 font-bold">
                    ₹{Number(displayed.recommended_refund_amount).toFixed(0)} / ₹
                    {Number(displayed.recommended_credit_amount).toFixed(0)}
                  </div>
                </div>
                <div>
                  <span className="text-slate-400">Confidence Score</span>
                  <div className="mt-0.5 font-bold">{(displayed.confidence_score * 100).toFixed(0)}%</div>
                </div>
                <div>
                  <span className="text-slate-400">Human Escalation</span>
                  <div className="mt-0.5 flex items-center gap-1 font-bold">
                    {displayed.requires_human_escalation ? (
                      <>
                        <ShieldAlert className="h-3.5 w-3.5 text-rose-500" /> Required
                      </>
                    ) : (
                      "Not Required"
                    )}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                <span>Policy Engine: {displayed.policy_reason}</span>
                <span>Provider: {displayed.llm_provider_used}</span>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Investigation History */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <h3 className="mb-3 text-sm font-semibold">Investigation History</h3>
        {historyQuery.isLoading && <LoadingState label="Loading investigation history..." />}
        {historyQuery.isError && <ErrorState message={extractApiError(historyQuery.error)} />}
        {historyQuery.data && historyQuery.data.length === 0 && (
          <EmptyState title="No investigations yet" subtitle="Run your first AI investigation above." />
        )}
        {historyQuery.data && historyQuery.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
                <tr>
                  <th className="py-2 pr-4">ID</th>
                  <th className="py-2 pr-4">Order</th>
                  <th className="py-2 pr-4">Identified Issue</th>
                  <th className="py-2 pr-4">Risk</th>
                  <th className="py-2 pr-4">Action</th>
                  <th className="py-2 pr-4">Confidence</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {historyQuery.data.map((inv) => (
                  <tr
                    key={inv.id}
                    onClick={() => setActiveResult(inv)}
                    className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50"
                  >
                    <td className="py-2.5 pr-4 font-semibold">#{inv.id}</td>
                    <td className="py-2.5 pr-4">Order #{inv.order_id}</td>
                    <td className="py-2.5 pr-4 capitalize">
                      {inv.identified_issue.replaceAll("_", " ")}
                    </td>
                    <td className="py-2.5 pr-4">
                      <RiskBadge tier={inv.risk_level} />
                    </td>
                    <td className="py-2.5 pr-4 capitalize">
                      {inv.recommended_action.replaceAll("_", " ")}
                    </td>
                    <td className="py-2.5 pr-4">{(inv.confidence_score * 100).toFixed(0)}%</td>
                    <td className="py-2.5">
                      <StatusBadge status={inv.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
