// Typed mirror of the internal analytical read contract.
export interface AnalysisComponentProvenanceResponse {
  analysis_id: string;
  analysis_type: string;
  document_sha256: string;
  analyzer: string;
  analyzer_version: string;
  judge: string | null;
  judge_version: string | null;
  provider: string | null;
  requested_model: string | null;
  reported_model: string | null;
  prompt_version: string | null;
}
export interface AnalysisComponentReference {
  analysis_id: string;
  analysis_type: string;
  document_sha256: string;
}
export interface CaptureRunMetadataResponse {
  outcome: string;
  http_status: number | null;
  started_at: string;
  finished_at: string;
  elapsed_ms: number | null;
  record_sha256: string;
  created_at: string;
}
export interface CitationSourceObservation {
  source_index: number;
  url: string;
  title: string | null;
}
export interface CitationSupportAttribution {
  support_index: number;
  source_indices: (number)[];
  localization_status: CitationSupportLocalizationStatus;
  start: number | null;
  end: number | null;
  text: string | null;
  entity_ids: (string)[];
}
export type CitationSupportLocalizationStatus = 'PROVIDED_SPAN' | 'LOCATED_FROM_TEXT' | 'UNLOCATABLE';
export interface CompetitiveWinRate {
  wins: number;
  losses: number;
  comparisons: number;
  value: number | null;
}
export interface ConsolidatedEntityObservation {
  entity_id: string;
  mention: EntityMention;
  recommendation: EntityRecommendation;
  perception: EntityPerception;
  ranking: EntityRanking;
  citation_support_indices: (number)[];
}
export interface DomainObservation {
  hostname: string;
  observation_count: number;
  run_ids: (string)[];
  citation_urls: (string)[];
  configured_entity_owners: (string)[];
  owned_domain_observation_count: number;
  observations: (SourceObservation)[];
}
export interface EntityCitationSupportObservation {
  run_id: string;
  consolidated_analysis: AnalysisComponentReference;
  source_analysis: AnalysisComponentReference;
  support_index: number;
  source_indices: (number)[];
  sources: (CitationSourceObservation)[];
  localization_status: CitationSupportLocalizationStatus;
  start: number | null;
  end: number | null;
  text: string | null;
}
export interface EntityDetailResponse {
  snapshot_id: string;
  entity: EntityMetricSummary;
  run_occurrences: (EntityRunOccurrence)[];
  recommendation_examples: (EntityRecommendationExample)[];
  perception_observations: (EntityPerceptionObservation)[];
  ranking_observations: (EntityRankingObservation)[];
  ranking_relations: (EntityRankingRelationObservation)[];
  citation_support_observations: (EntityCitationSupportObservation)[];
}
export interface EntityListResponse {
  snapshot_id: string;
  items: (EntityMetricSummary)[];
}
export interface EntityMention {
  entity_id: string;
  canonical_name: string;
  mentioned: boolean;
  mentions: (MentionSpan)[];
}
export interface EntityMetricSummary {
  entity_id: string;
  eligible_probe_count: number;
  mention_share: MetricValue;
  recommendation_share: MetricValue;
  top_1_share: MetricValue;
  top_3_share: MetricValue;
  citation_share: MetricValue;
  competitive_win_rate: CompetitiveWinRate;
  canonical_name: string;
}
export interface EntityPerception {
  entity_id: string;
  perceptions: (PerceptionEvidence)[];
}
export interface EntityPerceptionObservation {
  run_id: string;
  consolidated_analysis: AnalysisComponentReference;
  source_analysis: AnalysisComponentReference;
  polarity: PerceptionPolarity;
  start: number;
  end: number;
  text: string;
}
export interface EntityRanking {
  entity_id: string;
  position: number | null;
  explicitly_ranked: boolean;
  evidence: (RankingEvidence)[];
}
export interface EntityRankingObservation {
  run_id: string;
  consolidated_analysis: AnalysisComponentReference;
  source_analysis: AnalysisComponentReference;
  position: number;
  evidence: (RankingEvidence)[];
}
export interface EntityRankingRelationObservation {
  run_id: string;
  consolidated_analysis: AnalysisComponentReference;
  source_analysis: AnalysisComponentReference;
  ahead_entity_id: string;
  behind_entity_id: string;
  evidence: (RankingEvidence)[];
}
export interface EntityRecommendation {
  entity_id: string;
  decision: RecommendationDecision;
  strength: RecommendationStrength;
  explicitly_recommended: boolean;
  explicitly_discouraged: boolean;
  evidence: (RecommendationEvidence)[];
}
export interface EntityRecommendationExample {
  run_id: string;
  consolidated_analysis: AnalysisComponentReference;
  source_analysis: AnalysisComponentReference;
  decision: RecommendationDecision;
  strength: RecommendationStrength;
  evidence: RecommendationEvidence;
}
export interface EntityRunOccurrence {
  run_id: string;
  consolidated_analysis: AnalysisComponentReference;
  source_analysis: AnalysisComponentReference;
  normalization_id: string | null;
  normalization_status: string;
  mentioned: boolean;
  recommendation_decision: RecommendationDecision;
  ranking_position: number | null;
  citation_support_count: number;
}
export interface EntityVisibilityMetrics {
  entity_id: string;
  eligible_probe_count: number;
  mention_share: MetricValue;
  recommendation_share: MetricValue;
  top_1_share: MetricValue;
  top_3_share: MetricValue;
  citation_share: MetricValue;
  competitive_win_rate: CompetitiveWinRate;
}
export interface EvidenceHistoryResponse {
  snapshot_id: string;
  items: (EvidenceItemResponse)[];
  next_cursor: string | null;
}
export interface EvidenceItemResponse {
  run_id: string;
  entity_id: string | null;
  entity_ids: (string)[];
  evidence_type: EvidenceType;
  start: number | null;
  end: number | null;
  text: string | null;
  language: string;
  provider: string;
  surface: string;
  requested_model: string;
  reported_model: string | null;
  consolidated_analysis: AnalysisComponentReference;
  source_provenance: AnalysisComponentProvenanceResponse;
  recommendation_decision: RecommendationDecision | null;
  recommendation_strength: RecommendationStrength | null;
  polarity: PerceptionPolarity | null;
  position: number | null;
  ahead_entity_id: string | null;
  behind_entity_id: string | null;
  support_index: number | null;
  source_indices: (number)[];
  sources: (CitationSourceObservation)[];
  localization_status: CitationSupportLocalizationStatus | null;
}
export type EvidenceType = 'recommendation' | 'perception' | 'ranking' | 'ranking_relation' | 'citation';
export interface MentionSpan {
  start: number;
  end: number;
  text: string;
}
export interface MetricCoverage {
  selected_probe_count: number;
  eligible_probe_count: number;
  excluded_probe_count: number;
  exclusions: MetricExclusions;
}
export interface MetricExclusions {
  no_response: number;
  parse_error: number;
  unsupported: number;
  text_unavailable: number;
}
export interface MetricSnapshotDetailResponse {
  id: string;
  created_at: string;
  metric_set: string;
  schema_version: string;
  calculator: string;
  calculator_version: string;
  scope_sha256: string;
  document_sha256: string;
  coverage: MetricCoverage;
  consolidated_analyses: (AnalysisComponentReference)[];
  entities: (EntityVisibilityMetrics)[];
}
export interface MetricValue {
  numerator: number;
  denominator: number;
  value: number | null;
}
export interface NormalizationProvenance {
  response_artifact_id: string | null;
  response_sha256: string | null;
  normalizer: string;
  normalizer_version: string;
}
export interface NormalizationReadResponse {
  id: string;
  schema_version: string;
  response: NormalizedResponse | null;
  search: NormalizedSearch;
  citations: (NormalizedCitation)[];
  citation_supports: (NormalizedCitationSupport)[];
  provenance: NormalizationProvenance;
  document_sha256: string;
}
export interface NormalizedCitation {
  source_index: number;
  url: string;
  title: string | null;
}
export interface NormalizedCitationSupport {
  start_index: number | null;
  end_index: number | null;
  text: string | null;
  source_indices: (number)[];
}
export interface NormalizedResponse {
  text: string;
}
export interface NormalizedSearch {
  observed: boolean;
  queries: (string)[];
}
export interface PerceptionEvidence {
  start: number;
  end: number;
  text: string;
  polarity: PerceptionPolarity;
}
export type PerceptionPolarity = 'POSITIVE' | 'NEGATIVE' | 'MIXED' | 'NEUTRAL';
export interface RankingEvidence {
  start: number;
  end: number;
  text: string;
}
export interface RankingRelation {
  ahead_entity_id: string;
  behind_entity_id: string;
  evidence: (RankingEvidence)[];
}
export type RecommendationDecision = 'RECOMMENDED' | 'DISCOURAGED' | 'NEUTRAL' | 'UNCERTAIN';
export interface RecommendationEvidence {
  start: number;
  end: number;
  text: string;
}
export type RecommendationStrength = 'PRIMARY' | 'ALTERNATIVE' | 'NONE';
export interface RunComponentProvenanceResponse {
  consolidated: AnalysisComponentProvenanceResponse;
  entity_mention: AnalysisComponentProvenanceResponse;
  recommendation: AnalysisComponentProvenanceResponse;
  perception: AnalysisComponentProvenanceResponse;
  ranking: AnalysisComponentProvenanceResponse;
  citation_attribution: AnalysisComponentProvenanceResponse;
}
export interface SnapshotRunDetailResponse {
  snapshot_id: string;
  run_id: string;
  consolidated_analysis_id: string;
  normalization_id: string | null;
  normalization_status: string;
  language: string;
  text_available: boolean;
  provider: string;
  surface: string;
  requested_model: string;
  reported_model: string | null;
  query: string;
  capture: CaptureRunMetadataResponse;
  normalization: NormalizationReadResponse | null;
  entities: (ConsolidatedEntityObservation)[];
  mentions: (EntityMention)[];
  recommendations: (EntityRecommendation)[];
  perceptions: (EntityPerception)[];
  rankings: (EntityRanking)[];
  ranking_relations: (RankingRelation)[];
  citations: (CitationSourceObservation)[];
  citation_supports: (CitationSupportAttribution)[];
  component_provenance: RunComponentProvenanceResponse;
}
export interface SnapshotRunHistoryResponse {
  items: (SnapshotRunListItem)[];
  next_cursor: string | null;
}
export interface SnapshotRunListItem {
  run_id: string;
  consolidated_analysis_id: string;
  normalization_id: string | null;
  created_at: string;
  normalization_status: string;
  provider: string;
  surface: string;
  requested_model: string;
  reported_model: string | null;
  query: string;
  entity_count: number;
  mention_count: number;
  recommended_count: number;
  ranking_observation_count: number;
  citation_support_count: number;
}
export interface SourceObservation {
  run_id: string;
  consolidated_analysis_id: string;
  source_index: number;
  url: string;
  owned_entity_ids: (string)[];
  ownership_available: boolean;
}
export interface SourcesResponse {
  snapshot_id: string;
  observation_definition: string;
  domains: (DomainObservation)[];
  unparseable_url_count: number;
}
