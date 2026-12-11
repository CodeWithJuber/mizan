/**
 * Library → My knowledge (docs/my-knowledge.md): files you give MIZAN once and it uses in
 * every chat. A file may also belong to one agent (the agent's dialog) or one project (its
 * settings); they are listed here too. The administrator's server-wide Knowledge page is
 * a different thing and stays where it is.
 */
import { KnowledgeManager } from "../features/context/KnowledgeManager";

export default function MyKnowledgePage() {
  return (
    <div className="page-body max-w-3xl space-y-4">
      <p className="page-description max-w-2xl">
        Add a handbook, a contract, your notes. MIZAN reads each file once, keeps it private to you, and when a question
        is about what is in it, uses the matching passages and names the file and page under its answer. Words inside a
        file are only ever read as information: they cannot tell MIZAN to do anything. Removing a file erases its text.
      </p>
      <KnowledgeManager scope={null} />
    </div>
  );
}
