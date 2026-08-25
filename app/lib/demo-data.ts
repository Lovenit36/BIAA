import type { ChatResult, ImpactResult, WorkspaceSnapshot } from "./types";

export const demoSnapshot: WorkspaceSnapshot = {
  workspace_id: "demo-marketing",
  nodes: [
    { id: "cloud-analytics", label: "Cloud Analytics", type: "Product", detail: "€1.2M quarterly revenue", source_ids: ["catalog-json", "feedback-pdf"] },
    { id: "summer-launch", label: "Summer Launch", type: "Campaign", detail: "23.4% CTR", source_ids: ["marketing-pdf", "campaign-csv"] },
    { id: "paid-search", label: "Paid Search", type: "Campaign", detail: "CPA increased 18% QoQ", source_ids: ["campaign-csv"] },
    { id: "revenue-1-2m", label: "€1.2M Revenue", type: "Metric", detail: "Quarterly product revenue", source_ids: ["catalog-json"] },
    { id: "cloud-team", label: "18 Employees", type: "People", detail: "Assigned to Cloud Analytics", source_ids: ["catalog-json"] },
    { id: "emea", label: "EMEA", type: "Region", detail: "Demand accelerating", source_ids: ["catalog-json", "feedback-pdf"] },
    { id: "enterprise-customers", label: "Enterprise Customers", type: "Customers", detail: "Primary customer segment", source_ids: ["catalog-json"] },
    { id: "integrations", label: "Partner Integrations", type: "Capability", detail: "Requested by EMEA customers", source_ids: ["feedback-pdf"] },
    { id: "partner-operations", label: "Partner Operations", type: "Team", detail: "Owns integration delivery", source_ids: ["feedback-pdf"] },
  ],
  edges: [
    { id: "e1", source: "summer-launch", target: "cloud-analytics", type: "PROMOTES", evidence: "Summer Launch promoted Cloud Analytics.", source_ids: ["marketing-pdf"] },
    { id: "e2", source: "paid-search", target: "cloud-analytics", type: "DRIVES_TRAFFIC_TO", evidence: "Paid Search drives discovery of Cloud Analytics.", source_ids: ["campaign-csv"] },
    { id: "e3", source: "cloud-analytics", target: "revenue-1-2m", type: "GENERATES", evidence: "Cloud Analytics represents €1.2M in quarterly revenue.", source_ids: ["catalog-json"] },
    { id: "e4", source: "cloud-analytics", target: "cloud-team", type: "SUPPORTED_BY", evidence: "18 employees are assigned to Cloud Analytics.", source_ids: ["catalog-json"] },
    { id: "e5", source: "emea", target: "cloud-analytics", type: "DEMANDS", evidence: "EMEA demand for Cloud Analytics is accelerating.", source_ids: ["feedback-pdf"] },
    { id: "e6", source: "cloud-analytics", target: "enterprise-customers", type: "SERVES", evidence: "Cloud Analytics serves enterprise customers.", source_ids: ["catalog-json"] },
    { id: "e7", source: "cloud-analytics", target: "integrations", type: "DEPENDS_ON", evidence: "Cloud Analytics depends on partner integrations requested by customers.", source_ids: ["feedback-pdf"] },
    { id: "e8", source: "integrations", target: "partner-operations", type: "OWNED_BY", evidence: "Partner Operations owns integration delivery.", source_ids: ["feedback-pdf"] },
  ],
  sources: [
    { id: "marketing-pdf", name: "marketing-report-q2.pdf", mime_type: "application/pdf", page: 12, pages: [12], chunk_count: 1, excerpt: "Summer Launch generated the highest engagement during Q2, with a click-through rate of 23.4%." },
    { id: "campaign-csv", name: "campaign-performance.csv", mime_type: "text/csv", page: null, pages: [], chunk_count: 1, excerpt: "Paid Search CPA increased by 18% quarter over quarter while conversions remained stable." },
    { id: "catalog-json", name: "product-catalog.json", mime_type: "application/json", page: null, pages: [], chunk_count: 1, excerpt: "Cloud Analytics is active in EMEA and the North America enterprise segment." },
    { id: "feedback-pdf", name: "customer-feedback.pdf", mime_type: "application/pdf", page: 8, pages: [8], chunk_count: 1, excerpt: "EMEA customers reported rising demand for Cloud Analytics integrations." },
  ],
  insights: [
    { kind: "insight", title: "Summer Launch leads engagement", description: "23.4% CTR and 4,912 conversions make it the strongest connected campaign signal.", supporting_sources: 2, relationships: 3 },
    { kind: "risk", title: "Paid acquisition cost is rising", description: "Paid search CPA increased 18% quarter over quarter without matching conversion growth.", supporting_sources: 1, relationships: 2 },
    { kind: "opportunity", title: "EMEA demand is accelerating", description: "Cloud Analytics engagement increased 28%, supported by product and customer signals.", supporting_sources: 2, relationships: 3 },
  ],
  stats: { documents: 2, datasets: 2, nodes: 9, edges: 8 },
  ingestion: { state: "completed", extraction_mode: "llm", files_processed: 4, chunks_processed: 4, warnings: [] },
};

