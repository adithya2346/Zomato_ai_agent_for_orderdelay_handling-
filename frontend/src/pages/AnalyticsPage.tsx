import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { extractApiError, orderPulseApi } from "../api/client";
import { ErrorState, LoadingState } from "../components/ui/StateViews";

export function AnalyticsPage() {
  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: orderPulseApi.getDashboardSummary,
  });

  const metricsQuery = useQuery({
    queryKey: ["model-metrics"],
    queryFn: orderPulseApi.getModelMetrics,
  });

  if (summaryQuery.isLoading || metricsQuery.isLoading) {
    return <LoadingState label="Loading analytics & ML metrics..." />;
  }
  if (summaryQuery.isError) {
    return <ErrorState message={extractApiError(summaryQuery.error)} />;
  }

  const summary = summaryQuery.data!;
  const metrics = metricsQuery.data;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">Analytics & PyTorch Model Performance</h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Restaurant kitchen load, rider speed, resolution breakdown, and synthetic ML evaluation metrics.
        </p>
      </div>

      {metrics && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold">PyTorch Dual-Head Model ({metrics.model_version})</h3>
            <span className="text-xs text-slate-500">
              {metrics.dataset.total_samples.toLocaleString()} synthetic records
            </span>
          </div>
          <p className="mt-1 text-xs text-amber-600 dark:text-amber-400">
            {metrics.prototype_disclaimer}
          </p>
          <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-6">
            <div>
              <div className="text-xs text-slate-400">Delay MAE</div>
              <div className="text-lg font-bold">{metrics.pytorch_model.regression.mae}m</div>
            </div>
            <div>
              <div className="text-xs text-slate-400">Delay R²</div>
              <div className="text-lg font-bold">{metrics.pytorch_model.regression.r2}</div>
            </div>
            <div>
              <div className="text-xs text-slate-400">Accuracy</div>
              <div className="text-lg font-bold">
                {(metrics.pytorch_model.classification.accuracy * 100).toFixed(1)}%
              </div>
            </div>
            <div>
              <div className="text-xs text-slate-400">F1 Score</div>
              <div className="text-lg font-bold">{metrics.pytorch_model.classification.f1_score}</div>
            </div>
            <div>
              <div className="text-xs text-slate-400">ROC-AUC</div>
              <div className="text-lg font-bold">{metrics.pytorch_model.classification.roc_auc}</div>
            </div>
            <div>
              <div className="text-xs text-slate-400">Brier Score</div>
              <div className="text-lg font-bold">{metrics.pytorch_model.classification.brier_score}</div>
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h3 className="mb-4 text-sm font-semibold">Restaurant Kitchen Load (%)</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={summary.charts.restaurant_performance}>
                <CartesianGrid strokeDasharray="3 3" strokeOpacity={0.15} />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="kitchen_load_pct" fill="#f97316" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <h3 className="mb-4 text-sm font-semibold">Rider Average Speed (km/h)</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={summary.charts.rider_performance}>
                <CartesianGrid strokeDasharray="3 3" strokeOpacity={0.15} />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="avg_speed_kmh" fill="#0ea5e9" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
