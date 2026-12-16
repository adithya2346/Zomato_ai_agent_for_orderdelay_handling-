import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Bot,
  Clock,
  IndianRupee,
  Package,
  PlusCircle,
  ShieldAlert,
  Truck,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { extractApiError, orderPulseApi } from "../api/client";
import { RiskBadge, StatusBadge } from "../components/ui/Badges";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/StateViews";

const RISK_COLORS: Record<string, string> = {
  Low: "#10b981",
  Medium: "#f59e0b",
  High: "#f97316",
  Critical: "#e23744",
};

export function DashboardPage() {
  const queryClient = useQueryClient();

  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: orderPulseApi.getDashboardSummary,
  });

  const simulateMutation = useMutation({
    mutationFn: () => orderPulseApi.simulateOrders(5, false),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      queryClient.invalidateQueries({ queryKey: ["orders"] });
    },
  });

  if (summaryQuery.isLoading) return <LoadingState label="Loading OrderPulse overview..." />;
  if (summaryQuery.isError) {
    return (
      <ErrorState
        message={extractApiError(summaryQuery.error)}
        onRetry={() => summaryQuery.refetch()}
      />
    );
  }

  const data = summaryQuery.data!;
  const kpis = [
    { label: "Total Orders", value: kpisValue(data.kpis.total_orders), icon: Package },
    { label: "Active Orders", value: kpisValue(data.kpis.active_orders), icon: Truck },
    { label: "Delayed Orders", value: kpisValue(data.kpis.delayed_orders), icon: Clock },
    { label: "High-Risk Orders", value: kpisValue(data.kpis.high_risk_orders), icon: AlertCircle },
    {
      label: "Refunds & Credits",
      value: `₹${(data.kpis.total_refunds + data.kpis.total_credits).toFixed(0)}`,
      icon: IndianRupee,
    },
    { label: "AI Investigations", value: kpisValue(data.kpis.total_investigations), icon: Bot },
    {
      label: "Pending Escalations",
      value: kpisValue(data.kpis.pending_escalations),
      icon: ShieldAlert,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Operations Overview</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Real-time delivery risk telemetry, PyTorch predictions, and autonomous resolutions.
          </p>
        </div>

        <button
          onClick={() => simulateMutation.mutate()}
          disabled={simulateMutation.isPending}
          className="inline-flex items-center gap-2 rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-brand-600 disabled:opacity-60"
        >
          <PlusCircle className="h-4 w-4" />
          {simulateMutation.isPending ? "Simulating..." : "Simulate 5 Live Orders"}
        </button>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 xl:grid-cols-7">
        {kpis.map(({ label, value, icon: Icon }) => (
          <div
            key={label}
            className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900"
          >
            <div className="flex items-center justify-between text-slate-500 dark:text-slate-400">
              <span className="text-xs font-medium">{label}</span>
              <Icon className="h-4 w-4 text-brand-500" />
            </div>
            <div className="mt-2 text-2xl font-bold tracking-tight">{value}</div>
          </div>
        ))}
      </div>

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h3 className="text-sm font-semibold">Delivery Delay Distribution</h3>
          <p className="mb-4 text-xs text-slate-500 dark:text-slate-400">
            Predicted or elapsed delay buckets across all orders
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.charts.delay_distribution}>
                <CartesianGrid strokeDasharray="3 3" strokeOpacity={0.15} />
                <XAxis dataKey="bucket" tick={{ fontSize: 12 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#e23744" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h3 className="text-sm font-semibold">Order Risk Tier Breakdown</h3>
          <p className="mb-4 text-xs text-slate-500 dark:text-slate-400">
            PyTorch SLA breach risk classification
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.charts.risk_distribution}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={55}
                  outerRadius={90}
                  paddingAngle={3}
                >
                  {data.charts.risk_distribution.map((entry) => (
                    <Cell
                      key={entry.name}
                      fill={RISK_COLORS[entry.name] || "#64748b"}
                    />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Recent Orders */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold">Recent Order Activity</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Latest orders scored by the delivery risk model
            </p>
          </div>
          <Link
            to="/orders"
            className="text-xs font-semibold text-brand-500 hover:text-brand-600"
          >
            View all orders →
          </Link>
        </div>

        {data.recent_orders.length === 0 ? (
          <EmptyState
            title="No orders in database yet"
            subtitle="Click 'Simulate 5 Live Orders' above to generate and score orders."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
                <tr>
                  <th className="py-2.5 pr-4">Order</th>
                  <th className="py-2.5 pr-4">Restaurant</th>
                  <th className="py-2.5 pr-4">Status</th>
                  <th className="py-2.5 pr-4">Pred. Delay</th>
                  <th className="py-2.5 pr-4">Breach Prob.</th>
                  <th className="py-2.5">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.recent_orders.map((o) => (
                  <tr key={o.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                    <td className="py-3 pr-4 font-semibold">
                      <Link to={`/orders/${o.id}`} className="text-brand-500 hover:underline">
                        {o.order_code}
                      </Link>
                    </td>
                    <td className="py-3 pr-4">{o.restaurant_name}</td>
                    <td className="py-3 pr-4">
                      <StatusBadge status={o.status} />
                    </td>
                    <td className="py-3 pr-4">{o.predicted_delay_mins.toFixed(1)} min</td>
                    <td className="py-3 pr-4">{(o.sla_breach_prob * 100).toFixed(1)}%</td>
                    <td className="py-3">
                      <RiskBadge tier={o.risk_tier} />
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

function kpisValue(n: number): string {
  return n.toLocaleString();
}
