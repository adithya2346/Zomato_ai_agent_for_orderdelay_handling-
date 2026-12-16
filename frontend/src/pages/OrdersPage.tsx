import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpDown, PlusCircle, Search } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { extractApiError, orderPulseApi } from "../api/client";
import { RiskBadge, StatusBadge } from "../components/ui/Badges";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/StateViews";

export function OrdersPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);

  const ordersQuery = useQuery({
    queryKey: ["orders", search, statusFilter, riskFilter, sortBy, sortDir, page],
    queryFn: () =>
      orderPulseApi.getOrders({
        search: search || undefined,
        status: statusFilter || undefined,
        risk_tier: riskFilter || undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
        page,
        page_size: 12,
      }),
  });

  const simulateMutation = useMutation({
    mutationFn: () => orderPulseApi.simulateOrders(5, true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
  });

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setSortDir("desc");
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Live Order Monitoring</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Click any order to inspect telemetry, run AI investigation, or execute policy resolutions.
          </p>
        </div>
        <button
          onClick={() => simulateMutation.mutate()}
          disabled={simulateMutation.isPending}
          className="inline-flex items-center gap-2 rounded-xl bg-brand-500 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-60"
        >
          <PlusCircle className="h-4 w-4" />
          {simulateMutation.isPending ? "Simulating..." : "Simulate High-Risk Orders"}
        </button>
      </div>

      {/* Filters */}
      <div className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900 md:grid-cols-4">
        <div className="relative md:col-span-2">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search order code, customer, restaurant, or rider..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-800"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="">All Statuses</option>
          <option value="placed">Placed</option>
          <option value="preparing">Preparing</option>
          <option value="in_transit">In Transit</option>
          <option value="delayed">Delayed</option>
          <option value="delivered">Delivered</option>
          <option value="cancelled">Cancelled</option>
        </select>
        <select
          value={riskFilter}
          onChange={(e) => {
            setRiskFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm outline-none focus:border-brand-500 dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="">All Risk Levels</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
          <option value="critical">Critical</option>
        </select>
      </div>

      {ordersQuery.isLoading && <LoadingState label="Fetching live orders..." />}
      {ordersQuery.isError && (
        <ErrorState
          message={extractApiError(ordersQuery.error)}
          onRetry={() => ordersQuery.refetch()}
        />
      )}

      {ordersQuery.data && ordersQuery.data.items.length === 0 && (
        <EmptyState
          title="No matching orders"
          subtitle="Adjust filters or simulate new orders to populate the feed."
        />
      )}

      {ordersQuery.data && ordersQuery.data.items.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/60 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-3">Order ID</th>
                  <th className="px-4 py-3">Restaurant</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3">Rider</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">
                    <button
                      onClick={() => toggleSort("predicted_delay_mins")}
                      className="inline-flex items-center gap-1 font-semibold hover:text-slate-900 dark:hover:text-white"
                    >
                      Pred. Delay <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="px-4 py-3">
                    <button
                      onClick={() => toggleSort("sla_breach_prob")}
                      className="inline-flex items-center gap-1 font-semibold hover:text-slate-900 dark:hover:text-white"
                    >
                      Late Prob. <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="px-4 py-3">Risk Level</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {ordersQuery.data.items.map((o) => (
                  <tr
                    key={o.id}
                    onClick={() => navigate(`/orders/${o.id}`)}
                    className="cursor-pointer transition hover:bg-slate-50 dark:hover:bg-slate-800/50"
                  >
                    <td className="px-4 py-3 font-semibold text-brand-500">
                      {o.order_code}
                      {o.is_gold_member && (
                        <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800 dark:bg-amber-900/50 dark:text-amber-300">
                          GOLD
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3">{o.restaurant_name}</td>
                    <td className="px-4 py-3 font-mono text-xs">{o.customer_id}</td>
                    <td className="px-4 py-3">{o.rider_name}</td>
                    <td className="px-4 py-3">
                      <StatusBadge status={o.status} />
                    </td>
                    <td className="px-4 py-3 font-medium">{o.predicted_delay_mins.toFixed(1)} min</td>
                    <td className="px-4 py-3 font-medium">
                      {(o.sla_breach_prob * 100).toFixed(1)}%
                    </td>
                    <td className="px-4 py-3">
                      <RiskBadge tier={o.risk_tier} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
            <span>
              Page {ordersQuery.data.page} of {ordersQuery.data.total_pages} ({ordersQuery.data.total} orders)
            </span>
            <div className="flex gap-2">
              <button
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="rounded-lg border border-slate-200 px-3 py-1 font-medium disabled:opacity-40 dark:border-slate-700"
              >
                Previous
              </button>
              <button
                disabled={page >= ordersQuery.data.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-lg border border-slate-200 px-3 py-1 font-medium disabled:opacity-40 dark:border-slate-700"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
