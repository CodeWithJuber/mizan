/** Queue: background work waiting for and running on workers, and a form to add a task. */
import { PageTitle } from "../app/PageTitle";
import { useState } from "react";
import { QueueDashboard } from "../components/QueueDashboard";
import { QueueTaskForm } from "../components/QueueTaskForm";
import { useApi } from "../hooks/useApi";

export default function QueuePage() {
  const api = useApi();
  // Bumped when a task is queued, so the list shows it at once.
  const [queued, setQueued] = useState(0);
  return (
    <div className="page-body space-y-4">
      <div>
        <PageTitle>Queue</PageTitle>
        <p className="page-description">
          Background tasks waiting or running on the server, retried when that is safe. Administrators only.
        </p>
      </div>
      <QueueTaskForm api={api} onQueued={() => setQueued((count) => count + 1)} />
      <QueueDashboard api={api} refreshKey={queued} />
    </div>
  );
}
