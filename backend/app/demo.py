DEMO_FILES: list[tuple[str, str, bytes]] = [
    (
        "marketing-report-q2.txt",
        "text/plain",
        b"""Q2 Marketing Report
Summer Launch generated the highest engagement during Q2 with a click-through rate of 23.4 percent.
The campaign generated 4,912 conversions from 148,000 website sessions.
Cloud Analytics revenue grew 32 percent and performed especially well in EMEA.
Cloud Analytics represents EUR 1.2 million in quarterly revenue.
The Cloud Product Team assigns 18 employees to Cloud Analytics delivery and support.
The marketing team recommends expanding the Summer Launch message into the next quarter.""",
    ),
    (
        "campaign-performance.csv",
        "text/csv",
        b"""campaign,product,region,ctr,conversions,cpa_change
Summer Launch,Cloud Analytics,EMEA,23.4%,4912,-4%
Paid Search,Cloud Analytics,EMEA,12.1%,2110,+18%
Partner Webinar,Data Platform,North America,17.8%,980,+2%""",
    ),
    (
        "product-catalog.json",
        "application/json",
        b"""{"products":[{"name":"Cloud Analytics","regions":["EMEA","North America"],"growth":"32%"},{"name":"Data Platform","regions":["North America"],"growth":"11%"}]}""",
    ),
    (
        "customer-feedback.txt",
        "text/plain",
        b"""EMEA customers reported rising demand for Cloud Analytics integrations.
Cloud Analytics engagement increased 28 percent in EMEA.
Several enterprise customers requested faster onboarding and more partner integrations.""",
    ),
]

DEMO_GRAPH_NODES = [
    {"id": "cloud-analytics", "label": "Cloud Analytics", "type": "Product", "detail": "€1.2M quarterly revenue · 18 employees · EMEA engagement +28%", "source_names": ["marketing-report-q2.txt", "product-catalog.json", "customer-feedback.txt"]},
    {"id": "summer-launch", "label": "Summer Launch", "type": "Campaign", "detail": "23.4% CTR · 4,912 conversions", "source_names": ["marketing-report-q2.txt", "campaign-performance.csv"]},
    {"id": "paid-search", "label": "Paid Search", "type": "Campaign", "detail": "CPA increased 18%", "source_names": ["campaign-performance.csv"]},
    {"id": "revenue-1-2m", "label": "€1.2M Revenue", "type": "Metric", "detail": "Quarterly revenue connected to Cloud Analytics", "source_names": ["marketing-report-q2.txt"]},
    {"id": "cloud-team", "label": "18 Employees", "type": "People", "detail": "Cloud Product Team delivery and support", "source_names": ["marketing-report-q2.txt"]},
    {"id": "emea", "label": "EMEA", "type": "Region", "detail": "Cloud Analytics engagement increased 28%", "source_names": ["product-catalog.json", "customer-feedback.txt"]},
    {"id": "enterprise-customers", "label": "Enterprise Customers", "type": "Customers", "detail": "Customers requesting Cloud Analytics integrations", "source_names": ["customer-feedback.txt"]},
    {"id": "integrations", "label": "Partner Integrations", "type": "Capability", "detail": "Requested by EMEA enterprise customers", "source_names": ["customer-feedback.txt"]},
    {"id": "partner-operations", "label": "Partner Operations", "type": "Team", "detail": "Owns partner integration delivery", "source_names": ["customer-feedback.txt"]},
]

DEMO_GRAPH_EDGES = [
    {"id": "demo-e1", "source": "summer-launch", "target": "cloud-analytics", "type": "PROMOTES", "evidence": "Summer Launch promoted Cloud Analytics and generated 4,912 conversions.", "source_names": ["marketing-report-q2.txt", "campaign-performance.csv"]},
    {"id": "demo-e2", "source": "paid-search", "target": "cloud-analytics", "type": "DRIVES_TRAFFIC_TO", "evidence": "Paid Search drives Cloud Analytics traffic, with CPA up 18%.", "source_names": ["campaign-performance.csv"]},
    {"id": "demo-e3", "source": "cloud-analytics", "target": "revenue-1-2m", "type": "GENERATES", "evidence": "Cloud Analytics represents €1.2M in quarterly revenue.", "source_names": ["marketing-report-q2.txt"]},
    {"id": "demo-e4", "source": "cloud-analytics", "target": "cloud-team", "type": "SUPPORTED_BY", "evidence": "18 employees support Cloud Analytics delivery.", "source_names": ["marketing-report-q2.txt"]},
    {"id": "demo-e5", "source": "emea", "target": "cloud-analytics", "type": "DEMANDS", "evidence": "EMEA engagement for Cloud Analytics increased 28%.", "source_names": ["product-catalog.json", "customer-feedback.txt"]},
    {"id": "demo-e6", "source": "cloud-analytics", "target": "enterprise-customers", "type": "SERVES", "evidence": "Enterprise customers use and request Cloud Analytics integrations.", "source_names": ["customer-feedback.txt"]},
    {"id": "demo-e7", "source": "cloud-analytics", "target": "integrations", "type": "DEPENDS_ON", "evidence": "Cloud Analytics demand depends on partner integrations.", "source_names": ["customer-feedback.txt"]},
    {"id": "demo-e8", "source": "integrations", "target": "partner-operations", "type": "OWNED_BY", "evidence": "Partner Operations owns integration delivery.", "source_names": ["customer-feedback.txt"]},
]

DEMO_INSIGHTS = [
    {"kind": "insight", "title": "Summer Launch leads engagement", "description": "23.4% CTR and 4,912 conversions make it the strongest connected campaign signal.", "supporting_sources": 2, "relationships": 3},
    {"kind": "risk", "title": "Paid acquisition cost is rising", "description": "Paid Search CPA increased 18% without matching the Summer Launch conversion performance.", "supporting_sources": 1, "relationships": 2},
    {"kind": "opportunity", "title": "EMEA demand is accelerating", "description": "Cloud Analytics engagement increased 28%, supported by product and customer signals.", "supporting_sources": 3, "relationships": 4},
]
