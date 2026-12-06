import { useQuery } from "@tanstack/react-query";
import { Activity, Database, Radio, RefreshCw } from "lucide-react";
import { readSystemStatus } from "./api";

const checks = [
  { key: "api", label: "API", icon: Activity, passing: "Online" },
  {
    key: "database",
    label: "Database & PostGIS",
    icon: Database,
    passing: "Ready",
  },
] as const;

export default function SystemStatus() {
  const { data, dataUpdatedAt, isFetching, refetch } = useQuery({
    queryKey: ["system-status"],
    queryFn: ({ signal }) => readSystemStatus(signal),
    refetchInterval: 15_000,
  });

  return (
    <aside className="status-panel" aria-labelledby="system-title">
      <header className="panel-header">
        <h2 id="system-title">System status</h2>
        <button
          type="button"
          className="icon-button"
          aria-label="Refresh system status"
          disabled={isFetching}
          onClick={() => void refetch()}
        >
          <RefreshCw size={16} aria-hidden="true" />
        </button>
      </header>
      <div className="status-checks" aria-live="polite">
        {checks.map(({ key, label, icon: Icon, passing }) => {
          const available = data?.[key];
          return (
            <div className="status-row" key={key}>
              <Icon size={16} aria-hidden="true" />
              <span>{label}</span>
              <strong
                className={`check-value ${available === true ? "good" : available === false ? "warning" : ""}`}
              >
                <span aria-hidden="true" />
                {available === undefined
                  ? "Checking"
                  : available
                    ? passing
                    : "Unavailable"}
              </strong>
            </div>
          );
        })}
      </div>
      {dataUpdatedAt > 0 && (
        <p className="last-checked">
          Checked{" "}
          {new Intl.DateTimeFormat("en-GB", {
            timeStyle: "medium",
            timeZone: "UTC",
          }).format(dataUpdatedAt)}{" "}
          UTC
        </p>
      )}
      <section className="feed-status" aria-labelledby="feeds-title">
        <h3 id="feeds-title">
          <Radio size={16} aria-hidden="true" /> Data feeds
        </h3>
        <p>No feeds configured</p>
      </section>
    </aside>
  );
}
