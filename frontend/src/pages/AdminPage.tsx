import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, ToggleLeft, ToggleRight } from "lucide-react";
import { extractApiError, orderPulseApi } from "../api/client";
import { StatusBadge } from "../components/ui/Badges";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/StateViews";

const ROLE_MATRIX: Array<{ role: string; capability: string }> = [
  { role: "Admin", capability: "Full access to operations features and administrative configuration." },
  { role: "Operations", capability: "Operational features only — no administrative configuration." },
];

export function AdminPage() {
  const queryClient = useQueryClient();

  const policiesQuery = useQuery({
    queryKey: ["policies"],
    queryFn: orderPulseApi.getPolicies,
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      orderPulseApi.updatePolicy(id, { is_active }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["policies"] });
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">Administration</h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Administrator-only controls for policy configuration and access roles.
        </p>
      </div>

      <div className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-500" />
        <div className="space-y-2">
          <h3 className="text-sm font-bold">Role access matrix</h3>
          <ul className="space-y-1 text-xs text-slate-600 dark:text-slate-300">
            {ROLE_MATRIX.map((row) => (
              <li key={row.role}>
                <span className="font-semibold">{row.role}:</span> {row.capability}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-sm font-semibold">Policy Rules</h3>
          {toggleMutation.isError && (
            <span className="text-xs font-medium text-rose-500">
              {extractApiError(toggleMutation.error)}
            </span>
          )}
        </div>

        {policiesQuery.isLoading && <LoadingState label="Loading policy rules..." />}
        {policiesQuery.isError && (
          <ErrorState
            message={extractApiError(policiesQuery.error)}
            onRetry={() => policiesQuery.refetch()}
          />
        )}
        {policiesQuery.data && policiesQuery.data.length === 0 && (
          <EmptyState
            title="No policy rules"
            subtitle="Seed the database to configure refund and escalation policies."
          />
        )}

        {policiesQuery.data && policiesQuery.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Policy</th>
                  <th className="py-2 pr-4">Category</th>
                  <th className="py-2 pr-4">Min Delay</th>
                  <th className="py-2 pr-4">Refund / Gold</th>
                  <th className="py-2 pr-4">Max Cap</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2">Active</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {policiesQuery.data.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2.5 pr-4 font-semibold">{p.name}</td>
                    <td className="py-2.5 pr-4 capitalize">
                      {p.complaint_category.replaceAll("_", " ")}
                    </td>
                    <td className="py-2.5 pr-4">{p.min_delay_mins}m</td>
                    <td className="py-2.5 pr-4">
                      {p.refund_percent}% / +{p.gold_bonus_percent}%
                    </td>
                    <td className="py-2.5 pr-4">₹{Number(p.max_refund_amount).toFixed(0)}</td>
                    <td className="py-2.5 pr-4">
                      <StatusBadge status={p.is_active ? "active" : "inactive"} />
                    </td>
                    <td className="py-2.5">
                      <button
                        onClick={() => toggleMutation.mutate({ id: p.id, is_active: !p.is_active })}
                        disabled={toggleMutation.isPending}
                        aria-label={p.is_active ? "Deactivate policy" : "Activate policy"}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold disabled:opacity-50 ${
                          p.is_active
                            ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                            : "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400"
                        }`}
                      >
                        {p.is_active ? (
                          <>
                            <ToggleRight className="h-4 w-4" /> On
                          </>
                        ) : (
                          <>
                            <ToggleLeft className="h-4 w-4" /> Off
                          </>
                        )}
                      </button>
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
