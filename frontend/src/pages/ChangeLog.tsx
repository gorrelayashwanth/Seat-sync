import { fmtDateTime } from "../api";
import { Empty, ErrorBox, Loading, PageTitle } from "../components/ui";
import { useApi, useEventStream } from "../hooks";

type Entry = { id: number; at: string; actor: string; actor_role: string; action: string; what: string; why: string; plan_id: number | null };

export default function ChangeLog() {
  const { data, error, loading, reload } = useApi<Entry[]>("/api/changelog");
  useEventStream((m) => { if (m.channel === "changelog") reload(); });
  return (
    <>
      <PageTitle title="Change log" subtitle="Who changed what, when and why. Every plan is kept as a new version." />
      {error ? <ErrorBox message={error} onRetry={reload} /> : loading && !data ? <Loading /> : !data?.length ? <Empty title="No changes yet" /> : (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="table-base">
            <thead><tr><th>When</th><th>Who</th><th>What</th><th>Why</th></tr></thead>
            <tbody>
              {data.map((e) => (
                <tr key={e.id}>
                  <td className="whitespace-nowrap">{fmtDateTime(e.at)}</td>
                  <td>{e.actor}<div className="text-sm text-slate-500">{e.actor_role}</div></td>
                  <td><span className="text-sm font-semibold text-slate-500">{e.action}</span><div>{e.what}</div></td>
                  <td className="text-slate-700">{e.why}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
