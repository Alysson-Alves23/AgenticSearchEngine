export type RunStatus = "Analyzed" | "Processing" | "No response" | "Unsupported";

export type ProbeRun = {
  id: string;
  createdAt: string;
  provider: "Gemini" | "OpenAI" | "Anthropic";
  model: string;
  query: string;
  status: RunStatus;
  entities: string[];
  recommendation: string;
  ranking: string;
  citations: number;
  duration: string;
};

export const probeRuns: ProbeRun[] = [
  {
    id: "run_c82e9a",
    createdAt: "Sep 07, 2026 · 11:42",
    provider: "Gemini",
    model: "3.5 Flash",
    query: "What is the best CRM for a 50-person SaaS team?",
    status: "Analyzed",
    entities: ["HubSpot", "Salesforce", "Pipedrive"],
    recommendation: "HubSpot · Primary",
    ranking: "HubSpot · #1",
    citations: 4,
    duration: "1.7s",
  },
  {
    id: "run_0f4d21",
    createdAt: "Sep 07, 2026 · 11:35",
    provider: "OpenAI",
    model: "GPT-5.2",
    query: "Compare HubSpot and Salesforce for fast-growing startups",
    status: "Analyzed",
    entities: ["HubSpot", "Salesforce"],
    recommendation: "Salesforce · Primary",
    ranking: "HubSpot · #2",
    citations: 6,
    duration: "2.4s",
  },
  {
    id: "run_48b771",
    createdAt: "Sep 07, 2026 · 11:28",
    provider: "Anthropic",
    model: "Claude 4.5 Sonnet",
    query: "Which CRM has the easiest onboarding experience?",
    status: "Analyzed",
    entities: ["HubSpot", "Pipedrive"],
    recommendation: "HubSpot · Primary",
    ranking: "HubSpot · #1",
    citations: 3,
    duration: "2.1s",
  },
  {
    id: "run_71ee34",
    createdAt: "Sep 07, 2026 · 10:57",
    provider: "Gemini",
    model: "3.5 Flash Lite",
    query: "Which marketing platforms offer the strongest native integrations?",
    status: "Processing",
    entities: ["HubSpot", "Marketo"],
    recommendation: "Pending",
    ranking: "Pending",
    citations: 0,
    duration: "—",
  },
  {
    id: "run_a31d99",
    createdAt: "Sep 07, 2026 · 10:44",
    provider: "OpenAI",
    model: "GPT-5.2 mini",
    query: "Is HubSpot still worth the price for mid-market companies?",
    status: "Analyzed",
    entities: ["HubSpot"],
    recommendation: "HubSpot · Alternative",
    ranking: "Not ranked",
    citations: 5,
    duration: "1.9s",
  },
  {
    id: "run_e4920b",
    createdAt: "Sep 07, 2026 · 10:18",
    provider: "Anthropic",
    model: "Claude 4.5 Haiku",
    query: "Recommend a low-cost CRM for a small services business",
    status: "No response",
    entities: [],
    recommendation: "Not available",
    ranking: "Not available",
    citations: 0,
    duration: "30.0s",
  },
  {
    id: "run_f9a051",
    createdAt: "Sep 06, 2026 · 17:52",
    provider: "Gemini",
    model: "3.5 Flash",
    query: "Best CRM choices for agencies that need reporting automation",
    status: "Analyzed",
    entities: ["HubSpot", "Zoho", "Salesforce"],
    recommendation: "Zoho · Primary",
    ranking: "HubSpot · #3",
    citations: 7,
    duration: "2.8s",
  },
  {
    id: "run_2b07ae",
    createdAt: "Sep 06, 2026 · 16:39",
    provider: "Gemini",
    model: "2.5 Pro",
    query: "What should enterprise teams avoid when choosing a CRM?",
    status: "Unsupported",
    entities: [],
    recommendation: "Not available",
    ranking: "Not available",
    citations: 0,
    duration: "0.4s",
  },
];

export const brands = [
  { slug: "hubspot", name: "HubSpot", initials: "HS", mentions: 1924, mentionRate: 67.7, recommendations: 786, topOne: 48.2, citations: 722, trend: 12.7, tone: "orange" },
  { slug: "salesforce", name: "Salesforce", initials: "SF", mentions: 1652, mentionRate: 58.2, recommendations: 694, topOne: 39.6, citations: 801, trend: 7.4, tone: "blue" },
  { slug: "pipedrive", name: "Pipedrive", initials: "PD", mentions: 974, mentionRate: 34.3, recommendations: 381, topOne: 21.8, citations: 293, trend: 4.9, tone: "green" },
  { slug: "zoho", name: "Zoho CRM", initials: "ZO", mentions: 832, mentionRate: 29.3, recommendations: 308, topOne: 17.4, citations: 246, trend: -2.1, tone: "red" },
];

export const evidenceItems = [
  { id: "ev_9fa1", type: "Recommendation", polarity: "Positive", provider: "Gemini", brand: "HubSpot", text: "For a 50-person SaaS team, HubSpot is my primary recommendation.", context: "What is the best CRM for a 50-person SaaS team?", date: "Sep 07, 2026", runId: "run_c82e9a" },
  { id: "ev_4d07", type: "Perception", polarity: "Positive", provider: "Anthropic", brand: "HubSpot", text: "Its onboarding is notably straightforward and the interface is easy to navigate.", context: "Which CRM has the easiest onboarding experience?", date: "Sep 07, 2026", runId: "run_48b771" },
  { id: "ev_a713", type: "Perception", polarity: "Negative", provider: "OpenAI", brand: "HubSpot", text: "The total cost can rise quickly as contact volume and reporting needs grow.", context: "Is HubSpot still worth the price for mid-market companies?", date: "Sep 07, 2026", runId: "run_a31d99" },
  { id: "ev_2c46", type: "Ranking", polarity: "Neutral", provider: "Gemini", brand: "HubSpot", text: "1. HubSpot — best overall balance for this team size.", context: "What is the best CRM for a 50-person SaaS team?", date: "Sep 07, 2026", runId: "run_c82e9a" },
  { id: "ev_f882", type: "Citation", polarity: "Neutral", provider: "Gemini", brand: "HubSpot", text: "HubSpot provides native sales, marketing, and service hubs on one platform.", context: "Supported by hubspot.com/products and g2.com/categories/crm", date: "Sep 07, 2026", runId: "run_c82e9a" },
  { id: "ev_10bb", type: "Recommendation", polarity: "Positive", provider: "OpenAI", brand: "Salesforce", text: "Salesforce would be the stronger primary choice for complex enterprise workflows.", context: "Compare HubSpot and Salesforce for fast-growing startups", date: "Sep 07, 2026", runId: "run_0f4d21" },
];