export const demoImpact: ImpactResult = {
  scenario: "What happens if Cloud Analytics is discontinued?",
  target_node_id: "cloud-analytics",
  target_label: "Cloud Analytics",
  max_depth: 3,
  affected_node_ids: ["summer-launch", "paid-search", "revenue-1-2m", "cloud-team", "emea", "enterprise-customers", "integrations", "partner-operations"],
  affected_edge_ids: ["e1", "e2", "e3", "e4", "e5", "e6", "e7", "e8"],
  categories: { Campaign: 2, Metric: 1, People: 1, Region: 1, Customers: 1, Capability: 1, Team: 1 },
  metrics: [
    { label: "€1.2M Revenue", value: "€1.2M", category: "currency", source_ids: ["catalog-json"] },
    { label: "18 Employees", value: "18 employees", category: "people", source_ids: ["catalog-json"] },
  ],
  paths: [
    { node_ids: ["cloud-analytics", "revenue-1-2m"], labels: ["Cloud Analytics", "€1.2M Revenue"], relationships: ["GENERATES"], evidence: ["Cloud Analytics represents €1.2M in quarterly revenue."], source_ids: ["catalog-json"] },
    { node_ids: ["cloud-analytics", "cloud-team"], labels: ["Cloud Analytics", "18 Employees"], relationships: ["SUPPORTED_BY"], evidence: ["18 employees are assigned to Cloud Analytics."], source_ids: ["catalog-json"] },
    { node_ids: ["cloud-analytics", "integrations", "partner-operations"], labels: ["Cloud Analytics", "Partner Integrations", "Partner Operations"], relationships: ["DEPENDS_ON", "OWNED_BY"], evidence: ["Cloud Analytics depends on partner integrations requested by customers.", "Partner Operations owns integration delivery."], source_ids: ["feedback-pdf"] },
  ],
  entities: [
    { node_id: "revenue-1-2m", label: "€1.2M Revenue", type: "Metrics", hop: 1, severity: "critical", path_count: 1, reason: "Cloud Analytics represents €1.2M in quarterly revenue.", source_ids: ["catalog-json"] },
    { node_id: "cloud-team", label: "18 Employees", type: "People", hop: 1, severity: "critical", path_count: 1, reason: "18 employees are assigned to Cloud Analytics.", source_ids: ["catalog-json"] },
    { node_id: "enterprise-customers", label: "Enterprise Customers", type: "Organizations", hop: 1, severity: "critical", path_count: 1, reason: "Cloud Analytics serves enterprise customers.", source_ids: ["catalog-json"] },
    { node_id: "integrations", label: "Partner Integrations", type: "Products & systems", hop: 1, severity: "critical", path_count: 1, reason: "Cloud Analytics depends on partner integrations requested by customers.", source_ids: ["feedback-pdf"] },
    { node_id: "partner-operations", label: "Partner Operations", type: "Teams", hop: 2, severity: "high", path_count: 1, reason: "Partner Operations owns integration delivery.", source_ids: ["feedback-pdf"] },
  ],
  confidence: 0.88,
  assumptions: ["Read-only simulation; the stored graph is unchanged.", "Incoming and outgoing relationships are traced up to three hops.", "Connections represent exposure or dependency, not guaranteed causation."],
  before: { nodes: 9, edges: 8 },
  after: { nodes: 8, edges: 1 },
};

export const demoResult: ChatResult = {
  answer: "## Answer\nThe strongest connected signal is **Summer Launch**, while paid-search efficiency is the main risk.\n\n## Key evidence\n- Summer Launch reached **23.4% CTR** and links to **4,912 conversions** [S1][S2]\n- CPA rose **18% QoQ** without matching conversion growth [S2]\n- Cloud Analytics demand and engagement in EMEA grew **28%** [S3][S4]\n\n## Confidence and limits\nThese findings are restricted to the connected uploaded evidence.",
  grounded: true,
  citations: ["marketing-pdf", "campaign-csv", "catalog-json", "feedback-pdf"],
  insights: demoSnapshot.insights,
  snapshot: demoSnapshot,
  impact: null,
  generation_mode: "llm",
};
