import type { ReactNode } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { ShieldX } from "lucide-react";
import { useAuth } from "./AuthContext";
import { LoadingState } from "../components/ui/StateViews";
import type { UserRole } from "../types/api";

/** Gates a route subtree behind a valid session, redirecting to /login otherwise. */
export function ProtectedRoute() {
  const { status } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return (
      <div className="mx-auto max-w-md p-10">
        <LoadingState label="Verifying session..." />
      </div>
    );
  }

  if (status === "unauthenticated") {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
}

/** Renders an access-denied view when the current user lacks one of the roles. */
export function RequireRole({
  roles,
  children,
}: {
  roles: readonly UserRole[];
  children: ReactNode;
}) {
  const { hasRole } = useAuth();

  if (!hasRole(roles)) {
    return <AccessDenied />;
  }
  return <>{children}</>;
}

function AccessDenied() {
  return (
    <div className="mx-auto flex max-w-lg flex-col items-center justify-center rounded-2xl border border-rose-200 bg-rose-50/70 p-10 text-center dark:border-rose-900/60 dark:bg-rose-950/30">
      <ShieldX className="h-8 w-8 text-rose-500" />
      <h2 className="mt-3 text-lg font-bold text-rose-800 dark:text-rose-200">
        Access denied
      </h2>
      <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
        Your account does not have permission to view this administrative area.
        Contact an administrator if you believe this is a mistake.
      </p>
    </div>
  );
}
