/** /code is the coding home; /code/:projectId opens one project beside its chat. */
import { useParams } from "react-router-dom";
import CodeHome from "./CodeHome";
import ProjectView from "./ProjectView";

export default function CodePage() {
  const { projectId } = useParams();
  return projectId ? <ProjectView key={projectId} projectId={projectId} /> : <CodeHome />;
}
