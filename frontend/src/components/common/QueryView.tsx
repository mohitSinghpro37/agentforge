import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { ErrorState, Spinner } from "@/components/ui/feedback";

/** Renders loading / error states for a query, and the children once data is available. */
export function QueryView<T>({ query, children, loading }: { query: UseQueryResult<T, Error>; children: (data: T) => ReactNode; loading?: ReactNode }) {
  if (query.isPending) return <>{loading ?? <Spinner />}</>;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <>{children(query.data as T)}</>;
}
