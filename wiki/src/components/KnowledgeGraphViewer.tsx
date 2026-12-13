import { KnowledgeGraphViewer as SharedViewer, type KGData } from "@aivenir/knowledge-graph";
import { t } from "../lib/labels";

export default function KnowledgeGraphViewer({data}: {data: KGData}) {
  return <SharedViewer data={data} translate={t} />;
}
