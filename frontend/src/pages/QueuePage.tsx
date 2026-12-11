/** Queue: background work waiting for and running on workers, and a form to add a task. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { QueueDashboard } from "../components/QueueDashboard";
import { QueueTaskForm } from "../components/QueueTaskForm";
import { useApi } from "../hooks/useApi";

export default function QueuePage() {
  const api = useApi();
  // Bumped when a task is queued, so the list shows it at once.
  const [queued, setQueued] = useState(0);
  return (
    <div className="page-body space-y-4">
      <QueueTaskForm api={api} onQueued={() => setQueued((count) => count + 1)} />
      <QueueDashboard api={api} refreshKey={queued} />
      <p className="text-sm text-muted-foreground">
        A wide research run works here too, one item at a time: follow its table in{" "}
        <Link to="/research/wide" className="text-brand underline-offset-4 hover:underline focus-ring">Research → Wide research</Link>.
      </p>
    </div>
  );
}
